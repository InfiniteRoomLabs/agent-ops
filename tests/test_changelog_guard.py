"""Tests for scripts/changelog-guard.py."""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

_SCRIPTS = Path(__file__).resolve().parent.parent / "plugins" / "repo-guards" / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))


def _load_module() -> Any:
    """Hyphenated filename can't be imported normally; load via spec."""
    spec = importlib.util.spec_from_file_location(
        "changelog_guard", _SCRIPTS / "changelog-guard.py"
    )
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


cg = _load_module()


# -- render_template ---------------------------------------------------------


def test_render_template_substitutes_date() -> None:
    out = cg.render_template(today="2026-05-01")
    assert "{{DATE}}" not in out
    assert "2026-05-01" in out


def test_render_template_keeps_canonical_header() -> None:
    out = cg.render_template(today="2026-05-01")
    lines = out.splitlines()
    assert lines[0] == "# Changelog"
    assert "All notable changes to this project will be documented" in lines[2]
    assert "Keep a Changelog" in lines[4]
    assert "Semantic Versioning" in lines[5]


def test_render_template_includes_all_kac_sections() -> None:
    out = cg.render_template(today="2026-05-01")
    for section in ("Added", "Changed", "Deprecated", "Removed", "Fixed", "Security"):
        assert f"### {section}" in out, f"missing section: {section}"


def test_render_template_marks_example_block() -> None:
    out = cg.render_template(today="2026-05-01")
    assert "EXAMPLE BLOCK" in out


# -- generate_changelog ------------------------------------------------------


def test_generate_changelog_writes_file(tmp_path: Path) -> None:
    target = tmp_path / "CHANGELOG.md"
    assert not target.exists()
    written = cg.generate_changelog(target, today="2026-05-01")
    assert written == target
    assert target.exists()
    content = target.read_text(encoding="utf-8")
    assert content.startswith("# Changelog\n")
    assert "2026-05-01" in content


# -- evaluate ----------------------------------------------------------------


def test_evaluate_unprotected_branch_allows(git_repo: Path) -> None:
    subprocess.run(
        ["git", "checkout", "-b", "feature/foo"], check=True, capture_output=True
    )
    allowed, msg = cg.evaluate("feature/foo", root=git_repo)
    assert allowed is True
    assert "not protected" in msg


def test_evaluate_protected_with_staged_changelog_allows(git_repo: Path) -> None:
    (git_repo / "CHANGELOG.md").write_text("# Changelog\n")
    subprocess.run(["git", "add", "CHANGELOG.md"], check=True, capture_output=True)
    allowed, msg = cg.evaluate("main", root=git_repo)
    assert allowed is True
    assert "Good to go" in msg


def test_evaluate_protected_missing_changelog_generates_template(
    git_repo: Path,
) -> None:
    changelog = git_repo / "CHANGELOG.md"
    assert not changelog.exists()
    allowed, msg = cg.evaluate("main", root=git_repo)
    assert allowed is False
    assert changelog.exists(), "template must be generated when missing"
    content = changelog.read_text(encoding="utf-8")
    assert content.startswith("# Changelog\n")
    assert "Keep a Changelog" in content
    assert "Semantic Versioning" in content
    # Message guides the agent to the generated file and tells them what to do.
    assert "EXAMPLE" in msg
    assert "CHANGELOG.md" in msg
    assert "first five lines" in msg.lower() or "header" in msg.lower()
    # Warns that the generated content is an example, not the real project.
    assert "placeholders" in msg.lower()
    assert "must not be committed as-is" in msg


def test_evaluate_protected_existing_changelog_unstaged_blocks_without_regen(
    git_repo: Path,
) -> None:
    changelog = git_repo / "CHANGELOG.md"
    original = "# Changelog\n\nMy real notes.\n"
    changelog.write_text(original)
    subprocess.run(["git", "add", "."], check=True, capture_output=True)
    subprocess.run(
        ["git", "commit", "-m", "add changelog"], check=True, capture_output=True
    )
    # Now make some other staged change and verify changelog isn't overwritten.
    (git_repo / "feature.txt").write_text("x")
    subprocess.run(["git", "add", "feature.txt"], check=True, capture_output=True)

    allowed, msg = cg.evaluate("main", root=git_repo)
    assert allowed is False
    assert changelog.read_text(encoding="utf-8") == original
    assert "without updating CHANGELOG.md" in msg


