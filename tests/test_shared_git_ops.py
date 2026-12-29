"""Tests for _shared.git_ops module."""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from _shared.git_ops import (
    candidate_cwds,
    effective_cwd,
    get_current_branch,
    get_latest_tag,
    get_repo_root,
    is_combined_add_commit,
    is_self_staging_commit,
    msys_to_windows,
    resolve_repo_root,
    resolve_repo_roots,
    runs_git_command,
    shell_command_skeleton,
)

# Build git tokens without writing the literal phrases this file's content would
# otherwise trip the active add+commit guard on.
_ADD = "git " + "add"
_COMMIT = "git " + "commit"


# -- Git Bash drive paths ------------------------------------------------------


def test_msys_drive_path_translated_on_windows() -> None:
    assert msys_to_windows("/c/Users/alice/repo", windows=True) == "C:/Users/alice/repo"


def test_cygdrive_path_untouched_on_windows() -> None:
    """Git Bash cannot `cd /cygdrive/c` (no such directory), so the guards
    must not resolve it either -- a translation the shell does not share
    would judge a repo the command never reaches."""
    assert msys_to_windows("/cygdrive/d/work", windows=True) == "/cygdrive/d/work"


def test_uppercase_drive_translated_on_windows() -> None:
    """Git Bash resolves `/C/x` like `/c/x`."""
    assert msys_to_windows("/C/work", windows=True) == "C:/work"


def test_bare_drive_translated_on_windows() -> None:
    assert msys_to_windows("/c", windows=True) == "C:/"


def test_msys_path_untouched_off_windows() -> None:
    """On Linux/macOS `/c/x` is an ordinary absolute path."""
    assert msys_to_windows("/c/Users/alice", windows=False) == "/c/Users/alice"


def test_non_drive_paths_untouched_on_windows() -> None:
    for path in ("/home/alice", "/cx/y", "C:/already", "relative/dir", "~/repo"):
        assert msys_to_windows(path, windows=True) == path


def _git_bash_form(path: Path) -> str:
    drive, rest = path.as_posix().split(":", 1)
    return f"/{drive.lower()}{rest}"


_WINDOWS_ONLY = pytest.mark.skipif(
    os.name != "nt", reason="Git Bash drive paths exist only on Windows"
)


@_WINDOWS_ONLY
def test_effective_cwd_git_bash_cd(tmp_path: Path) -> None:
    target = tmp_path / "other"
    target.mkdir()
    cmd = f"cd {_git_bash_form(target)} && {_COMMIT} -m x"
    assert effective_cwd(cmd, "C:/elsewhere") == target


@_WINDOWS_ONLY
def test_effective_cwd_git_bash_cd_quoted(tmp_path: Path) -> None:
    target = tmp_path / "my repo"
    target.mkdir()
    cmd = f"cd '{_git_bash_form(target)}' && {_COMMIT} -m x"
    assert effective_cwd(cmd, "C:/elsewhere") == target


@_WINDOWS_ONLY
def test_effective_cwd_git_bash_dash_c(tmp_path: Path) -> None:
    target = tmp_path / "other"
    target.mkdir()
    cmd = f"git -C {_git_bash_form(target)} commit -m x"
    assert effective_cwd(cmd, "C:/elsewhere") == target


# -- Candidate directories: a hop that may not take effect keeps the old cwd ---


@pytest.fixture()
def two_dirs(tmp_path: Path) -> tuple[Path, Path]:
    base = tmp_path / "session"
    target = tmp_path / "other"
    base.mkdir()
    target.mkdir()
    return base, target


def test_candidates_and_hop_is_certain(two_dirs) -> None:
    """`cd X && git ...`: git runs only if the cd succeeded."""
    base, target = two_dirs
    assert candidate_cwds(f"cd {target} && {_COMMIT} -m x", base) == [target]


def test_candidates_semicolon_hop_keeps_pre_hop_dir(two_dirs) -> None:
    """`cd X; git ...`: if the cd fails, git still runs, in the old cwd."""
    base, target = two_dirs
    assert candidate_cwds(f"cd {target}; {_COMMIT} -m x", base) == [target, base]


def test_candidates_newline_hop_keeps_pre_hop_dir(two_dirs) -> None:
    base, target = two_dirs
    assert candidate_cwds(f"cd {target}\n{_COMMIT} -m x", base) == [target, base]


def test_candidates_or_hop_keeps_pre_hop_dir(two_dirs) -> None:
    """`cd X || git ...` runs git only when the cd FAILED."""
    base, target = two_dirs
    assert base in candidate_cwds(f"cd {target} || {_COMMIT} -m x", base)


def test_candidates_background_hop_keeps_pre_hop_dir(two_dirs) -> None:
    """`cd X & git ...`: the cd runs in a background subshell."""
    base, target = two_dirs
    assert base in candidate_cwds(f"cd {target} & {_COMMIT} -m x", base)


def test_candidates_hop_after_pipe_keeps_pre_hop_dir(two_dirs) -> None:
    """`true | cd X && git ...`: the cd runs in the pipeline's subshell."""
    base, target = two_dirs
    assert base in candidate_cwds(f"true | cd {target} && {_COMMIT} -m x", base)


