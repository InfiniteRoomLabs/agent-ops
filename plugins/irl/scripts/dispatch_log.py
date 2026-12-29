# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
"""Count how often an agent is started without a model. Temporary.

An async PreToolUse hook on the Agent tool appends one JSON line per call to
`dispatch-log.jsonl` in the plugin's data directory: the date, the agent type and
whether `model` was set. Nothing else from the call is kept -- no prompt, no
description, no path, no session id.

It feeds one decision: after about a week of use, either add a hook that asks for
`model` on every Agent call (if calls without one are common) or add nothing.
Remove this script and its hook once that is decided. Calls that workflow agents
start without the Agent tool are not counted.

Subcommands:
  log       hook entrypoint: reads the payload on stdin, never fails the call
  summary   print the counts
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import Counter
from datetime import date
from pathlib import Path

LOG_NAME = "dispatch-log.jsonl"
# A name such as `agency:engineering:code-reviewer`. Anything else, a path or a
# sentence with a newline, is not written down.
AGENT_TYPE = re.compile(r"[\w:. -]{1,100}")


def entry(payload: object, *, today: str) -> dict[str, object] | None:
    """The line to log for a hook payload, or None if it is not an Agent call."""
    if not isinstance(payload, dict) or payload.get("tool_name") != "Agent":
        return None
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        return None
    agent_type = tool_input.get("subagent_type")
    if not agent_type:
        agent_type = "(default)"
    elif not isinstance(agent_type, str) or not AGENT_TYPE.fullmatch(agent_type):
        agent_type = "(other)"
    return {"date": today, "agent_type": agent_type, "model_set": bool(tool_input.get("model"))}


def log() -> None:
    """Append the line for the payload on stdin."""
    data_dir = os.environ.get("CLAUDE_PLUGIN_DATA")
    if not data_dir:
        return
    payload = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    line = entry(payload, today=date.today().isoformat())
    if line is None:
        return
    folder = Path(data_dir)
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / LOG_NAME).open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(line) + "\n")


def data_dirs() -> list[Path]:
    """The data directories of `irl`, however it was installed or loaded."""
    config = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    return sorted((config / "plugins" / "data").glob("irl-*"))


def entries(folders: list[Path]) -> list[dict[str, object]]:
    """Every readable line of the logs in `folders`."""
    found = []
    for log_file in (folder / LOG_NAME for folder in folders):
        if not log_file.is_file():
            continue
        for text in log_file.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                found.append(json.loads(text))
            except ValueError:
                continue
    return found


def summary(found: list[dict[str, object]]) -> str:
    """The counts, the agent types with the most dispatches first."""
    if not found:
        return "No dispatches logged."
    total = Counter(str(e["agent_type"]) for e in found)
    without = Counter(str(e["agent_type"]) for e in found if not e["model_set"])
    days = sorted(str(e["date"]) for e in found)
    share = round(100 * without.total() / len(found))
    width = max(map(len, total))
    return "\n".join(
        [
            f"{len(found)} dispatches, {days[0]} to {days[-1]}",
            f"{without.total()} without model ({share}%)",
            "",
            f"  {'agent type':<{width}}  total  without model",
            *(f"  {name:<{width}}  {count:>5}  {without[name]:>13}" for name, count in total.most_common()),
        ]
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("log", help="hook entrypoint")
    report = commands.add_parser("summary", help="print the counts")
    report.add_argument("--data-dir", type=Path, help="the plugin data directory to read")
    args = parser.parse_args(argv)

    if args.command == "log":
        # A counter must never get in the way of the call it counts.
        try:
            log()
        except Exception:
            pass
    else:
        print(summary(entries([args.data_dir] if args.data_dir else data_dirs())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