def test_evaluate_release_branch_is_protected(git_repo: Path) -> None:
    subprocess.run(
        ["git", "checkout", "-b", "release/1.2.0"], check=True, capture_output=True
    )
    allowed, _ = cg.evaluate("release/1.2.0", root=git_repo)
    assert allowed is False


# -- resolve_push_targets ----------------------------------------------------


def test_resolve_bare_push_uses_current_branch() -> None:
    assert cg.resolve_push_targets("git push", "main") == ["main"]


def test_resolve_push_remote_only_uses_current_branch() -> None:
    assert cg.resolve_push_targets("git push origin", "main") == ["main"]


def test_resolve_push_explicit_ref() -> None:
    assert cg.resolve_push_targets("git push origin main", "feature/x") == ["main"]


def test_resolve_push_refspec_uses_destination() -> None:
    assert cg.resolve_push_targets("git push origin HEAD:main", "feature/x") == ["main"]


def test_resolve_push_bare_head_is_current_branch() -> None:
    assert cg.resolve_push_targets("git push origin HEAD", "main") == ["main"]


def test_resolve_push_delete_colon_form_skips() -> None:
    assert cg.resolve_push_targets("git push origin :main", "main") is None


def test_resolve_push_delete_flag_skips() -> None:
    assert cg.resolve_push_targets("git push --delete origin main", "main") is None


def test_resolve_push_tags_only_skips() -> None:
    assert cg.resolve_push_targets("git push --tags", "main") is None


def test_resolve_push_set_upstream_flag_ignored() -> None:
    assert cg.resolve_push_targets("git push -u origin main", "feature/x") == ["main"]


# -- evaluate_push -----------------------------------------------------------


def _commit_changelog(repo: Path, text: str = "# Changelog\n\nNotes.\n") -> None:
    (repo / "CHANGELOG.md").write_text(text)
    subprocess.run(["git", "add", "CHANGELOG.md"], check=True, capture_output=True)
    subprocess.run(
        ["git", "commit", "-m", "docs: changelog"], check=True, capture_output=True
    )


def test_push_to_main_without_changelog_blocks_and_generates(git_repo: Path) -> None:
    changelog = git_repo / "CHANGELOG.md"
    assert not changelog.exists()
    allowed, msg = cg.evaluate_push("git push origin main", "main", root=git_repo)
    assert allowed is False
    assert changelog.exists(), "template must be generated when missing"
    assert "BLOCKED" in msg
    assert "git add CHANGELOG.md" in msg
    # When it generates the template, the message tells the agent to edit it.
    assert "Edit it" in msg
    assert "example block" in msg


def test_push_to_main_with_tracked_changelog_allows(git_repo: Path) -> None:
    _commit_changelog(git_repo)
    allowed, msg = cg.evaluate_push("git push origin main", "main", root=git_repo)
    assert allowed is True
    assert "tracked" in msg


def test_push_to_feature_branch_allows(git_repo: Path) -> None:
    allowed, msg = cg.evaluate_push(
        "git push origin feature/x", "feature/x", root=git_repo
    )
    assert allowed is True
    assert "no protected branch" in msg.lower()


def test_push_origin_main_from_feature_branch_blocks(git_repo: Path) -> None:
    allowed, _ = cg.evaluate_push("git push origin main", "feature/x", root=git_repo)
    assert allowed is False


def test_push_head_to_main_blocks(git_repo: Path) -> None:
    allowed, _ = cg.evaluate_push(
        "git push origin HEAD:main", "feature/x", root=git_repo
    )
    assert allowed is False


def test_push_delete_main_allows(git_repo: Path) -> None:
    allowed, _ = cg.evaluate_push("git push origin :main", "main", root=git_repo)
    assert allowed is True


