"""Tests for version-guard.py."""

import io
import json
import subprocess as sp
from pathlib import Path
from typing import Callable

import pytest
import semver

import version_guard
from version_guard import ManifestSpec


def test_load_config_from_yaml(git_repo: Path) -> None:
    """Config file overrides auto-detection."""
    from version_guard import load_config

    (git_repo / ".version-guard.yaml").write_text(
        "manifests:\n"
        "  - path: custom/version.json\n"
        "    field: version\n"
        "protected_branches: '^(main|develop)$'\n"
        "strategy: conventional\n"
    )
    config = load_config(git_repo)
    assert len(config.manifests) == 1
    assert config.manifests[0].path == "custom/version.json"
    assert config.manifests[0].field == "version"
    assert config.protected_branches == "^(main|develop)$"
    assert config.strategy == "conventional"


def test_load_config_defaults_when_no_yaml(git_repo: Path) -> None:
    """No config file means sensible defaults."""
    from version_guard import load_config

    config = load_config(git_repo)
    assert config.strategy == "manifest-only"
    assert config.protected_branches == "^(main|master|release/.+)$"
    assert config.manifests == []
    assert config.changelog == "CHANGELOG.md"
    assert config.tag_prefix == "v"


def test_load_config_detects_commitlint(git_repo: Path) -> None:
    """Presence of commitlint config upgrades strategy to conventional."""
    from version_guard import load_config

    (git_repo / ".commitlintrc.json").write_text("{}")
    config = load_config(git_repo)
    assert config.strategy == "conventional"


def test_detect_package_json(git_repo: Path) -> None:
    from version_guard import detect_manifests
    (git_repo / "package.json").write_text('{"version": "1.2.3"}')
    manifests = detect_manifests(git_repo)
    assert len(manifests) == 1
    assert manifests[0].path == "package.json"
    assert manifests[0].field == "version"

def test_detect_pyproject_toml(git_repo: Path) -> None:
    from version_guard import detect_manifests
    (git_repo / "pyproject.toml").write_text('[project]\nname = "foo"\nversion = "0.1.0"\n')
    manifests = detect_manifests(git_repo)
    assert len(manifests) == 1
    assert manifests[0].path == "pyproject.toml"

def test_detect_plugin_json(git_repo: Path) -> None:
    from version_guard import detect_manifests
    plugin_dir = git_repo / ".claude-plugin"
    plugin_dir.mkdir()
    (plugin_dir / "plugin.json").write_text('{"version": "1.0.0"}')
    manifests = detect_manifests(git_repo)
    assert len(manifests) == 1
    assert manifests[0].path == ".claude-plugin/plugin.json"

def test_detect_no_manifests(git_repo: Path) -> None:
    from version_guard import detect_manifests
    manifests = detect_manifests(git_repo)
    assert manifests == []

def test_detect_multiple_manifests(git_repo: Path) -> None:
    from version_guard import detect_manifests
    (git_repo / "package.json").write_text('{"version": "1.0.0"}')
    (git_repo / "pyproject.toml").write_text('[project]\nname = "x"\nversion = "1.0.0"\n')
    manifests = detect_manifests(git_repo)
    assert len(manifests) == 2


def test_read_version_from_json(git_repo: Path) -> None:
    from version_guard import read_manifest_version
    (git_repo / "package.json").write_text('{"version": "2.1.0"}')
    version = read_manifest_version(git_repo, ManifestSpec(path="package.json", field="version"))
    assert version == "2.1.0"

def test_read_version_from_toml(git_repo: Path) -> None:
    from version_guard import read_manifest_version
    (git_repo / "pyproject.toml").write_text('[project]\nname = "foo"\nversion = "3.0.1"\n')
    version = read_manifest_version(git_repo, ManifestSpec(path="pyproject.toml", field="project.version"))
    assert version == "3.0.1"

def test_read_version_missing_file(git_repo: Path) -> None:
    from version_guard import read_manifest_version
    version = read_manifest_version(git_repo, ManifestSpec(path="nope.json", field="version"))
    assert version is None

