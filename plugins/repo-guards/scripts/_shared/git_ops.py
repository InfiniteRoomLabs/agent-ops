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

# Heredoc: <<TAG ... TAG or <<-TAG / <<'TAG' / <<"TAG", up to the closing tag.
# Group 3 is the rest of the first line, which is still part of the command.
_HEREDOC_RE = re.compile(
    r"<<-?\s*(['\"]?)(\w+)\1([^\n]*)\n.*?^[ \t]*\2\b", re.DOTALL | re.MULTILINE
)
# What is text rather than structure, by the quoting rules of each shell: an
# escaped character, a quoted span or a comment. Group 1 is a continued line.
# One left-to-right scan, so a quote inside another string or a comment cannot
# pair with a later one and hide the commands in between.
# (Bash: an escaped letter stays, because `\git` runs git.)
_COMMENT = r"(?<![^\s;&|(])#[^\r\n]*"
_BASH_TEXT_RE = re.compile(
    rf"""(\\\r?\n)|\\\W|\$'(?:[^'\\]|\\.)*'|'[^']*'|"(?:[^"\\]|\\.)*"|{_COMMENT}""",
    re.DOTALL,
)
_POWERSHELL_TEXT_RE = re.compile(
    rf"""(`\r?\n)|`.|@(['"])[ \t]*\r?\n.*?^\2@|'[^']*'|"(?:[^"`]|`.)*"|<#.*?#>|{_COMMENT}""",
    re.DOTALL | re.MULTILINE,
)

# One word of the skeleton: plain characters, `...`, {...} or ${...}, and (...)
# or $(...) with one level of nested parentheses.
_GROUP = r"(?:\((?:[^()]|\([^()]*\))*\)|\{[^{}\n]*\})"
_WORD = rf"(?:[^\s;&|(){{}}$`]|\$?{_GROUP}|\$(?![({{])|`[^`]*`|`(?![^`]*`))+"
# Global options git accepts before the subcommand (`git -C <dir> commit`).
# Searching for them costs at worst the square of the command's length; that
# shows only in input no one types (half a second for 8,000 characters).
_GIT_OPTIONS = (
    r"(?:\s+(?:"
    rf"(?:-[Cc]|--(?:git-dir|work-tree|namespace|config-env|attr-source))\s+{_WORD}"
    r"|-[pP]"
    rf"|--(?!(?:help|version)\b)[\w-]+(?:={_WORD})?"
    r"))*"
)


def _without_heredocs(command: str, powershell: bool) -> str:
    return command if powershell else _HEREDOC_RE.sub(r" \3\n", command)


@lru_cache(maxsize=8)
def shell_command_skeleton(command: str, powershell: bool = False) -> str:
    """Strip heredoc bodies, replace quoted text and comments with runs of `_`,
    and join continued lines, so command-detection regexes see structure, not
    argument/message text.

    Without this, a commit message that merely mentions "git add" (or an echoed
    JSON payload containing "git commit") false-triggers the guards. Heredocs
    go first: their tags can be quoted and their bodies may hold unmatched
    quotes. The placeholder keeps a quoted argument one word -- with a space,
    `git -C "my dir" commit` would read `commit` as the directory -- and holds
    no letter a flag test could match. It has the length of the text it
    replaces, so an offset in the skeleton is an offset in the command.
    """
    pattern = _POWERSHELL_TEXT_RE if powershell else _BASH_TEXT_RE
    return pattern.sub(
        lambda m: (" " if m.group(1) else "_") * len(m.group(0)),
        _without_heredocs(command, powershell),
    )


def _git_invocations(skeleton: str, subcommand: str | None = None) -> list[re.Match[str]]:
    """Every `git [global options] <subcommand>` in `skeleton` (every `git`
    when `subcommand` is None). Group 1 is the global options. `subcommand`
    may be a regex alternation such as ``commit|tag``."""
    tail = rf"\s+(?:{subcommand})(?![\w-])" if subcommand else ""
    return list(re.finditer(rf"\b(?i:git)\b({_GIT_OPTIONS}){tail}", skeleton))


def runs_git_command(command: str, subcommand: str, powershell: bool = False) -> bool:
    """True if `command` actually invokes `git <subcommand>` (not inside a
    quoted message/heredoc body), with or without global options in between."""
    return bool(_git_invocations(shell_command_skeleton(command, powershell), subcommand))