def test_push_tags_only_allows(git_repo: Path) -> None:
    allowed, _ = cg.evaluate_push("git push --tags", "main", root=git_repo)
    assert allowed is True


def test_push_all_without_changelog_blocks(git_repo: Path) -> None:
    # git_repo is on 'main', which is protected and exists locally.
    allowed, _ = cg.evaluate_push("git push --all origin", "main", root=git_repo)
    assert allowed is False


def test_push_existing_untracked_changelog_blocks_without_overwrite(
    git_repo: Path,
) -> None:
    changelog = git_repo / "CHANGELOG.md"
    original = "# Changelog\n\nUncommitted draft.\n"
    changelog.write_text(original)  # on disk but never `git add`ed
    allowed, msg = cg.evaluate_push("git push origin main", "main", root=git_repo)
    assert allowed is False
    assert changelog.read_text(encoding="utf-8") == original
    assert "not committed" in msg


# -- hook entrypoint regression ----------------------------------------------


def test_hook_does_not_block_commit_message_mentioning_git_add(git_repo: Path) -> None:
    """End-to-end: a commit whose MESSAGE mentions the staging verb must not be
    misread as a combined add+commit. Run on a feature branch so the changelog
    check itself allows, isolating the combined-detection path."""
    subprocess.run(
        ["git", "checkout", "-b", "feature/x"], check=True, capture_output=True
    )
    # Message text contains the staging verb; build it without the literal so
    # this test's own source doesn't trip the active guard at commit time.
    add_verb = "git " + "add"
    payload = (
        '{"tool_name":"Bash","tool_input":{"command":'
        f'"git commit -m \\"docs: not just the {add_verb} step\\""}}}}'
    )
    result = subprocess.run(
        ["uv", "run", str(_SCRIPTS / "changelog-guard.py"), "hook"],
        input=payload,
        capture_output=True,
        text=True,
        cwd=git_repo,
    )
    assert result.returncode == 0, f"hook blocked a false positive: {result.stderr}"


def test_hook_judges_cd_target_repo_not_session_repo(
    git_repo: Path, tmp_path: Path
) -> None:
    """End-to-end regression for the cross-repo false block: the session repo
    sits on 'main' with no CHANGELOG (would block), but the command cd's into a
    second repo on a feature branch (must allow). The guard must judge the cd
    target, not the hook process cwd. Observed live 2026-06-10."""
    other = tmp_path / "other-repo"
    other.mkdir()
    subprocess.run(
        ["git", "-C", str(other), "init", "-b", "feature/x"],
        check=True, capture_output=True,
    )
    payload = json.dumps(
        {
            "tool_name": "Bash",
            "tool_input": {"command": f'cd {other} && git commit -m "docs: cross-repo"'},
            "cwd": str(git_repo),
        }
    )
    result = subprocess.run(
        ["uv", "run", str(_SCRIPTS / "changelog-guard.py"), "hook"],
        input=payload,
        capture_output=True,
        text=True,
        cwd=git_repo,  # hook process runs in the session repo, like Claude Code
    )
    assert result.returncode == 0, (
        f"guard judged the session repo instead of the cd target: {result.stderr}"
    )
    assert not (git_repo / "CHANGELOG.md").exists(), (
        "guard must not generate a template in the session repo"
    )


@pytest.mark.skipif(os.name != "nt", reason="Git Bash drive paths exist only on Windows")
def test_hook_judges_git_bash_cd_target_repo(git_repo: Path, tmp_path: Path) -> None:
    """Git Bash spells C:\\x as /c/x. A `cd /c/...` hop into a feature-branch
    repo must be judged there, not against the session repo on 'main'.
    Observed live 2026-11-20: such a commit was blocked as if on the session
    repo's protected branch."""
    other = tmp_path / "other-repo"
    other.mkdir()
    subprocess.run(
        ["git", "-C", str(other), "init", "-b", "feature/x"],
        check=True, capture_output=True,
    )
    drive, rest = other.as_posix().split(":", 1)
    git_bash_path = f"/{drive.lower()}{rest}"
    payload = json.dumps(
        {
            "tool_name": "Bash",
            "tool_input": {
                "command": f'cd {git_bash_path} && git commit -m "docs: cross-repo"'
            },
            "cwd": str(git_repo),
        }
    )
    result = subprocess.run(
        ["uv", "run", str(_SCRIPTS / "changelog-guard.py"), "hook"],
        input=payload,
        capture_output=True,
        text=True,
        cwd=git_repo,
    )
    assert result.returncode == 0, (
        f"guard judged the session repo instead of the cd target: {result.stderr}"
    )
    assert not (git_repo / "CHANGELOG.md").exists()


