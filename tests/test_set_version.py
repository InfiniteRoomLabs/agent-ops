"""Tests for tools/set_version.py."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import set_version
from plugin_layout import PLUGIN_NAMES, PLUGINS


@pytest.fixture()
def repo(tmp_path: Path) -> Path:
    """A marketplace of two plugins at 1.0.0; a third folder is not listed."""
    entries = [{"name": name, "source": f"./plugins/{name}"} for name in ("one", "two")]
    marketplace = tmp_path / ".claude-plugin" / "marketplace.json"
    marketplace.parent.mkdir()
    marketplace.write_text(json.dumps({"plugins": entries}), encoding="utf-8")
    for name in ("one", "two", "unlisted"):
        manifest = _manifest(tmp_path, name)
        manifest.parent.mkdir(parents=True)
        data = {"name": name, "version": "1.0.0", "description": f"caf{chr(0xE9)}"}
        manifest.write_text(json.dumps(data), encoding="utf-8")
    return tmp_path


def _manifest(root: Path, name: str) -> Path:
    return root / "plugins" / name / ".claude-plugin" / "plugin.json"


def _version(root: Path, name: str) -> str:
    return json.loads(_manifest(root, name).read_text(encoding="utf-8"))["version"]


@pytest.mark.parametrize("version", ["2.0.0", "2.0.0-rc.1"])
def test_writes_the_version_into_every_listed_manifest(repo: Path, version: str) -> None:
    assert set_version.main([version], root=repo) == 0
    assert [_version(repo, n) for n in ("one", "two", "unlisted")] == [version, version, "1.0.0"]


def test_changes_nothing_but_the_version(repo: Path) -> None:
    set_version.main(["2.0.0"], root=repo)
    expected = f'{{\n  "name": "one",\n  "version": "2.0.0",\n  "description": "caf{chr(0xE9)}"\n}}\n'
    assert _manifest(repo, "one").read_bytes() == expected.encode()


@pytest.mark.parametrize("version", ["2.0", "v2.0.0", "2.0.0-", "02.0.0", "latest", ""])
def test_rejects_what_is_not_semver(repo: Path, version: str) -> None:
    with pytest.raises(SystemExit) as error:
        set_version.main([version], root=repo)
    assert error.value.code == 2
    assert _version(repo, "one") == "1.0.0"


def test_a_missing_manifest_leaves_the_others_alone(repo: Path) -> None:
    """Half-written versions would disagree, which version_guard then blocks."""
    _manifest(repo, "two").unlink()
    with pytest.raises(FileNotFoundError):
        set_version.main(["2.0.0"], root=repo)
    assert _version(repo, "one") == "1.0.0"


def test_finds_the_five_manifests_of_this_repository() -> None:
    assert sorted(set_version.manifests()) == sorted(
        PLUGINS[name] / ".claude-plugin" / "plugin.json" for name in PLUGIN_NAMES
    )
