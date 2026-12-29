"""Each plugin works when only its own folder is copied: Claude Code installs
`plugins/<name>/` and nothing around it."""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from plugin_layout import PLUGIN_NAMES, PLUGINS, ROOT, files

# `skills/x/SKILL.md`, not the tail of a longer path or of a URL.
PATH = re.compile(r"(?<![\w./{}<>-])(?:\./)?((?:[\w.-]+/)+[\w.-]*\w)")
SCRIPTS = [
    pytest.param(name, path.relative_to(root), id=f"{name}/{path.name}")
    for name, root in PLUGINS.items()
    for path in files(root)
    if path.suffix == ".py" and "_shared" not in path.parts
]


def outside_paths(plugin: Path, text: str) -> list[str]:
    """The paths in `text` that only exist elsewhere in this repository: in
    another plugin, or in the parts that are not shipped at all."""
    others = [root for root in PLUGINS.values() if root != plugin]
    return [
        path
        for path in PATH.findall(text)
        if not (plugin / path).exists()
        and (
            path.startswith("plugins/")
            or any((other / path).exists() for other in others)
            or (path.startswith(("docs/", "tests/", "tools/")) and (ROOT / path).is_file())
        )
    ]


@pytest.mark.parametrize("name", PLUGIN_NAMES)
def test_no_file_names_a_path_outside_its_plugin(name: str) -> None:
    root = PLUGINS[name]
    found = {
        path.relative_to(root).as_posix(): outside
        for path in files(root)
        if (outside := outside_paths(root, path.read_text(encoding="utf-8")))
    }
    assert found == {}


def test_a_path_outside_the_plugin_is_caught() -> None:
    core = PLUGINS["core"]
    text = (
        "Run `scripts/version_guard.py`, see [forge](./skills/persona-forge/SKILL.md), "
        "tools/set_version.py and plugins/irl. Not outside: hooks/hooks.json, src/app.py, "
        "<your-repo>/scripts/version_guard.py, https://example.com/scripts/version_guard.py."
    )
    assert outside_paths(core, text) == [
        "scripts/version_guard.py",
        "skills/persona-forge/SKILL.md",
        "tools/set_version.py",
        "plugins/irl",
    ]


@pytest.mark.parametrize("name,script", SCRIPTS)
def test_script_starts_from_a_copy_of_its_plugin(name: str, script: Path, tmp_path: Path) -> None:
    """The copy's path has a space in it, as a home folder may."""
    copy = tmp_path / "installed plugins" / name
    shutil.copytree(PLUGINS[name], copy, ignore=shutil.ignore_patterns("__pycache__"))
    result = subprocess.run(
        [sys.executable, str(copy / script), "--help"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=tmp_path,
    )
    assert result.returncode == 0, result.stderr


def test_core_contains_no_python() -> None:
    """`core` is on everywhere, so it must not need uv or start an interpreter."""
    assert [p.name for p in files(PLUGINS["core"]) if p.suffix == ".py"] == []
    hooks = (PLUGINS["core"] / "hooks" / "hooks.json").read_text(encoding="utf-8")
    assert not re.search(r"\b(?:uv|uvx|python3?)\b", hooks)