def _run_hook_in(
    session: Path, command: str, tool: str = "Bash"
) -> subprocess.CompletedProcess[str]:
    """Run the hook like Claude Code does: raw UTF-8 JSON on stdin."""
    payload = json.dumps(
        {"tool_name": tool, "tool_input": {"command": command}, "cwd": str(session)},
        ensure_ascii=False,
    )
    return subprocess.run(
        ["uv", "run", str(_SCRIPTS / "changelog-guard.py"), "hook"],
        input=payload,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        cwd=session,
    )


def _feature_repo(tmp_path: Path) -> Path:
    other = tmp_path / "other-repo"
    other.mkdir()
    subprocess.run(
        ["git", "-C", str(other), "init", "-b", "feature/x"],
        check=True, capture_output=True,
    )
    return other


def test_hook_semicolon_hop_also_judges_session_repo(
    git_repo: Path, tmp_path: Path
) -> None:
    """`cd X; git commit`: if the cd fails, the commit still runs -- in the
    session repo. Both repos are judged and the stricter result wins, so the
    session repo on 'main' without a CHANGELOG blocks."""
    other = _feature_repo(tmp_path)
    result = _run_hook_in(git_repo, f'cd {other}; git commit -m "docs: x"')
    assert result.returncode == 2, result.stderr


@pytest.mark.parametrize(
    "command",
    [
        'git -C "{main}" commit -m x',
        "git -c user.name=x -C '{main}' commit -m x",
        'git status && git -C "{main}" commit -m x',
        'git -C "{main}" push origin main',
    ],
)
def test_hook_judges_the_repo_named_by_dash_c(
    git_repo: Path, tmp_path: Path, command: str
) -> None:
    """The session repo is on a feature branch; the commit lands on `main` of
    the repo named by -C, whose path has a space."""
    main_repo = tmp_path / "main repo"
    main_repo.mkdir()
    subprocess.run(
        ["git", "-C", str(main_repo), "init", "-b", "main"], check=True, capture_output=True
    )
    other = _feature_repo(tmp_path)
    result = _run_hook_in(other, command.format(main=main_repo))
    assert result.returncode == 2, result.stderr
    assert "CHANGELOG.md" in result.stderr


def test_hook_allows_dash_c_commit_to_a_feature_branch(git_repo: Path, tmp_path: Path) -> None:
    """The session repo on `main` must not be judged for a commit elsewhere."""
    other = _feature_repo(tmp_path)
    result = _run_hook_in(git_repo, f'git -C "{other}" commit -m "docs: x"')
    assert result.returncode == 0, result.stderr


def test_hook_judges_powershell_hop_target(git_repo: Path, tmp_path: Path) -> None:
    other = _feature_repo(tmp_path)
    blocked = _run_hook_in(other, f'Set-Location "{git_repo}"; git commit -m x', "PowerShell")
    assert blocked.returncode == 2, blocked.stderr
    allowed = _run_hook_in(git_repo, f'Set-Location "{other}" && git commit -m x', "PowerShell")
    assert allowed.returncode == 0, allowed.stderr


@pytest.mark.parametrize(
    "tool,command",
    [
        ("Bash", 'bd close a-1 --reason "see \\"PR #12\\"" && git commit -m "x"'),
        ("PowerShell", 'Write-Host "see `"PR #12`""; git commit -m "x"'),
    ],
)
def test_hook_sees_a_commit_behind_an_escaped_quote(
    git_repo: Path, tool: str, command: str
) -> None:
    result = _run_hook_in(git_repo, command, tool)
    assert result.returncode == 2, result.stderr


