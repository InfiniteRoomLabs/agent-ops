"""Checks on every plugin's hooks/hooks.json, and on the rule that every script
has a test."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from fnmatch import fnmatch
from pathlib import Path
from typing import Any

import pytest

import format_files
from plugin_layout import PLUGINS, ROOT

PLUGIN_ROOT = "${CLAUDE_PLUGIN_ROOT}"
GUARD_SCRIPTS = PLUGINS["repo-guards"] / "scripts"
GIT_GUARDS = ["changelog-guard.py", "version_guard.py", "commit_guard.py"]
HOOK_FILES = {
    name: root / "hooks" / "hooks.json"
    for name, root in PLUGINS.items()
    if (root / "hooks" / "hooks.json").exists()
}


def _handlers(*plugins: str) -> list[tuple[str, str | None, dict[str, Any]]]:
    """(event, matcher, handler) for every hook the named plugins register, or
    all plugins."""
    return [
        (event, group.get("matcher"), handler)
        for name in plugins or HOOK_FILES
        for event, groups in json.loads(HOOK_FILES[name].read_text(encoding="utf-8"))[
            "hooks"
        ].items()
        for group in groups
        for handler in group["hooks"]
    ]


def _named_files(handler: dict[str, Any]) -> list[str]:
    """The plugin files a handler names, relative to the plugin."""
    text = " ".join([handler["command"], *handler.get("args", [])])
    return re.findall(r"\$\{CLAUDE_PLUGIN_ROOT\}/([\w./-]+)", text)


def _script(handler: dict[str, Any]) -> str:
    """Name of the script an exec-form `uv run` handler starts, or ''."""
    args = handler.get("args", [])
    return args[1].rsplit("/", 1)[-1] if args[:1] == ["run"] and len(args) > 1 else ""


def _filters(event: str, script: str, *arguments: str) -> set[str | None]:
    """The `if` filters under which `event` runs `script <arguments>`."""
    return {
        h.get("if")
        for e, _, h in _handlers()
        if e == event and _script(h) == script and h["args"][2:] == list(arguments)
    }


# -- launching -----------------------------------------------------------------


def test_uv_hooks_use_exec_form() -> None:
    """Exec form needs no quoting, so a space in the install path is safe."""
    uv_hooks = [h for _, _, h in _handlers() if h["command"].split()[0] == "uv"]
    assert uv_hooks
    for handler in uv_hooks:
        assert handler["command"] == "uv", handler
        assert handler["args"][0] == "run", handler
        assert handler["args"][1].startswith(f"{PLUGIN_ROOT}/scripts/"), handler


def test_shell_form_commands_quote_the_plugin_root() -> None:
    """Unquoted, a path with a space splits in two; the failed launch can exit
    2, which blocks the tool call."""
    for _, _, handler in _handlers():
        if "args" not in handler:
            unquoted = re.sub(r'"[^"]*"', "", handler["command"])
            assert "CLAUDE_PLUGIN_ROOT" not in unquoted, handler["command"]


@pytest.mark.parametrize("plugin", HOOK_FILES)
def test_every_named_file_exists(plugin: str) -> None:
    for _, _, handler in _handlers(plugin):
        paths = _named_files(handler)
        assert paths, f"no plugin file in {handler}"
        for path in paths:
            assert (PLUGINS[plugin] / path).is_file(), path


def test_each_hook_is_in_its_own_plugin() -> None:
    """The release guards are a choice each repository makes, so they never run
    from `core`, which is on everywhere."""
    assert {
        plugin: {Path(f).name for _, _, h in _handlers(plugin) for f in _named_files(h)}
        for plugin in HOOK_FILES
    } == {
        "core": {"orchestration-cost-policy.md"},
        "repo-guards": {*GIT_GUARDS, "format_files.py", "teammate-gate.py"},
        "irl": {"irl_beads.py", "dispatch_log.py"},
    }


def test_the_dispatch_log_records_every_agent_call_and_never_blocks() -> None:
    """It counts all dispatches, so it has no `if`. Async, so it cannot hold up
    or refuse the call."""
    [(event, matcher, handler)] = [
        h for h in _handlers() if _script(h[2]) == "dispatch_log.py"
    ]
    assert (event, matcher) == ("PreToolUse", "Agent")
    assert handler["args"][2:] == ["log"]
    assert handler["async"] is True
    assert "if" not in handler and "onFailure" not in handler


# -- filters: which calls start a hook --------------------------------------------


@pytest.mark.parametrize(
    "event,script,arguments",
    [
        ("PreToolUse", "changelog-guard.py", ["hook"]),
        ("PreToolUse", "version_guard.py", ["hook"]),
        ("PreToolUse", "commit_guard.py", ["pre"]),
        ("PostToolUse", "commit_guard.py", ["post"]),
    ],
)
def test_git_guards_cover_both_shells(event: str, script: str, arguments: list[str]) -> None:
    """The leading `*` also covers `sudo git`, `/usr/bin/git` and `env git`,
    which the scripts recognize."""
    assert _filters(event, script, *arguments) == {"Bash(*git *)", "PowerShell(*git *)"}


def test_bd_guard_covers_both_shells_and_fails_closed() -> None:
    assert _filters("PreToolUse", "irl_beads.py", "guard") == {
        f"{shell}(*{program} *)" for shell in ("Bash", "PowerShell") for program in ("bd", "bd.exe")
    }
    for event, _, handler in _handlers():
        if event == "PreToolUse" and _script(handler) == "irl_beads.py":
            assert handler["onFailure"] == "block", handler


def test_only_the_bd_guard_fails_closed() -> None:
    """A broken install must not stop every commit in a user's repositories."""
    closed = {_script(h) for _, _, h in _handlers() if h.get("onFailure") == "block"}
    assert closed == {"irl_beads.py"}


