# /// script
# dependencies = []
# ///
"""Set up and guard beads (`bd`) projects on the IRL homelab Dolt service.

One deterministic CLI behind the `/initialize-project-in-irl-beads` command,
the `irl-beads` skill and two plugin hooks. Standard library only, so the hook
entrypoints start fast and never resolve dependencies.

The issue database lives on a tailnet-only Dolt sql-server (one database per
project). Repositories are public, so the setup must leave no path from the
repo to the issues: no Dolt remote, no `sync.remote`, no JSONL export, no
password in the tree.

Subcommands:
  status         one-screen state of the current project
  login          write the password into bd's credentials file (never printed)
  init           initialize the project, then make it private and verify it
  verify         re-check an initialized project
  guard          PreToolUse hook: block commands that would publish the issues
  session-start  SessionStart hook: a few lines of context, or nothing

Exit codes: 0 ok, 1 failed, 2 blocked (hook), 3 a person must act first.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import shutil
import socket
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Sequence

HOST = os.environ.get("IRL_BEADS_HOST", "dolt.lab.infiniteroomlabs.cloud")
PORT = int(os.environ.get("IRL_BEADS_PORT", "30307"))
USER = os.environ.get("IRL_BEADS_USER", "beads")
BW_ITEM = os.environ.get("IRL_BEADS_BW_ITEM", "dolt-beads-beads-password")
FNOX_KEY = "BEADS_DOLT_PASSWORD"
OVERRIDE = "IRL_BEADS_OVERRIDE=1"
BD_COMMIT_PREFIXES = ("bd init:", "bd:")
CONFIG_BEGIN = "# >>> irl-beads (managed by agency: /initialize-project-in-irl-beads)"
CONFIG_END = "# <<< irl-beads"
DOC_BEGIN = "<!-- irl-beads:begin (managed; edit outside this block) -->"
DOC_END = "<!-- irl-beads:end -->"
ORG_PREFIXES = ("infinite-room-labs-", "infiniteroomlabs-", "irl-")
DB_NAME_RE = re.compile(r"^[A-Za-z0-9_-]+$")  # the instance's backup job allowlist

Runner = Callable[..., "Result"]


@dataclass
class Result:
    rc: int
    out: str = ""
    err: str = ""


def find_exe(name: str, cwd: Path | None = None) -> str | None:
    """Resolve a program from PATH only. Windows searches the current directory
    first, so a repository could plant its own `bd.exe` or `git.exe`; anything
    that resolves inside the working directory (or the directory a command is
    about to run in) is refused."""
    os.environ.setdefault("NoDefaultCurrentDirectoryInExePath", "1")
    home = Path.home().resolve()
    banned = {d for d in ({Path.cwd().resolve()} | ({Path(cwd).resolve()} if cwd else set()))
              if d != home and d not in home.parents}  # a project, not the home directory
    entries = []
    for entry in os.environ.get("PATH", "").split(os.pathsep):
        if entry.strip() in ("", "."):
            continue
        try:
            resolved = Path(entry).resolve()
        except OSError:
            continue
        if not any(resolved == b or b in resolved.parents for b in banned):
            entries.append(entry)
    found = shutil.which(name, path=os.pathsep.join(entries))
    if not found:
        return None
    where = Path(found).resolve()
    return None if any(b in where.parents for b in banned) else found


def run(cmd: Sequence[str], cwd: Path | None = None, env: dict | None = None,
        timeout: int = 120) -> Result:
    """Run a command; never raises, never echoes."""
    exe = find_exe(cmd[0], cwd)
    if exe is None:
        return Result(127, "", f"{cmd[0]} not found on PATH")
    try:
        p = subprocess.run([exe, *cmd[1:]], cwd=cwd, env=env, timeout=timeout,
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace", stdin=subprocess.DEVNULL)
        return Result(p.returncode, p.stdout or "", p.stderr or "")
    except (OSError, subprocess.TimeoutExpired) as exc:
        return Result(127, "", str(exc))


# --------------------------------------------------------------------------
# Pure helpers (tested directly)
# --------------------------------------------------------------------------

def repo_name_from_remote(url: str) -> str:
    """`git@github.com:Org/my-repo.git` -> `my-repo`; empty when unparseable."""
    tail = re.split(r"[/:]", url.strip().rstrip("/"))[-1]
    return tail[:-4] if tail.endswith(".git") else tail


def database_name(name: str) -> str:
    """Repo name -> database name the instance's backup job accepts."""
    db = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
    if not db:
        raise ValueError(f"cannot derive a database name from {name!r}")
    return f"p_{db}" if db[0].isdigit() else db


def issue_prefix(name: str) -> str:
    """Short issue prefix: org prefix dropped, long multi-word names -> initials."""
    low = name.lower()
    for org in ORG_PREFIXES:
        if low.startswith(org) and len(low) > len(org):
            low = low[len(org):]
            break
    tokens = [t for t in re.split(r"[^a-z0-9]+", low) if t]
    if not tokens:
        raise ValueError(f"cannot derive an issue prefix from {name!r}")
    joined = "".join(tokens)
    if len(tokens) > 1 and len(joined) > 8:
        joined = "".join(t[0] for t in tokens)
    return joined[:12]


def top_level_blocks(text: str) -> dict[str, dict[str, str]]:
    """Minimal reader for the two-level YAML bd writes: {block: {key: value}}."""
    blocks: dict[str, dict[str, str]] = {}
    current: dict[str, str] | None = None
    for raw in text.splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        if not raw[0].isspace():
            key, _, value = raw.partition(":")
            current = blocks.setdefault(key.strip(), {})
            if value.strip():
                current[""] = value.strip().strip("\"'")
        elif current is not None and ":" in raw:
            key, _, value = raw.strip().partition(":")
            current[key.strip()] = value.strip().strip("\"'")
    return blocks


