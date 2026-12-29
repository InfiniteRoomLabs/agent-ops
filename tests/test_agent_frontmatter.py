"""Frontmatter and tool-list checks for every agent in the plugins."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

from plugin_layout import PLUGINS, ROOT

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
    return sorted(path for root in PLUGINS.values() for path in root.glob("agents/**/*.md"))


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


def test_only_agency_ships_agents_except_for_two_homelab_ones() -> None:
    """Agents cost tokens in every session, so the other plugins stay free of them."""
    elsewhere = [p for p in _agent_files() if not p.is_relative_to(PLUGINS["agency"])]
    assert [p.stem for p in elsewhere] == ["beads-backfill-analyst", "entropy"]
    assert all(p.is_relative_to(PLUGINS["irl"]) for p in elsewhere)
    assert len(_agent_files()) > 150


@pytest.mark.parametrize("path", _agent_files(), ids=lambda p: p.relative_to(ROOT).as_posix())
def test_agent_frontmatter(path: Path) -> None:
    meta, body = _split(path)

    for key in REQUIRED_KEYS:
        assert key in meta, f"{path.name}: missing '{key}'"

    unknown = [t for t in _tool_names(meta["tools"]) if t not in ALLOWED_TOOLS]
    assert not unknown, f"{path.name}: tools outside the allowed set: {unknown}"

    # An MCP tool the list leaves out cannot be called, whatever the text says.
    absent = set(re.findall(r"\bmcp__[\w-]+", "\n".join(body))) - set(_tool_names(meta["tools"]))
    assert not absent, f"{path.name}: names MCP tools it does not have: {sorted(absent)}"

    assert meta["model"] in VALID_MODELS, f"{path.name}: bad model {meta['model']!r}"

    memory = [line for line in body if line.startswith(MEMORY_PREFIX)]
    assert not memory, f"{path.name}: memory bullet still present: {memory}"
