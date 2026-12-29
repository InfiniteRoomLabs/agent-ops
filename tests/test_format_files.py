"""Tests for scripts/format_files.py."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

import format_files
from format_files import Rule

runner = CliRunner()


def _payload(path: Path, tool: str = "Edit") -> bytes:
    """Hook stdin as Claude Code sends it: raw UTF-8, here with a character
    the Windows ANSI code page cannot decode."""
    data = {
        "tool_name": tool,
        "tool_input": {"file_path": str(path), "content": chr(0x201D)},
    }
    return json.dumps(data, ensure_ascii=False).encode("utf-8")


def _context(stdout: str) -> str:
    output = json.loads(stdout)["hookSpecificOutput"]
    assert output["hookEventName"] == "PostToolUse"
    return output["additionalContext"]


def _formatter(code: str) -> list[str]:
    """A format command that runs `code` with the file as sys.argv[1]."""
    return [sys.executable, "-c", code, "{file}"]


# -- matching ----------------------------------------------------------------


@pytest.mark.parametrize(
    "path,pattern,expected",
    [
        ("/repo/sub/uv.lock", "uv.lock", True),
        ("/repo/uv.lock.md", "uv.lock", False),
        ("/repo/modules/main.tf", "*.tf", True),
        ("/repo/main.tfvars", "*.tf", False),
        ("/repo/gen/a.py", "*/gen/*", True),  # a pattern with '/' sees the whole path
        ("/repo/src/a.py", "*/gen/*", False),
    ],
)
def test_matches(path: str, pattern: str, expected: bool) -> None:
    assert format_files.matches(path, pattern) is expected


def test_find_rules_filters_by_action() -> None:
    assert format_files.find_rules("/repo/uv.lock", "block")
    assert format_files.find_rules("/repo/uv.lock", "format") == []


# -- pre: block edits to generated files --------------------------------------


@pytest.mark.parametrize("tool", ["Edit", "Write"])
@pytest.mark.parametrize(
    "name", [p for r in format_files.RULES if r.action == "block" for p in r.patterns]
)
def test_pre_blocks_lock_files(tmp_path: Path, name: str, tool: str) -> None:
    result = runner.invoke(format_files.app, ["pre"], input=_payload(tmp_path / name, tool))
    assert result.exit_code == 2
    assert result.stderr.startswith("BLOCKED: Do not edit lock files directly")
    assert result.stdout == ""


def test_pre_blocks_when_the_console_code_page_cannot_decode_the_content(tmp_path: Path) -> None:
    """Run as a real process, because only then does stdin use the code page."""
    script = Path(format_files.__file__)
    result = subprocess.run(
        ["uv", "run", str(script), "pre"],
        input=_payload(tmp_path / "uv.lock", "Write"),
        capture_output=True,
        cwd=tmp_path,
    )
    assert result.returncode == 2, result.stderr


@pytest.mark.parametrize("name", ["main.py", "flake.lock", "main.tf", "lock.md"])
def test_pre_allows_other_files(tmp_path: Path, name: str) -> None:
    result = runner.invoke(format_files.app, ["pre"], input=_payload(tmp_path / name))
    assert (result.exit_code, result.output) == (0, "")


@pytest.mark.parametrize("command", ["pre", "post"])
@pytest.mark.parametrize("data", [b"not json", b"{}", b'{"tool_input": {}}'])
def test_malformed_payload_never_blocks(command: str, data: bytes) -> None:
    result = runner.invoke(format_files.app, [command], input=data)
    assert (result.exit_code, result.output) == (0, "")


# -- post: run formatters ------------------------------------------------------


def test_post_formats_and_tells_claude(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    target = tmp_path / "main.tf"
    target.write_text("a=1\n")
    rewrite = "import sys, pathlib; pathlib.Path(sys.argv[1]).write_text('a = 1\\n')"
    monkeypatch.setattr(
        format_files, "RULES", [Rule(["*.tf"], "format", command=_formatter(rewrite))]
    )
    result = runner.invoke(format_files.app, ["post"], input=_payload(target))
    assert (result.exit_code, result.stderr) == (0, "")
    assert target.read_text() == "a = 1\n"
    assert _context(result.stdout).endswith("formatted main.tf")


def test_post_reports_several_formatters_in_one_json_object(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Claude Code ignores stdout that holds two JSON objects."""
    target = tmp_path / "main.tf"
    target.write_text("a=1\n")
    monkeypatch.setattr(
        format_files,
        "RULES",
        [
            Rule(["*.tf"], "format", command=_formatter("pass")),
            Rule(["main.*"], "format", command=_formatter("raise SystemExit('bad syntax')")),
        ],
    )
    result = runner.invoke(format_files.app, ["post"], input=_payload(target))
    assert (result.exit_code, result.stderr) == (0, "")
    first, second = _context(result.stdout).splitlines()
    assert first.endswith("formatted main.tf")
    assert second.endswith("failed on main.tf: bad syntax")


def test_post_is_silent_when_there_is_nothing_to_do(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "main.tf").write_text("a=1\n")
    (tmp_path / "main.py").write_text("a=1\n")
    monkeypatch.setattr(
        format_files, "RULES", [Rule(["*.tf"], "format", command=["no-such-binary", "{file}"])]
    )
    for name in ("main.tf", "main.py", "deleted.tf"):  # no binary, no rule, no file
        result = runner.invoke(format_files.app, ["post"], input=_payload(tmp_path / name))
        assert (result.exit_code, result.output) == (0, ""), name


def test_rules_lists_the_table() -> None:
    result = runner.invoke(format_files.app, ["rules"])
    assert result.exit_code == 0
    assert "[F] *.tf  ->  terraform fmt {file}" in result.output
    assert "[B] pnpm-lock.yaml" in result.output
