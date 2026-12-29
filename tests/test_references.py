"""Every file link and every name such as ``agency:market-scan`` resolves.

Covers all text in the plugins (scripts excepted), this repository's own rules
and skills, and its documentation. Two kinds of file reference count: relative
Markdown links, and ``${CLAUDE_PLUGIN_ROOT}/...`` paths. In a plugin, both must
stay inside its own folder.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from plugin_layout import PLUGIN_NAMES, PLUGINS, ROOT, component_names, files, plugin_of

SOURCES = sorted(
    [
        *(p for root in PLUGINS.values() for p in files(root) if p.suffix in (".md", ".json", ".js")),
        *ROOT.glob(".claude/rules/*.md"),
        *ROOT.glob(".claude/skills/**/*.md"),
        *ROOT.glob("docs/guides/*.md"),
        *(ROOT / f"{name}.md" for name in ("README", "CLAUDE", "AGENTS", "CONTRIBUTING", "TESTING")),
    ]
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
SCOPED_NAME = re.compile(
    rf"(?<![\w-])((?:{'|'.join(PLUGIN_NAMES)}):[a-z0-9][\w-]*(?::[a-z0-9][\w-]*)*)"
)
KNOWN_NAMES = {f"{name}:{part}" for name, root in PLUGINS.items() for part in component_names(root)}


def missing_links(path: Path, text: str) -> list[str]:
    """Return the file references in ``text`` that point at nothing, or out of
    the plugin ``path`` is in."""
    plugin = plugin_of(path)

    def resolves(target: Path) -> bool:
        return target.exists() and (plugin is None or target.resolve().is_relative_to(plugin))

    missing = [
        f"${{CLAUDE_PLUGIN_ROOT}}/{target}"
        for target in PLUGIN_PATH.findall(text)
        if plugin is None or not resolves(plugin / target)
    ]
    if TEMPLATE_DIR in path.relative_to(ROOT).parts:
        return missing
    # A link inside code is an example, not a link.
    prose = INLINE_CODE.sub("", FENCED_BLOCK.sub("", text))
    for link in MARKDOWN_LINK.findall(prose) + LINK_DEFINITION.findall(prose):
        target = link.split("#", 1)[0]
        if not target or "://" in target or target.startswith(("mailto:", "$", "<", "{")):
            continue
        if not resolves(path.parent / target):
            missing.append(link)
    return missing


def test_sources_are_found():
    assert ROOT / "README.md" in SOURCES
    assert {plugin_of(path) for path in SOURCES} == {None, *PLUGINS.values()}
    assert len(SOURCES) > 200


@pytest.mark.parametrize("path", SOURCES, ids=lambda p: p.relative_to(ROOT).as_posix())
def test_references_resolve(path: Path):
    text = path.read_text(encoding="utf-8")
    unknown = sorted(set(SCOPED_NAME.findall(text)) - KNOWN_NAMES)
    assert missing_links(path, text) == [], "links that lead nowhere, or out of the plugin"
    assert unknown == [], "names that are not a skill, command or agent of that plugin"


def test_a_dead_link_and_an_unknown_name_are_caught():
    text = "[gone](no-such-file.md) ${CLAUDE_PLUGIN_ROOT}/scripts/no_such.py agency:no-such"
    assert missing_links(ROOT / "README.md", text) == [
        "${CLAUDE_PLUGIN_ROOT}/scripts/no_such.py",
        "no-such-file.md",
    ]
    assert SCOPED_NAME.findall(text) == ["agency:no-such"]


def test_a_link_out_of_the_plugin_is_caught():
    """Both files exist here; neither comes with the installed plugin."""
    text = "[other](../../../irl/hooks/hooks.json) ${CLAUDE_PLUGIN_ROOT}/scripts/irl_beads.py"
    path = PLUGINS["repo-guards"] / "skills" / "release-prep" / "SKILL.md"
    assert (path.parent / "../../../irl/hooks/hooks.json").exists()
    assert missing_links(path, text) == [
        "${CLAUDE_PLUGIN_ROOT}/scripts/irl_beads.py",
        "../../../irl/hooks/hooks.json",
    ]


@pytest.mark.parametrize(
    "old", ["agency:new-goal-loop", "agency:irl-beads", "agency:engineering:beads-backfill-analyst"]
)
def test_a_name_from_before_the_split_is_unknown(old: str):
    assert SCOPED_NAME.findall(f"use `{old}`") == [old]
    assert old not in KNOWN_NAMES


def readme_section(heading: str) -> str:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    return readme.split(f"\n## {heading}\n", 1)[1].split("\n## ", 1)[0]


@pytest.mark.parametrize("name", PLUGIN_NAMES)
def test_the_readme_lists_every_part(name: str):
    listed = set(re.findall(r"`/?([\w:-]+)`", readme_section(f"`{name}`")))
    parts = component_names(PLUGINS[name])
    if name == "agency":  # its agents have a table of their own, checked below
        parts = {part for part in parts if ":" not in part}
    assert parts <= listed


def test_the_migration_table_names_the_right_plugin():
    """A row holds names, the old prefix `agency:`, and the new prefix."""
    rows = re.findall(r"^\|(.*)\| `agency:` \| `([\w-]+):` \|$", readme_section("Moving from 1.x"), re.M)
    assert {plugin for _, plugin in rows} == set(PLUGIN_NAMES)
    wrong = [
        f"{plugin}:{part}"
        for names, plugin in rows
        for part in re.findall(r"`([a-z][\w:-]*)`", names)
        if f"{plugin}:{part}" not in KNOWN_NAMES
    ]
    assert wrong == []


def test_the_readme_lists_every_agent():
    table = readme_section("`agency`").split("| Division | Agents |\n|---|---|\n", 1)[1]
    table = table.split("\n\n", 1)[0]
    listed = {
        f"{division}:{agent}"
        for row in table.splitlines()
        for division, *agents in [re.findall(r"`([^`]+)`", row)]
        for agent in agents
    }
    assert listed == {part for part in component_names(PLUGINS["agency"]) if ":" in part}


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
    assert SCOPED_NAME.findall("run agency:market-scanX.") == ["agency:market-scanX"]
    assert "agency:market-scan" in KNOWN_NAMES
    assert "agency:market-scanX" not in KNOWN_NAMES
