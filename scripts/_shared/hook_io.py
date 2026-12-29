"""Hook stdin/stdout helpers. Standard library only: hooks that import these
run on every git command, and importing pydantic or typer costs more than the
rest of the hook."""
from __future__ import annotations

import json
import sys


def read_stdin() -> str:
    """The hook payload as text. Claude Code writes UTF-8, but Python on
    Windows opens the pipe with the ANSI code page: a curly quote in a commit
    message then fails to parse, and a guard that fails lets the call through."""
    buffer = getattr(sys.stdin, "buffer", None)
    if buffer is None:
        return sys.stdin.read()
    return buffer.read().decode("utf-8", errors="replace")


def read_shell_call() -> tuple[str, str, bool]:
    """(command, cwd, is PowerShell) from a Bash or PowerShell hook payload;
    missing fields are empty. Raises ValueError when the payload is malformed."""
    payload = json.loads(read_stdin())
    if not isinstance(payload, dict):
        raise ValueError("hook payload is not a JSON object")
    tool_input = payload.get("tool_input", {})
    if not isinstance(tool_input, dict):
        raise ValueError("tool_input is not a JSON object")
    command, cwd = tool_input.get("command", ""), payload.get("cwd", "")
    if not isinstance(command, str) or not isinstance(cwd, str):
        raise ValueError("command and cwd must be strings")
    return command, cwd, payload.get("tool_name") == "PowerShell"


def print_context(event: str, messages: list[str]) -> None:
    """Show `messages` to Claude next to the tool result. Prints one JSON
    object, because Claude Code reads stdout as JSON only when it holds exactly
    one, and never shows Claude the stderr of a hook that exits 0."""
    if messages:
        output = {"hookEventName": event, "additionalContext": "\n".join(messages)}
        print(json.dumps({"hookSpecificOutput": output}))