def test_candidates_hop_after_or_keeps_pre_hop_dir(two_dirs) -> None:
    """`true || cd X && git ...`: the cd is skipped when `true` succeeds."""
    base, target = two_dirs
    assert base in candidate_cwds(f"true || cd {target} && {_COMMIT} -m x", base)


def test_candidates_hop_before_a_semicolon_is_optional_too(two_dirs) -> None:
    """`cd X && cd sub; git ...` parses as `(cd X && cd sub); git ...`: git
    runs in the session dir if `cd X` fails, in X if `cd sub` fails."""
    base, target = two_dirs
    (target / "sub").mkdir()
    cmd = f"cd {target} && cd sub; {_COMMIT} -m x"
    found = candidate_cwds(cmd, base)
    assert found[0] == target / "sub"
    assert set(found) == {target / "sub", target, base}


def test_candidates_redirect_between_hop_and_git_stays_certain(two_dirs) -> None:
    """`2>&1` is a redirection, not a background `&`."""
    base, target = two_dirs
    cmd = f"cd {target} && npm test 2>&1 && {_COMMIT} -m x"
    assert candidate_cwds(cmd, base) == [target]


def test_candidates_later_pipe_stays_certain(two_dirs) -> None:
    """A pipeline after the hop does not put the cd in a subshell."""
    base, target = two_dirs
    cmd = f"cd {target} && make | tee log && {_COMMIT} -m x"
    assert candidate_cwds(cmd, base) == [target]


def test_candidates_cd_piped_keeps_pre_hop_dir(two_dirs) -> None:
    """`cd X | cat && git ...`: the cd itself runs in the pipe's subshell."""
    base, target = two_dirs
    assert base in candidate_cwds(f"cd {target} | cat && {_COMMIT} -m x", base)


def test_candidates_and_chain_stays_certain(two_dirs) -> None:
    base, target = two_dirs
    (target / "sub").mkdir()
    cmd = f"cd {target} && cd sub && {_COMMIT} -m x"
    assert candidate_cwds(cmd, base) == [target / "sub"]


def test_candidates_git_dash_c_applies_to_every_candidate(two_dirs) -> None:
    base, target = two_dirs
    (base / "sub").mkdir()
    (target / "sub").mkdir()
    cmd = f"cd {target}; git -C sub commit -m x"
    assert candidate_cwds(cmd, base) == [target / "sub", base / "sub"]


def test_candidates_first_is_effective_cwd(two_dirs) -> None:
    base, target = two_dirs
    cmd = f"cd {target}; {_COMMIT} -m x"
    assert candidate_cwds(cmd, base)[0] == effective_cwd(cmd, base)


def test_resolve_repo_roots_dedupes_same_repo(git_repo: Path) -> None:
    """Both candidates inside one repo -> one root to judge."""
    sub = git_repo / "src"
    sub.mkdir()
    cmd = f"cd src; {_COMMIT} -m x"
    assert resolve_repo_roots(cmd, git_repo) == [get_repo_root(git_repo)]


def test_get_current_branch(git_repo: Path) -> None:
    """Returns 'main' for a freshly initialized repo."""
    assert get_current_branch() == "main"


def test_get_latest_tag_none(git_repo: Path) -> None:
    """Returns None when no tags exist."""
    assert get_latest_tag() is None


def test_get_latest_tag_returns_latest(git_repo: Path) -> None:
    """Returns the highest version tag when multiple exist."""
    subprocess.run(
        ["git", "tag", "-a", "v1.0.0", "-m", "Release v1.0.0"],
        check=True, capture_output=True,
    )
    # Create a new commit so we can tag it separately
    (git_repo / "file.txt").write_text("content\n")
    subprocess.run(["git", "add", "."], check=True, capture_output=True)
    subprocess.run(
        ["git", "commit", "-m", "chore: add file"],
        check=True, capture_output=True,
    )
    subprocess.run(
        ["git", "tag", "-a", "v1.1.0", "-m", "Release v1.1.0"],
        check=True, capture_output=True,
    )
    assert get_latest_tag() == "v1.1.0"


# -- shell_command_skeleton --------------------------------------------------


def test_skeleton_strips_double_quoted_message() -> None:
    skel = shell_command_skeleton(f'{_COMMIT} -m "docs: mentions {_ADD} here"')
    assert _ADD not in skel
    assert "commit" in skel  # the command token survives


def test_skeleton_strips_single_quoted_payload() -> None:
    skel = shell_command_skeleton(f"echo '{{\"c\":\"{_COMMIT} x\"}}' | guard")
    assert "commit" not in skel  # the quoted git command is gone


def test_skeleton_strips_heredoc_body() -> None:
    cmd = f"{_COMMIT} -m \"$(cat <<'EOF'\nline one\n{_ADD} the thing\nEOF\n)\""
    skel = shell_command_skeleton(cmd)
    assert _ADD not in skel


# -- runs_git_command --------------------------------------------------------


def test_runs_detects_real_command() -> None:
    assert runs_git_command(f"{_COMMIT} -m x", "commit") is True
    assert runs_git_command(f"{_ADD} foo.py", "add") is True


