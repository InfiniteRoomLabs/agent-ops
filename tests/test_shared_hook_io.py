"""Tests for _shared.hook_io: the standard-library hook stdin/stdout helpers."""
from __future__ import annotations

import io
import json

import pytest

from _shared.hook_io import print_context, read_shell_call


def _stdin(monkeypatch: pytest.MonkeyPatch, data: bytes, encoding: str = "utf-8") -> None:
    monkeypatch.setattr("sys.stdin", io.TextIOWrapper(io.BytesIO(data), encoding=encoding))


@pytest.mark.parametrize("tool,powershell", [("PowerShell", True), ("Bash", False)])
def test_reads_command_cwd_and_shell(
    monkeypatch: pytest.MonkeyPatch, tool: str, powershell: bool
) -> None:
    payload = {"tool_name": tool, "tool_input": {"command": "git log"}, "cwd": "/repo"}
    _stdin(monkeypatch, json.dumps(payload).encode())
    assert read_shell_call() == ("git log", "/repo", powershell)


def test_missing_fields_default_to_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    _stdin(monkeypatch, b"{}")
    assert read_shell_call() == ("", "", False)


def test_payload_is_utf8_whatever_the_console_code_page(monkeypatch: pytest.MonkeyPatch) -> None:
    """Python on Windows opens the pipe with the ANSI code page, which has no
    character for one byte of U+201D."""
    command = "git commit -m '" + chr(0x201C) + "x" + chr(0x201D) + "'"
    data = json.dumps({"tool_input": {"command": command}}, ensure_ascii=False).encode("utf-8")
    _stdin(monkeypatch, data, encoding="cp1252")
    assert read_shell_call() == (command, "", False)


def test_accepts_a_text_only_stdin(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.stdin", io.StringIO('{"tool_input": {"command": "ls"}}'))
    assert read_shell_call() == ("ls", "", False)


@pytest.mark.parametrize(
    "data",
    [
        b"",
        b"not json",
        b"[1]",
        b'{"tool_input": "ls"}',
        b'{"tool_input": {"command": 1}}',
        b'{"tool_input": {"command": "ls"}, "cwd": 1}',
    ],
)
def test_malformed_payload_raises_value_error(monkeypatch: pytest.MonkeyPatch, data: bytes) -> None:
    _stdin(monkeypatch, data)
    with pytest.raises(ValueError):
        read_shell_call()


def test_print_context_is_one_json_object(capsys: pytest.CaptureFixture[str]) -> None:
    print_context("PostToolUse", ["one", "two " + chr(0x201D)])
    out = capsys.readouterr().out
    assert out.isascii()
    assert json.loads(out) == {
        "hookSpecificOutput": {
            "hookEventName": "PostToolUse",
            "additionalContext": "one\ntwo " + chr(0x201D),
        }
    }


def test_print_context_without_messages_prints_nothing(capsys: pytest.CaptureFixture[str]) -> None:
    print_context("PostToolUse", [])
    assert capsys.readouterr().out == ""