def test_read_version_missing_field(git_repo: Path) -> None:
    from version_guard import read_manifest_version
    (git_repo / "package.json").write_text('{"name": "foo"}')
    version = read_manifest_version(git_repo, ManifestSpec(path="package.json", field="version"))
    assert version is None

def test_manifest_consistency_all_match(git_repo: Path) -> None:
    from version_guard import check_manifest_consistency
    (git_repo / "package.json").write_text('{"version": "1.5.0"}')
    plugin_dir = git_repo / ".claude-plugin"
    plugin_dir.mkdir()
    (plugin_dir / "plugin.json").write_text('{"version": "1.5.0"}')
    specs = [
        ManifestSpec(path="package.json", field="version"),
        ManifestSpec(path=".claude-plugin/plugin.json", field="version"),
    ]
    ok, msg = check_manifest_consistency(git_repo, specs)
    assert ok is True

def test_manifest_consistency_mismatch(git_repo: Path) -> None:
    from version_guard import check_manifest_consistency
    (git_repo / "package.json").write_text('{"version": "1.5.0"}')
    plugin_dir = git_repo / ".claude-plugin"
    plugin_dir.mkdir()
    (plugin_dir / "plugin.json").write_text('{"version": "1.4.0"}')
    specs = [
        ManifestSpec(path="package.json", field="version"),
        ManifestSpec(path=".claude-plugin/plugin.json", field="version"),
    ]
    ok, msg = check_manifest_consistency(git_repo, specs)
    assert ok is False
    assert "1.5.0" in msg
    assert "1.4.0" in msg


# -- Task 5: Git tag version detection --


def test_get_latest_tag_version(tagged_repo: Path) -> None:
    from version_guard import get_latest_tag_version
    ver = get_latest_tag_version("v")
    assert ver == semver.Version.parse("1.0.0")


def test_get_latest_tag_version_no_tags(git_repo: Path) -> None:
    from version_guard import get_latest_tag_version
    ver = get_latest_tag_version("v")
    assert ver is None


def test_get_latest_tag_version_multiple(tagged_repo: Path) -> None:
    from version_guard import get_latest_tag_version
    (tagged_repo / "a.txt").write_text("a")
    sp.run(["git", "add", "."], check=True, capture_output=True)
    sp.run(["git", "commit", "-m", "feat: add a"], check=True, capture_output=True)
    sp.run(["git", "tag", "-a", "v1.1.0", "-m", "v1.1.0"], check=True, capture_output=True)
    ver = get_latest_tag_version("v")
    assert ver == semver.Version.parse("1.1.0")


# -- Task 6: Conventional commits parser --


def test_compute_bump_from_fix(tagged_repo: Path) -> None:
    from version_guard import compute_next_version
    (tagged_repo / "b.txt").write_text("b")
    sp.run(["git", "add", "."], check=True, capture_output=True)
    sp.run(["git", "commit", "-m", "fix: correct typo"], check=True, capture_output=True)
    nxt = compute_next_version(semver.Version.parse("1.0.0"), "v")
    assert nxt == semver.Version.parse("1.0.1")


def test_compute_bump_from_feat(tagged_repo: Path) -> None:
    from version_guard import compute_next_version
    (tagged_repo / "c.txt").write_text("c")
    sp.run(["git", "add", "."], check=True, capture_output=True)
    sp.run(["git", "commit", "-m", "feat: add widget"], check=True, capture_output=True)
    nxt = compute_next_version(semver.Version.parse("1.0.0"), "v")
    assert nxt == semver.Version.parse("1.1.0")


def test_compute_bump_from_breaking_bang(tagged_repo: Path) -> None:
    from version_guard import compute_next_version
    (tagged_repo / "d.txt").write_text("d")
    sp.run(["git", "add", "."], check=True, capture_output=True)
    sp.run(["git", "commit", "-m", "feat!: redesign API"], check=True, capture_output=True)
    nxt = compute_next_version(semver.Version.parse("1.0.0"), "v")
    assert nxt == semver.Version.parse("2.0.0")