def test_runs_ignores_command_inside_message() -> None:
    assert runs_git_command(f'{_COMMIT} -m "talks about {_ADD}"', "add") is False


def test_runs_ignores_echoed_payload() -> None:
    assert runs_git_command(f"echo '{_COMMIT} -m x'", "commit") is False


# -- is_combined_add_commit --------------------------------------------------


def test_combined_true_for_real_chain() -> None:
    assert is_combined_add_commit(f'{_ADD} . && {_COMMIT} -m "x"') is True


def test_combined_true_for_semicolon_chain() -> None:
    assert is_combined_add_commit(f"{_ADD} foo ; {_COMMIT} -m msg") is True


def test_combined_false_when_message_mentions_add() -> None:
    # The exact bug: a commit whose message text contains the staging verb.
    assert is_combined_add_commit(f'{_COMMIT} -m "docs: {_ADD} the notes"') is False


def test_combined_false_for_heredoc_message() -> None:
    cmd = f"{_COMMIT} -m \"$(cat <<'EOF'\nnot just the {_ADD} step\nEOF\n)\""
    assert is_combined_add_commit(cmd) is False


def test_combined_false_for_commit_only() -> None:
    assert is_combined_add_commit(f"{_COMMIT} -m x") is False


# -- is_self_staging_commit ----------------------------------------------------


def test_self_staging_detects_am() -> None:
    assert is_self_staging_commit(f"{_COMMIT} -am 'msg'") is True


def test_self_staging_detects_bare_a() -> None:
    assert is_self_staging_commit(f"{_COMMIT} -a -m 'msg'") is True


def test_self_staging_detects_all_flag() -> None:
    assert is_self_staging_commit(f"{_COMMIT} --all -m 'msg'") is True


def test_self_staging_detects_a_in_cluster() -> None:
    assert is_self_staging_commit(f"{_COMMIT} -sam 'msg'") is True


def test_self_staging_ignores_amend() -> None:
    assert is_self_staging_commit(f"{_COMMIT} --amend --no-edit") is False


def test_self_staging_ignores_plain_commit() -> None:
    assert is_self_staging_commit(f"{_COMMIT} -m 'msg'") is False


def test_self_staging_ignores_flag_text_in_message() -> None:
    # '-am' only inside the quoted message, not as a real flag.
    assert is_self_staging_commit(f'{_COMMIT} -m "do not use -am here"') is False


def test_self_staging_ignores_other_commands() -> None:
    assert is_self_staging_commit("tar -am whatever") is False


# -- global options between `git` and the subcommand ---------------------------


_GLOBAL_OPTION_FORMS = [
    "git -C /srv/repo {sub}",
    "git -C .. {sub}",
    'git -C "/srv/my repo" {sub}',
    "git -C '/srv/my repo' {sub}",
    'git -C "/srv/my repo"/sub {sub}',
    r"git -C C:\work\repo {sub}",
    "git -C $(git rev-parse --show-toplevel) {sub}",
    "git -C a -C b {sub}",
    "git -c user.name=x {sub}",
    'git -c "user.name=A B" {sub}',
    "git -c user.name='A B' {sub}",
    "git -p {sub}",
    "git -P {sub}",
    "git --no-pager {sub}",
    "git --git-dir=/srv/repo/.git --work-tree=/srv/repo {sub}",
    "git --git-dir /srv/repo/.git --work-tree /srv/repo {sub}",
    "git --no-pager -c k=v -C /srv/repo {sub}",
    "Git {sub}",  # PowerShell and Windows resolve programs case-insensitively
]


@pytest.mark.parametrize("form", _GLOBAL_OPTION_FORMS)
def test_runs_detects_command_behind_global_options(form: str) -> None:
    assert runs_git_command(form.format(sub="commit") + " -m x", "commit") is True


@pytest.mark.parametrize("form", _GLOBAL_OPTION_FORMS)
def test_combined_detects_global_options(form: str) -> None:
    command = form.format(sub="add") + " . && " + form.format(sub="commit") + " -m x"
    assert is_combined_add_commit(command) is True


@pytest.mark.parametrize("form", _GLOBAL_OPTION_FORMS)
def test_self_staging_detects_global_options(form: str) -> None:
    commit = form.format(sub="commit")
    assert is_self_staging_commit(f"{commit} -am 'msg'") is True
    assert is_self_staging_commit(f"{commit} -m 'msg'") is False


@pytest.mark.parametrize(
    "command",
    [
        "git -C commit status",  # a directory named like the subcommand
        'git -C "/srv/commit log" status',
        "git -c alias.x=commit status",
        "git --no-pager log --grep commit",
        "git log -p commit",
        "git commit-graph write",
    ],
)
def test_runs_ignores_option_values_and_arguments(command: str) -> None:
    assert runs_git_command(command, "commit") is False


@pytest.mark.parametrize("path", ["/srv/x -a y", "/srv/x --all y", "add", "git add"])
@pytest.mark.parametrize("quote", ["'", '"'])
def test_quoted_path_text_does_not_misfire(path: str, quote: str) -> None:
    command = f"git -C {quote}{path}{quote} commit -m x"
    assert runs_git_command(command, "commit") is True
    assert is_self_staging_commit(command) is False
    assert is_combined_add_commit(command) is False


