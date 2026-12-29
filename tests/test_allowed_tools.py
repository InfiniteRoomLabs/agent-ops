"""`allowed-tools` in commands and skills: no blanket shell approval, and a rule
for a plugin script is spelled as the body spells the command (a Bash rule
matches the command text as written)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from plugin_layout import PLUGINS, ROOT

FILES = sorted(
    path
    for root in (*PLUGINS.values(), ROOT / ".claude")
    for path in (*root.glob("commands/*.md"), *root.glob("skills/*/SKILL.md"))
)
BLANKET = {None, "*", "uv run:*", "uv run *"}
# `git diff --output=<file>` writes any file, so only a fixed command is safe.
OPEN_GIT_DIFF = re.compile(r"git diff\b.*\*")


def split_file(path: Path) -> tuple[list[str | None], str]:
    """The Bash rules of a file (None for a bare `Bash`) and its body."""
    _, frontmatter, body = path.read_text(encoding="utf-8").split("---\n", 2)
    line = re.search(r"^allowed-tools:(.*)$", frontmatter, re.MULTILINE)
    if not line:
        return [], body
    return [m.group(1) for m in re.finditer(r"\bBash\b(?:\(([^)]*)\))?", line.group(1))], body


def relative(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def test_files_are_found() -> None:
    assert {path.stem for path in FILES} > {"SKILL", "publish-package", "arch-sync", "trend-watch"}
    assert ROOT / ".claude" / "skills" / "new-agent" / "SKILL.md" in FILES


@pytest.mark.parametrize("path", FILES, ids=relative)
def test_no_blanket_shell_approval(path: Path) -> None:
    rules, _ = split_file(path)

    assert [r for r in rules if r in BLANKET] == []


@pytest.mark.parametrize("path", FILES, ids=relative)
def test_no_approval_that_can_write_through_git_diff(path: Path) -> None:
    rules, _ = split_file(path)

    assert [r for r in rules if r and OPEN_GIT_DIFF.search(r)] == []


@pytest.mark.parametrize("path", FILES, ids=relative)
def test_plugin_script_rules_match_the_body(path: Path) -> None:
    rules, body = split_file(path)
    literals = [r.removesuffix(" *") for r in rules if r and "${CLAUDE_PLUGIN_ROOT}" in r]

    assert [rule for rule in literals if rule not in body] == []