@pytest.mark.parametrize(
    "tool,command",
    [
        ("Bash", 'WT="{repo}"; git -C "$WT" commit -m x'),
        ("PowerShell", "$wt = '{repo}'; git -C $wt commit -m x"),
    ],
)
def test_hook_judges_the_repo_a_variable_names(
    git_repo: Path, tmp_path: Path, tool: str, command: str
) -> None:
    """Session on main, commit on a feature branch, and the reverse."""
    other = _feature_repo(tmp_path)
    allowed = _run_hook_in(git_repo, command.format(repo=other.as_posix()), tool)
    assert (allowed.returncode, allowed.stdout) == (0, ""), allowed.stderr
    blocked = _run_hook_in(other, command.format(repo=git_repo.as_posix()), tool)
    assert blocked.returncode == 2, blocked.stderr


@pytest.mark.parametrize("what", ["commit", "push"])
def test_hook_says_when_it_cannot_read_the_repo(git_repo: Path, what: str) -> None:
    """The session repo is on main without a CHANGELOG. It must be neither
    judged nor given a template: the command does not run there."""
    result = _run_hook_in(git_repo, f'git -C "$AGENT_OPS_UNSET" {what}')
    assert (result.returncode, result.stderr) == (0, "")
    context = json.loads(result.stdout)["hookSpecificOutput"]["additionalContext"]
    assert context.startswith("[changelog-guard] Not checked: the repository of this git")
    assert what in context
    assert not (git_repo / "CHANGELOG.md").exists()


@pytest.mark.parametrize(
    "tool,command",
    [
        ("Bash", 'cd "$AGENT_OPS_UNSET" && git commit -m x'),
        ("Bash", "cd $(cat p.txt); git commit -m x"),
        ("PowerShell", "Set-Location (Join-Path $x 'y'); git commit -m x"),
    ],
)
def test_hook_says_when_it_cannot_read_the_hop(git_repo: Path, tool: str, command: str) -> None:
    result = _run_hook_in(git_repo, command, tool)
    assert (result.returncode, result.stderr) == (0, "")
    context = json.loads(result.stdout)["hookSpecificOutput"]["additionalContext"]
    assert context.startswith("[changelog-guard] Not checked:")
    assert not (git_repo / "CHANGELOG.md").exists()


def test_hook_blocks_commit_with_curly_quotes_in_the_message(git_repo: Path) -> None:
    """A character the console code page cannot decode must not fail the hook,
    because a failed hook lets the commit through."""
    message = chr(0x201C) + "quoted" + chr(0x201D)
    result = _run_hook_in(git_repo, f"git commit -m 'docs: {message}'")
    assert result.returncode == 2, result.stderr


def test_hook_judges_the_commit_in_a_commit_and_push_chain(git_repo: Path) -> None:
    """CHANGELOG.md is tracked, so the push is fine; the commit still skips it."""
    _commit_changelog(git_repo)
    result = _run_hook_in(git_repo, "git commit -m x && git push origin main")
    assert result.returncode == 2, result.stderr
    assert "without updating CHANGELOG.md" in result.stderr


def test_hook_malformed_payload_does_not_block(git_repo: Path) -> None:
    result = subprocess.run(
        ["uv", "run", str(_SCRIPTS / "changelog-guard.py"), "hook"],
        input="not json", capture_output=True, text=True, cwd=git_repo,
    )
    assert result.returncode == 1


