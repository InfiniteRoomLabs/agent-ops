# /// script
# dependencies = []
# ///
"""Turn a repository's history into beads issues with as little model work as
possible.

  digest   read git, GitHub and Claude Code sessions; write fixed-size chunk
           files an analyst subagent can read one at a time
  import   validate the analysts' candidate issues, give them stable ids and
           original dates, and load them with `bd import`

Everything is written under `<git-dir>/irl-beads/`, which git never tracks:
the chunks quote session transcripts and the issue database is private.
Standard library only.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from collections import defaultdict
from pathlib import Path
from typing import Iterable, Sequence

sys.path.insert(0, str(Path(__file__).parent))
from irl_beads import find_exe  # noqa: E402

CHUNK_BYTES = 60_000
SECRET_RE = re.compile(
    r"(?i)(?:(?:api[_-]?key|token|secret|password|passwd|bearer|authorization)\s*[:=]\s*\S+"
    r"|\b(?:ghp|gho|github_pat|sk|xox[abp]|AKIA)[A-Za-z0-9_\-]{12,}"
    r"|-----BEGIN [A-Z ]*PRIVATE KEY-----)")
PR_RE = re.compile(r"(?:Merge pull request #|\(#)(\d+)\)?")
SCOPE_RE = re.compile(r"^(\w+)(?:\(([^)]+)\))?!?:\s*(.+)$")
MARKER_RE = r"\b(TODO|FIXME|HACK|XXX)\b"
TYPES = {"task", "bug", "feature", "epic", "chore"}
STATUSES = {"open", "closed"}


def sh(cmd: Sequence[str], cwd: Path | None = None, timeout: int = 180) -> tuple[int, str]:
    exe = find_exe(cmd[0], cwd)
    if exe is None:
        return 127, ""
    try:
        p = subprocess.run([exe, *cmd[1:]], cwd=cwd, timeout=timeout, capture_output=True,
                           text=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL)
        return p.returncode, p.stdout or ""
    except (OSError, subprocess.TimeoutExpired):
        return 127, ""


# --------------------------------------------------------------------------
# Pure helpers
# --------------------------------------------------------------------------

def redact(text: str) -> str:
    return SECRET_RE.sub("[REDACTED]", text)


def parse_commits(log: str) -> list[dict]:
    """Parse `git log --format=%H%x1f%aI%x1f%s%x1f%D%x1e --name-only` output."""
    commits = []
    for record in log.split("\x1e"):
        head, _, files = record.strip("\n").partition("\n")
        parts = head.split("\x1f")
        if len(parts) < 3:
            continue
        paths = [f for f in files.splitlines() if f.strip()]
        commits.append({"hash": parts[0][:10], "date": parts[1][:10], "subject": parts[2],
                        "files": len(paths), "area": top_area(paths), "prs": PR_RE.findall(parts[2])})
    return commits


def top_area(paths: Iterable[str]) -> str:
    counts: dict[str, int] = defaultdict(int)
    for p in paths:
        counts[p.split("/")[0] if "/" in p else "(root)"] += 1
    return max(counts, key=lambda k: (counts[k], k)) if counts else "(none)"


def unit_key(commit: dict) -> str:
    """Group commits into work units: by conventional scope, else by area, per month."""
    m = SCOPE_RE.match(commit["subject"])
    scope = (m.group(2) or m.group(1)) if m else commit["area"]
    return f"{commit['date'][:7]} {scope.lower()}"


def render_units(commits: list[dict]) -> list[str]:
    """One text block per work unit, oldest first."""
    units: dict[str, list[dict]] = defaultdict(list)
    for c in commits:
        units[unit_key(c)].append(c)
    blocks = []
    for key in sorted(units):
        cs = sorted(units[key], key=lambda c: c["date"])
        prs = sorted({p for c in cs for p in c["prs"]}, key=int)
        lines = [f"## unit {key} | {cs[0]['date']}..{cs[-1]['date']} | {len(cs)} commits"
                 + (f" | PRs {' '.join('#' + p for p in prs)}" if prs else "")]
        lines += [f"- {c['hash']} {c['date']} [{c['area']}] {c['subject']}" for c in cs]
        blocks.append("\n".join(lines))
    return blocks


def condense_session(lines: Iterable[str], limit: int = 1500) -> str:
    """Owner prompts and assistant end-of-turn text; tool traffic dropped."""
    out = []
    for raw in lines:
        try:
            rec = json.loads(raw)
        except json.JSONDecodeError:
            continue
        msg = rec.get("message") or {}
        role = msg.get("role")
        content = msg.get("content")
        if role not in ("user", "assistant") or rec.get("isMeta"):
            continue
        if isinstance(content, list):
            if role == "assistant" and any(b.get("type") == "tool_use" for b in content if isinstance(b, dict)):
                continue  # mid-turn narration, not a report
            content = "\n".join(b.get("text", "") for b in content
                                if isinstance(b, dict) and b.get("type") == "text")
        if not isinstance(content, str) or not content.strip() or content.lstrip().startswith("<"):
            continue
        stamp = (rec.get("timestamp") or "")[:10]
        out.append(f"[{stamp} {role}] {redact(content.strip())[:limit]}")
    return "\n".join(out)


def pack_chunks(blocks: Iterable[str], limit: int = CHUNK_BYTES) -> list[str]:
    """Greedy pack whole blocks into chunks; an oversize block is cut, not dropped."""
    chunks, current, size = [], [], 0
    for block in blocks:
        block = block[:limit]
        if current and size + len(block) > limit:
            chunks.append("\n\n".join(current))
            current, size = [], 0
        current.append(block)
        size += len(block) + 2
    if current:
        chunks.append("\n\n".join(current))
    return chunks


def stable_id(prefix: str, key: str) -> str:
    return f"{prefix}-{hashlib.sha1(key.encode('utf-8')).hexdigest()[:8]}"


def iso(day: str) -> str:
    return day if "T" in day else f"{day}T12:00:00Z"


def check_candidate(n: int, c: object) -> str:
    """Empty string when the candidate is usable, else why it is not."""
    if not isinstance(c, dict):
        return f"candidate {n}: not a JSON object"
    key = str(c.get("key") or "").strip()
    if not key or not str(c.get("title") or "").strip():
        return f"candidate {n}: needs key and title"
    if c.get("type", "task") not in TYPES or c.get("status", "open") not in STATUSES:
        return f"{key}: bad type or status"
    if c.get("status") == "closed" and not c.get("closed"):
        return f"{key}: closed without a closed date"
    if not isinstance(c.get("priority", 3), int) or isinstance(c.get("priority", 3), bool) \
            or not 0 <= c.get("priority", 3) <= 4:
        return f"{key}: priority must be an integer 0 to 4"
    for name in ("labels", "evidence"):
        value = c.get(name, [])
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            return f"{key}: {name} must be a list of strings"
    return ""


def merge_candidates(group: list[dict]) -> dict:
    """Several analysts saw the same work. The result must not depend on who
    wrote first: closed beats open, the earliest start and the latest end win,
    evidence and labels are unioned, and other fields come from the fullest
    candidate (ties broken by content, not by position)."""
    ordered = sorted(group, key=lambda c: (-len(json.dumps(c, sort_keys=True)), json.dumps(c, sort_keys=True)))
    out: dict = {}
    for c in ordered:
        for k, v in c.items():
            if v not in (None, "", []) and k not in out:
                out[k] = v
    closed = [c for c in ordered if c.get("status") == "closed"]
    out["status"] = "closed" if closed else "open"
    created = sorted(str(c["created"]) for c in group if c.get("created"))
    if created:
        out["created"] = created[0]
    if closed:
        out["closed"] = sorted(str(c["closed"]) for c in closed)[-1]
        out["close_reason"] = next((c["close_reason"] for c in closed if c.get("close_reason")), "done")
    else:
        out.pop("closed", None)
        out.pop("close_reason", None)
    out["evidence"] = sorted({e for c in group for e in c.get("evidence", [])})
    out["labels"] = sorted({label for c in group for label in c.get("labels", [])})
    return out


def assign_ids(merged: dict[str, dict], prefix: str, known: dict[str, str]) -> tuple[dict[str, str], list[str]]:
    """key -> id. Ids already handed out (`known`) never change, so importing
    again after candidates were added or removed updates the same issues.
    Children are `<parent id>.<n>`; a new child takes the next free number."""
    errors: list[str] = []
    ids = {k: known[k] for k in merged if k in known}
    taken = set(known.values())
    for key in sorted(k for k in merged if k not in ids and not merged[k].get("parent")):
        candidate = stable_id(prefix, key)
        if candidate in taken:
            errors.append(f"{key}: id {candidate} is already used by another key; rename the key")
            continue
        ids[key] = candidate
        taken.add(candidate)
    for _ in range(len(merged)):  # parents before children, any depth
        progressed = False
        for key in sorted(k for k in merged if k not in ids and merged[k].get("parent") in ids):
            parent_id = ids[merged[key]["parent"]]
            n = 1
            while f"{parent_id}.{n}" in taken:
                n += 1
            ids[key] = f"{parent_id}.{n}"
            taken.add(ids[key])
            progressed = True
        if not progressed:
            break
    for key in sorted(k for k in merged if k not in ids):
        if merged[key].get("parent"):
            errors.append(f"{key}: parent {merged[key]['parent']!r} is not a usable candidate key")
    return ids, errors


def build_issues(candidates: list, prefix: str,
                 known: dict[str, str] | None = None) -> tuple[list[dict], list[str], dict[str, str]]:
    """Candidates -> (bd import rows, errors, key -> id map to persist)."""
    errors: list[str] = []
    groups: dict[str, list[dict]] = defaultdict(list)
    for n, c in enumerate(candidates, 1):
        problem = check_candidate(n, c)
        if problem:
            errors.append(problem)
        else:
            groups[str(c["key"]).strip()].append(c)
    merged = {key: merge_candidates(group) for key, group in groups.items()}
    ids, id_errors = assign_ids(merged, prefix, dict(known or {}))
    errors += id_errors
    rows = []
    for key in sorted(ids):
        c = merged[key]
        body = str(c.get("description") or "").strip()
        if c.get("evidence"):
            body += "\n\n## Evidence\n" + "\n".join(f"- {e}" for e in c["evidence"])
        row = {"id": ids[key], "title": redact(str(c["title"]).strip()), "description": redact(body),
               "status": c["status"], "priority": c.get("priority", 3),
               "issue_type": c.get("type", "task"), "created_at": iso(str(c.get("created") or "1970-01-01")),
               "created_by": "backfill",
               "updated_at": iso(str(c.get("closed") or c.get("created") or "1970-01-01")),
               "labels": sorted({"backfill", *c.get("labels", [])}), "dependencies": []}
        if row["status"] == "closed":
            row["closed_at"] = iso(str(c["closed"]))
            row["close_reason"] = str(c.get("close_reason") or "done")
        if c.get("parent"):
            row["dependencies"].append({"issue_id": ids[key], "depends_on_id": ids[c["parent"]], "type": "parent-child"})
        rows.append(row)
    return rows, errors, ids


# --------------------------------------------------------------------------
# Commands
# --------------------------------------------------------------------------

def work_dir(root: Path) -> Path:
    rc, out = sh(["git", "rev-parse", "--absolute-git-dir"], cwd=root)
    d = Path(out.strip() if rc == 0 else root / ".git") / "irl-beads"
    d.mkdir(parents=True, exist_ok=True)
    return d


def session_dirs(root: Path) -> list[Path]:
    """Claude Code keys transcripts by the project path with separators as dashes."""
    slug = re.sub(r"[^A-Za-z0-9]", "-", str(root.resolve()))
    base = Path.home() / ".claude" / "projects"
    return [d for d in (base / slug, base / slug.lstrip("-")) if d.is_dir()]


def cmd_digest(args: argparse.Namespace) -> int:
    rc, top = sh(["git", "rev-parse", "--show-toplevel"])
    if rc != 0:
        print("error: not inside a git repository")
        return 1
    root, blocks = Path(top.strip()), []
    out = work_dir(root)
    _, log = sh(["git", "log", "--all", "--reverse", "--format=%x1e%H%x1f%aI%x1f%s%x1f%D", "--name-only"], cwd=root)
    commits = parse_commits(log)
    blocks += render_units(commits)
    prs = []
    if find_exe("gh", root):
        rc, raw = sh(["gh", "pr", "list", "--state", "all", "--limit", "1000", "--json",
                      "number,title,state,createdAt,mergedAt,closedAt,body"], cwd=root)
        prs = json.loads(raw) if rc == 0 and raw.strip() else []
        for p in sorted(prs, key=lambda p: p["number"]):
            blocks.append(f"## PR #{p['number']} [{p['state']}] {p['title']} | opened {p['createdAt'][:10]}"
                          f" | closed {(p.get('mergedAt') or p.get('closedAt') or '')[:10]}\n"
                          + redact((p.get("body") or "").strip())[:1200])
    _, markers = sh(["git", "grep", "-n", "-I", "-E", MARKER_RE, "--", ".", ":!*.lock"], cwd=root)
    marker_lines = markers.splitlines()
    if marker_lines:
        blocks.append("## code markers (still in the tree: open work)\n" + "\n".join(m[:220] for m in marker_lines[:400]))
    sessions = 0
    if not args.no_sessions:
        for d in session_dirs(root):
            for f in sorted(d.glob("*.jsonl")):
                with open(f, encoding="utf-8", errors="replace") as fh:
                    text = condense_session(fh)
                if text:
                    sessions += 1
                    blocks.append(f"## session {f.stem[:8]}\n{text}")
    for old in out.glob("chunk-*.md"):
        old.unlink()
    stale = out / "candidates.jsonl"
    if stale.is_file():
        stale.replace(out / "candidates.previous.jsonl")
        print("previous-candidates: moved to candidates.previous.jsonl (this digest starts a new run)")
    chunks = pack_chunks(blocks)
    for n, chunk in enumerate(chunks, 1):
        (out / f"chunk-{n:03d}.md").write_text(redact(chunk) + "\n", encoding="utf-8", newline="\n")
    print(f"commits: {len(commits)}\nprs: {len(prs)}\nmarkers: {len(marker_lines)}\nsessions: {sessions}")
    print(f"chunks: {len(chunks)} in {out} (chunk-001.md ..), one analyst each")
    print(f"candidates: analysts append to {out / 'candidates.jsonl'}")
    return 0


def cmd_import(args: argparse.Namespace) -> int:
    rc, top = sh(["git", "rev-parse", "--show-toplevel"])
    root = Path(top.strip()) if rc == 0 else Path.cwd()
    out = work_dir(root)
    src = Path(args.file) if args.file else out / "candidates.jsonl"
    candidates, bad = [], 0
    for line in src.read_text(encoding="utf-8").splitlines():
        if line.strip():
            try:
                candidates.append(json.loads(line))
            except json.JSONDecodeError:
                bad += 1
    _, got = sh(["bd", "config", "get", "issue_prefix"], cwd=root)
    prefix = (got.strip().splitlines() or [""])[-1].strip()
    if not prefix:
        print("error: bd has no issue prefix here (is the project initialized?)")
        return 1
    map_file = out / "id-map.json"
    known = json.loads(map_file.read_text(encoding="utf-8")) if map_file.is_file() else {}
    rows, errors, ids = build_issues(candidates, prefix, known)
    target = out / "issues.jsonl"
    target.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8", newline="\n")
    closed = sum(r["status"] == "closed" for r in rows)
    print(f"candidates: {len(candidates)} ({bad} unparseable lines)\nissues: {len(rows)} ({closed} closed, {len(rows) - closed} open)")
    for e in errors[:40]:
        print(f"  - {e}")
    if errors or bad:
        print("NEXT: fix the candidates above and rerun; nothing was imported")
        return 1
    if args.dry_run:
        print(f"dry-run: wrote {target}, imported nothing")
        return 0
    rc, _ = sh(["bd", "import", str(target)], cwd=root, timeout=900)
    if rc == 0:  # ids are promises once issues exist under them
        map_file.write_text(json.dumps({**known, **ids}, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    print("import: ok (rerunning updates the same issues)" if rc == 0 else "import: FAILED, run `bd import` on the file to see why")
    return 0 if rc == 0 else 1


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="irl_beads_history", description=(__doc__ or "").splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    digest = sub.add_parser("digest")
    digest.add_argument("--no-sessions", action="store_true")
    imp = sub.add_parser("import")
    imp.add_argument("file", nargs="?")
    imp.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    return cmd_digest(args) if args.cmd == "digest" else cmd_import(args)


if __name__ == "__main__":
    sys.exit(main())
