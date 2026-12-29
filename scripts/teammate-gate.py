# /// script
# dependencies = ["pydantic>=2", "typer>=0.15", "pyyaml>=6"]
# ///
"""Send a teammate back to fix encoding artifacts before it goes idle.

TeammateIdle hook for agent teams. Checks the .md files the teammate wrote for
characters that should be ASCII (smart quotes, dashes, ...).

The check is scoped to the files the teammate itself wrote, read from its own
transcript, so a teammate is never sent back to fix files it did not touch --
possibly ones it must not touch, which loops forever. Without a locatable
transcript it falls back to every changed file (``git status --porcelain``).

Exit behavior:
  - Clean:      exit 0, no output
  - Violations: exit 2 + message on stderr (teammate retries)
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import typer
from _shared.encoding import find_encoding_artifacts, format_artifact_codepoints  # noqa: E402
from _shared.frontmatter_config import resolve_typed  # noqa: E402
from _shared.hook_io import read_stdin  # noqa: E402
from pydantic import BaseModel, Field

app = typer.Typer(no_args_is_help=True)


@app.callback()
def _main() -> None:
    """Validate a teammate's files before it goes idle (TeammateIdle hook)."""
    # The callback keeps `idle` a named command. Without it Typer folds a
    # single command into the program and rejects the name with exit 2.


# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------


class EnforcementConfig(BaseModel):
    teammate_validation: bool = True
    # "encoding" is the only check; other names are ignored.
    teammate_checks: list[str] = Field(default_factory=lambda: ["encoding"])


# ---------------------------------------------------------------------------
# Check functions
# ---------------------------------------------------------------------------


def check_encoding(files: list[Path]) -> list[str]:
    """Check .md files for problematic characters. Returns one
    "<file>: <what was found>" line per bad file."""
    violations: list[str] = []
    for f in files:
        if f.suffix != ".md":
            continue
        try:
            content = f.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        found = find_encoding_artifacts(content)
        if found:
            chars_desc = format_artifact_codepoints(found)
            violations.append(f"{f}: Problematic characters found: {chars_desc}")
    return violations


# ---------------------------------------------------------------------------
# Which files to judge
# ---------------------------------------------------------------------------


def _read_payload() -> dict:
    """The hook's stdin JSON payload; ``{}`` when missing or malformed."""
    try:
        payload = json.loads(read_stdin())
    except Exception:
        return {}
    return payload if isinstance(payload, dict) else {}


def _payload_cwd(payload: dict) -> Path:
    """The payload's ``cwd``, else the process cwd.

    Teammates run in worktrees: validating the PROCESS cwd inspects the wrong
    tree (a bad file missed, or a clean teammate blocked for other people's
    files).
    """
    raw = payload.get("cwd", "")
    return Path(raw) if isinstance(raw, str) and raw else Path.cwd()


# Tools whose calls write a file; NotebookEdit names it `notebook_path`.
WRITE_TOOLS = {"Edit", "MultiEdit", "Write", "NotebookEdit"}


def teammate_transcript(payload: dict) -> Path | None:
    """The teammate's own transcript, or None when it cannot be located.

    The payload's ``transcript_path`` is the SESSION's transcript even when
    the hook fires for a teammate; ``agent_id`` names the teammate. Claude
    Code (2.1.329) keeps the teammate's transcript at
    ``<session transcript without .jsonl>/subagents/agent-<agent_id>.jsonl``.
    That layout is observed, not documented, hence the None fallback.
    """
    session = payload.get("transcript_path")
    agent_id = payload.get("agent_id")
    if not (isinstance(session, str) and session and isinstance(agent_id, str) and agent_id):
        return None
    path = Path(session).with_suffix("") / "subagents" / f"agent-{agent_id}.jsonl"
    return path if path.is_file() else None


def files_edited_in_transcript(transcript: Path) -> list[Path]:
    """Files the agent wrote with Edit/Write/NotebookEdit, first-seen order,
    without duplicates. Unparseable lines are skipped."""
    seen: dict[str, None] = {}
    with transcript.open(encoding="utf-8", errors="replace") as fh:
        for line in fh:
            try:
                record = json.loads(line)
            except ValueError:
                continue
            message = record.get("message") if isinstance(record, dict) else None
            content = message.get("content") if isinstance(message, dict) else None
            if not isinstance(content, list):
                continue
            for block in content:
                if not (
                    isinstance(block, dict)
                    and block.get("type") == "tool_use"
                    and block.get("name") in WRITE_TOOLS
                ):
                    continue
                tool_input = block.get("input")
                if not isinstance(tool_input, dict):
                    continue
                path = tool_input.get("file_path") or tool_input.get("notebook_path")
                if isinstance(path, str) and path:
                    seen.setdefault(path, None)
    return [Path(p) for p in seen]


def _get_changed_files(cwd: Path | None = None) -> list[Path]:
    """Discover changed files (repo-relative) for the repo at ``cwd``.

    Uses ``-z`` (NUL-separated, no quoting -- spaced/quoted paths survive)
    and ``--untracked-files=all`` (files inside new untracked directories
    are listed individually instead of as ``dir/``).
    """
    result = subprocess.run(
        ["git", "status", "--porcelain", "-z", "--untracked-files=all"],
        capture_output=True,
        text=True,
        cwd=cwd,
    )
    files: list[Path] = []
    fields = result.stdout.split("\0")
    i = 0
    while i < len(fields):
        entry = fields[i]
        i += 1
        if len(entry) < 4:
            continue
        status, path_part = entry[:2], entry[3:]
        files.append(Path(path_part))
        # Renames/copies: the ORIGINAL path follows as its own NUL field.
        if "R" in status or "C" in status:
            i += 1
    return files


# ---------------------------------------------------------------------------
# Typer command
# ---------------------------------------------------------------------------


@app.command()
def idle() -> None:
    """TeammateIdle hook entry point. Reads JSON payload from stdin."""
    payload = _read_payload()
    cwd = _payload_cwd(payload)
    config = resolve_typed(EnforcementConfig, "enforcement", cwd=cwd)
    if not config.teammate_validation or "encoding" not in config.teammate_checks:
        raise typer.Exit(0)

    # Judge what the teammate wrote, wherever it wrote it; the whole changed
    # tree only when its transcript is not available.
    transcript = teammate_transcript(payload)
    if transcript is None:
        files = [cwd / f for f in _get_changed_files(cwd)]
    else:
        files = [f for f in files_edited_in_transcript(transcript) if f.is_file()]

    violations = check_encoding(files)
    if violations:
        lines = "\n".join(f"  - {v}" for v in violations)
        typer.echo(f"Encoding violations found. Fix before continuing:\n{lines}", err=True)
        raise typer.Exit(2)


if __name__ == "__main__":
    app()