def test_compute_bump_from_breaking_footer(tagged_repo: Path) -> None:
    from version_guard import compute_next_version
    (tagged_repo / "e.txt").write_text("e")
    sp.run(["git", "add", "."], check=True, capture_output=True)
    sp.run(["git", "commit", "-m", "feat: new thing\n\nBREAKING CHANGE: removed old API"], check=True, capture_output=True)
    nxt = compute_next_version(semver.Version.parse("1.0.0"), "v")
    assert nxt == semver.Version.parse("2.0.0")


def test_compute_bump_highest_wins(tagged_repo: Path) -> None:
    from version_guard import compute_next_version
    for name, msg in [("f.txt", "fix: a"), ("g.txt", "feat: b"), ("h.txt", "fix: c")]:
        (tagged_repo / name).write_text(name)
        sp.run(["git", "add", "."], check=True, capture_output=True)
        sp.run(["git", "commit", "-m", msg], check=True, capture_output=True)
    nxt = compute_next_version(semver.Version.parse("1.0.0"), "v")
    assert nxt == semver.Version.parse("1.1.0")


def test_compute_bump_no_bumping_commits(tagged_repo: Path) -> None:
    from version_guard import compute_next_version
    (tagged_repo / "i.txt").write_text("i")
    sp.run(["git", "add", "."], check=True, capture_output=True)
    sp.run(["git", "commit", "-m", "chore: update readme"], check=True, capture_output=True)
    nxt = compute_next_version(semver.Version.parse("1.0.0"), "v")
    assert nxt == semver.Version.parse("1.0.0")


def test_compute_bump_no_commits_since_tag(tagged_repo: Path) -> None:
    from version_guard import compute_next_version
    nxt = compute_next_version(semver.Version.parse("1.0.0"), "v")
    assert nxt == semver.Version.parse("1.0.0")


# -- Task 7: Core evaluate() function --


def test_evaluate_non_protected_branch(git_repo: Path) -> None:
    """Non-protected branches exit silently (no output)."""
    from version_guard import evaluate, VersionGuardConfig

    sp.run(["git", "checkout", "-b", "feature/foo"], check=True, capture_output=True)
    config = VersionGuardConfig()
    result = evaluate(
        config=config,
        project_dir=git_repo,
        commit_message="feat: something",
        is_tag=False,
    )
    assert result.allowed is True
    assert result.message == ""


def test_evaluate_release_commit_version_match(repo_with_manifest: Path) -> None:
    """Release commit with matching manifest version passes."""
    from version_guard import evaluate, VersionGuardConfig, ManifestSpec

    # Bump manifest to 1.1.0 and add a feat commit
    (repo_with_manifest / "new.txt").write_text("x")
    sp.run(["git", "add", "."], check=True, capture_output=True)
    sp.run(["git", "commit", "-m", "feat: add new"], check=True, capture_output=True)
    (repo_with_manifest / "package.json").write_text('{"version": "1.1.0"}')
    sp.run(["git", "add", "."], check=True, capture_output=True)

    config = VersionGuardConfig(
        strategy="conventional",
        manifests=[ManifestSpec(path="package.json", field="version")],
    )
    result = evaluate(
        config=config,
        project_dir=repo_with_manifest,
        commit_message="release: v1.1.0",
        is_tag=False,
    )
    assert result.allowed is True


def test_evaluate_release_commit_version_too_low(repo_with_manifest: Path) -> None:
    """Release commit with manifest version lower than computed blocks."""
    from version_guard import evaluate, VersionGuardConfig, ManifestSpec

    (repo_with_manifest / "new.txt").write_text("x")
    sp.run(["git", "add", "."], check=True, capture_output=True)
    sp.run(["git", "commit", "-m", "feat: add new"], check=True, capture_output=True)
    # Manifest says 1.0.1 but feat commit requires at least 1.1.0
    (repo_with_manifest / "package.json").write_text('{"version": "1.0.1"}')
    sp.run(["git", "add", "."], check=True, capture_output=True)

    config = VersionGuardConfig(
        strategy="conventional",
        manifests=[ManifestSpec(path="package.json", field="version")],
    )
    result = evaluate(
        config=config,
        project_dir=repo_with_manifest,
        commit_message="release: v1.0.1",
        is_tag=False,
    )
    assert result.allowed is False
    assert "too low" in result.message.lower() or "1.1.0" in result.message


