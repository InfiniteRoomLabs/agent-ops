"""`allowed-tools` in commands and skills: no blanket shell approval, and a rule
for a plugin script is spelled as the body spells the command (a Bash rule
matches the command text as written)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
FILES = sorted([*ROOT.glob("commands/*.md"), *ROOT.glob("skills/*/SKILL.md")])
# The agent persona loaders still approve all of Bash; they are due for removal.
STILL_BARE = {
    "commands/load-agent.md",
    "commands/end-agent-session.md",
    "skills/load-agent/SKILL.md",
    "skills/end-agent-session/SKILL.md",
}
BLANKET = {None, "*", "uv run:*", "uv run *"}


def split_file(path: Path) -> tuple[list[str | None], str]:
    """The Bash rules of a file (None for a bare `Bash`) and its body."""
    _, frontmatter, body = path.read_text(encoding="utf-8").split("---\n", 2)
    line = re.search(r"^allowed-tools:(.*)$", frontmatter, re.MULTILINE)
    if not line:
        return [], body
    return [m.group(1) for m in re.finditer(r"\bBash\b(?:\(([^)]*)\))?", line.group(1))], body


def relative(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


@pytest.mark.parametrize("path", [p for p in FILES if relative(p) not in STILL_BARE], ids=relative)
def test_no_blanket_shell_approval(path: Path) -> None:
    rules, _ = split_file(path)

    assert [r for r in rules if r in BLANKET] == []


@pytest.mark.parametrize("path", FILES, ids=relative)
def test_plugin_script_rules_match_the_body(path: Path) -> None:
    rules, body = split_file(path)
    literals = [r.removesuffix(" *") for r in rules if r and "${CLAUDE_PLUGIN_ROOT}" in r]

    assert [rule for rule in literals if rule not in body] == []