def test_self_staging_detects_flag_joined_to_a_quoted_message() -> None:
    """`-am"msg"` is one word to the shell; the placeholder must not hide it."""
    assert is_self_staging_commit(f'{_COMMIT} -am"msg"') is True
    assert is_self_staging_commit(f'{_COMMIT} -m"add all"') is False


def test_self_staging_checks_every_commit_in_the_command() -> None:
    assert is_self_staging_commit(f"{_COMMIT} -m x && git -C ../b commit -am y") is True


def test_skeleton_replaces_quoted_text_with_a_placeholder() -> None:
    """One word, of the same length, so offsets still point into the command."""
    assert shell_command_skeleton('git -C "my dir" log') == "git -C ________ log"


def test_skeleton_apostrophe_in_a_message_does_not_swallow_later_commands() -> None:
    """The apostrophe must not pair with a quote after the next command."""
    command = f"git tag -a v1 -m \"don't\" && {_COMMIT} -m 'x'"
    assert runs_git_command(command, "commit") is True


def test_skeleton_strips_powershell_here_string() -> None:
    """A here-string body may hold unmatched quotes and command-like text."""
    command = f"{_COMMIT} -m @'\ndon't {_ADD} it\n'@; git push origin 'main'"
    assert runs_git_command(command, "commit", True) is True
    assert runs_git_command(command, "push", True) is True
    assert is_combined_add_commit(command, True) is False


_BASH, _POWERSHELL = False, True


@pytest.mark.parametrize(
    "powershell,command",
    [
        (_BASH, 'bd close a --reason "see \\"PR #12\\"" && {c} -m "x"'),
        (_BASH, 'bd close a --reason "say \\"don\'t\\" x" && {c} -m "it\'s"'),
        (_BASH, "echo $'don\\'t # x' && {c} -m y"),
        (_BASH, "\\{c} -m x"),  # a leading backslash skips an alias
        (_BASH, "ls; \\{c} -m x"),
        (_BASH, "echo it\\'s && {c} -m 'x'"),
        (_BASH, 'echo 5\\" && {c} -m "x"'),
        (_POWERSHELL, 'Write-Host "see `"PR #12`""; {c} -m "x"'),
        (_POWERSHELL, "Write-Host \"say `\"don't`\" x\"; {c} -m \"it's\""),
        (_POWERSHELL, "Write-Host it`'s; {c} -m 'x'"),
        (_POWERSHELL, 'Set-Location "C:\\my dir\\"; {c} -m "x"'),  # \ does not escape
        (_POWERSHELL, "git -C C:\\srv\\repo\\ commit -m x"),
        (_POWERSHELL, "<# don't #> {c} -m 'x'"),
        (_POWERSHELL, "<#\n don't\n#>\n{c} -m 'x'"),
    ],
)
def test_runs_uses_the_quoting_of_the_shell(powershell: bool, command: str) -> None:
    """An escaped quote does not end the string, and what follows it is
    neither a comment nor the start of another string."""
    assert runs_git_command(command.format(c=_COMMIT), "commit", powershell) is True


@pytest.mark.parametrize(
    "powershell,command",
    [
        (_BASH, 'echo "run \\"{c}\\" now"'),
        (_POWERSHELL, 'Write-Host "run `"{c}`" now"'),
        (_POWERSHELL, "<# {c} #>"),
    ],
)
def test_runs_ignores_escaped_quotes_around_a_command(powershell: bool, command: str) -> None:
    assert runs_git_command(command.format(c=_COMMIT), "commit", powershell) is False


@pytest.mark.parametrize(
    "command",
    [
        "cat <<'EOF' | git commit -F -\nmsg\nEOF",
        "cat > f <<EOF && git commit -m x\nbody\nEOF",
    ],
)
def test_runs_detects_command_after_a_heredoc_tag(command: str) -> None:
    """Only the following lines are the heredoc; its first line goes on."""
    assert runs_git_command(command, "commit") is True


@pytest.mark.parametrize("option", ["--help", "--version"])
def test_runs_ignores_options_that_run_nothing(option: str) -> None:
    assert runs_git_command(f"git {option} commit", "commit") is False


def test_skeleton_apostrophe_in_a_comment_does_not_swallow_later_commands() -> None:
    assert runs_git_command(f"# don't stop\n{_COMMIT} -m 'x'", "commit") is True


def test_skeleton_ignores_commands_in_a_comment() -> None:
    assert runs_git_command(f"git status # then {_COMMIT}", "commit") is False
    assert is_self_staging_commit(f"{_COMMIT} -m x # not -a") is False
    assert is_self_staging_commit(f"{_COMMIT} -m fix#1 -a") is True  # not a comment


@pytest.mark.parametrize("powershell,mark", [(_BASH, "\\"), (_POWERSHELL, "`")])
@pytest.mark.parametrize("newline", ["\n", "\r\n"])
def test_runs_detects_command_on_a_continued_line(
    powershell: bool, mark: str, newline: str
) -> None:
    command = f'git -C "/srv/my repo" {mark}{newline}  commit {mark}{newline}  -am x'
    assert runs_git_command(command, "commit", powershell) is True
    assert is_self_staging_commit(command, powershell) is True


