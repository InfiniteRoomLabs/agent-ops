"""Tests for scripts/dispatch_log.py: what is logged, what never is, and that the
hook entrypoint cannot fail a tool call."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

import dispatch_log as dl
from plugin_layout import PLUGINS

SCRIPT = PLUGINS["irl"] / "scripts" / "dispatch_log.py"
PRIVATE = "private text"


def payload(**tool_input: Any) -> dict[str, Any]:
    """A PreToolUse payload for the Agent tool, with private text everywhere the
    log must not copy it from."""
    return {
        "session_id": f"session-{PRIVATE}",
        "transcript_path": f"/home/{PRIVATE}/transcript.jsonl",
        "cwd": f"/home/{PRIVATE}/project",
        "hook_event_name": "PreToolUse",
        "tool_name": "Agent",
        "tool_input": {
            "prompt": f"prompt {PRIVATE}",
            "description": f"description {PRIVATE}",
            **tool_input,
        },
    }


def lines(data_dir: Path) -> list[dict[str, Any]]:
    log = data_dir / dl.LOG_NAME
    return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]


def hook(monkeypatch: pytest.MonkeyPatch, data_dir: Path, stdin: bytes) -> int:
    monkeypatch.setenv("CLAUDE_PLUGIN_DATA", str(data_dir))
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(stdin), encoding="utf-8"))
    return dl.main(["log"])


class TestLog:
    def test_one_line_holds_the_date_the_type_and_whether_model_was_set(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        data_dir = tmp_path / "not yet there"
        stdin = json.dumps(payload(subagent_type="Explore", model="haiku")).encode()
        assert hook(monkeypatch, data_dir, stdin) == 0
        [line] = lines(data_dir)
        assert set(line) == {"date", "agent_type", "model_set"}
        assert line["agent_type"] == "Explore"
        assert line["model_set"] is True
        assert len(line["date"]) == 10

    def test_nothing_private_reaches_the_file(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        stdin = json.dumps(payload(subagent_type="general-purpose", name=PRIVATE)).encode()
        assert hook(monkeypatch, tmp_path, stdin) == 0
        assert PRIVATE not in (tmp_path / dl.LOG_NAME).read_text(encoding="utf-8")
        assert list(tmp_path.iterdir()) == [tmp_path / dl.LOG_NAME]

    @pytest.mark.parametrize(
        "agent_type,logged",
        [
            ("agency:engineering:code-reviewer", "agency:engineering:code-reviewer"),
            (None, "(default)"),
            ("", "(default)"),
            (f"/home/{PRIVATE}/agent", "(other)"),
            (f"two\nlines {PRIVATE}", "(other)"),
            ("x" * 200, "(other)"),
            (["a list"], "(other)"),
            (f"please look at {PRIVATE}", "(other)"),
            ("two words", "(other)"),
        ],
    )
    def test_only_a_name_is_logged_as_the_type(self, agent_type: Any, logged: str) -> None:
        tool_input = {} if agent_type is None else {"subagent_type": agent_type}
        entry = dl.entry(payload(**tool_input), today="2030-01-02")
        assert entry == {"date": "2030-01-02", "agent_type": logged, "model_set": False}

    @pytest.mark.parametrize("model", [None, ""])
    def test_an_empty_model_is_not_set(self, model: Any) -> None:
        entry = dl.entry(payload(model=model), today="2030-01-02")
        assert entry is not None and entry["model_set"] is False

    @pytest.mark.parametrize(
        "other", [None, [], "text", {"tool_name": "Bash", "tool_input": {}}, {"tool_name": "Agent"}]
    )
    def test_another_payload_is_not_an_entry(self, other: Any) -> None:
        assert dl.entry(other, today="2030-01-02") is None

    def test_entries_are_appended(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        for agent_type in ("Explore", "Plan"):
            hook(monkeypatch, tmp_path, json.dumps(payload(subagent_type=agent_type)).encode())
        assert [line["agent_type"] for line in lines(tmp_path)] == ["Explore", "Plan"]


def test_lines_from_processes_running_at_once_all_arrive(tmp_path: Path) -> None:
    """Parallel dispatches start one hook process each."""
    count = 24
    env = {**os.environ, "CLAUDE_PLUGIN_DATA": str(tmp_path)}
    started = [
        subprocess.Popen([sys.executable, str(SCRIPT), "log"], stdin=subprocess.PIPE, env=env)
        for _ in range(count)
    ]
    # Every process is waiting on stdin, so they all write at about the same time.
    for number, process in enumerate(started):
        assert process.stdin is not None
        process.stdin.write(json.dumps(payload(subagent_type=f"agent-{number}")).encode())
        process.stdin.close()
    assert [process.wait(timeout=60) for process in started] == [0] * count
    sent = {f"agent-{number}" for number in range(count)}
    if sys.platform == "win32":
        # Append is not atomic here, so a line can be overwritten: `summary`
        # says so, and counts what is left of one as unreadable.
        kept = [str(e["agent_type"]) for e in dl.entries([tmp_path])[0]]
        assert kept and set(kept) <= sent and len(kept) == len(set(kept))
    else:
        assert sorted(line["agent_type"] for line in lines(tmp_path)) == sorted(sent)


class TestNeverFails:
    @pytest.mark.parametrize("stdin", [b"", b"not json", b"\xff\xfe", b"[1, 2]"])
    def test_bad_input_exits_0_and_logs_nothing(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, stdin: bytes,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        assert hook(monkeypatch, tmp_path, stdin) == 0
        assert not (tmp_path / dl.LOG_NAME).exists()
        assert capsys.readouterr() == ("", "")

    def test_a_data_directory_that_cannot_be_written_exits_0(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        in_the_way = tmp_path / "a-file"
        in_the_way.write_text("", encoding="utf-8")
        assert hook(monkeypatch, in_the_way, json.dumps(payload()).encode()) == 0

    def test_without_a_data_directory_nothing_is_written(self, tmp_path: Path) -> None:
        """Never fall back to the working directory, which may be a repository."""
        done = subprocess.run(
            [sys.executable, str(SCRIPT), "log"],
            input=json.dumps(payload()),
            capture_output=True,
            text=True,
            cwd=tmp_path,
            env={"SYSTEMROOT": "C:\\Windows"} if sys.platform == "win32" else {},
        )
        assert (done.returncode, done.stdout, done.stderr) == (0, "", "")
        assert list(tmp_path.iterdir()) == []


class TestSummary:
    def write(self, data_dir: Path, *entries: tuple[str, str, bool]) -> None:
        data_dir.mkdir(parents=True, exist_ok=True)
        text = "".join(
            json.dumps({"date": d, "agent_type": a, "model_set": m}) + "\n" for d, a, m in entries
        )
        (data_dir / dl.LOG_NAME).write_text(text + "half a li", encoding="utf-8")

    def test_counts_dispatches_without_a_model(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        self.write(
            tmp_path,
            ("2030-01-02", "Explore", True),
            ("2030-01-01", "general-purpose", False),
            ("2030-01-08", "general-purpose", True),
            ("2030-01-03", "general-purpose", False),
        )
        assert dl.main(["summary", "--data-dir", str(tmp_path)]) == 0
        out = capsys.readouterr().out
        assert "4 dispatches, 2030-01-01 to 2030-01-08" in out
        assert "2 without model (50%)" in out
        header, *rows = [row.split() for row in out.splitlines() if row.startswith("  ")]
        assert header == ["agent", "type", "total", "without", "model"]
        assert rows == [["general-purpose", "3", "2"], ["Explore", "1", "0"]]

    def test_counts_lines_that_are_not_entries_as_unreadable(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        self.write(tmp_path, ("2030-01-01", "Plan", False))
        other = [
            "5",
            "[]",
            '"text"',
            "{}",
            '{"date": "2030-01-01", "model_set": true}',
            '{"date": 1, "agent_type": "Plan", "model_set": true}',
        ]
        with (tmp_path / dl.LOG_NAME).open("a", encoding="utf-8") as log:
            log.write("\n" + "\n".join(other) + "\n")
        assert dl.main(["summary", "--data-dir", str(tmp_path)]) == 0
        out = capsys.readouterr().out
        assert "1 dispatches" in out
        # The six above and the half line `write` leaves.
        assert "7 unreadable lines skipped" in out

    def test_finds_the_log_of_an_installed_irl_plugin(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path))
        data = tmp_path / "plugins" / "data"
        self.write(data / "irl-infinite-room-labs", ("2030-01-01", "Plan", False))
        self.write(data / "irl-inline", ("2030-01-02", "Plan", True))
        self.write(data / "other-plugin", ("2030-01-03", "Plan", True))
        assert dl.main(["summary"]) == 0
        assert "2 dispatches" in capsys.readouterr().out

    def test_says_when_there_is_no_log(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        assert dl.main(["summary", "--data-dir", str(tmp_path)]) == 0
        assert "No dispatches logged" in capsys.readouterr().out