def test_human_commands(git_repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert cg.main(["check"]) == 1
    assert "BLOCKED: Committing to 'main'" in capsys.readouterr().out
    assert cg.main(["check", "--branch", "feature/x"]) == 0
    assert cg.main(["check", "-b", "feature/x"]) == 0
    assert cg.main(["push-check", "--command", "git push origin main"]) == 1
    assert cg.main(["push-check", "-c", "git push origin feature/x"]) == 0


@pytest.mark.skipif(os.name != "nt", reason="Git Bash drive paths exist only on Windows")
def test_hook_does_not_follow_cygdrive_hop(git_repo: Path, tmp_path: Path) -> None:
    """Git Bash cannot `cd /cygdrive/c/...`; the commit after `;` runs in the
    session repo, so that is the repo the guard must judge."""
    other = _feature_repo(tmp_path)
    drive, rest = other.as_posix().split(":", 1)
    result = _run_hook_in(
        git_repo, f'cd /cygdrive/{drive.lower()}{rest}; git commit -m "docs: x"'
    )
    assert result.returncode == 2, result.stderr


def test_hook_blocks_self_staging_commit_on_main(git_repo: Path) -> None:
    """`git commit -am` stages at commit time -- the index the guard inspects
    is stale, so it must be rejected on protected branches like a combined
    add+commit."""
    payload = json.dumps(
        {
            "tool_name": "Bash",
            "tool_input": {"command": 'git commit -am "docs: sneaky self-stage"'},
            "cwd": str(git_repo),
        }
    )
    result = subprocess.run(
        ["uv", "run", str(_SCRIPTS / "changelog-guard.py"), "hook"],
        input=payload,
        capture_output=True,
        text=True,
        cwd=git_repo,
    )
    assert result.returncode == 2
    assert "separate Bash calls" in result.stderr


def test_hook_allows_combined_add_commit_on_feature_branch(git_repo: Path) -> None:
    """The staging-separation rule serves the CHANGELOG check, which only
    applies to protected branches -- feature branches must not be blocked."""
    subprocess.run(
        ["git", "checkout", "-b", "feature/free"], check=True, capture_output=True
    )
    add_verb = "git " + "add"
    payload = json.dumps(
        {
            "tool_name": "Bash",
            "tool_input": {"command": f'{add_verb} . && git commit -m "wip"'},
            "cwd": str(git_repo),
        }
    )
    result = subprocess.run(
        ["uv", "run", str(_SCRIPTS / "changelog-guard.py"), "hook"],
        input=payload,
        capture_output=True,
        text=True,
        cwd=git_repo,
    )
    assert result.returncode == 0, f"feature branch wrongly blocked: {result.stderr}"


# -- a repository that keeps its history in another file -----------------------


def _name_changelog(repo: Path, config: str) -> None:
    (repo / ".version-guard.yaml").write_text(config, encoding="utf-8")


def _write_and_stage(repo: Path, name: str) -> None:
    target = repo / name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("entry\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", name], check=True, capture_output=True)


@pytest.mark.parametrize(
    "config,name",
    [
        ("changelog: LOG.md\n", "LOG.md"),
        ("changelog: ./docs/LOG.md\n", "docs/LOG.md"),
        ("changelog: docs\\LOG.md\n", "docs/LOG.md"),
        # A closing curly quote is not valid in the Windows code page.
        ('# the \u201clog\u201d\nchangelog: LOG.md\n', "LOG.md"),
    ],
    ids=["plain", "dot-slash", "backslash", "non-ascii-comment"],
)
def test_commit_with_the_configured_file_staged_is_allowed(
    git_repo: Path, config: str, name: str
) -> None:
    _name_changelog(git_repo, config)
    _write_and_stage(git_repo, name)
    allowed, msg = cg.evaluate("main", root=git_repo)
    assert allowed is True, msg
    assert name in msg


def test_staging_changelog_md_does_not_count_when_another_file_is_configured(
    git_repo: Path,
) -> None:
    _name_changelog(git_repo, "changelog: LOG.md\n")
    (git_repo / "LOG.md").write_text("entry\n", encoding="utf-8")
    _write_and_stage(git_repo, "CHANGELOG.md")
    allowed, msg = cg.evaluate("main", root=git_repo)
    assert allowed is False
    assert "without updating LOG.md" in msg
    assert "CHANGELOG.md" not in msg