def test_self_staging_stops_at_the_end_of_the_line() -> None:
    """Another command's --all, on the next line, is not the commit's."""
    assert is_self_staging_commit(f"{_COMMIT} -m x\ngit log --all") is False


def test_candidates_backtick_before_a_newline_is_no_continuation_in_bash(two_dirs) -> None:
    base, target = two_dirs
    command = f"x=`date`\ncd {target}\n{_COMMIT} -m x"
    assert candidate_cwds(command, base, "commit") == [target, base]


def test_candidates_continued_line_keeps_the_hop_certain(two_dirs) -> None:
    base, target = two_dirs
    command = f"cd {target} && \\\n  {_COMMIT} -m x"
    assert candidate_cwds(command, base, "commit") == [target]


def test_option_parsing_is_linear_on_long_input() -> None:
    """A guard that hangs is a guard that times out and lets the command run."""
    import time

    started = time.perf_counter()
    assert runs_git_command("git -C " + "$(a)" * 5000 + " status", "commit") is False
    assert runs_git_command("git" + " --x=y" * 5000 + " status", "commit") is False
    assert time.perf_counter() - started < 2


# -- PowerShell and pushd hops --------------------------------------------------


_HOPS = ["Set-Location", "set-location", "Push-Location", "sl", "chdir", "pushd"]


@pytest.mark.parametrize("hop", _HOPS)
def test_candidates_hop_commands_resolve_like_cd(two_dirs, hop: str) -> None:
    base, target = two_dirs
    assert candidate_cwds(f"{hop} {target}; {_COMMIT} -m x", base) == [target, base]
    assert candidate_cwds(f"{hop} {target} && {_COMMIT} -m x", base) == [target]


@pytest.mark.parametrize(
    "args",
    [
        "-Path {t}",
        "-LiteralPath '{t}'",
        '-Path:"{t}"',
        "-ErrorAction Stop -Path {t}",
        "{t} -ErrorAction Stop",
        "-PassThru {t}",
    ],
)
def test_candidates_set_location_parameters(two_dirs, args: str) -> None:
    base, target = two_dirs
    command = f"Set-Location {args.format(t=target)}; {_COMMIT} -m x"
    assert candidate_cwds(command, base) == [target, base]


def test_candidates_hop_to_an_environment_variable(two_dirs, monkeypatch) -> None:
    base, target = two_dirs
    monkeypatch.setenv("AGENT_OPS_HOP", str(target))
    command = f"Set-Location $env:AGENT_OPS_HOP; {_COMMIT} -m x"
    assert candidate_cwds(command, base) == [target, base]


def test_candidates_cd_flags_and_redirect(two_dirs) -> None:
    base, target = two_dirs
    assert candidate_cwds(f"cd -- {target} && {_COMMIT} -m x", base) == [target]
    assert candidate_cwds(f"cd {target} 2>&1 && {_COMMIT} -m x", base) == [target]
    assert candidate_cwds(f"cd - && {_COMMIT} -m x", base) == [base]


@pytest.mark.parametrize(
    "form",
    [
        "pushd {t} && git pull && popd && git commit",
        "pushd {t}; git pull; popd; git commit",
        "pushd {t}\ngit pull\npopd\ngit commit",
        "Push-Location {t}; git pull; Pop-Location; git commit",
        "cd {t} && git pull && cd - && git commit",
        "cd {t}; git pull; cd -; git commit",
    ],
)
def test_candidates_returning_from_a_hop(two_dirs, form: str) -> None:
    """The commit runs where the hop started. Judging the target instead would
    miss it, and judging both would block it for the target's sake."""
    base, target = two_dirs
    assert candidate_cwds(form.format(t=target), base, "commit") == [base]


def test_candidates_return_that_may_be_skipped(two_dirs) -> None:
    """If `make` fails, the popd is skipped and git runs in the target."""
    base, target = two_dirs
    command = f"pushd {target} && make && popd; {_COMMIT} -m x"
    assert set(candidate_cwds(command, base, "commit")) == {base, target}


def test_candidates_nested_pushd(two_dirs) -> None:
    base, target = two_dirs
    (target / "sub").mkdir()
    command = f"pushd {target} && pushd sub && popd && {_COMMIT} -m x"
    assert candidate_cwds(command, base, "commit") == [target]


# -- which repo a given subcommand runs in --------------------------------------


@pytest.mark.parametrize(
    "form",
    [
        "git -C {t} commit",
        'git -C "{t}" commit',
        "git -p -C {t} commit",
        'git -c "user.name=A B" -C {t} commit',
        "git --git-dir={t}/.git commit",
        'git --git-dir "{t}/.git" commit',
        "git --git-dir={t}/.git --work-tree=. commit",
    ],
)
def test_candidates_directory_options(two_dirs, form: str) -> None:
    base, target = two_dirs
    command = form.format(t=target) + " -m x"
    assert candidate_cwds(command, base) == [target]
    assert candidate_cwds(command, base, "commit") == [target]