def config_block(host: str, port: int, database: str) -> str:
    return "\n".join([
        CONFIG_BEGIN,
        f"# Issues live in database `{database}` on the tailnet-only Dolt service.",
        "# That server is the cross-machine sync, so there is deliberately no",
        "# sync.remote, no Dolt remote and no JSONL export: each would publish",
        "# the issue database through this repository. The password is not here;",
        "# it is in bd's credentials file, outside the repo.",
        "export:", "    auto: false",
        "import:", "    auto: false",
        "dolt:", "    auto-start: false", f"    host: {host}", f"    port: {port}",
        CONFIG_END, "",
    ])


def privatize_config(text: str, host: str, port: int, database: str) -> str:
    """Drop sync/export/import/dolt blocks and any earlier managed block, then
    append the managed block. Idempotent; comments elsewhere are kept."""
    out: list[str] = []
    skipping = managed = False
    for line in text.replace("\r\n", "\n").split("\n"):
        if line.startswith(CONFIG_BEGIN.split(" (")[0]):
            managed = True
            continue
        if managed:
            managed = not line.startswith(CONFIG_END)
            continue
        if line[:1].isspace() and line.strip():
            if skipping:
                continue  # a key inside a dropped block
        elif line.strip():
            skipping = (not line.startswith("#")
                        and line.split(":")[0].strip() in {"sync", "export", "import", "dolt"})
            if skipping:
                continue  # the dropped block's own header
        out.append(asciify(line))
    body = "\n".join(out).rstrip("\n")
    return f"{body}\n\n{config_block(host, port, database)}"


def asciify(text: str) -> str:
    for src, dst in (("—", "--"), ("–", "-"), ("→", "->"),
                     ("•", "-"), ("─", "-")):
        text = text.replace(src, dst)
    return text


def strip_metadata_port(text: str) -> str:
    """bd deprecates `dolt_server_port` in metadata.json; the port file wins."""
    data = json.loads(text)
    data.pop("dolt_server_port", None)
    return json.dumps(data, indent=2) + "\n"


def credentials_get(text: str, section: str) -> str:
    inside = False
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("["):
            inside = line == section
        elif inside and re.match(r"password\s*=", line):
            return line.split("=", 1)[1].strip()
    return ""


def credentials_upsert(text: str, section: str, password: str) -> str:
    """Replace (or add) one `[host:port]` section, leaving the others alone."""
    kept: list[str] = []
    skipping = False
    for line in text.replace("\r\n", "\n").split("\n"):
        if line.strip().startswith("["):
            skipping = line.strip() == section
        if not skipping:
            kept.append(line)
    body = "\n".join(kept).strip("\n")
    return (body + "\n\n" if body else "") + f"{section}\npassword = {password}\n"


def upsert_marked(text: str, block: str, begin: str = DOC_BEGIN, end: str = DOC_END) -> str:
    wrapped = f"{begin}\n{block.strip()}\n{end}"
    if begin in text and end in text:
        head, _, rest = text.partition(begin)
        return head + wrapped + rest.partition(end)[2]
    return (text.rstrip("\n") + "\n\n" if text.strip() else "") + wrapped + "\n"


def doc_block(prefix: str, database: str) -> str:
    return f"""## Task tracking: beads (`bd`)

Work items live in beads, in database `{database}` on the IRL homelab Dolt service (tailnet only). Issue ids look like `{prefix}-a1b2`.

- Find work `bd ready`; read `bd show <id>`; start `bd update <id> --claim`; finish `bd close <id> --reason "..."`; new `bd create --title "..." --description "..." --type task|bug|feature -p 0-4`. Full reference: `bd prime --export`.
- **The issue database is private and this repository may be public.** Never add a Dolt remote or `sync.remote`, never run `bd dolt push`, never enable or commit a JSONL export.
- `bd` says access denied or cannot connect: the machine needs the tailnet and the password. Run `/initialize-project-in-irl-beads` (it repairs both) or see the `irl-beads` skill.
- Never `bd edit` (it opens an editor and hangs an agent); use `bd update <id> --title/--description/--notes`."""


PRIME_HOOK = "bd prime --hook-json"


def prime_text(prefix: str, database: str) -> str:
    """What `bd prime` prints at session start, instead of its 6 KB default."""
    return doc_block(prefix, database).replace("## Task tracking: beads (`bd`)", "# beads (`bd`) in this project", 1) + "\n"


def merge_settings(text: str) -> str | None:
    """Add bd's SessionStart hook to a Claude Code settings document. Returns
    the new text, or None when it is already there. Raises ValueError when the
    document is not a JSON object (the file is then left alone)."""
    data = json.loads(text) if text.strip() else {}
    if not isinstance(data, dict) or not isinstance(data.get("hooks", {}), dict):
        raise ValueError("settings.json is not a JSON object")
    start = data.setdefault("hooks", {}).setdefault("SessionStart", [])
    if not isinstance(start, list):
        raise ValueError("hooks.SessionStart is not a list")
    if "bd prime" in json.dumps(start):
        return None
    start.append({"matcher": "", "hooks": [{"type": "command", "command": PRIME_HOOK}]})
    return json.dumps(data, indent=2) + "\n"


def merge_gitignore(text: str) -> str:
    wanted = [".beads/dolt-config.log", ".beads/dolt-server.port", ".beads/issues.jsonl"]
    have = {line.strip() for line in text.splitlines()}
    missing = [w for w in wanted if w not in have]
    if not missing:
        return text
    head = text.rstrip("\n") + "\n\n" if text.strip() else ""
    return head + "# beads: local runtime files and exports stay out of git\n" + "\n".join(missing) + "\n"


