"""Common git operations."""
from __future__ import annotations

import os
import re
import subprocess
from functools import lru_cache
from pathlib import Path

# Default protected-branch pattern shared by the guards. version_guard's
# per-repo config can override it; changelog-guard uses it as-is.
PROTECTED_BRANCHES_DEFAULT = r"^(main|master|release/.+)$"

# Heredoc body: <<TAG ... TAG or <<-TAG / <<'TAG' / <<"TAG", up to the closing tag.
_HEREDOC_RE = re.compile(r"<<-?\s*(['\"]?)(\w+)\1.*?^[ \t]*\2\b", re.DOTALL | re.MULTILINE)
# A PowerShell here-string (@'...'@ or @"..."@), a quoted span, or a comment,
# found in one left-to-right scan: an apostrophe inside a double-quoted message
# or a comment must not pair with a later quote and hide the commands between.
_QUOTED_RE = re.compile(
    r"""@(['"])[ \t]*\r?\n.*?^\1@|'[^']*'|"[^"]*"|(?<![^\s;&|(])#[^\r\n]*""",
    re.DOTALL | re.MULTILINE,
)
# A line continued with a backslash (Bash) or a backtick (PowerShell).
_CONTINUATION_RE = re.compile(r"[\\`]\r?\n")

# One shell word once quoted text is a placeholder: plain characters, `$(...)`
# (one level of nested parentheses) and `...` substitutions. The alternatives
# never overlap, so matching stays linear.
_WORD = (
    r"(?:[^\s$`]|\$\((?:[^()]|\([^()]*\))*\)|\$(?!\()|`[^`]*`|`(?![^`]*`))+"
)
# Global options git accepts before the subcommand (`git -C <dir> commit`).
_GIT_OPTIONS = (
    r"(?:\s+(?:"
    rf"(?:-[Cc]|--(?:git-dir|work-tree|namespace|config-env|attr-source))\s+{_WORD}"
    r"|-[pP]"
    rf"|--[\w-]+(?:={_WORD})?"
    r"))*"
)


@lru_cache(maxsize=8)
def shell_command_skeleton(command: str) -> str:
    """Strip heredoc bodies, replace quoted spans and comments with `_`, and
    join continued lines, so command-detection regexes see structure, not
    argument/message text.

    Without this, a commit message that merely mentions "git add" (or an echoed
    JSON payload containing "git commit") false-triggers the guards. Heredocs
    go first: their tags can be quoted and their bodies may hold unmatched
    quotes. The placeholder keeps a quoted argument one word -- with a space,
    `git -C "my dir" commit` would read `commit` as the directory -- and holds
    no letter a flag test could match.
    """
    return _CONTINUATION_RE.sub(" ", _QUOTED_RE.sub("_", _HEREDOC_RE.sub(" ", command)))


def _git_invocations(skeleton: str, subcommand: str | None = None) -> list[re.Match[str]]:
    """Every `git [global options] <subcommand>` in `skeleton` (every `git`
    when `subcommand` is None). Group 1 is the global options. `subcommand`
    may be a regex alternation such as ``commit|tag``."""
    tail = rf"\s+(?:{subcommand})\b" if subcommand else ""
    return list(re.finditer(rf"\b(?i:git)\b({_GIT_OPTIONS}){tail}", skeleton))


def runs_git_command(command: str, subcommand: str) -> bool:
    """True if `command` actually invokes `git <subcommand>` (not inside a
    quoted message/heredoc body), with or without global options in between."""
    return bool(_git_invocations(shell_command_skeleton(command), subcommand))


def is_combined_add_commit(command: str) -> bool:
    """True if a single shell command both stages and commits (e.g.
    `git add . && git commit -m ...`).

    The guards inspect the staged index at PreToolUse, BEFORE the command runs,
    so a combined add+commit would have them read a stale (pre-add) index. They
    require the two steps be separate Bash calls so the inspected snapshot is
    final. For `git commit -a` / `-am` / `--all` (which stage tracked changes
    at commit time, same staleness problem) see is_self_staging_commit()."""
    return runs_git_command(command, "add") and runs_git_command(command, "commit")


def is_self_staging_commit(command: str) -> bool:
    """True for `git commit -a` / `-am` / `--all` and friends -- commits that
    stage tracked modifications at commit time.

    Same staleness problem as a combined add+commit: the index the guards
    inspected pre-commit is not the index the commit will record. `--amend`
    does NOT match (double-dash, not `--all`)."""
    skeleton = shell_command_skeleton(command)
    for m in _git_invocations(skeleton, "commit"):
        segment = re.split(r"[;&|]", skeleton[m.end():], maxsplit=1)[0]
        # `--all`, or a short-flag cluster containing 'a' (e.g. -a, -am, -sam,
        # or -am"msg", which the skeleton shows as -am_). Double-dash options
        # like --amend never match: the char after '-' must be a letter.
        if re.search(r"(?:^|\s)(?:--all\b|-[a-zA-Z]*a)", segment):
            return True
    return False