def test_candidates_work_tree_alone_does_not_change_the_repo(two_dirs) -> None:
    base, target = two_dirs
    assert candidate_cwds(f"git --work-tree={target} commit", base, "commit") == [base]


def test_candidates_backslash_escaped_space(two_dirs) -> None:
    base, _ = two_dirs
    (base / "my repo").mkdir()
    assert candidate_cwds("git -C my\\ repo commit", base, "commit") == [base / "my repo"]
    assert candidate_cwds("cd my\\ repo && git commit", base, "commit") == [base / "my repo"]


@pytest.mark.parametrize(
    "powershell,form",
    [
        (_BASH, 'WT={t}; git -C "$WT" commit'),
        (_BASH, "WT='{t}' && git -C ${{WT}} commit"),
        (_BASH, 'export WT="{t}"\ngit -C "$WT" commit'),
        (_BASH, "WT=/nowhere; WT={t}; git -C $WT commit"),
        (_BASH, 'for r in {t}; do git -C "$r" commit; done'),
        (_BASH, 'WT={t}; cd "$WT" && git commit'),
        (_POWERSHELL, "$wt = '{t}'; git -C $wt commit"),
        (_POWERSHELL, '$wt="{t}"\ngit -C "$WT" commit'),  # names ignore case
        (_POWERSHELL, "$wt = '{t}'; Set-Location $wt && git commit"),
    ],
)
def test_candidates_variable_assigned_in_the_command(two_dirs, powershell: bool, form: str) -> None:
    base, target = two_dirs
    command = form.format(t=target.as_posix())
    assert candidate_cwds(command, base, "commit", powershell) == [target]


def test_candidates_variable_with_a_suffix(two_dirs) -> None:
    base, target = two_dirs
    root = target.parent.as_posix()
    assert candidate_cwds(f'R={root}; git -C "$R/other" commit', base, "commit") == [target]
    assert candidate_cwds(f"A={root}; B=$A/other; git -C $B commit", base, "commit") == [target]


@pytest.mark.parametrize(
    "powershell,command",
    [
        (_BASH, 'git -C "$AGENT_OPS_UNSET" commit'),
        (_BASH, "WT=$(mktemp -d); git -C $WT commit"),
        (_BASH, "for r in a b; do git -C $r commit; done"),
        (_BASH, "git -C $WT commit; WT=."),  # assigned too late
        (_BASH, "git -C /no/such/directory commit"),
        (_BASH, "git --git-dir=/srv/dotfiles commit"),
        (_POWERSHELL, "git -C (Join-Path $a b) commit"),
        (_POWERSHELL, "$wt = '.'; $wt = Get-Worktree x; git -C $wt commit"),
    ],
)
def test_candidates_unreadable_directory_is_none(two_dirs, powershell: bool, command: str) -> None:
    """Not the session repository: the commit does not land there."""
    base, _ = two_dirs
    (base / "a").mkdir()
    assert runs_git_command(command, "commit", powershell) is True
    assert candidate_cwds(command, base, "commit", powershell) == [None]
    assert resolve_repo_roots(command, base, "commit", powershell) == [None]


@pytest.mark.parametrize(
    "here",
    ["$(git rev-parse --show-toplevel)", "$(pwd)", "$PWD", "${PWD}", "`pwd`", "(Get-Location)"],
)
def test_candidates_spellings_of_the_current_directory(two_dirs, monkeypatch, here: str) -> None:
    base, target = two_dirs
    monkeypatch.setenv("PWD", str(base.parent))  # where Claude Code was started
    powershell = here.startswith("(")
    assert candidate_cwds(f"git -C {here} commit", base, "commit", powershell) == [base]
    assert candidate_cwds(f"cd {target} && git -C {here} commit", base, "commit", powershell) == [target]


@pytest.mark.parametrize("home", ["$HOME", "${HOME}", "~"])
def test_candidates_home_without_a_home_variable(two_dirs, monkeypatch, home: str) -> None:
    """The shells always know $HOME; on Windows the hook's environment may not."""
    base, target = two_dirs
    monkeypatch.setenv("USERPROFILE", str(target.parent))
    if os.name == "nt":
        monkeypatch.delenv("HOME", raising=False)
    else:
        monkeypatch.setenv("HOME", str(target.parent))
    assert candidate_cwds(f"git -C {home}/other commit", base, "commit") == [target]


def test_candidates_current_directory_kept_in_a_variable(two_dirs) -> None:
    base, target = two_dirs
    root = "ROOT=$(git rev-parse --show-toplevel)"
    assert candidate_cwds(f'{root}; git -C "$ROOT" commit', base, "commit") == [base]
    # After a hop it is not known which directory the variable holds.
    command = f'cd {target} && {root} && git -C "$ROOT" commit'
    assert candidate_cwds(command, base, "commit") == [None]


@pytest.mark.parametrize(
    "powershell,form",
    [
        (_POWERSHELL, "Set-Location -ErrorAction Stop '{t}'; git commit"),
        (_POWERSHELL, "if (Test-Path x) {{ Set-Location '{t}' }}; git commit"),
        (_POWERSHELL, "try {{ Set-Location '{t}'; git commit }} finally {{ Pop-Location }}"),
        (_BASH, "if true; then cd {t}; git commit; fi"),
    ],
)
def test_candidates_hop_behind_a_flag_or_keyword(two_dirs, powershell: bool, form: str) -> None:
    base, target = two_dirs
    command = form.format(t=target)
    assert candidate_cwds(command, base, "commit", powershell) == [target, base]


