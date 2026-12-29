"""Every file link and every ``agency:`` name in the plugin resolves.

Covers skills, commands, agents, hooks and the README. Two kinds of file
reference count: relative Markdown links, and ``${CLAUDE_PLUGIN_ROOT}/...``
paths.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent

SOURCES = sorted(
    path
    for path in (
        *ROOT.glob("skills/**/*.md"),
        *ROOT.glob("commands/**/*.md"),
        *ROOT.glob("agents/**/*.md"),
        *ROOT.glob("hooks/**/*"),
        ROOT / "README.md",
    )
    if path.is_file()
)

# Files under skills/*/templates are copied into other repositories, so their
# relative links point into those repositories.
TEMPLATE_DIR = "templates"

# The closing fence may be indented differently from the opening one.
FENCED_BLOCK = re.compile(r"^[ \t]*(`{3,}|~{3,}).*?^[ \t]*\1", re.MULTILINE | re.DOTALL)
INLINE_CODE = re.compile(r"`[^`\n]*`")
# Link text may wrap onto the next line, but not across a blank one.
MARKDOWN_LINK = re.compile(r"\[(?:[^\]\n]|\n(?![ \t]*\n))*\]\(<?([^)>\s]+)>?[^)\n]*\)")
# `[label]: target`, the definition behind a reference-style link.
LINK_DEFINITION = re.compile(r"^ {0,3}\[[^\]^\n]+\]:[ \t]*<?([^>\s]+)", re.MULTILINE)
PLUGIN_PATH = re.compile(r"\$\{CLAUDE_PLUGIN_ROOT\}/([\w./-]*\w)")
# The name runs to the last word character, so `agency:standupX` is not `standup`.
AGENCY_NAME = re.compile(r"(?<![\w-])agency:([a-z0-9][\w-]*(?::[a-z0-9][\w-]*)*)")


def known_names() -> set[str]:
    """Return what may follow ``agency:``: skills, commands and agents."""
    skills = {path.parent.name for path in ROOT.glob("skills/*/SKILL.md")}
    commands = {path.stem for path in ROOT.glob("commands/*.md")}
    agents = {
        ":".join(path.relative_to(ROOT / "agents").with_suffix("").parts)
        for path in ROOT.glob("agents/**/*.md")
    }
    return skills | commands | agents


def missing_links(path: Path, text: str) -> list[str]:
    """Return the file references in ``text`` that point at nothing."""
    missing = [
        f"${{CLAUDE_PLUGIN_ROOT}}/{target}"
        for target in PLUGIN_PATH.findall(text)
        if not (ROOT / target).exists()
    ]
    if TEMPLATE_DIR in path.relative_to(ROOT).parts:
        return missing
    # A link inside code is an example, not a link.
    prose = INLINE_CODE.sub("", FENCED_BLOCK.sub("", text))
    for link in MARKDOWN_LINK.findall(prose) + LINK_DEFINITION.findall(prose):
        target = link.split("#", 1)[0]
        if not target or "://" in target or target.startswith(("mailto:", "$", "<", "{")):
            continue
        if not (path.parent / target).exists():
            missing.append(link)
    return missing


def test_sources_are_found():
    assert ROOT / "README.md" in SOURCES
    assert len(SOURCES) > 100


@pytest.mark.parametrize("path", SOURCES, ids=lambda p: p.relative_to(ROOT).as_posix())
def test_references_resolve(path: Path):
    text = path.read_text(encoding="utf-8")
    unknown = sorted(set(AGENCY_NAME.findall(text)) - known_names())
    assert missing_links(path, text) == [], "links to files that do not exist"
    assert unknown == [], "names after agency: that are not a skill, command or agent"


def test_a_dead_link_and_an_unknown_name_are_caught():
    text = "[gone](no-such-file.md) ${CLAUDE_PLUGIN_ROOT}/scripts/no_such.py agency:no-such"
    assert missing_links(ROOT / "README.md", text) == [
        "${CLAUDE_PLUGIN_ROOT}/scripts/no_such.py",
        "no-such-file.md",
    ]
    assert AGENCY_NAME.findall(text) == ["no-such"]


@pytest.mark.parametrize(
    "text",
    [
        "[a link whose text\nwraps](no-such-file.md)",
        "[gone][ref]\n\n[ref]: no-such-file.md",
        # Were the fence not seen as closed, the second block would swallow the link.
        "```\ncode\n  ```\n[gone](no-such-file.md)\n```\nmore\n```\n",
    ],
    ids=["wrapped-text", "reference-style", "uneven-fence"],
)
def test_other_forms_of_dead_link_are_caught(text: str):
    assert missing_links(ROOT / "README.md", text) == ["no-such-file.md"]


def test_a_name_that_only_starts_like_a_real_one_is_unknown():
    assert AGENCY_NAME.findall("run agency:standupX.") == ["standupX"]
    assert "standupX" not in known_names()
