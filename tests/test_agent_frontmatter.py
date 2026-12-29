"""Frontmatter and tool-list checks for every agent under agents/."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
AGENTS_DIR = REPO_ROOT / "agents"

# core/orchestrator.md is being removed in a later task; skip it here.
SKIPPED = {"core/orchestrator.md"}

ALLOWED_TOOLS = {
    "Read",
    "Write",
    "Edit",
    "Glob",
    "Grep",
    "Bash",
    "WebSearch",
    "WebFetch",
    "Agent",
    "SendMessage",
    "TaskStop",
    "Skill",
}
REQUIRED_KEYS = ("description", "model", "tools", "color", "tags")
VALID_MODELS = {"opus", "sonnet", "haiku", "inherit"}
MEMORY_PREFIX = "- **Memory**:"


def _agent_files() -> list[Path]:
    files = []
    for path in sorted(AGENTS_DIR.rglob("*.md")):
        rel = path.relative_to(AGENTS_DIR).as_posix()
        if rel in SKIPPED:
            continue
        files.append(path)
    return files


def _split(path: Path) -> tuple[dict, list[str]]:
    text = path.read_text(encoding="utf-8")
    lines = text.split("\n")
    assert lines[0] == "---", f"{path}: missing opening frontmatter fence"
    end = lines.index("---", 1)
    meta = yaml.safe_load("\n".join(lines[1:end]))
    return meta, lines[end + 1 :]


def _tool_names(tools) -> list[str]:
    if isinstance(tools, str):
        return [t.strip() for t in tools.split(",") if t.strip()]
    assert isinstance(tools, list), f"tools must be a string or list, got {type(tools)}"
    return [str(t).strip() for t in tools]


@pytest.mark.parametrize("path", _agent_files(), ids=lambda p: p.relative_to(AGENTS_DIR).as_posix())
def test_agent_frontmatter(path: Path) -> None:
    meta, body = _split(path)

    for key in REQUIRED_KEYS:
        assert key in meta, f"{path.name}: missing '{key}'"

    unknown = [t for t in _tool_names(meta["tools"]) if t not in ALLOWED_TOOLS]
    assert not unknown, f"{path.name}: tools outside the allowed set: {unknown}"

    assert meta["model"] in VALID_MODELS, f"{path.name}: bad model {meta['model']!r}"

    memory = [line for line in body if line.startswith(MEMORY_PREFIX)]
    assert not memory, f"{path.name}: memory bullet still present: {memory}"