WRAPPERS = {"env", "command", "exec", "nohup", "sudo", "time", "timeout", "xargs", "nice", "builtin"}
VALUE_FLAGS = {"-C", "--directory", "--db", "--database", "--actor", "--dolt-auto-commit", "--mem-profile"}
SEPARATORS = {";", "&&", "||", "|", "&", "(", ")", "|&", ";;"}
HINT = f" If the owner asked for exactly this, prefix the command with {OVERRIDE}."
EDIT_REASON = "`bd edit` opens an editor and hangs; use `bd update <id> --title/--description/--notes`"
PUSH_REASON = "`bd dolt push` would publish the private issue database"
REMOTE_REASON = "a Dolt remote would publish the private issue database"
SYNC_REASON = "sync.remote would publish the private issue database"
AUTO_REASON = "JSONL auto-export puts the issues in the repository"
EXPORT_REASON = "`bd export` writes the issues into the repository; export outside it with -o ../<file>"
FALLBACK_RE = re.compile(r"\b(?i:bd)(?:\.exe)?\b[^|;&\n]*\b(dolt\s+push|dolt\s+remote\s+add|sync\.remote|export|edit)\b")
HERE_STRING_RE = re.compile(r"@(['\"])[ \t]*\r?\n.*?^\1@", re.DOTALL | re.MULTILINE)
# Quoted text or an escaped character, else (group 1) a comment.
BASH_COMMENT_RE = re.compile(
    r"""\$'(?:[^'\\]|\\.)*'|'[^']*'|"(?:[^"\\]|\\.)*"|\\.|(?<![^\s;&|(])(#[^\n]*)""", re.DOTALL)
PS_COMMENT_RE = re.compile(r"""'[^']*'|"(?:[^"`]|`.)*"|`.|(<#.*?#>|(?<![^\s;&|(])#[^\n]*)""", re.DOTALL)
# Group 1: the first line. Group 2: the quote of the tag. Group 4: the body.
HEREDOC_RE = re.compile(r"^([^\n]*<<-?\s*(['\"]?)(\w+)\2[^\n]*\n)(.*?)^[ \t]*\3\b", re.DOTALL | re.MULTILINE)
# A command that runs what a heredoc wrote: a shell, or a script made executable or run in place.
RUNS_SCRIPT_RE = re.compile(r"(?<![\w.-])(?:ba|da|k|z|s)?sh\b|(?:^|[;&|(\n])\s*(?:\./|(?:\.|source|chmod)\s)")
# Spellings of the directory the command is in, or (the repository root) of one above it.
HERE_RE = re.compile(r"\$?\((?:git rev-parse --show-toplevel|pwd|Get-Location)\)|`pwd`|\$PWD\b|\$\{PWD\}", re.I)
HOPS = {"cd", "chdir", "pushd", "sl", "set-location", "push-location"}  # PowerShell ignores case


def strip_comments(command: str, powershell: bool = False) -> str:
    return (PS_COMMENT_RE if powershell else BASH_COMMENT_RE).sub(
        lambda m: " " if m.group(1) else m.group(0), command)


def strip_heredocs(command: str) -> str:
    """Drop heredoc bodies that are data. One may be run, and stays, when the
    rest of the command runs a script (`bash <<EOF`, or `./x.sh` after writing
    x.sh), or when it holds a substitution under an unquoted tag."""
    rest = BASH_COMMENT_RE.sub("_", HEREDOC_RE.sub(r"\1", command))  # without quoted text
    runs_script = RUNS_SCRIPT_RE.search(rest) is not None

    def keep(m: re.Match[str]) -> str:
        runs = runs_script or (not m.group(2) and re.search(r"\$\(|`", m.group(4)))
        return m.group(0) if runs else m.group(1)
    return HEREDOC_RE.sub(keep, command)


def simple_commands(command: str, powershell: bool = False) -> list[list[str]] | None:
    """The command as the shell will see it: one word list per simple command,
    quotes and comments removed. None when it cannot be tokenized."""
    if powershell:  # the backtick escapes, and the backslash is an ordinary character
        command = strip_comments(HERE_STRING_RE.sub("_", command), powershell)
        command = re.sub(r"`\r?\n", " ", command)
        command = HERE_RE.sub(".", command)
        command = re.sub(r"\$\{([\w:]+)\}", r"$\1", command)  # its braces would split the command
        command = re.sub(r"\$[\w:]+\s*=(?!=)", " ; ", command)  # `$x = bd ...` runs bd
    else:
        command = strip_comments(command)
        command = re.sub(r"(?<!\\)((?:\\\\)*)\\\r?\n", r"\1", command)  # a continued line is one command
        command = HERE_RE.sub(".", command).replace("`", " ;$ ")
    # A substitution starts a command. Its `$` stays, so that a quoted path
    # built from one (cd "$(cat p)") is still seen as known only to the shell.
    command = command.replace("\n", " ; ").replace("$(", " ;$ ")
    lexer = shlex.shlex(command, posix=True, punctuation_chars="();<>|&{}" if powershell else True)
    lexer.whitespace_split = True
    lexer.commenters = ""  # shlex would drop everything after a '#', later lines included
    if powershell:
        lexer.escape = "`"
    try:
        tokens = list(lexer)
    except ValueError:
        return None
    commands: list[list[str]] = [[]]
    for token in tokens:
        if token in SEPARATORS or set(token) <= set(";&|(){}"):
            commands.append([])
        else:
            commands[-1].append(token)
    return [c for c in commands if c]


def to_path(raw: str, base: Path | None) -> Path | None:
    """A directory or file named in a command, or None when only the shell knows."""
    if not raw or raw == "-" or "$" in raw or (raw.startswith("~") and not raw.startswith(("~/", "~\\")) and raw != "~"):
        return None
    drive = re.match(r"^/([a-zA-Z])/(.*)$", raw)  # Git Bash: /c/x -> C:/x
    if drive and os.name == "nt":
        raw = f"{drive.group(1).upper()}:/{drive.group(2)}"
    path = Path(raw).expanduser()
    if path.is_absolute() or raw.startswith("/"):  # pathlib on Windows wants a drive
        return path
    return base / path if base is not None else None


KEYWORDS = {"if", "then", "elif", "else", "do", "while", "until", "time", "!", "{", "}", "function",
            "try", "catch", "finally", "$"}
SUBCOMMANDS = {
    "create", "update", "close", "show", "list", "ready", "dep", "search", "config", "dolt", "sql", "import",
    "init", "prime", "stats", "doctor", "remember", "memories", "label", "comment", "reopen", "defer", "blocked",
    "history", "lint", "stale", "orphans", "human", "formula", "mol", "setup", "supersede", "unclaim",
    "preflight", "quickstart", "version", "help", "export", "edit",
}


