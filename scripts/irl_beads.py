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
    banned = {Path.cwd().resolve()} | ({Path(cwd).resolve()} if cwd else set())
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

- Find work `bd ready`; read `bd show <id>`; start `bd update <id> --claim`; finish `bd close <id> --reason "..."`; new `bd create --title "..." --description "..." --type task|bug|feature -p 0-4`. Full reference: `bd prime`.
- **The issue database is private and this repository may be public.** Never add a Dolt remote or `sync.remote`, never run `bd dolt push`, never enable or commit a JSONL export.
- `bd` says access denied or cannot connect: the machine needs the tailnet and the password. Run `/initialize-project-in-irl-beads` (it repairs both) or see the `irl-beads` skill.
- Never `bd edit` (it opens an editor and hangs an agent); use `bd update <id> --title/--description/--notes`."""


def merge_gitignore(text: str) -> str:
    wanted = [".beads/dolt-config.log", ".beads/dolt-server.port", ".beads/issues.jsonl"]
    have = {line.strip() for line in text.splitlines()}
    missing = [w for w in wanted if w not in have]
    if not missing:
        return text
    head = text.rstrip("\n") + "\n\n" if text.strip() else ""
    return head + "# beads: local runtime files and exports stay out of git\n" + "\n".join(missing) + "\n"


GUARD_RULES: tuple[tuple[str, str], ...] = (
    (r"\bbd\b[^|;&]*\bdolt\s+push\b", "`bd dolt push` would publish the private issue database"),
    (r"\bbd\b[^|;&]*\bdolt\s+remote\s+add\b", "a Dolt remote would publish the private issue database"),
    (r"\bbd\b[^|;&]*\bconfig\s+set\s+sync\.remote\b", "sync.remote would publish the private issue database"),
    (r"\bbd\b[^|;&]*\bconfig\s+set\s+export\.auto\s+true\b", "JSONL auto-export puts the issues in the repository"),
    (r"\bbd\s+(-\S+\s+)*export(?![.\w])(?![^|;&]*(-o|--output)[ =]+(/|~|\$|\.\./))",
     "`bd export` writes the issues into the repository; export outside it with -o ../<file>"),
)
EDIT_RULE = (r"(^|[;&|]\s*)bd\s+edit\b", "`bd edit` opens an editor and hangs; use `bd update <id> --title/--description/--notes`")


def evaluate_guard(command: str, irl_project: bool) -> tuple[bool, str]:
    """(allow, reason). Cheap first: most commands never mention bd."""
    if "bd" not in command or OVERRIDE in command:
        return True, ""
    if re.search(EDIT_RULE[0], command):
        return False, EDIT_RULE[1]
    if irl_project:
        for pattern, reason in GUARD_RULES:
            if re.search(pattern, command):
                return False, f"{reason}. If the owner asked for exactly this, prefix the command with {OVERRIDE}."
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


def git_root(cwd: Path, runner: Runner = run) -> Path | None:
    got = runner(["git", "rev-parse", "--show-toplevel"], cwd=cwd)
    return Path(got.out.strip()) if got.rc == 0 and got.out.strip() else None


def project_names(root: Path, runner: Runner = run) -> str:
    url = runner(["git", "remote", "get-url", "origin"], cwd=root)
    return (repo_name_from_remote(url.out) if url.rc == 0 else "") or root.name


def verify(root: Path, rep: Report, runner: Runner = run, env: dict | None = None) -> None:
    """Checks that hold for every correctly set up project. Appends to rep."""
    beads = root / ".beads"
    problems: list[str] = []
    blocks = top_level_blocks((beads / "config.yaml").read_text(encoding="utf-8"))
    dolt = blocks.get("dolt", {})
    if dolt.get("host") != HOST or dolt.get("port") != str(PORT):
        problems.append("config.yaml does not point at the IRL service")
    if blocks.get("sync", {}).get("remote"):
        problems.append("config.yaml sets sync.remote")
    if blocks.get("export", {}).get("auto") != "false":
        problems.append("export.auto is not explicitly false")
    if (beads / "issues.jsonl").exists():
        problems.append(".beads/issues.jsonl exists")
    for name in ("config.yaml", "metadata.json"):
        if re.search(r"(?i)password\s*[:=]\s*\S", (beads / name).read_text(encoding="utf-8")):
            problems.append(f".beads/{name} carries a password")
    remotes = runner(["bd", "dolt", "remote", "list"], cwd=root, env=env)
    names = [ln.split()[0] for ln in remotes.out.splitlines() if re.match(r"^\S+\s+\S+://", ln)]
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
    password = ensure_password(root, rep, runner)
    if not password:
        return rep
    if args.dry_run:
        rep.add("dry-run", "would initialize" if fresh else "would repair")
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
            return rep
    remotes = runner(["bd", "dolt", "remote", "list"], cwd=root, env=env)
    for line in remotes.out.splitlines():
        if re.match(r"^\S+\s+\S+://", line):
            runner(["bd", "dolt", "remote", "remove", line.split()[0]], cwd=root, env=env)
            rep.add("dolt-remote", f"removed {line.split()[0]} (bd init points it at the git remote)")
    # bd commits on the current branch by itself, at init and again when a
    # remote is removed. Take those commits back (files stay staged) so the
    # change lands by the repository's own process. Only bd's commits qualify.
    subjects = runner(["git", "log", "--format=%s", f"{head}..HEAD"], cwd=root).out.splitlines() if head else []
    if subjects and all(s.startswith(BD_COMMIT_PREFIXES) for s in subjects):
        runner(["git", "reset", "--soft", head], cwd=root)
        rep.add("bd-auto-commits", f"{len(subjects)} undone (files left staged)")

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
    tracked = [".beads/.gitignore", ".beads/README.md", ".beads/config.yaml", ".beads/metadata.json",
               ".gitignore", *[d.name for d in docs]]
    runner(["git", "add", "--", *tracked], cwd=root)
    rep.add("files", "staged, not committed: " + " ".join(tracked))

    count = runner(["bd", "sql", "--csv", "SELECT COUNT(*) FROM issues"], cwd=root, env=env).out.split()
    issues = int(count[-1]) if count and count[-1].isdigit() else 0
    if fresh and (issues or stored_prefix != prefix):
        rep.add("ATTACHED", f"database {database} already existed ({issues} issues, prefix {stored_prefix}); "
                "nothing was overwritten. Wrong project? `git reset` these files, delete .beads, rerun with --database")
    else:
        rep.add("issues", issues)
    verify(root, rep, runner, env)
    if rep.rc == 0:
        rep.next.append("commit the staged files on a branch by this repo's process (never the credentials file)")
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


def read_payload() -> dict:
    try:
        return json.loads(sys.stdin.read() or "{}")
    except (json.JSONDecodeError, OSError):
        return {}


def session_start_text(root: Path | None, has_password: bool) -> str:
    if root is None:
        return ""
    lines = ["[irl-beads] Issues for this project are in beads on the tailnet-only IRL Dolt service. "
             "The database is private: never `bd dolt push`, add a Dolt remote, or export JSONL into the repo."]
    settings = root / ".claude" / "settings.json"
    primed = settings.is_file() and "bd prime" in settings.read_text(encoding="utf-8", errors="replace")
    if not primed:
        lines.append("Use `bd ready`, `bd show <id>`, `bd update <id> --claim`, `bd close <id>`, `bd create`; "
                     "`bd prime` prints the full reference when you need it.")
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
    for name in ("status", "login", "verify", "guard", "session-start"):
        sub.add_parser(name)
    args, _extra = parser.parse_known_args(argv)

    if args.cmd == "guard":
        payload = read_payload()
        command = (payload.get("tool_input") or {}).get("command", "")
        if "bd" not in command:
            return 0
        allow, reason = evaluate_guard(command, find_project(hook_cwd(payload)) is not None)
        if not allow:
            print(f"irl-beads: blocked. {reason}", file=sys.stderr)
            return 2
        return 0
    if args.cmd == "session-start":
        text = session_start_text(find_project(hook_cwd(read_payload())), bool(stored_password()))
        if text:
            print(text)
        return 0
    rep = {"init": cmd_init, "status": cmd_status, "login": cmd_login, "verify": cmd_verify}[args.cmd](args)
    print(rep.render())
    return rep.rc


if __name__ == "__main__":
    sys.exit(main())