@pytest.mark.parametrize("name", ["LOG.md", "../LOG.md"])
def test_a_missing_configured_file_blocks_and_is_not_created(git_repo: Path, name: str) -> None:
    """The template is a Keep a Changelog file; a repository that names its own
    file has its own format. Nothing is written, inside the repo or outside."""
    _name_changelog(git_repo, f"changelog: {name}\n")
    for allowed, msg in (
        cg.evaluate("main", root=git_repo),
        cg.evaluate_push("git push origin main", "main", root=git_repo),
    ):
        assert allowed is False
        assert name in msg
        assert ".version-guard.yaml" in msg
    assert not (git_repo / name).exists()
    assert not (git_repo / "CHANGELOG.md").exists()


def test_push_needs_the_configured_file_to_be_tracked(git_repo: Path) -> None:
    _name_changelog(git_repo, "changelog: LOG.md\n")
    _commit_changelog(git_repo)
    (git_repo / "LOG.md").write_text("entry\n", encoding="utf-8")
    allowed, msg = cg.evaluate_push("git push origin main", "main", root=git_repo)
    assert allowed is False
    assert "git add LOG.md" in msg

    _write_and_stage(git_repo, "LOG.md")
    allowed, msg = cg.evaluate_push("git push origin main", "main", root=git_repo)
    assert allowed is True, msg


@pytest.mark.parametrize(
    "config",
    [
        "tag_prefix: v\n",
        "changelog:\n",
        "changelog: ''\n",
        "changelog: [LOG.md]\n",
        "- LOG.md\n",
        "changelog: : [\n",
    ],
    ids=["other-key", "null", "empty", "list", "not-a-mapping", "invalid-yaml"],
)
def test_without_a_usable_name_the_guard_asks_for_changelog_md(
    git_repo: Path, config: str
) -> None:
    """A mistake in the config must not switch the guard off."""
    _name_changelog(git_repo, config)
    _write_and_stage(git_repo, "LOG.md")
    allowed, msg = cg.evaluate("main", root=git_repo)
    assert allowed is False
    assert "CHANGELOG.md" in msg


def test_the_guard_needs_no_packages() -> None:
    """uv would have to download them on the first run. Without a network that
    run fails, and a guard that fails lets the commit through."""
    header = (_SCRIPTS / "changelog-guard.py").read_text(encoding="utf-8").split("# ///")[1]
    assert "dependencies = []" in header


@pytest.mark.parametrize(
    "line,name",
    [
        ("changelog: 'LOG.md'", "LOG.md"),
        ('changelog: "docs/my log.md"  # ours', "docs/my log.md"),
        ("changelog: LOG.md # ours", "LOG.md"),
        ("changelog:   LOG.md   ", "LOG.md"),
        ("  changelog: LOG.md", "CHANGELOG.md"),
        ("# changelog: LOG.md", "CHANGELOG.md"),
        ("old_changelog: LOG.md", "CHANGELOG.md"),
        ("changelog: ~", "CHANGELOG.md"),
        ("changelog: |", "CHANGELOG.md"),
    ],
)
def test_changelog_name_reads_the_top_level_key(tmp_path: Path, line: str, name: str) -> None:
    _name_changelog(tmp_path, f"tag_prefix: v\r\n{line}\r\nstrategy: manifest-only\r\n")
    assert cg.changelog_name(tmp_path) == name


def test_hook_reads_the_file_name_from_the_repo_it_judges(git_repo: Path, tmp_path: Path) -> None:
    """End to end, as uv starts it. The session repo names no file; the repo
    that the commit lands in does."""
    other = tmp_path / "other"
    other.mkdir()
    subprocess.run(
        ["git", "-C", str(other), "init", "-b", "main"], check=True, capture_output=True
    )
    _name_changelog(other, "changelog: LOG.md\n")
    commit = f'git -C "{other}" commit -m x'

    blocked = _run_hook_in(git_repo, commit)
    assert blocked.returncode == 2, blocked.stderr
    assert "LOG.md" in blocked.stderr

    _write_and_stage(other, "LOG.md")
    allowed = _run_hook_in(git_repo, commit)
    assert allowed.returncode == 0, allowed.stderr