def stages_at_commit_time(command: str) -> bool:
    """True when the staged index a PreToolUse guard inspects is NOT the index
    the commit will record: a combined add+commit chain, or a self-staging
    commit (`git commit -a/-am/--all`). This disjunction IS the staleness
    policy -- new staleness forms get added here, not in each guard."""
    return is_combined_add_commit(command) or is_self_staging_commit(command)


STAGING_SEPARATION_MESSAGE = (
    "BLOCKED: Stage and commit in separate Bash calls (and avoid -a/-am).\n"
    "The {guard} guard needs to inspect the final staged files before\n"
    "the commit runs. Run 'git add' first, then a plain 'git commit'."
)


# -- Working-directory resolution ---------------------------------------------

# A directory change at a command position (start of command, or after && || ;
# | or a newline): `cd`, `pushd` or `popd`, or PowerShell's cmdlets and aliases,
# whose names are case-insensitive. Group 1 = the command, group 2 = its
# arguments.
_HOP_RE = re.compile(
    r"(?:^|&&|\|\||;|\||\n)\s*"
    r"((?i:cd|chdir|pushd|popd|sl|(?:Set|Push|Pop)-Location))(?![^\s;&|)])([^;&|\n)]*)"
)
_PATH_PARAMETER_RE = re.compile(r"-(?:literal)?path(?::|$)", re.IGNORECASE)

# The global options that move git to another directory. Group 1 = the option,
# group 2 = its value.
_DIR_OPTION_RE = re.compile(rf"\s(-C|--work-tree|--git-dir)[\s=]+({_WORD})")
_POWERSHELL_ENV_RE = re.compile(r"\$env:(\w+)", re.IGNORECASE)


# Git Bash spells drive paths `/c/Users/...` (`/C/...` works too). It does NOT
# resolve Cygwin's `/cygdrive/c/...` ("No such file or directory"), so neither
# do the guards: a translation the shell does not share would judge a repo the
# command never reaches.
_MSYS_DRIVE_RE = re.compile(r"^/([A-Za-z])(?=/|$)")


def msys_to_windows(path: str, *, windows: bool | None = None) -> str:
    """Translate a Git Bash drive path (``/c/x``) to ``C:/x`` when running on
    Windows, where Python cannot resolve the MSYS form; return every other
    path unchanged. ``windows`` defaults to the current platform (injectable
    for tests)."""
    if windows is None:
        windows = os.name == "nt"
    m = _MSYS_DRIVE_RE.match(path) if windows else None
    if not m:
        return path
    return f"{m.group(1).upper()}:/{path[m.end():].lstrip('/')}"


def _unquote(token: str) -> str:
    token = token.strip()
    if len(token) >= 2 and token[0] == token[-1] and token[0] in "'\"":
        return token[1:-1]
    # Mixed quoting ("my dir"/sub): drop any remaining quote chars.
    return token.replace("'", "").replace('"', "")


def _apply_path(base: Path, raw: str) -> Path:
    named = _POWERSHELL_ENV_RE.sub(r"${\1}", _unquote(raw))
    target = msys_to_windows(os.path.expandvars(named))
    p = Path(target).expanduser()
    if not p.is_absolute():
        p = base / p
    return Path(os.path.normpath(p))


def _apply_path_if_dir(base: Path, raw: str) -> Path:
    """`_apply_path`, but an unresolvable hop (unset shell var, missing dir)
    keeps `base` so later relative hops stay anchored to a real directory."""
    target = _apply_path(base, raw)
    return target if target.is_dir() else base


def _dedupe(paths: list[Path]) -> list[Path]:
    out: list[Path] = []
    for p in paths:
        if p not in out:
            out.append(p)
    return out


# Between a `cd` hop and the git command, these make the hop optional: `;` /
# newline (git runs even if the cd failed), `||` (git runs only if it failed)
# and a background `&` (the chain holding the cd runs in a subshell). `&&` is
# safe, and so is a later pipeline; a pipe right after the cd is checked
# separately. Redirections such as `2>&1` and `&>file` are not separators.
_OPTIONAL_JOIN_RE = re.compile(r"[;\n]|\|\||&")
_AMP_REDIRECT_RE = re.compile(r"\d*[<>]&\d*-?|&>>?")