def program(word: str) -> str:
    return re.sub(r"\.(exe|cmd|bat)$", "", re.split(r"[\\/]", word)[-1].lower())


def bd_words(words: list[str]) -> tuple[list[str], list[str], bool] | None:
    """(subcommand words, all arguments, certain) when this simple command runs
    bd, or may. `certain` is False when something unrecognised sits in front of
    the bd word (a redirection, an unknown wrapper): the caller then judges the
    text conservatively instead of trusting positions."""
    where = next((n for n, w in enumerate(words) if program(w) == "bd"), None)
    if where is None:
        return None
    certain = all(re.match(r"^\w+=", w) or program(w) in WRAPPERS or w in KEYWORDS or w.startswith("-")
                  or w.replace(".", "").isdigit() for w in words[:where])
    args = words[where + 1:]
    sub_words, skip = [], False
    for arg in args:
        if skip:
            skip = False
        elif arg in VALUE_FLAGS:
            skip = True
        elif not arg.startswith("-"):
            sub_words.append(arg)
    return sub_words, args, certain


def contains(words: list[str], seq: tuple[str, ...]) -> int:
    """Index just past the first place `seq` appears in `words`, or 0."""
    for n in range(len(words) - len(seq) + 1):
        if tuple(words[n:n + len(seq)]) == seq:
            return n + len(seq)
    return 0


def flag_values(args: list[str], names: tuple[str, ...]) -> list[str]:
    found = []
    for n, arg in enumerate(args):
        if arg in names and n + 1 < len(args):
            found.append(args[n + 1])
        for name in names:
            if arg.startswith(name + "="):
                found.append(arg.split("=", 1)[1])
    return found


def hop_targets(args: list[str]) -> list[str]:
    """The directories a hop may go to, most likely first; empty when none is
    named. A word behind a flag may be the flag's value (`-ErrorAction Stop`)
    or the directory (`-PassThru C:\\x`), so it counts too, but last."""
    redirect = next((n for n, arg in enumerate(args) if set(arg) <= set("<>&")), None)
    if redirect is not None:  # `2>$null`: the stream, the arrow and its target
        args = args[:redirect - 1 if redirect and args[redirect - 1] in ("1", "2", "*") else redirect]
    likely: list[str] = []
    behind_flag: list[str] = []
    after_flag = False
    for arg in args:
        named = re.match(r"(?i)-(?:literal)?path(?::(.+))?$", arg)
        if named and named.group(1):
            likely.append(named.group(1))
        elif not arg.startswith("-"):
            (behind_flag if after_flag else likely).append(arg)
        after_flag = arg.startswith("-") and not named
    return likely + behind_flag


def evaluate_guard(command: str, cwd: Path,
                   in_project: Callable[[Path], Path | None] | None = None,
                   powershell: bool = False) -> tuple[bool, str]:
    """(allow, reason). Walks the command the way the shell runs it, tracking
    `cd`, so each bd call is judged in the directory it will really run in. A
    directory only the shell can resolve counts as a project (fail closed)."""
    if "bd" not in command.lower() or OVERRIDE in command:
        return True, ""
    in_project = in_project or find_project
    if not powershell:
        command = strip_heredocs(command)
    commands = simple_commands(command, powershell)
    if commands is None:  # unbalanced quotes: judge the raw text, conservatively
        m = FALLBACK_RE.search(command.replace('"', "").replace("'", ""))
        return (False, f"this command could not be parsed and mentions `bd {m.group(1)}`.{HINT}") if m else (True, "")
    # Every directory bd might run in: the session's and each cd/pushd target.
    # A cd inside a subshell or after `||` may not take effect, so earlier
    # directories stay candidates; one the shell alone can resolve makes the
    # answer unknown, and unknown is treated as a project.
    here: Path | None = cwd
    dirs: list[Path] = [cwd]
    unknown = False
    judged = 0
    for words in commands:
        while words and words[0].lower() in KEYWORDS:  # `then cd x`, `{ Set-Location x`
            words = words[1:]
        if not words:
            continue
        if program(words[0]) in HOPS:
            targets = [to_path(t, here) for t in hop_targets(words[1:])] or [None]
            here = targets[0]
            unknown = unknown or None in targets
            dirs.extend(t for t in targets if t is not None)
            continue
        found = bd_words(words)
        if found is None:
            continue
        sub, args, certain = found
        # A value-taking flag this guard does not know shifts the subcommand by
        # one word, so `edit` and `export` are also looked for in second place.
        verb = next((w for w in sub if w in SUBCOMMANDS), "")
        judged += 1
        if verb == "edit":
            return False, EDIT_REASON
        bases, base_unknown = list(dirs), unknown
        for raw in flag_values(args, ("-C", "--directory")):
            for origin in dirs:
                named = to_path(raw, origin)
                if named is None:
                    base_unknown = True
                else:
                    bases.append(named)
        if not base_unknown and all(in_project(d) is None for d in bases):
            continue  # every directory it could run in is known and none is a project
        if not certain:
            m = FALLBACK_RE.search(" ".join(words))
            if m:
                return False, f"this command may run `bd {m.group(1)}`.{HINT}"
        if contains(sub, ("dolt", "push")):
            return False, f"{PUSH_REASON}.{HINT}"
        if contains(sub, ("dolt", "remote", "add")):
            return False, f"{REMOTE_REASON}.{HINT}"
        at = contains(sub, ("config", "set"))
        if at:
            rest = " ".join(sub[at:]).lower()
            if rest.startswith("sync.remote"):
                return False, f"{SYNC_REASON}.{HINT}"
            if re.match(r"export\.auto[ =]+(true|1|yes|on)\b", rest):
                return False, f"{AUTO_REASON}.{HINT}"
        if verb == "export":
            outputs = flag_values(args, ("-o", "--output"))
            if len(outputs) != 1 or (base_unknown and to_path(outputs[0], None) is None):
                return False, f"{EXPORT_REASON}.{HINT}"
            for base in bases:
                target = to_path(outputs[0], base)
                try:
                    resolved = target.resolve() if target is not None else None
                    root = in_project(resolved.parent) if resolved is not None else None
                    inside = resolved is None or (
                        root is not None and (resolved == root.resolve() or root.resolve() in resolved.parents))
                except OSError:
                    inside = True
                if inside:
                    return False, f"{EXPORT_REASON}.{HINT}"
    if not judged and (unknown or any(in_project(d) is not None for d in dirs)):
        quoted = r"\"[^\"]*\"|'[^']*'" if powershell else r"\"(?:[^\"\\]|\\.)*\"|'[^']*'"
        m = FALLBACK_RE.search(re.sub(quoted, '""', command))
        if m:
            return False, f"this command mentions `bd {m.group(1)}` but could not be followed.{HINT}"
    return True, ""