def is_combined_add_commit(command: str, powershell: bool = False) -> bool:
    """True if a single shell command both stages and commits (e.g.
    `git add . && git commit -m ...`).

    The guards inspect the staged index at PreToolUse, BEFORE the command runs,
    so a combined add+commit would have them read a stale (pre-add) index. They
    require the two steps be separate Bash calls so the inspected snapshot is
    final. For `git commit -a` / `-am` / `--all` (which stage tracked changes
    at commit time, same staleness problem) see is_self_staging_commit()."""
    return runs_git_command(command, "add", powershell) and runs_git_command(
        command, "commit", powershell
    )


def is_self_staging_commit(command: str, powershell: bool = False) -> bool:
    """True for `git commit -a` / `-am` / `--all` and friends -- commits that
    stage tracked modifications at commit time.

    Same staleness problem as a combined add+commit: the index the guards
    inspected pre-commit is not the index the commit will record. `--amend`
    does NOT match (double-dash, not `--all`)."""
    skeleton = shell_command_skeleton(command, powershell)
    for m in _git_invocations(skeleton, "commit"):
        segment = re.split(r"[;&|\n]", skeleton[m.end():], maxsplit=1)[0]
        # `--all`, or a short-flag cluster containing 'a' (e.g. -a, -am, -sam,
        # or -am"msg", which the skeleton shows as -am_). Double-dash options
        # like --amend never match: the char after '-' must be a letter.
        if re.search(r"(?:^|\s)(?:--all\b|-[a-zA-Z]*a)", segment):
            return True
    return False


def stages_at_commit_time(command: str, powershell: bool = False) -> bool:
    """True when the staged index a PreToolUse guard inspects is NOT the index
    the commit will record: a combined add+commit chain, or a self-staging
    commit (`git commit -a/-am/--all`). This disjunction IS the staleness
    policy -- new staleness forms get added here, not in each guard."""
    return is_combined_add_commit(command, powershell) or is_self_staging_commit(
        command, powershell
    )


STAGING_SEPARATION_MESSAGE = (
    "BLOCKED: Stage and commit in separate Bash calls (and avoid -a/-am).\n"
    "The {guard} guard needs to inspect the final staged files before\n"
    "the commit runs. Run 'git add' first, then a plain 'git commit'."
)

# Advice for a git command whose repository is None in `resolve_repo_roots`.
UNREADABLE_REPO_MESSAGE = (
    "[{guard}-guard] Not checked: the repository of this git {what} could not be "
    "read from the command. Name it with a literal path to have it checked."
)


# -- Working-directory resolution ---------------------------------------------

# A directory change at a command position (start of command, or after && || ;
# | { or a newline, maybe behind then/do/else): `cd`, `pushd` or `popd`, or
# PowerShell's cmdlets and aliases, whose names are case-insensitive.
# Group 1 = the command, group 2 = its arguments.
_HOP_RE = re.compile(
    r"(?:^|&&|\|\||;|\||\n|\{)[^\S\n]*(?:(?:then|do|else)\s+)?"
    r"((?i:cd|chdir|pushd|popd|sl|(?:Set|Push|Pop)-Location))(?![^\s;&|)}])"
    rf"((?:[^\S\n]+{_WORD})*)"
)
# One argument of a hop, without the name in PowerShell's `-Path:<dir>`.
_HOP_WORD_RE = re.compile(rf"(?:-\w+:)?({_WORD})")

# The global options that move git to another repository. Group 1 = the option,
# group 2 = its value. (`--work-tree` alone keeps the repository.)
_DIR_OPTION_RE = re.compile(rf"\s(-C|--git-dir)[\s=]+({_WORD})")

# A variable set in the command: Bash `x=<word>` (not the `x=<word> cmd` prefix)
# and `for x in <word>`, PowerShell `$x = <value>`.
_ASSIGN_RE = re.compile(
    rf"(?<![^\s;&|(])(?:(\w+)=|for\s+(\w+)\s+in\s+)({_WORD})(?=\s*(?:[;&|\n]|$))"
    r"|\$(\w+)\s*=([^;&|\n}]*)"
)
_VARIABLE_RE = re.compile(r"\$(?:\{(\w+)\}|(\w+))")
_POWERSHELL_ENV_RE = re.compile(r"\$env:(\w+)", re.IGNORECASE)
# Spellings of the directory the command is in. $PWD is not read from the
# environment: there it names the directory Claude Code was started in.
_HERE_RE = re.compile(
    r"\$?\((?:git rev-parse --show-toplevel|pwd|Get-Location)\)|`pwd`|\$PWD\b|\$\{PWD\}",
    re.IGNORECASE,
)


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
    # Mixed quoting ("my dir"/sub): drop any remaining quote chars. A space in
    # an unquoted word is escaped, with a backslash or PowerShell's backtick.
    return re.sub(r"[\\`] ", " ", token.replace("'", "").replace('"', ""))


