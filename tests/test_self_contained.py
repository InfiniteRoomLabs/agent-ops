"""Each plugin works when only its own folder is copied: Claude Code installs
`plugins/<name>/` and nothing around it."""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from plugin_layout import PLUGIN_NAMES, PLUGINS, ROOT, files, plugin_of

# `${CLAUDE_PLUGIN_ROOT}/x`, `skills/x/SKILL.md` or `TESTING.md`, but not the tail
# of a longer path or of a URL. Group 1 is the variable, group 2 the path.
PATH = re.compile(
    r"(?:(\$\{?CLAUDE_PLUGIN_ROOT\}?/)|(?<![\w./{}<>-])(?:\./)?)((?:[\w.-]+/)*[\w.-]*\w)"
)
# Files here that a plugin may name, because it means those of the repository it
# is used in.
ANY_REPOSITORY = {
    ".claude/.gitignore",
    ".claude/settings.json",
    ".gitignore",
    ".version-guard.yaml",
    "AGENTS.md",
    "CHANGELOG.md",
    "CLAUDE.md",
    "CONTRIBUTING.md",
    "LICENSE",
    "README.md",
    "pyproject.toml",
    "uv.lock",
}
NOT_SHIPPED = {
    path
    for path in subprocess.run(
        ["git", "ls-files"], capture_output=True, text=True, check=True, cwd=ROOT
    ).stdout.splitlines()
    if "/" not in path or path.startswith((".claude/", "docs/", "tests/", "tools/"))
} - ANY_REPOSITORY
SCRIPTS = [
    pytest.param(name, path.relative_to(root), id=f"{name}/{path.name}")
    for name, root in PLUGINS.items()
    for path in files(root)
    if path.suffix == ".py" and "_shared" not in path.parts
]


def outside_paths(source: Path, text: str) -> list[str]:
    """The paths in `text`, found in the plugin file `source`, that leave the
    plugin or only exist elsewhere in this repository: in another plugin, or in
    the parts that are not shipped at all. `docs/phases/` is where the goal loop
    keeps files in the user's repository, so it is never one of them."""
    plugin = plugin_of(source)
    assert plugin is not None
    others = [root for root in PLUGINS.values() if root != plugin]

    def is_outside(variable: str, path: str) -> bool:
        if variable:
            return not (plugin / path).resolve().is_relative_to(plugin)
        if path.startswith("../"):
            target = (source.parent / path).resolve()
            if not target.is_relative_to(plugin):
                return True
            # Counted from another folder than this one, it may still mean a file
            # of another plugin: look at what follows the `../`.
            rest = re.sub(r"^(\.\./)+", "", path)
            return not target.exists() and any(
                (root / rest).exists() for root in (ROOT / "plugins", *others)
            )
        if "/" not in path:
            return path in NOT_SHIPPED
        if path.startswith("docs/phases/"):
            return False
        return not (plugin / path).exists() and (
            path.startswith("plugins/")
            or path in NOT_SHIPPED
            or any((other / path).exists() for other in others)
        )

    return [variable + path for variable, path in PATH.findall(text) if is_outside(variable, path)]


@pytest.mark.parametrize("name", PLUGIN_NAMES)
def test_no_file_names_a_path_outside_its_plugin(name: str) -> None:
    found = {
        path.relative_to(ROOT).as_posix(): outside
        for path in files(PLUGINS[name])
        if (outside := outside_paths(path, path.read_text(encoding="utf-8")))
    }
    assert found == {}


SKILL = PLUGINS["core"] / "skills" / "orchestration-cost-policy" / "SKILL.md"


@pytest.mark.parametrize(
    "path",
    [
        "scripts/version_guard.py",
        "skills/persona-forge/SKILL.md",
        "plugins/irl",
        "tools/set_version.py",
        "tests/test_manifests.py",
        ".claude/rules/agents.md",
        "TESTING.md",
        # Leaves the plugin, from this file's folder.
        "../../../irl/scripts/irl_beads.py",
        "../../../no-such-plugin/x.py",
        # Stays inside when read from this folder, but means the other plugin.
        "../../irl/scripts/irl_beads.py",
        "../irl/scripts/irl_beads.py",
        "${CLAUDE_PLUGIN_ROOT}/../irl/scripts/irl_beads.py",
    ],
)
def test_a_path_outside_the_plugin_is_caught(path: str) -> None:
    assert outside_paths(SKILL, f"Run `{path}`, or see [it]({path}).") == [path, path]


@pytest.mark.parametrize(
    "path",
    [
        "hooks/hooks.json",
        "${CLAUDE_PLUGIN_ROOT}/hooks/hooks.json",
        "../../hooks/hooks.json",
        # In the repository the plugin is used in.
        "src/app.py",
        "../utils/request",
        "README.md",
        ".claude/settings.json",
        # Somewhere else altogether.
        "<your-repo>/scripts/version_guard.py",
        "https://example.com/scripts/version_guard.py",
        "~/.claude/rules/agents.md",
        "docs/TESTING.md",
    ],
)
def test_other_paths_are_left_alone(path: str) -> None:
    assert outside_paths(SKILL, f"Run `{path}`, or see [it]({path}).") == []


def test_phase_folders_are_the_users_even_when_this_repository_has_them(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The goal loop may be set up here too; its skill still means the target's."""
    committed = {"docs/phases/_templates/qa.md", "docs/guide.md"}
    monkeypatch.setattr(sys.modules[__name__], "NOT_SHIPPED", committed)
    text = "docs/phases/_templates/qa.md and docs/guide.md"
    assert outside_paths(SKILL, text) == ["docs/guide.md"]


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