def effective_cwd(command: str, payload_cwd: str | Path | None = None) -> Path:
    """The directory a git invocation inside `command` most likely runs in:
    the first of ``candidate_cwds``."""
    return candidate_cwds(command, payload_cwd)[0]


def _hop_target(masked: str, start: int, end: int) -> tuple[int, int] | None:
    """Span of the directory named in a hop's arguments (`masked[start:end]`):
    the value of -Path/-LiteralPath, else the first word that is not a flag."""
    words = [m.span() for m in re.compile(r"\S+").finditer(masked, start, end)]
    for n, (s, e) in enumerate(words):
        named = _PATH_PARAMETER_RE.match(masked, s, e)
        if named and named.end() < e:
            return named.end(), e  # -Path:<dir>
        if named:
            return words[n + 1] if n + 1 < len(words) else None
    return next(((s, e) for s, e in words if masked[s] != "-" or e - s == 1), None)


def _apply_dir_options(base: Path, text: str, masked: str, span: tuple[int, int]) -> Path:
    """`base` after the global options in `span` that move git elsewhere.
    Repeated `-C` options chain, as they do in git."""
    for m in _DIR_OPTION_RE.finditer(masked, *span):
        raw = _unquote(text[slice(*m.span(2))])
        if m.group(1) == "--git-dir":
            if Path(raw).name != ".git":
                continue  # a bare repository has no work tree to judge
            raw = str(Path(raw).parent)
        base = _apply_path_if_dir(base, raw)
    return base


def candidate_cwds(
    command: str,
    payload_cwd: str | Path | None = None,
    subcommand: str | None = None,
) -> list[Path]:
    """Every directory a git invocation inside `command` may run in, most
    likely first. With `subcommand`, only invocations of that subcommand count
    (`git -C <other> status && git commit` commits in the session repo);
    without it, the first git invocation does.

    Hook processes inherit the session cwd, but the agent's command may hop
    repos first (`cd /other/repo && git commit ...`) or use `git -C <path>`.
    Without this, the guards inspect the WRONG repo's branch/index -- the
    session repo instead of the cd-target (observed live: a cross-repo commit
    falsely blocked because CHANGELOG.md was checked in the session repo).

    Resolution: start from `payload_cwd` (the hook payload's `cwd` field, i.e.
    where the shell command will run), apply each `cd <path>` (or `pushd`, or
    PowerShell's Set-Location/Push-Location and aliases) that appears before
    the git invocation in order (relative paths chain), then apply its own
    `-C <path>`, `--work-tree` or `--git-dir <path>/.git`. A hop is CERTAIN
    only when it runs unconditionally in the main shell and only `&&` separates
    it from the git command (git then runs only if the cd succeeded). Any other
    hop may not take effect -- a failed `cd X; git ...` still runs git, in the
    old cwd -- so the pre-hop directories stay candidates and callers judge
    them all. `popd`, Pop-Location and `cd -` undo the hop they belong to.

    Heredoc bodies are stripped first so quoted text cannot inject phantom
    `cd`s. Limitations (accepted): `cd` with no argument, a hop inside a
    subshell (`(cd X && git ...)`), and shell variables that are not plain
    $VAR/${VAR}/$env:VAR expansions are ignored; so is a `cd` AFTER the git
    invocation. A hop whose target is not an existing directory (e.g.
    `P=~/x; cd $P` -- `$P` is assigned inside the command, not in the hook's
    env) is ignored rather than poisoning the cwd.
    """
    base = Path(payload_cwd) if payload_cwd else Path.cwd()
    text = _HEREDOC_RE.sub(" ", command)

    # The skeleton again, but offset-preserving: each quoted span becomes a run
    # of `_` of the same length. Matches run on `masked`, so text inside quotes
    # is never structure; quoted PATHS are read back from `text`.
    masked = _QUOTED_RE.sub(lambda m: "_" * len(m.group(0)), text)
    masked = _CONTINUATION_RE.sub(lambda m: " " * len(m.group(0)), masked)

    def _certain(hop: re.Match[str], target_end: int, git_start: int, back: bool) -> bool:
        lead = masked[hop.start(0):hop.start(1)].strip()  # separator before `cd`
        if lead not in ("", "&&", ";"):
            return False  # after `||` or `|` the cd may be skipped or subshelled
        if back and lead != "&&":
            return True  # it always runs, and fails only if there was no hop to undo
        between = _AMP_REDIRECT_RE.sub(" ", masked[target_end:git_start])
        between = between.replace("&&", "  ")
        if _OPTIONAL_JOIN_RE.search(between):
            return False
        # A pipe right after the cd puts the cd itself in a subshell.
        return not between.lstrip(" \t").startswith("|")

    def _after_hops(git_start: int) -> list[Path]:
        candidates = [base]
        previous = candidates  # where `cd -` goes
        pushed: list[list[Path]] = []  # where each `popd` goes
        for hop in _HOP_RE.finditer(masked):
            if hop.start(1) >= git_start:
                break
            name, end = hop.group(1).lower(), hop.end(1)
            if name in ("popd", "pop-location"):
                back, moved = True, pushed.pop() if pushed else candidates
            else:
                target = _hop_target(masked, *hop.span(2))
                if target is None:
                    continue
                raw, end = text[slice(*target)], target[1]
                back = _unquote(raw) == "-"
                moved = previous if back else [_apply_path_if_dir(c, raw) for c in candidates]
                if name in ("pushd", "push-location"):
                    pushed.append(candidates)
            previous = candidates
            certain = _certain(hop, end, git_start, back)
            candidates = _dedupe(moved if certain else moved + candidates)
        return candidates

    invocations = _git_invocations(masked, subcommand)
    if subcommand is None:
        invocations = invocations[:1]
    if not invocations:
        return _after_hops(len(text))
    return _dedupe(
        [
            _apply_dir_options(c, text, masked, git.span(1))
            for git in invocations
            for c in _after_hops(git.start())
        ]
    )