def find_project(start: Path) -> Path | None:
    """Nearest ancestor whose .beads/config.yaml points at the IRL service."""
    for d in (start, *start.parents):
        cfg = d / ".beads" / "config.yaml"
        if cfg.is_file():
            try:
                return d if top_level_blocks(cfg.read_text(encoding="utf-8")).get("dolt", {}).get("host") == HOST else None
            except OSError:
                return None
    return None


def credential_files() -> list[Path]:
    if os.environ.get("BEADS_CREDENTIALS_FILE"):
        return [Path(os.environ["BEADS_CREDENTIALS_FILE"])]
    files = [Path.home() / ".config" / "beads" / "credentials"]
    if os.environ.get("APPDATA"):
        files.append(Path(os.environ["APPDATA"]) / "beads" / "credentials")
    return files


def stored_password() -> str:
    if os.environ.get(FNOX_KEY):
        return os.environ[FNOX_KEY]
    for f in credential_files():
        if f.is_file():
            pw = credentials_get(f.read_text(encoding="utf-8", errors="replace"), f"[{HOST}:{PORT}]")
            if pw:
                return pw
    return ""


def reachable(host: str = HOST, port: int = PORT, timeout: float = 4.0) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


# --------------------------------------------------------------------------
# Operations
# --------------------------------------------------------------------------

@dataclass
class Report:
    lines: list[str] = field(default_factory=list)
    next: list[str] = field(default_factory=list)
    rc: int = 0

    def add(self, key: str, value: object) -> None:
        self.lines.append(f"{key}: {value}")

    def render(self) -> str:
        return "\n".join(self.lines + [f"NEXT: {n}" for n in self.next])


def fetch_password(root: Path, runner: Runner = run) -> str:
    """Bitwarden -> memory. fnox first (laptop, agent-box), then bw (desktop)."""
    got = runner(["fnox", "get", FNOX_KEY], cwd=root, timeout=60)
    pw = got.out.strip() if got.rc == 0 else ""
    if not pw:
        env = dict(os.environ)
        session_file = Path.home() / ".bw_session"
        if not env.get("BW_SESSION") and session_file.is_file():
            env["BW_SESSION"] = session_file.read_text(encoding="utf-8").strip()
        got = runner(["bw", "get", "password", BW_ITEM], env=env, timeout=60)
        pw = got.out.strip() if got.rc == 0 else ""
    return pw.replace("\r", "").replace("\n", "")