def test_evaluate_release_commit_version_higher_warns(
    repo_with_manifest: Path,
) -> None:
    """Release commit with manifest version higher than computed warns but allows."""
    from version_guard import evaluate, VersionGuardConfig, ManifestSpec

    (repo_with_manifest / "new.txt").write_text("x")
    sp.run(["git", "add", "."], check=True, capture_output=True)
    sp.run(["git", "commit", "-m", "fix: small fix"], check=True, capture_output=True)
    # Manifest says 2.0.0 but fix commit only requires 1.0.1
    (repo_with_manifest / "package.json").write_text('{"version": "2.0.0"}')
    sp.run(["git", "add", "."], check=True, capture_output=True)

    config = VersionGuardConfig(
        strategy="conventional",
        manifests=[ManifestSpec(path="package.json", field="version")],
    )
    result = evaluate(
        config=config,
        project_dir=repo_with_manifest,
        commit_message="release: v2.0.0",
        is_tag=False,
    )
    assert result.allowed is True
    assert "higher" in result.message.lower()


def test_evaluate_tag_matches_manifest(repo_with_manifest: Path) -> None:
    """Tag creation matching manifest version passes."""
    from version_guard import evaluate, VersionGuardConfig, ManifestSpec

    config = VersionGuardConfig(
        manifests=[ManifestSpec(path="package.json", field="version")],
    )
    result = evaluate(
        config=config,
        project_dir=repo_with_manifest,
        commit_message="",
        is_tag=True,
        tag_version="1.0.0",
    )
    assert result.allowed is True


def test_evaluate_tag_mismatches_manifest(repo_with_manifest: Path) -> None:
    """Tag creation not matching manifest version blocks."""
    from version_guard import evaluate, VersionGuardConfig, ManifestSpec

    config = VersionGuardConfig(
        manifests=[ManifestSpec(path="package.json", field="version")],
    )
    result = evaluate(
        config=config,
        project_dir=repo_with_manifest,
        commit_message="",
        is_tag=True,
        tag_version="2.0.0",
    )
    assert result.allowed is False
    assert "2.0.0" in result.message
    assert "1.0.0" in result.message


def test_evaluate_manifest_consistency_blocks(git_repo: Path) -> None:
    """Manifests disagreeing blocks on release commits."""
    from version_guard import evaluate, VersionGuardConfig, ManifestSpec

    (git_repo / "package.json").write_text('{"version": "1.0.0"}')
    plugin_dir = git_repo / ".claude-plugin"
    plugin_dir.mkdir()
    (plugin_dir / "plugin.json").write_text('{"version": "0.9.0"}')
    sp.run(["git", "add", "."], check=True, capture_output=True)
    sp.run(
        ["git", "tag", "-a", "v1.0.0", "-m", "v1.0.0"],
        check=True,
        capture_output=True,
    )

    config = VersionGuardConfig(
        manifests=[
            ManifestSpec(path="package.json", field="version"),
            ManifestSpec(path=".claude-plugin/plugin.json", field="version"),
        ],
    )
    result = evaluate(
        config=config,
        project_dir=git_repo,
        commit_message="release: v1.0.0",
        is_tag=False,
    )
    assert result.allowed is False
    assert "disagree" in result.message.lower()


def test_evaluate_no_tags_advisory(git_repo: Path) -> None:
    """Repos with no tags get an advisory, never block."""
    from version_guard import evaluate, VersionGuardConfig

    # Need a manifest so we don't exit early at "no manifests found"
    (git_repo / "package.json").write_text('{"version": "1.0.0"}')
    sp.run(["git", "add", "."], check=True, capture_output=True)

    config = VersionGuardConfig(strategy="conventional")
    result = evaluate(
        config=config,
        project_dir=git_repo,
        commit_message="release: v1.0.0",
        is_tag=False,
    )
    assert result.allowed is True
    assert "no version tags" in result.message.lower()