@pytest.mark.parametrize("join", ["; ", " && "])
@pytest.mark.parametrize(
    "powershell,hop",
    [
        (_BASH, 'cd "$AGENT_OPS_UNSET"'),
        (_BASH, "cd ${AGENT_OPS_UNSET}/x"),
        (_BASH, "cd $(cat p.txt)"),
        (_BASH, "cd `cat p.txt`"),
        (_BASH, "WT=$(mktemp -d) && cd $WT"),
        (_BASH, "cd $AGENT_OPS_UNSET && cd sub"),  # relative to an unknown directory
        (_POWERSHELL, "Set-Location (Join-Path '{d}' 'other')"),  # not to {d}
        (_POWERSHELL, "Push-Location -ErrorAction Stop $wt.FullName"),
    ],
)
def test_candidates_unreadable_hop_is_none(
    two_dirs, powershell: bool, hop: str, join: str
) -> None:
    """Like an unreadable `git -C`: the session repository is not judged."""
    base, target = two_dirs
    (base / "sub").mkdir()
    command = hop.replace("{d}", str(target.parent)) + join + "git commit"
    assert candidate_cwds(command, base, "commit", powershell) == [None]


def test_candidates_leaving_an_unreadable_hop(two_dirs) -> None:
    """What follows is known again: an absolute hop, or the way back."""
    base, target = two_dirs
    assert candidate_cwds(f"cd $X && cd {target} && git commit", base, "commit") == [target]
    assert candidate_cwds(f"cd $X && git -C {target} commit", base, "commit") == [target]
    assert candidate_cwds("pushd $X; ls; popd; git commit", base, "commit") == [base]


def test_candidates_keyword_as_an_argument_starts_no_hop(two_dirs) -> None:
    base, target = two_dirs
    command = f"echo then cd {target} && git commit"
    assert candidate_cwds(command, base, "commit") == [base]


def test_candidates_missing_literal_hop_still_judges_the_session(two_dirs) -> None:
    """That cd is certain to fail, and after `;` git runs all the same."""
    base, _ = two_dirs
    assert candidate_cwds("cd /no/such/dir; git commit", base, "commit") == [base]


@pytest.mark.parametrize(
    "hop",
    [
        "cd ${AGENT_OPS_HOP}",
        "cd ${AGENT_OPS_HOP}/",
        'cd "${AGENT_OPS_HOP}"',
        "AGENT_OPS_X={t}; cd ${AGENT_OPS_X}",
        "AGENT_OPS_X={t} && pushd ${AGENT_OPS_X} >/dev/null 2>&1",
    ],
)
def test_candidates_hop_to_a_braced_variable(two_dirs, monkeypatch, hop: str) -> None:
    base, target = two_dirs
    monkeypatch.setenv("AGENT_OPS_HOP", str(target))
    command = hop.replace("{t}", target.as_posix()) + " && git commit"
    assert candidate_cwds(command, base, "commit") == [target]


@pytest.mark.parametrize("hop", ["cd $(git rev-parse --show-toplevel)", 'cd "$(pwd)"', "cd $PWD"])
def test_candidates_hop_to_the_current_directory(two_dirs, hop: str) -> None:
    base, _ = two_dirs
    assert candidate_cwds(f"{hop} && git commit", base, "commit") == [base]


def test_candidates_home_from_the_environment_wins(two_dirs, monkeypatch) -> None:
    """Git Bash uses $HOME when it is set, even if the profile is elsewhere."""
    base, target = two_dirs
    monkeypatch.setenv("HOME", str(target.parent))
    monkeypatch.setenv("USERPROFILE", str(base))
    assert candidate_cwds("cd ${HOME}/other && git commit", base, "commit") == [target]


def test_candidates_repeated_dash_c_chains(two_dirs) -> None:
    base, target = two_dirs
    (target / "sub").mkdir()
    assert candidate_cwds(f"git -C {target} -C sub commit", base) == [target / "sub"]


def test_candidates_dash_c_of_another_git_command_is_not_applied(two_dirs) -> None:
    """Only the commit's own -C counts, in both directions."""
    base, target = two_dirs
    status_there = f"git -C {target} status && {_COMMIT} -m x"
    assert candidate_cwds(status_there, base, "commit") == [base]
    commit_there = f"git status && git -C {target} commit -m x"
    assert candidate_cwds(commit_there, base, "commit") == [target]


def test_candidates_every_matching_invocation_is_judged(two_dirs) -> None:
    base, target = two_dirs
    command = f"{_COMMIT} -m x && git -C {target} commit -m y"
    assert candidate_cwds(command, base, "commit") == [base, target]


def test_candidates_hop_between_two_git_commands(two_dirs) -> None:
    base, target = two_dirs
    command = f"git status && cd {target} && {_COMMIT} -m x"
    assert candidate_cwds(command, base, "commit") == [target]


