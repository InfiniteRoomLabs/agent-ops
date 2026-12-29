"""Pydantic models for Claude Code Bash hook payloads.

auto-tag subclasses these for its PostToolUse ``tool_response``. The guards
that run on every git command use ``_shared.hook_io`` instead, which does not
import pydantic.
"""
from __future__ import annotations

from pydantic import BaseModel


class BashToolInput(BaseModel):
    command: str = ""


class BashHookPayload(BaseModel):
    """PreToolUse/PostToolUse payload for a Bash command."""

    tool_name: str = ""
    tool_input: BashToolInput = BashToolInput()
    cwd: str = ""