def get_repo_root(cwd: str | Path | None = None) -> Path:
    """Repo toplevel for `cwd` (or process cwd). Falls back to `cwd` itself
    when git is unavailable or the directory is not a repo."""
    fallback = Path(cwd) if cwd else Path.cwd()
    if not fallback.is_dir():
        fallback = Path.cwd()  # never hand subprocess a cwd it cannot chdir into
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            capture_output=True, text=True, cwd=fallback,
        )
    except (FileNotFoundError, OSError):
        return fallback
    top = result.stdout.strip()
    if result.returncode != 0 or not top:
        return fallback
    return Path(top)


def resolve_repo_root(command: str, payload_cwd: str | Path | None = None) -> Path:
    """The repo a git invocation in `command` actually targets.

    Payload cwd (empty string = absent) -> effective_cwd (apply `cd` hops /
    `git -C`) -> repo toplevel. Without it, a cross-repo command
    (`cd /other/repo && git commit`) gets judged against the session repo's
    branch and index. Guards that BLOCK should use ``resolve_repo_roots``.
    """
    return get_repo_root(effective_cwd(command, payload_cwd or None))


def resolve_repo_roots(
    command: str,
    payload_cwd: str | Path | None = None,
    subcommand: str | None = None,
) -> list[Path]:
    """Every repo a git invocation in `command` may target, most likely first.

    THE entry point for blocking hooks: judge each root and let the stricter
    result win, so an optional hop (`cd X; git commit`) cannot steer the
    guard to X while the commit lands in the session repo. Pass the
    `subcommand` being judged, so another git command's `-C` cannot either.
    """
    found = candidate_cwds(command, payload_cwd or None, subcommand)
    return _dedupe([get_repo_root(c) for c in found])


def get_staged_files(cwd: str | Path | None = None) -> list[str]:
    """Currently staged file paths (root-relative), for the repo at `cwd`."""
    result = subprocess.run(
        ["git", "diff", "--cached", "--name-only"],
        capture_output=True, text=True, cwd=cwd,
    )
    return [line for line in result.stdout.strip().splitlines() if line]


def get_current_branch(cwd: str | Path | None = None) -> str:
    """Return the current git branch name (for the repo at `cwd`, defaulting
    to the process cwd)."""
    result = subprocess.run(
        ["git", "branch", "--show-current"],
        capture_output=True, text=True, cwd=cwd,
    )
    return result.stdout.strip()


def get_latest_tag(prefix: str = "v", cwd: str | Path | None = None) -> str | None:
    """Return the latest tag string matching {prefix}*, or None.

    Sorted by version (git's -v:refname). Returns the full tag string
    including the prefix (e.g., "v1.3.0"). The setting makes git sort
    2.0.0-rc.1 before 2.0.0; without it the candidate counts as the later one.
    """
    result = subprocess.run(
        ["git", "-c", "versionsort.suffix=-", "tag", "-l", f"{prefix}*", "--sort=-v:refname"],
        capture_output=True, text=True, cwd=cwd,
    )
    for line in result.stdout.strip().splitlines():
        tag = line.strip()
        if tag:
            return tag
    return None