def _apply_path(base: Path | None, raw: str) -> Path | None:
    """`raw` seen from `base`. None when only the shell knows it: a variable or
    a substitution is left, or it is relative to a `base` that is None."""
    named = _POWERSHELL_ENV_RE.sub(r"${\1}", _HERE_RE.sub(".", _unquote(raw)))
    named = os.path.expandvars(named)
    named = re.sub(r"^\$(?:HOME\b|\{HOME\})", "~", named)  # may be unset on Windows
    if named.startswith("(") or "$" in named or "`" in named:
        return None
    p = Path(msys_to_windows(named)).expanduser()
    if not p.is_absolute():
        if base is None:
            return None
        p = base / p
    return Path(os.path.normpath(p))


def _hop(base: Path | None, raws: list[str]) -> Path | None:
    """The first of `raws` that is a directory; None when there is none and one
    is unreadable. A literal path that does not exist keeps `base`: that `cd`
    fails, and the shell stays where it was."""
    targets = [_apply_path(base, raw) for raw in raws]
    found = next((t for t in targets if t is not None and t.is_dir()), None)
    return found or (None if None in targets else base)


# Between a `cd` hop and the git command, these make the hop optional: `;` /
# newline (git runs even if the cd failed), `||` (git runs only if it failed)
# and a background `&` (the chain holding the cd runs in a subshell). `&&` is
# safe, and so is a later pipeline; a pipe right after the cd is checked
# separately. Redirections such as `2>&1` and `&>file` are not separators.
_OPTIONAL_JOIN_RE = re.compile(r"[;\n]|\|\||&")
_AMP_REDIRECT_RE = re.compile(r"\d*[<>]&\d*-?|&>>?")


def effective_cwd(command: str, payload_cwd: str | Path | None = None) -> Path:
    """The directory a git invocation inside `command` most likely runs in:
    the first of ``candidate_cwds``, or `payload_cwd` when that is unreadable."""
    return candidate_cwds(command, payload_cwd)[0] or Path(payload_cwd or Path.cwd())