def write_credentials(password: str) -> list[Path]:
    section = f"[{HOST}:{PORT}]"
    written = []
    for f in credential_files():
        f.parent.mkdir(parents=True, exist_ok=True)
        old = f.read_text(encoding="utf-8", errors="replace") if f.is_file() else ""
        tmp = f.with_name(f.name + ".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(credentials_upsert(old, section, password))
        os.replace(tmp, f)
        try:
            os.chmod(f, 0o600)
        except OSError:
            pass
        written.append(f)
    return written


def ensure_password(root: Path, rep: Report, runner: Runner = run) -> str:
    pw = stored_password()
    if pw:
        rep.add("credentials", "present")
        return pw
    pw = fetch_password(root, runner)
    if pw:
        write_credentials(pw)
        rep.add("credentials", "written from Bitwarden")
        return pw
    rep.add("credentials", "MISSING")
    rep.next.append("unlock Bitwarden (in infra: ./scripts/bw-unlock-prompt.sh), then rerun this command")
    rep.rc = 3
    return ""


def ignored_paths(root: Path, paths: Sequence[str], runner: Runner = run) -> dict[str, str]:
    """{path: the rule that ignores it} for the paths git would refuse to add.
    Files git already tracks are never reported, whatever the rules say."""
    if not paths:
        return {}
    got = runner(["git", "check-ignore", "-v", "--", *paths], cwd=root)
    found: dict[str, str] = {}
    for line in got.out.splitlines():  # <source>:<line>:<pattern><TAB><path>
        rule, tab, path = line.partition("\t")
        if tab:
            source, number, pattern = (rule.split(":", 2) + ["", ""])[:3]
            found[path.strip().strip('"')] = f"{source}:{number} {pattern}"
    return found


def setup_paths(root: Path) -> list[str]:
    """Every file the setup writes and means to have in git."""
    docs = [n for n in ("CLAUDE.md", "AGENTS.md") if (root / n).is_file()] or ["CLAUDE.md"]
    return [".beads/.gitignore", ".beads/README.md", ".beads/config.yaml", ".beads/metadata.json",
            ".beads/PRIME.md", ".gitignore", *docs, ".claude/settings.json"]


def report_ignored(ignored: dict[str, str], rep: Report, future: bool = False) -> None:
    for path, rule in ignored.items():
        if path == ".claude/settings.json":
            continue  # reported on the session-hook line; a local-only hook is fine
        rep.add("ignored", f"{path} ({rule}); {'would not be' if future else 'not'} staged")
        why = " (other clones find the database through it)" if path.endswith("metadata.json") else ""
        rep.next.append(f"decide whether to track {path}{why}: add `!{path}` to .gitignore and `git add {path}`; "
                        "this command never forces past an ignore rule")


def describe_tree(root: Path, rep: Report, runner: Runner = run) -> None:
    branch = runner(["git", "branch", "--show-current"], cwd=root).out.strip() or "(detached HEAD)"
    dirty = [ln for ln in runner(["git", "status", "--porcelain"], cwd=root).out.splitlines() if ln.strip()]
    rep.add("branch", branch + (f" ({len(dirty)} other change(s) already in the working tree, left untouched)" if dirty else ""))


def git_root(cwd: Path, runner: Runner = run) -> Path | None:
    got = runner(["git", "rev-parse", "--show-toplevel"], cwd=cwd)
    return Path(got.out.strip()) if got.rc == 0 and got.out.strip() else None


def project_names(root: Path, runner: Runner = run) -> str:
    url = runner(["git", "remote", "get-url", "origin"], cwd=root)
    return (repo_name_from_remote(url.out) if url.rc == 0 else "") or root.name


def dolt_remotes(listing: Result) -> tuple[list[str], bool]:
    """(remote names, could the list be read). Any line that is not a known
    non-remote line counts as a remote, so a changed output format fails closed."""
    if listing.rc != 0:
        return [], False
    names = []
    for line in listing.out.splitlines():
        text = line.strip()
        if not text or text.startswith(("No remotes", "Warning", "The port file", "Remove dolt_server_port")):
            continue
        names.append(text.split()[0].rstrip(":"))
    return names, True


def undo_bd_commits(root: Path, head: str, rep: Report, runner: Runner = run) -> None:
    """bd commits on the current branch by itself, at init and again when a
    remote is removed. Take those commits back (files stay staged) so the change
    lands by the repository's own process. Only bd's own commits qualify."""
    spec = [f"{head}..HEAD"] if head else ["HEAD"]
    log = runner(["git", "log", "--format=%s", *spec], cwd=root)
    subjects = log.out.splitlines() if log.rc == 0 else []
    if not subjects or not all(s.startswith(BD_COMMIT_PREFIXES) for s in subjects):
        return
    if head:
        runner(["git", "reset", "--soft", head], cwd=root)
    else:  # the repository had no commit before bd made its own
        runner(["git", "update-ref", "-d", "HEAD"], cwd=root)
    rep.add("bd-auto-commits", f"{len(subjects)} undone (their files are staged again below)")


def refresh_password(root: Path, password: str, rep: Report, runner: Runner = run) -> None:
    """After a failed connection: the stored password may have been rotated."""
    new = "" if os.environ.get(FNOX_KEY) else fetch_password(root, runner)
    if new and new != password:
        write_credentials(new)
        rep.add("credentials", "the stored password was stale; replaced from Bitwarden")
        rep.next.append("rerun this command (the new password is in place)")
    else:
        rep.next.append("if the password was rotated: unlock Bitwarden, run `irl_beads.py login`, rerun; "
                        "otherwise check the tailnet")


def verify(root: Path, rep: Report, runner: Runner = run, env: dict | None = None) -> None:
    """Checks that hold for every correctly set up project. Appends to rep."""
    beads = root / ".beads"
    problems: list[str] = []
    blocks = top_level_blocks((beads / "config.yaml").read_text(encoding="utf-8"))
    dolt = blocks.get("dolt", {})
    if dolt.get("host") != HOST or dolt.get("port") != str(PORT):
        problems.append("config.yaml does not point at the IRL service")
    raw_cfg = (beads / "config.yaml").read_text(encoding="utf-8")
    if blocks.get("sync", {}).get("remote") or re.search(r"(?m)^sync\.remote\s*:\s*\S", raw_cfg):
        problems.append("config.yaml sets sync.remote")
    if blocks.get("export", {}).get("auto") != "false":
        problems.append("export.auto is not explicitly false")
    if (beads / "issues.jsonl").exists():
        problems.append(".beads/issues.jsonl exists")
    for name in ("config.yaml", "metadata.json"):
        if re.search(r"""(?i)password["']?\s*[:=]\s*["']?[^\s"',}]""", (beads / name).read_text(encoding="utf-8")):
            problems.append(f".beads/{name} carries a password")
    names, listed = dolt_remotes(runner(["bd", "dolt", "remote", "list"], cwd=root, env=env))
    if not listed:
        problems.append("could not list Dolt remotes (`bd dolt remote list` failed)")
    if names:
        problems.append(f"Dolt remote(s) configured: {', '.join(names)}")
    test = runner(["bd", "dolt", "test"], cwd=root, env=env, timeout=30)
    rep.add("connection", "ok" if test.rc == 0 else "FAILED")
    if test.rc != 0:
        problems.append("bd cannot connect (tailnet up? password current?)")
    if runner(["git", "remote", "get-url", "origin"], cwd=root).rc == 0:
        refs = runner(["git", "ls-remote", "origin", "refs/dolt/*"], cwd=root, timeout=25)
        if refs.rc != 0:
            rep.add("published-refs", "unverified (git remote not reachable)")
        elif refs.out.strip():
            problems.append("the git remote already holds refs/dolt/* -- the issues were pushed; delete those refs")
        else:
            rep.add("published-refs", "none")
    rep.add("private", "ok" if not problems else "PROBLEMS")
    for p in problems:
        rep.lines.append(f"  - {p}")
    if problems:
        rep.rc = rep.rc or 1


def cmd_init(args: argparse.Namespace, runner: Runner = run) -> Report:
    rep = Report()
    root = git_root(Path.cwd(), runner)
    if root is None:
        rep.add("error", "not inside a git repository")
        rep.rc = 1
        return rep
    name = project_names(root, runner)
    database = args.database or database_name(name)
    prefix = args.prefix or issue_prefix(name)
    if not DB_NAME_RE.match(database):
        rep.add("error", f"database name {database!r} must match {DB_NAME_RE.pattern}")
        rep.rc = 1
        return rep
    beads = root / ".beads"
    existing = beads / "metadata.json"
    fresh = not existing.is_file()
    if not fresh:
        meta = json.loads(existing.read_text(encoding="utf-8"))
        if meta.get("dolt_server_host") != HOST:
            rep.add("error", "this project already has a beads database elsewhere "
                    f"({meta.get('dolt_mode', 'embedded')}); migrating it is a separate job: "
                    "see the irl-beads skill, references/migrate.md")
            rep.rc = 3
            return rep
        database = meta.get("dolt_database", database)
    rep.add("project", f"{root.name} (database {database}, prefix {prefix if fresh else 'as stored'})")
    if not find_exe("bd"):
        rep.add("error", "bd is not on PATH")
        rep.next.append("install beads: `mise use -g github:gastownhall/beads` (or the release binary), then rerun")
        rep.rc = 3
        return rep
    if not reachable():
        rep.add("error", f"{HOST}:{PORT} is not reachable")
        rep.next.append("join the tailnet (`tailscale status`), then rerun")
        rep.rc = 3
        return rep
    if args.dry_run:
        rep.add("credentials", "present" if stored_password() else "missing (a real run fetches them from Bitwarden)")
        describe_tree(root, rep, runner)
        report_ignored(ignored_paths(root, setup_paths(root), runner), rep, future=True)
        rep.add("dry-run", "would initialize" if fresh else "would repair")
        return rep
    describe_tree(root, rep, runner)
    password = ensure_password(root, rep, runner)
    if not password:
        return rep
    env = {**os.environ, FNOX_KEY: password, "BD_NON_INTERACTIVE": "1"}

    head = runner(["git", "rev-parse", "--verify", "-q", "HEAD"], cwd=root).out.strip()
    if fresh:
        got = runner(["bd", "init", "--server", "--external", "--server-host", HOST,
                      "--server-port", str(PORT), "--server-user", USER, "-p", prefix,
                      "--database", database, "--non-interactive", "--role", "maintainer",
                      "--skip-agents", "--skip-hooks", "--quiet"], cwd=root, env=env, timeout=180)
        if got.rc != 0 or not existing.is_file():
            tail = ((got.err or got.out).strip().splitlines() or ["no output"])[-1]
            rep.add("error", "bd init failed: " + tail[:300])
            rep.rc = 1
            undo_bd_commits(root, head, rep, runner)
            if re.search(r"(?i)access denied|authentication", got.err + got.out):
                refresh_password(root, password, rep, runner)
            return rep
    for name in dolt_remotes(runner(["bd", "dolt", "remote", "list"], cwd=root, env=env))[0]:
        runner(["bd", "dolt", "remote", "remove", name], cwd=root, env=env)
        rep.add("dolt-remote", f"removed {name} (bd init points it at the git remote)")
    undo_bd_commits(root, head, rep, runner)

    cfg = beads / "config.yaml"
    write(cfg, privatize_config(cfg.read_text(encoding="utf-8"), HOST, PORT, database))
    write(existing, strip_metadata_port(existing.read_text(encoding="utf-8")))
    (beads / "dolt-server.port").write_text(str(PORT), encoding="utf-8")
    write(beads / "README.md", f"# beads\n\nIssue tracker config for this repository. The issues are in database "
          f"`{database}` on the IRL homelab Dolt service, not in git. See `bd prime`.\n")
    ignore = root / ".gitignore"
    write(ignore, merge_gitignore(ignore.read_text(encoding="utf-8") if ignore.is_file() else ""))
    stored = runner(["bd", "config", "get", "issue_prefix"], cwd=root, env=env).out.strip().splitlines()
    stored_prefix = stored[-1].strip() if stored else prefix
    docs = [p for p in (root / "CLAUDE.md", root / "AGENTS.md") if p.is_file()] or [root / "CLAUDE.md"]
    for doc in docs:
        old = doc.read_text(encoding="utf-8") if doc.is_file() else ""
        write(doc, upsert_marked(old, doc_block(stored_prefix, database)))
    # bd's own Claude Code integration: its SessionStart hook, fed by a short
    # PRIME.md. Without the hook bd considers itself not set up and says so on
    # every command, and sessions without the agency plugin get no context.
    write(beads / "PRIME.md", prime_text(stored_prefix, database))
    tracked = [".beads/.gitignore", ".beads/README.md", ".beads/config.yaml", ".beads/metadata.json",
               ".beads/PRIME.md", ".gitignore", *[d.name for d in docs]]
    settings = root / ".claude" / "settings.json"
    try:
        merged = merge_settings(settings.read_text(encoding="utf-8") if settings.is_file() else "")
        if merged is not None:
            settings.parent.mkdir(exist_ok=True)
            write(settings, merged)
        tracked.append(".claude/settings.json")
        hook_state = "installed" if merged is not None else "present"
    except (ValueError, OSError) as exc:
        hook_state = ""
        rep.add("session-hook", f"NOT installed ({exc}); add `{PRIME_HOOK}` as a SessionStart hook by hand")
    # One ignored path makes `git add` exit 1 for the whole call, so ask git
    # first, stage what it will take, and name the rest with the rule. Never -f:
    # an ignore rule may be protecting private files.
    tracked = [t for t in tracked if (root / t).is_file()]
    ignored = ignored_paths(root, tracked, runner)
    if hook_state:
        local = " in .claude/settings.json (ignored by git here, so this clone only)"
        rep.add("session-hook", hook_state + (local if ".claude/settings.json" in ignored else ""))
    wanted = [t for t in tracked if t not in ignored]
    staged = runner(["git", "add", "--", *wanted], cwd=root) if wanted else Result(0)
    staging_failed = staged.rc != 0
    if staging_failed:
        reason = ((staged.err or staged.out).strip().splitlines() or ["no message from git"])[0][:200]
        rep.add("files", f"written but NOT staged, git add failed ({reason}): " + " ".join(wanted))
        rep.next.append("stage them yourself: `git add -- " + " ".join(wanted) + "`")
    else:
        rep.add("files", "staged, not committed: " + " ".join(wanted))
    report_ignored(ignored, rep)

    count = runner(["bd", "sql", "--csv", "SELECT COUNT(*) FROM issues"], cwd=root, env=env).out.split()
    issues = int(count[-1]) if count and count[-1].isdigit() else 0
    if fresh and (issues or stored_prefix != prefix):
        rep.add("ATTACHED", f"database {database} already existed ({issues} issues, prefix {stored_prefix}); "
                "nothing was overwritten. Wrong project? `git reset` these files, delete .beads, rerun with --database")
    else:
        rep.add("issues", issues)
    verify(root, rep, runner, env)
    if "connection: FAILED" in rep.lines:
        refresh_password(root, password, rep, runner)
    if rep.rc == 0:
        rep.next.append("commit the staged files on a branch by this repo's process (never the credentials file)")
        rep.rc = 1 if staging_failed else 0
        if fresh and not issues:
            rep.next.append(f"declare the database for disaster restore: in infra group_vars `irl_dolt_instances` "
                            f"-> beads -> databases add `- {{name: {database}, restoreFrom: \"file:///backups/{database}\"}}`")
            rep.next.append("optional: backfill the history with the irl-beads skill (references/backfill.md)")
    return rep


def write(path: Path, text: str) -> None:
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def cmd_status(_args: argparse.Namespace, runner: Runner = run) -> Report:
    rep = Report()
    root = git_root(Path.cwd(), runner) or Path.cwd()
    meta = root / ".beads" / "metadata.json"
    if meta.is_file():
        data = json.loads(meta.read_text(encoding="utf-8"))
        where = "IRL service" if data.get("dolt_server_host") == HOST else f"elsewhere ({data.get('dolt_mode', 'embedded')})"
        rep.add("beads", f"initialized, {where}, database {data.get('dolt_database', '?')}")
    else:
        name = project_names(root, runner)
        rep.add("beads", f"not initialized (would use database {database_name(name)}, prefix {issue_prefix(name)})")
    rep.add("bd", "on PATH" if find_exe("bd") else "MISSING")
    rep.add("tailnet", "service reachable" if reachable() else "service NOT reachable")
    rep.add("credentials", "present" if stored_password() else "missing")
    return rep


def cmd_login(_args: argparse.Namespace, runner: Runner = run) -> Report:
    rep = Report()
    root = git_root(Path.cwd(), runner) or Path.cwd()
    pw = fetch_password(root, runner)
    if not pw:
        rep.add("credentials", "Bitwarden did not return the password (locked vault, or no fnox/bw here)")
        rep.rc = 3
        return rep
    for f in write_credentials(pw):
        rep.add("wrote", f"[{HOST}:{PORT}] to {f}")
    return rep


def cmd_verify(_args: argparse.Namespace, runner: Runner = run) -> Report:
    rep = Report()
    root = find_project(Path.cwd())
    if root is None:
        rep.add("error", "no IRL beads project here")
        rep.rc = 1
        return rep
    pw = stored_password()
    verify(root, rep, runner, {**os.environ, FNOX_KEY: pw} if pw else None)
    return rep


def hook_cwd(payload: dict) -> Path:
    return Path(payload.get("cwd") or os.getcwd())


def read_payload() -> dict | None:
    """The hook payload, or None when it is not a JSON object. Claude Code
    writes UTF-8; Python on Windows would read the pipe with the ANSI code page
    and garble a non-ASCII project path."""
    try:
        buffer = getattr(sys.stdin, "buffer", None)
        text = buffer.read().decode("utf-8", errors="replace") if buffer else sys.stdin.read()
        payload = json.loads(text)
    except (json.JSONDecodeError, OSError):
        return None
    return payload if isinstance(payload, dict) else None


def session_start_text(root: Path | None, has_password: bool) -> str:
    if root is None:
        return ""
    settings = root / ".claude" / "settings.json"
    primed = settings.is_file() and "bd prime" in settings.read_text(encoding="utf-8", errors="replace")
    # A project whose own hook prints its PRIME.md has already said all of this.
    lines = [] if primed and (root / ".beads" / "PRIME.md").is_file() else [
        "[irl-beads] Issues for this project are in beads on the tailnet-only IRL Dolt service. "
        "The database is private: never `bd dolt push`, add a Dolt remote, or export JSONL into the repo."]
    if not primed:
        lines.append("Use `bd ready`, `bd show <id>`, `bd update <id> --claim`, `bd close <id>`, `bd create`; "
                     "`bd prime --export` prints the full reference when you need it.")
    if not has_password:
        lines.append("bd has no password on this machine yet: run /initialize-project-in-irl-beads to repair it.")
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="irl_beads", description=(__doc__ or "").splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    init = sub.add_parser("init")
    init.add_argument("--prefix")
    init.add_argument("--database")
    init.add_argument("--dry-run", action="store_true")
    init.add_argument("--report", action="store_true",
                      help="always exit 0 and print the exit code as a line (for callers that drop output on failure)")
    for name in ("status", "login", "verify", "guard", "session-start"):
        sub.add_parser(name)
    args, _extra = parser.parse_known_args(argv)

    if args.cmd == "guard":
        payload = read_payload() or {}
        command = (payload.get("tool_input") or {}).get("command")
        if not isinstance(command, str):
            print("irl-beads: blocked. The hook payload could not be read.", file=sys.stderr)
            return 2
        powershell = payload.get("tool_name") == "PowerShell"
        allow, reason = evaluate_guard(command, hook_cwd(payload), powershell=powershell)
        if not allow:
            if powershell:  # `NAME=1 command` is not PowerShell syntax
                reason = reason.replace(OVERRIDE, f"$env:{OVERRIDE};")
            print(f"irl-beads: blocked. {reason}", file=sys.stderr)
            return 2
        return 0
    if args.cmd == "session-start":
        text = session_start_text(find_project(hook_cwd(read_payload() or {})), bool(stored_password()))
        if text:
            print(text)
        return 0
    rep = {"init": cmd_init, "status": cmd_status, "login": cmd_login, "verify": cmd_verify}[args.cmd](args)
    if getattr(args, "report", False):
        rep.lines.append(f"exit: {rep.rc}")
        print(rep.render())
        return 0
    print(rep.render())
    return rep.rc


if __name__ == "__main__":
    sys.exit(main())