# -- Task 8: CLI commands (check + hook) --


@pytest.fixture()
def fire(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> Callable[..., tuple[int, str, str]]:
    """Run the hook on a command; returns (exit code, stdout, stderr)."""

    def _fire(command: str, cwd: Path | None = None) -> tuple[int, str, str]:
        payload = {"tool_name": "Bash", "tool_input": {"command": command}}
        if cwd is not None:
            payload["cwd"] = str(cwd)
        monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(payload)))
        code = version_guard.main(["hook"])
        out = capsys.readouterr()
        return code, out.out, out.err

    return _fire


def _context(stdout: str) -> str:
    """The text Claude reads from the hook's one JSON object."""
    output = json.loads(stdout)["hookSpecificOutput"]
    assert output["hookEventName"] == "PreToolUse"
    return output["additionalContext"]


def test_check_command_passes(repo_with_manifest: Path) -> None:
    """check command exits 0 when manifests are consistent and version > tag."""
    # Bump manifest ahead of the tag so Tier 1 doesn't block
    (repo_with_manifest / "package.json").write_text('{"version": "1.1.0"}')
    sp.run(["git", "add", "."], check=True, capture_output=True)

    assert version_guard.main(["check", "--project-dir", str(repo_with_manifest)]) == 0


def test_check_command_blocks_unless_dry_run(
    repo_with_manifest: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Manifest and tag are both 1.0.0, so a release would be refused."""
    assert version_guard.main(["check", "-d", str(repo_with_manifest)]) == 1
    assert "not newer than" in capsys.readouterr().out
    assert version_guard.main(["check", "--dry-run"]) == 0
    assert "not newer than" in capsys.readouterr().out


def test_hook_ignores_non_commit(git_repo: Path, fire) -> None:
    """Hook exits 0 for non-commit Bash commands."""
    assert fire("ls -la") == (0, "", "")


def test_hook_blocks_combined_add_commit(git_repo: Path, fire) -> None:
    """Hook blocks combined git add + git commit."""
    assert fire('git add . && git commit -m "release: v1.0.0"')[0] == 2


def test_hook_ignores_non_git(git_repo: Path, fire) -> None:
    """Hook exits 0 for non-git operations."""
    assert fire("echo hello") == (0, "", "")


def test_hook_handles_git_tag_a_pattern(repo_with_manifest: Path, fire) -> None:
    """Hook correctly parses git tag -a v1.0.0 -m 'msg' (the most common form)."""
    # Tag matches manifest (1.0.0) so should pass
    assert fire('git tag -a v1.0.0 -m "Release v1.0.0"')[0] == 0


def test_hook_judges_a_tag_in_the_repo_named_by_dash_c(
    repo_with_manifest: Path, tmp_path: Path, fire
) -> None:
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    code, out, err = fire(f'git -C "{repo_with_manifest}" tag -a v9.9.9 -m x', elsewhere)
    assert (code, out) == (2, "")
    assert "Tag v9.9.9 does not match package.json version 1.0.0" in err


def test_hook_says_when_it_cannot_read_the_repo(repo_with_manifest: Path, fire) -> None:
    """Judged in the session repo, this tag would be refused."""
    code, out, err = fire('git -C "$AGENT_OPS_UNSET" tag v9.9.9', repo_with_manifest)
    assert (code, err) == (0, "")
    assert _context(out).startswith("[version-guard] Not checked:")


def test_hook_malformed_payload_does_not_block(monkeypatch: pytest.MonkeyPatch) -> None:
    """An uncaught error exits 1, which Claude Code treats as non-blocking."""
    monkeypatch.setattr("sys.stdin", io.StringIO("not json"))
    with pytest.raises(ValueError):
        version_guard.main(["hook"])


# -- advice on allowed commits reaches Claude --


def test_hook_advice_is_context_for_claude(repo_with_manifest: Path, fire) -> None:
    (repo_with_manifest / ".version-guard.yaml").write_text("strategy: conventional\n")
    sp.run(["git", "add", "."], check=True, capture_output=True)
    sp.run(["git", "commit", "-m", "feat: x"], check=True, capture_output=True)
    code, out, err = fire("git commit -m 'docs: y'")
    assert (code, err) == (0, "")
    assert "next version should be 1.1.0" in _context(out)


def test_hook_manifest_mismatch_on_a_regular_commit_does_not_say_blocked(
    repo_with_manifest: Path, fire
) -> None:
    """The commit goes ahead, so the advice must not claim it was blocked."""
    (repo_with_manifest / "pyproject.toml").write_text('[project]\nversion = "9.9.9"\n')
    code, out, _ = fire("git commit -m 'docs: y'")
    assert code == 0
    context = _context(out)
    assert context.startswith("[version-guard] WARN: Manifest versions disagree")
    assert "BLOCKED" not in context

    code, out, err = fire("git commit -m 'release: v9.9.9'")
    assert (code, out) == (2, "")
    assert err.startswith("BLOCKED: Manifest versions disagree")


def test_hook_no_tags_note_only_on_release_commits(git_repo: Path, fire) -> None:
    (git_repo / "package.json").write_text('{"version": "1.0.0"}')
    assert fire("git commit -m 'docs: y'") == (0, "", "")
    code, out, _ = fire("git commit -m 'release: v1.0.0'")
    assert code == 0
    assert "No version tags found" in _context(out)


def test_hook_advice_for_two_repos_is_one_json_object(
    repo_with_manifest: Path, tmp_path: Path, fire
) -> None:
    """`cd X; git commit` judges both repos; stdout must hold one object."""
    other = tmp_path / "other"
    other.mkdir()
    sp.run(["git", "init", "-b", "main"], check=True, capture_output=True, cwd=other)
    for repo in (repo_with_manifest, other):
        (repo / "package.json").write_text('{"version": "1.0.0"}')
        (repo / "Cargo.toml").write_text('[package]\nversion = "2.0.0"\n')
    code, out, _ = fire(f"cd '{other}'; git commit -m 'docs: y'", repo_with_manifest)
    assert code == 0
    assert _context(out).count("Manifest versions disagree") == 2


# -- config file shapes --


def test_load_config_ignores_unknown_keys(git_repo: Path) -> None:
    from version_guard import load_config

    (git_repo / ".version-guard.yaml").write_text(
        "future_option: 1\n"
        "manifests:\n"
        "  - path: VERSION\n"
        "    field: null\n"
        "    note: x\n"
        "  - path: package.json\n"
    )
    config = load_config(git_repo)
    assert config.manifests == [
        ManifestSpec(path="VERSION", field=None),
        ManifestSpec(path="package.json", field="version"),
    ]


@pytest.mark.parametrize(
    "text",
    [
        "tag_prefix: 1\n",
        "tag_prefix:\n",
        "manifests: package.json\n",
        "manifests: [package.json]\n",
        "manifests: [{field: version}]\n",
        "- a list\n",
    ],
)
def test_load_config_rejects_wrong_types(git_repo: Path, text: str) -> None:
    from version_guard import load_config

    (git_repo / ".version-guard.yaml").write_text(text)
    with pytest.raises((TypeError, ValueError)):
        load_config(git_repo)


def test_hook_handles_heredoc_release_commit(repo_with_manifest: Path, fire) -> None:
    r"""Hook detects release: in HEREDOC-style commit messages."""
    heredoc_cmd = (
        'git commit -m "$(cat <<\'EOF\'\n'
        'release: v1.1.0\n'
        '\n'
        'Co-Authored-By: Test\n'
        'EOF\n'
        ')"'
    )
    # On main with conventional strategy not active by default,
    # release commit triggers Tier 1 checks
    # Manifest is 1.0.0, tag is 1.0.0 -- should block (not newer)
    assert fire(heredoc_cmd)[0] == 2


def test_hook_semicolon_hop_also_judges_session_repo(
    git_repo: Path, tmp_path: Path, fire
) -> None:
    """`cd X; <stage> && git commit`: if the cd fails the commit runs in the
    session repo on 'main', where staging at commit time is blocked. The
    feature-branch cd target alone would allow it; the stricter result wins."""
    other = tmp_path / "other-repo"
    other.mkdir()
    sp.run(["git", "-C", str(other), "init", "-b", "feature/x"], check=True, capture_output=True)
    stage = "git " + "add"
    command = f'cd {other}; {stage} . && git commit -m "wip"'
    code, _, err = fire(command, git_repo)
    assert code == 2
    assert "separate Bash calls" in err


# -- pre-release versions --


@pytest.mark.parametrize(
    "strategy,tags,commit,manifest,allowed",
    [
        ("manifest-only", ["1.0.0"], None, "2.0.0-rc.1", True),
        ("manifest-only", ["2.0.0-rc.1"], None, "2.0.0-rc.1", False),
        ("manifest-only", ["2.0.0-rc.1"], None, "2.0.0-rc.2", True),
        ("manifest-only", ["2.0.0-rc.1"], None, "2.0.0", True),
        # The final release is newer than its candidates, also in the tag list.
        ("manifest-only", ["2.0.0-rc.1", "2.0.0"], None, "2.0.0", False),
        ("manifest-only", ["2.0.0-rc.1", "2.0.0"], None, "2.0.1", True),
        # A candidate for the version the commits call for is high enough.
        ("conventional", ["1.0.0"], "feat!: x", "2.0.0-rc.1", True),
        ("conventional", ["1.0.0"], "feat!: x", "1.1.0-rc.1", False),
        # Commits after a candidate do not move the version it is a candidate for.
        ("conventional", ["2.0.0-rc.1"], "feat: x", "2.0.0-rc.2", True),
        ("conventional", ["2.0.0-rc.1"], "feat: x", "2.0.0", True),
        ("conventional", ["2.0.0-rc.1"], "feat: x", "2.0.0-rc.1", False),
        # Nothing calls for a new version, but this one is older than the tag.
        ("conventional", ["2.0.0-rc.2"], "chore: x", "2.0.0-rc.1", False),
    ],
)
def test_release_commit_with_a_pre_release_version(
    git_repo: Path, fire, strategy: str, tags: list[str], commit: str | None, manifest: str, allowed: bool
) -> None:
    (git_repo / ".version-guard.yaml").write_text(f"strategy: {strategy}\ntag_prefix: core--v\n")
    for tag in tags:
        sp.run(["git", "tag", "-a", f"core--v{tag}", "-m", tag], check=True)
    if commit:
        sp.run(["git", "commit", "-q", "--allow-empty", "-m", commit], check=True)
    (git_repo / "package.json").write_text(json.dumps({"version": manifest}))
    code, out, _ = fire(f"git commit -m 'release: v{manifest}'")
    assert (code == 0, out) == (allowed, "")


@pytest.mark.parametrize("manifest,code", [("2.0.0-rc.1", 0), ("2.0.0", 2)])
def test_a_pre_release_tag_must_match_the_manifest(
    git_repo: Path, fire, manifest: str, code: int
) -> None:
    (git_repo / "package.json").write_text(json.dumps({"version": manifest}))
    assert fire("git tag -a v2.0.0-rc.1 -m 'v2.0.0-rc.1'")[0] == code


@pytest.mark.parametrize(
    "command,code",
    [
        ('git tag "v2.0.0"', 0),
        ("git tag 'v2.0.0'", 0),
        ('git tag -a "v2.0.0" -m "Release v2.0.0"', 0),
        ("git tag v2.0.0; git status", 0),
        ('git tag "v2.0.1"', 2),
        ('git tag "v2.0.0-rc.1"', 2),
        ('git tag "v2.0.0+build.5"', 2),
    ],
)
def test_the_tag_ends_where_its_quotes_do(
    git_repo: Path, fire, command: str, code: int
) -> None:
    (git_repo / "package.json").write_text(json.dumps({"version": "2.0.0"}))
    result, _, err = fire(command)
    assert result == code
    assert '"' not in err and "'" not in err