def test_no_tool_hook_starts_unfiltered() -> None:
    """An `if` filter is what keeps an unrelated call from starting a process.
    Its tool must be one the group's matcher lets through."""
    for event, matcher, handler in _handlers():
        # The dispatch log wants every call of its tool; its own test covers it.
        if event in ("PreToolUse", "PostToolUse") and _script(handler) != "dispatch_log.py":
            rule = re.fullmatch(r"(\w+)\(.+\)", handler.get("if", ""))
            assert rule, handler
            assert matcher is not None and rule[1] in matcher.split("|"), handler


@pytest.mark.parametrize("tool", ["Edit", "Write"])
@pytest.mark.parametrize(
    "action,pattern", [(r.action, p) for r in format_files.RULES for p in r.patterns]
)
def test_every_format_rule_has_a_handler(action: str, pattern: str, tool: str) -> None:
    """A rule without a matching `if` handler never runs, with no warning."""
    event, argument = {
        "block": ("PreToolUse", "pre"),
        "format": ("PostToolUse", "post"),
    }[action]
    globs = [
        rule[len(tool) + 1 : -1].removeprefix("//**/")
        for rule in _filters(event, "format_files.py", argument)
        if rule and rule.startswith(f"{tool}(//**/")
    ]
    assert any(fnmatch(pattern, glob) for glob in globs), f"{tool} {pattern}: only {globs}"


def test_cost_policy_is_not_repeated_on_resume() -> None:
    """A resumed session already has the text in its history."""
    matchers = [m for _, m, h in _handlers() if "orchestration-cost-policy.md" in h["command"]]
    assert matchers == ["startup|clear|compact"]


def test_cost_policy_stays_short() -> None:
    """Every new session carries this text."""
    text = (PLUGINS["core"] / "hooks" / "orchestration-cost-policy.md").read_text(encoding="utf-8")
    assert len(text) < 750


# -- start-up cost -----------------------------------------------------------------


@pytest.mark.parametrize("script", GIT_GUARDS)
def test_git_guards_start_with_the_standard_library_only(script: str) -> None:
    """These run on every git command; each of these imports is slower than
    the guard itself."""
    code = (
        "import runpy, sys\n"
        f"sys.path.insert(0, {str(GUARD_SCRIPTS)!r})\n"
        f"runpy.run_path({str(GUARD_SCRIPTS / script)!r}, run_name='guard')\n"
        "slow = {'pydantic', 'typer', 'click', 'yaml', 'semver', 'dataclasses'}\n"
        "print(sorted(slow & set(sys.modules)))\n"
    )
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert result.stdout.strip() == "[]", result.stdout + result.stderr


# -- testing standard S1 -------------------------------------------------------------

# Script names that need no test file, each with a reason.
UNTESTED_ON_PURPOSE: dict[str, str] = {}
SCRIPTS = sorted(
    p.name
    for folder in ("plugins/*/scripts", "plugins/*/skills/*", "tools")
    for p in ROOT.glob(f"{folder}/*.py")
)


def test_scripts_are_found() -> None:
    assert {"changelog-guard.py", "irl_beads.py", "render_mermaid.py", "set_version.py"} <= {*SCRIPTS}


@pytest.mark.parametrize("script", SCRIPTS)
def test_every_script_has_a_test_file(script: str) -> None:
    """Standard S1 in TESTING.md: foo-bar.py -> tests/test_foo_bar.py."""
    if script in UNTESTED_ON_PURPOSE:
        pytest.skip(UNTESTED_ON_PURPOSE[script])
    expected = ROOT / "tests" / f"test_{Path(script).stem.replace('-', '_')}.py"
    assert expected.is_file(), f"{script} needs tests/{expected.name}"