def candidate_cwds(
    command: str,
    payload_cwd: str | Path | None = None,
    subcommand: str | None = None,
    powershell: bool = False,
) -> list[Path | None]:
    """Every directory a git invocation inside `command` may run in, most
    likely first. With `subcommand`, only invocations of that subcommand count
    (`git -C <other> status && git commit` commits in the session repo);
    without it, the first git invocation does. None stands for a directory the
    hook cannot read from the command: a hop, `-C` or `--git-dir` whose value
    only the shell knows, or a `-C` that names no directory.

    Hook processes inherit the session cwd, but the agent's command may hop
    repos first (`cd /other/repo && git commit ...`) or use `git -C <path>`.
    Without this, the guards inspect the WRONG repo's branch/index -- the
    session repo instead of the cd-target (observed live: a cross-repo commit
    falsely blocked because CHANGELOG.md was checked in the session repo).

    Resolution: start from `payload_cwd` (the hook payload's `cwd` field, i.e.
    where the shell command will run), apply each `cd <path>` (or `pushd`, or
    PowerShell's Set-Location/Push-Location and aliases) that appears before
    the git invocation in order (relative paths chain), then apply its own
    `-C <path>` or `--git-dir <path>/.git`. A hop is CERTAIN only when it runs
    unconditionally in the main shell and only `&&` separates it from the git
    command (git then runs only if the cd succeeded). Any other hop may not
    take effect -- a failed `cd X; git ...` still runs git, in the old cwd --
    so the pre-hop directories stay candidates and callers judge them all. An
    unreadable hop replaces them: the session repo is not judged in its place.
    `popd`, Pop-Location and `cd -` undo the hop they belong to. A variable
    counts when the command itself assigned it, or else from the environment.

    Heredoc bodies are stripped first so quoted text cannot inject phantom
    `cd`s. Limitations (accepted): `cd` with no argument, a hop inside a
    subshell (`(cd X && git ...)`), and a hop to a literal path that does not
    exist are ignored; so is a `cd` AFTER the git invocation.
    """
    base = Path(payload_cwd) if payload_cwd else Path.cwd()
    # Matches run on `masked`, so text inside quotes is never structure; quoted
    # PATHS are read back from `text`, at the same offsets.
    text = _without_heredocs(command, powershell)
    masked = shell_command_skeleton(command, powershell)
    fold = str.lower if powershell else str  # PowerShell's names ignore case

    def _filled(span: tuple[int, int]) -> str:
        """The argument at `span`, unquoted, with the variables that the
        command assigned before it filled in."""
        known: dict[str, str] = {}

        def value(m: re.Match[str]) -> str:
            return known.get(fold(m.group(1) or m.group(2)), m.group(0))

        for m in _ASSIGN_RE.finditer(masked, 0, span[0]):
            assigned = _unquote(text[slice(*m.span(3 if m.group(3) else 5))])
            if not _HOP_RE.search(masked, 0, m.start()):
                assigned = _HERE_RE.sub(lambda _: str(base), assigned)
            elif _HERE_RE.search(assigned):
                assigned = "$"  # unreadable: what was current after some hop
            name = m.group(1) or m.group(2) or m.group(4)
            known[fold(name)] = _VARIABLE_RE.sub(value, assigned)
        return _VARIABLE_RE.sub(value, _unquote(text[slice(*span)]))

    def _after_options(start: Path | None, options: tuple[int, int]) -> Path | None:
        """`start` after the global options that move git to another repo.
        Repeated `-C` options chain, as they do in git."""
        current = start
        for m in _DIR_OPTION_RE.finditer(masked, *options):
            raw = _filled(m.span(2))
            if m.group(1) == "--git-dir":
                if Path(raw).name != ".git":
                    return None  # a bare repository has no work tree to judge
                raw = str(Path(raw).parent)
            current = _apply_path(current, raw)
            if current is None or not current.is_dir():
                return None
        return current

    def _certain(hop: re.Match[str], target_end: int, git_start: int, back: bool) -> bool:
        lead = masked[hop.start(0):hop.start(1)].strip()  # what precedes the `cd`
        if lead in ("||", "|"):
            return False  # the cd may be skipped, or run in a subshell
        if back and lead in ("", ";"):
            return True  # it always runs, and fails only if there was no hop to undo
        between = _AMP_REDIRECT_RE.sub(" ", masked[target_end:git_start])
        between = between.replace("&&", "  ")
        if _OPTIONAL_JOIN_RE.search(between):
            return False
        # A pipe right after the cd puts the cd itself in a subshell.
        return not between.lstrip(" \t").startswith("|")

    def _after_hops(git_start: int) -> list[Path | None]:
        candidates: list[Path | None] = [base]
        previous = candidates  # where `cd -` goes
        pushed: list[list[Path | None]] = []  # where each `popd` goes
        for hop in _HOP_RE.finditer(masked):
            if hop.start(1) >= git_start:
                break
            name, end = hop.group(1).lower(), hop.end(1)
            if name in ("popd", "pop-location"):
                back, moved = True, pushed.pop() if pushed else candidates
            else:
                # Every word but the flags. A flag's value (`-ErrorAction Stop`)
                # is among them; the first word that is a directory wins.
                words = [w.span(1) for w in _HOP_WORD_RE.finditer(masked, *hop.span(2))]
                words = [(s, e) for s, e in words if masked[s] != "-" or e - s == 1]
                if not words:
                    continue
                end = words[0][1]
                raws = [_filled(w) for w in words]
                back = raws[0] == "-"
                moved = previous if back else [_hop(c, raws) for c in candidates]
                if name in ("pushd", "push-location"):
                    pushed.append(candidates)
            previous = candidates
            certain = None in moved or _certain(hop, end, git_start, back)
            candidates = list(dict.fromkeys(moved if certain else moved + candidates))
        return candidates

    invocations = _git_invocations(masked, subcommand)
    if subcommand is None:
        invocations = invocations[:1]
    if not invocations:
        return _after_hops(len(text))
    return list(
        dict.fromkeys(
            _after_options(c, git.span(1))
            for git in invocations
            for c in _after_hops(git.start())
        )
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
    powershell: bool = False,
) -> list[Path | None]:
    """Every repo a git invocation in `command` may target, most likely first.

    THE entry point for blocking hooks: judge each root and let the stricter
    result win, so an optional hop (`cd X; git commit`) cannot steer the
    guard to X while the commit lands in the session repo. Pass the
    `subcommand` being judged, so another git command's `-C` cannot either.

    None stands for a repository the command names in a way the hook cannot
    read. Do not judge the session repo in its place: allow the command and
    print UNREADABLE_REPO_MESSAGE.
    """
    found = candidate_cwds(command, payload_cwd or None, subcommand, powershell)
    return list(dict.fromkeys(None if c is None else get_repo_root(c) for c in found))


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
