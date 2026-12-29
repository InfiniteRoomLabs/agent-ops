"""Where the five plugins are and what they hold, for tests that look at all of them."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLUGIN_NAMES = ("core", "repo-guards", "irl", "workbench", "agency")
PLUGINS = {name: ROOT / "plugins" / name for name in PLUGIN_NAMES}


def component_names(plugin: Path) -> set[str]:
    """What may follow `<plugin>:` -- its skills, commands, workflows and agents."""
    workflows = {path.stem for path in plugin.glob("workflows/*.js")}
    skills = {path.parent.name for path in plugin.glob("skills/*/SKILL.md")}
    commands = {path.stem for path in plugin.glob("commands/*.md")}
    agents = {
        ":".join(path.relative_to(plugin / "agents").with_suffix("").parts)
        for path in plugin.glob("agents/**/*.md")
    }
    return skills | commands | workflows | agents


def files(plugin: Path) -> list[Path]:
    """Every file a user gets with the plugin, without Python's caches."""
    return sorted(p for p in plugin.rglob("*") if p.is_file() and "__pycache__" not in p.parts)


def plugin_of(path: Path) -> Path | None:
    """The plugin folder `path` is in, or None for the rest of the repository."""
    return next((root for root in PLUGINS.values() if path.is_relative_to(root)), None)
