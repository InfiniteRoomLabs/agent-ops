"""The marketplace file, the five plugin manifests, and the version they share."""

from __future__ import annotations

import json
import re
import tomllib
from typing import Any

import pytest
import semver
import yaml

from plugin_layout import PLUGIN_NAMES, PLUGINS, ROOT


def _json(relative: str) -> dict[str, Any]:
    return json.loads((ROOT / relative).read_text(encoding="utf-8"))


MARKETPLACE = _json(".claude-plugin/marketplace.json")
MANIFESTS = {name: _json(f"plugins/{name}/.claude-plugin/plugin.json") for name in PLUGIN_NAMES}


def test_marketplace_lists_the_five_plugins() -> None:
    sources = {entry["name"]: entry["source"] for entry in MARKETPLACE["plugins"]}
    assert sources == {name: f"./plugins/{name}" for name in PLUGIN_NAMES}
    assert {p.name for p in (ROOT / "plugins").iterdir() if p.is_dir()} == set(PLUGIN_NAMES)
    # `renames` maps one old name to one new one, so it cannot describe the split.
    assert "renames" not in MARKETPLACE


def test_only_the_manifests_carry_a_version() -> None:
    """`plugin.json` wins over the marketplace entry, so a second copy could only
    be wrong. A manifest at the root would turn the repository into a plugin."""
    assert [e["name"] for e in MARKETPLACE["plugins"] if "version" in e] == []
    assert not (ROOT / ".claude-plugin" / "plugin.json").exists()


@pytest.mark.parametrize("name", PLUGIN_NAMES)
def test_a_plugin_stands_on_its_own(name: str) -> None:
    """Were `agency` to depend on `repo-guards`, the guards would no longer be
    a choice each repository makes."""
    entry = next(e for e in MARKETPLACE["plugins"] if e["name"] == name)
    for source in (MANIFESTS[name], entry):
        assert source["name"] == name
        assert source["description"]
        assert not {"dependencies", "optionalDependencies", "userConfig"} & source.keys()


def test_versions_move_in_lockstep() -> None:
    versions = {name: manifest["version"] for name, manifest in MANIFESTS.items()}
    assert len(set(versions.values())) == 1, versions
    assert semver.Version.is_valid(versions["core"])


def test_version_guard_watches_every_manifest_and_nothing_else() -> None:
    config = yaml.safe_load((ROOT / ".version-guard.yaml").read_text(encoding="utf-8"))
    assert {m["path"] for m in config["manifests"]} == {
        f"plugins/{name}/.claude-plugin/plugin.json" for name in PLUGIN_NAMES
    }
    # Tags are `<plugin>--v<version>`; one plugin's tags stand for all five.
    assert config["tag_prefix"].removesuffix("--v") in PLUGINS


def test_the_python_project_has_no_release_version() -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert project["version"] == "0.0.0"


@pytest.mark.parametrize("doc", ["README.md", "plugins/irl/skills/project-onboard/SKILL.md"])
def test_documented_repository_settings(doc: str) -> None:
    """The block people copy turns on the core and the guards, not the agents."""
    blocks = re.findall(r"^```json\n(.*?)^```", (ROOT / doc).read_text(encoding="utf-8"), re.M | re.S)
    settings = [data for data in map(json.loads, blocks) if "enabledPlugins" in data]
    assert len(settings) == 1
    marketplace = MARKETPLACE["name"]
    assert settings[0]["enabledPlugins"] == {
        f"core@{marketplace}": True,
        f"repo-guards@{marketplace}": True,
    }
    assert list(settings[0]["extraKnownMarketplaces"]) == [marketplace]


# -- changelog -----------------------------------------------------------------


def has_changelog_heading(changelog: str, version: str) -> bool:
    """A release needs `## [<version>] - <date>`. A pre-release may still be
    under `## [Unreleased]`."""
    if re.search(rf"^## \[{re.escape(version)}\] - \d{{4}}-\d\d-\d\d$", changelog, re.MULTILINE):
        return True
    unreleased = re.search(r"^## \[Unreleased\]$", changelog, re.MULTILINE)
    return bool(unreleased and semver.Version.parse(version).prerelease)


def test_the_changelog_has_a_heading_for_this_version() -> None:
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    version = MANIFESTS["core"]["version"]
    assert has_changelog_heading(changelog, version), f"CHANGELOG.md has no heading for {version}"


@pytest.mark.parametrize(
    "changelog,version,expected",
    [
        ("## [Unreleased]\n", "2.0.0-rc.1", True),
        ("## [2.0.0-rc.1] - 2026-01-02\n", "2.0.0-rc.1", True),
        ("## [Unreleased]\n\n## [2.0.0] - 2026-01-02\n", "2.0.0", True),
        ("## [Unreleased]\n", "2.0.0", False),
        ("## [2.0.0-rc.1] - 2026-01-02\n", "2.0.0", False),
        ("## [2.0.0]\n", "2.0.0", False),
        ("## [2x0x0] - 2026-01-02\n", "2.0.0", False),
        ("## [1.9.0] - 2026-01-02\n", "2.0.0-rc.1", False),
    ],
)
def test_changelog_heading_rule(changelog: str, version: str, expected: bool) -> None:
    assert has_changelog_heading(changelog, version) is expected
