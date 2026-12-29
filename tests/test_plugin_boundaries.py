"""`core`, `repo-guards`, `workbench` and `agency` know nothing about each other
or about the homelab: each has to make sense alone, prompts included, and could
move to a repository of its own. Where one needs something another provides, its
text names the job ("scan the history for secrets"), not the plugin, skill or
agent that does it."""

from __future__ import annotations

import re
from functools import cache
from pathlib import Path

import pytest

from plugin_layout import PLUGIN_NAMES, PLUGINS, ROOT, component_names, files

# `irl` is the owner's own glue: it sets repositories up with the other plugins
# and describes the homelab, so it may name both.
GLUE = "irl"
STANDALONE = [name for name in PLUGIN_NAMES if name != GLUE]

HOMELAB = {
    "the homelab": r"(?i)homelab",
    "its secrets script": r"bw-sync",
    "its stack": r"(?i)\bIRL stack\b",
    "its vault folders": r"\bIRL/\w",
    "its namespace": r"(?:-n|--namespace)[= ]+irl\b|\bnamespace\W{1,3}irl\b|\birl\W{0,2} namespace\b",
}


@cache
def other_plugins(plugin: str) -> dict[str, str]:
    """Patterns for every way to name a plugin other than `plugin`. `core` and
    `agency` are ordinary words too, so a bare word does not count."""
    names = "|".join(name for name in PLUGIN_NAMES if name != plugin)
    # Skills and commands by their bare name. One without a hyphen, and the name
    # of an agent (`code-reviewer`), can be meant as ordinary words.
    parts = "|".join(
        sorted(
            part
            for name in PLUGIN_NAMES
            if name != plugin
            for part in component_names(PLUGINS[name]) - component_names(PLUGINS[plugin])
            if "-" in part and ":" not in part
        )
    )
    guards = {} if plugin == "repo-guards" else {
        "a guard hook by name": r"(?i)\b(?:changelog|version|commit)[ _-]guard\b|\bteammate-gate\b"
    }
    return {
        **guards,
        # Also typed, as in `/release-prep`, but not inside a longer path.
        "a skill of another plugin": rf"(?<![\w:-])(?<![\w.]/)(?:{parts})(?![\w-])",
        # `agency:core:ceo` names no part of `core`, hence the colon before it.
        "a part of another plugin": rf"(?<![\w:-])(?:{names}):[a-z][\w-]*",
        "another plugin to install": rf"(?<![\w-])(?:{names})@infinite-room-labs",
        "another plugin in backticks": rf"`(?:{names})`",
        "another plugin by name": rf"(?i)(?<![\w-])(?:{names})\W{{0,3}} plugin\b",
    }


def ties(plugin: str, text: str) -> list[str]:
    """`kind: match` for everything in `text` that ties `plugin` to another
    plugin or to the homelab."""
    patterns = {**other_plugins(plugin), **HOMELAB}
    return [
        f"{kind}: {match.group()}"
        for kind, pattern in patterns.items()
        for match in re.finditer(pattern, text)
    ]


def shipped(plugin: str) -> list[Path]:
    """All files of the plugin: skills, agents, evals, workflows and scripts."""
    return files(PLUGINS[plugin])


@pytest.mark.parametrize("plugin", STANDALONE)
def test_the_plugin_stands_alone(plugin: str) -> None:
    found = {
        path.relative_to(ROOT).as_posix(): sorted(set(tied))
        for path in shipped(plugin)
        if (tied := ties(plugin, path.read_text(encoding="utf-8")))
    }
    assert found == {}


@pytest.mark.parametrize(
    "plugin,text,kind",
    [
        ("agency", "hand it to `repo-guards:release-prep`", "a part of another plugin"),
        ("workbench", "use agency:core:reality-checker", "a part of another plugin"),
        ("core", '"repo-guards@infinite-room-labs": true', "another plugin to install"),
        ("repo-guards", "it comes with `agency`", "another plugin in backticks"),
        ("repo-guards", "the Agency plugin has one", "another plugin by name"),
        ("workbench", "if the `core` plugin is on", "another plugin by name"),
        ("agency", "the **irl** plugin", "another plugin by name"),
        ("agency", "a handoff to the `release-prep` skill", "a skill of another plugin"),
        ("repo-guards", "then /new-goal-loop takes over", "a skill of another plugin"),
        ("workbench", "staged separately (version guard)", "a guard hook by name"),
        ("agency", "http://<HOMELAB_IP>:30001", "the homelab"),
        ("agency", "run `bw-sync.sh --dry-run`", "its secrets script"),
        ("agency", "## IRL Stack Awareness", "its stack"),
        ("agency", "keys are under IRL/Services", "its vault folders"),
        ("agency", "kubectl get pods -n irl", "its namespace"),
        ("agency", "kubectl get pods --namespace=irl", "its namespace"),
        ("agency", 'up{namespace="irl"}', "its namespace"),
        ("agency", "in the `irl` namespace", "its namespace"),
        ("agency", "a service in namespace irl", "its namespace"),
    ],
)
def test_each_kind_of_tie_is_caught(plugin: str, text: str, kind: str) -> None:
    assert kind in {tie.split(": ", 1)[0] for tie in ties(plugin, text)}


@pytest.mark.parametrize(
    "plugin,text",
    [
        ("workbench", "`/workbench:review-gate` of the `workbench` plugin"),
        ("agency", "agency:core:ceo and agency@infinite-room-labs"),
        ("repo-guards", "run `release-prep`; version-guard blocks a mismatch"),
        ("workbench", "scan the history for secrets; use a skill for it if there is one"),
        ("workbench", "import from '../core/component.js'; keep the core small"),
        ("repo-guards", "an agency hired for this; core: true"),
        ("agency", "You are the CTO of Infinite Room Labs."),
        ("agency", "kubectl get pods -n <namespace>"),
        ("agency", "Fix the girl's profile, a whirl namespace"),
    ],
)
def test_own_names_and_ordinary_words_are_fine(plugin: str, text: str) -> None:
    assert ties(plugin, text) == []


def test_every_plugin_but_the_glue_is_checked() -> None:
    assert {*STANDALONE, GLUE} == set(PLUGIN_NAMES)
    kinds = {path.suffix for plugin in STANDALONE for path in shipped(plugin)}
    assert kinds >= {".md", ".json", ".py", ".js"}
    assert any("evals" in path.parts for path in shipped("workbench"))