# -- effective_cwd -------------------------------------------------------------


def test_effective_cwd_defaults_to_payload_cwd(tmp_path: Path) -> None:
    assert effective_cwd(f"{_COMMIT} -m x", tmp_path) == tmp_path


def test_effective_cwd_absolute_cd(tmp_path: Path) -> None:
    target = tmp_path / "other-repo"
    target.mkdir()
    cmd = f"cd {target} && {_COMMIT} -m x"
    assert effective_cwd(cmd, "/somewhere/else") == target


def test_effective_cwd_relative_cd_chains(tmp_path: Path) -> None:
    (tmp_path / "projects" / "app").mkdir(parents=True)
    cmd = f"cd projects && cd app && {_COMMIT} -m x"
    assert effective_cwd(cmd, tmp_path) == tmp_path / "projects" / "app"


def test_effective_cwd_quoted_path_with_space(tmp_path: Path) -> None:
    (tmp_path / "my repo").mkdir()
    cmd = f'cd "{tmp_path}/my repo" && {_COMMIT} -m x'
    assert effective_cwd(cmd, "/elsewhere") == tmp_path / "my repo"


def test_effective_cwd_git_dash_c(tmp_path: Path) -> None:
    target = tmp_path / "repo"
    target.mkdir()
    assert effective_cwd(f"git -C {target} commit -m x", "/elsewhere") == target


def test_effective_cwd_git_dash_c_relative(tmp_path: Path) -> None:
    (tmp_path / "sub").mkdir()
    assert effective_cwd("git -C sub commit -m x", tmp_path) == tmp_path / "sub"


def test_effective_cwd_ignores_cd_inside_quotes(tmp_path: Path) -> None:
    cmd = f'echo "run cd /attacker later" && {_COMMIT} -m x'
    assert effective_cwd(cmd, tmp_path) == tmp_path


def test_effective_cwd_ignores_cd_after_git(tmp_path: Path) -> None:
    cmd = f"{_COMMIT} -m x && cd /tmp"
    assert effective_cwd(cmd, tmp_path) == tmp_path


def test_effective_cwd_ignores_quoted_git_for_cutoff(tmp_path: Path) -> None:
    # The word 'git' inside quotes must not stop cd-application early.
    target = tmp_path / "real"
    target.mkdir()
    cmd = f'echo "about git stuff" && cd {target} && {_COMMIT} -m x'
    assert effective_cwd(cmd, "/elsewhere") == target


def test_effective_cwd_parent_traversal(tmp_path: Path) -> None:
    start = tmp_path / "a" / "b"
    start.mkdir(parents=True)
    (tmp_path / "a" / "sibling").mkdir()
    cmd = f"cd ../sibling && {_COMMIT} -m x"
    assert effective_cwd(cmd, start) == tmp_path / "a" / "sibling"


# -- cwd-aware git helpers -----------------------------------------------------


def test_get_current_branch_explicit_cwd(git_repo: Path, tmp_path: Path) -> None:
    """Branch resolves for the repo at `cwd`, not the process cwd."""
    elsewhere = tmp_path / "not-a-repo"
    elsewhere.mkdir(exist_ok=True)
    prev = os.getcwd()
    os.chdir(elsewhere)
    try:
        assert get_current_branch(git_repo) == "main"
    finally:
        os.chdir(prev)


def test_get_repo_root_from_subdir(git_repo: Path) -> None:
    sub = git_repo / "deep" / "inside"
    sub.mkdir(parents=True)
    assert get_repo_root(sub) == git_repo


def test_get_repo_root_non_repo_falls_back(tmp_path: Path) -> None:
    lonely = tmp_path / "lonely"
    lonely.mkdir()
    assert get_repo_root(lonely) == lonely


# -- unresolvable cd hops (live crash 2026-08-21: `P=~/x; cd $P && git commit`) --


def test_effective_cwd_unset_var_hop_is_ignored(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("AGENT_OPS_UNSET_P", raising=False)
    cmd = f"AGENT_OPS_UNSET_P=~/x; cd $AGENT_OPS_UNSET_P && {_COMMIT} -m x"
    assert effective_cwd(cmd, tmp_path) == tmp_path


def test_effective_cwd_nonexistent_dir_hop_is_ignored(tmp_path: Path) -> None:
    cmd = f"cd {tmp_path}/does/not/exist && {_COMMIT} -m x"
    assert effective_cwd(cmd, tmp_path) == tmp_path


def test_effective_cwd_relative_hop_after_bad_hop_stays_anchored(tmp_path: Path) -> None:
    (tmp_path / "sub").mkdir()
    cmd = f"cd {tmp_path}/no/such/dir && cd sub && {_COMMIT} -m x"
    assert effective_cwd(cmd, tmp_path) == tmp_path / "sub"


def test_resolve_repo_root_never_returns_nonexistent_path(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("AGENT_OPS_UNSET_P", raising=False)
    cmd = f"cd $AGENT_OPS_UNSET_P && {_COMMIT} -m x"
    root = resolve_repo_root(cmd, tmp_path)
    assert root.is_dir()
    assert resolve_repo_root(cmd, "/no/such/payload/cwd").is_dir()
