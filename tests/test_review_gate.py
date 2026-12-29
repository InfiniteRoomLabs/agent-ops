"""The review-gate workflow of `workbench`: it parses, its `meta` is a literal,
it agrees with the work-order templates of `new-goal-loop`, and a lane that does
not report never passes.

The script is run in Node with stand-ins for `agent` and `parallel`, so no model
is called.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

from plugin_layout import PLUGINS

SCRIPT = PLUGINS["workbench"] / "workflows" / "review-gate.js"
TEMPLATES = PLUGINS["workbench"] / "skills" / "new-goal-loop" / "templates"
LANES = ["code-review", "simplify", "security", "qa"]
ARGS = {
    "repo": "/work/repo",
    "phase": "2",
    "base": "aaa1111",
    "head": "bbb2222",
    "model": "opus",
    "workOrders": {lane: f"docs/phases/_templates/{lane}.md" for lane in LANES},
}
PASSING = {"code-review": "APPROVE", "simplify": "OPTIONAL", "security": "PASS", "qa": "PASS"}

# Runs the body as the workflow runtime does: an async function with the hooks in
# scope. `replies` maps a lane to what its agent returns; a missing lane is null.
HARNESS = """
const fs = require('fs')
const { script, args, replies } = JSON.parse(fs.readFileSync(0, 'utf8'))
const body = script.replace(/^export const meta/m, 'const meta')
const AsyncFunction = Object.getPrototypeOf(async () => {}).constructor
const run = new AsyncFunction('args', 'agent', 'parallel', 'phase', 'log', body)
const calls = []
let running = 0
const agent = async (prompt, opts) => {
  calls.push({ prompt, opts, alongside: running })
  running++
  await new Promise(resolve => setImmediate(resolve))
  running--
  return replies[opts.label] ?? null
}
const parallel = thunks => Promise.all(thunks.map(t => t().catch(() => null)))
run(args, agent, parallel, () => {}, () => {}).then(
  result => console.log(JSON.stringify({ result, calls })),
  error => console.log(JSON.stringify({ error: String(error.message), calls })),
)
"""


def reply(lane: str, verdict: str, blocking: list[str] | None = None) -> dict[str, Any]:
    return {
        "verdict": verdict,
        "blocking": blocking or [],
        "report": f"docs/phases/2/reports/{lane}.md",
    }


def replies(changed: dict[str, Any] | None = None) -> dict[str, Any]:
    """Every lane passing, except those given (`{"code-review": None}` drops one)."""
    all_passing = {lane: reply(lane, verdict) for lane, verdict in PASSING.items()}
    return {**all_passing, **(changed or {})}


def node() -> str:
    found = shutil.which("node")
    if not found:
        if os.environ.get("CI"):
            pytest.fail("CI needs Node to check the workflow script")
        pytest.skip("Node is not installed")
    return found


def run(args: Any = ARGS, answers: dict[str, Any] | None = None) -> dict[str, Any]:
    payload = {
        "script": SCRIPT.read_text(encoding="utf-8"),
        "args": args,
        "replies": replies() if answers is None else answers,
    }
    done = subprocess.run(
        [node(), "-e", HARNESS],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


# -- the file ---------------------------------------------------------------------


def meta_block() -> str:
    source = SCRIPT.read_text(encoding="utf-8")
    assert source.startswith("export const meta = {\n"), "meta must be the first statement"
    return source[len("export const meta = ") : source.index("\n}\n") + 2]


def test_meta_is_a_literal() -> None:
    """A variable, call or spread in `meta` drops the command from the `/` list."""
    bare = re.sub(r"'(?:[^'\\\n]|\\.)*'", "0", meta_block())
    bare = re.sub(r"\b[A-Za-z_]\w*\s*:", "", bare)
    assert re.fullmatch(r"(?:[\s{}\[\],0-9]|true|false)*", bare), bare


def test_the_command_is_named_after_the_file() -> None:
    assert re.search(r"^  name: 'review-gate',$", meta_block(), re.M)
    assert re.search(r"^  description: '", meta_block(), re.M)


def test_the_script_uses_nothing_the_runtime_refuses() -> None:
    source = SCRIPT.read_text(encoding="utf-8")
    for refused in ("Date.now", "Math.random", "new Date", "import(", "require("):
        assert refused not in source


# -- agreement with the work-order templates ---------------------------------------


def test_the_lanes_are_the_review_work_orders() -> None:
    work_orders = {
        path.stem
        for path in TEMPLATES.glob("*.md")
        if path.read_text(encoding="utf-8").startswith("# Work order:")
    }
    assert set(LANES) == work_orders - {"implementer"}
    assert [call["opts"]["label"] for call in run()["calls"]] == LANES


@pytest.mark.parametrize("lane", LANES)
def test_verdicts_and_report_file_match_the_template(lane: str) -> None:
    deliver = (TEMPLATES / f"{lane}.md").read_text(encoding="utf-8").split("\n## Deliver\n")[1]
    words = set(re.findall(r"\*\*([A-Z][A-Z -]+)\*\*", deliver)) - {"BLOCKING", "ADVISORY"}
    call = next(c for c in run()["calls"] if c["opts"]["label"] == lane)
    assert set(call["opts"]["schema"]["properties"]["verdict"]["enum"]) == words
    assert f"docs/phases/<n>/reports/{lane}.md" in deliver
    assert f"docs/phases/2/reports/{lane}.md" in call["prompt"]


# -- dispatch ----------------------------------------------------------------------


def test_three_lanes_run_together_and_qa_alone_after_them() -> None:
    """Two runs of the gate command collide, so QA waits for the others."""
    assert [call["alongside"] for call in run()["calls"]] == [0, 1, 2, 0]


def test_each_lane_gets_its_work_order_the_commits_and_the_model() -> None:
    for call in run()["calls"]:
        lane = call["opts"]["label"]
        for part in ("/work/repo", "aaa1111...bbb2222", f"docs/phases/_templates/{lane}.md"):
            assert part in call["prompt"], lane
        assert call["opts"]["model"] == "opus"
        assert call["opts"]["agentType"] == "general-purpose"


def test_args_may_arrive_as_json_text() -> None:
    assert run(json.dumps(ARGS))["result"]["verdict"] == "PASS"


def test_phase_0_may_be_a_number() -> None:
    """The first phase of every goal loop is Phase 0."""
    answers = {lane: {**r, "report": f"docs/phases/0/reports/{lane}.md"} for lane, r in replies().items()}
    assert run({**ARGS, "phase": 0}, answers)["result"]["verdict"] == "PASS"


@pytest.mark.parametrize(
    "args",
    [
        None,
        {**ARGS, "model": ""},
        {key: value for key, value in ARGS.items() if key != "head"},
        {**ARGS, "workOrders": {"qa": "qa.md"}},
        {**ARGS, "phase": "../2"},
        {**ARGS, "phase": "."},
        {**ARGS, "phase": ".."},
    ],
    ids=["no-args", "empty-model", "no-head", "missing-work-orders", "phase-is-a-path", "dot", "dot-dot"],
)
def test_bad_args_stop_before_any_agent(args: Any) -> None:
    out = run(args)
    assert "review-gate needs" in out["error"]
    assert out["calls"] == []


# -- the combined verdict ----------------------------------------------------------


def test_every_lane_passing_passes() -> None:
    result = run()["result"]
    assert result["verdict"] == "PASS"
    assert result["notPassed"] == []
    assert [(lane["lane"], lane["verdict"]) for lane in result["lanes"]] == list(PASSING.items())


@pytest.mark.parametrize("lane", LANES)
def test_a_lane_that_returns_nothing_is_not_passed(lane: str) -> None:
    result = run(answers=replies({lane: None}))["result"]
    assert result["verdict"] == "NEEDS WORK"
    assert result["notPassed"] == [lane]
    missing = next(entry for entry in result["lanes"] if entry["lane"] == lane)
    assert missing["verdict"] == "NO REPORT"
    assert missing["report"] == f"docs/phases/2/reports/{lane}.md"


@pytest.mark.parametrize(
    "lane,answer",
    [
        ("code-review", reply("code-review", "REQUEST CHANGES")),
        ("security", reply("security", "BLOCK")),
        ("qa", reply("qa", "NEEDS WORK")),
        ("code-review", reply("code-review", "APPROVE", ["1. src/a.py:3 drops the last row"])),
        ("qa", {**reply("qa", "PASS"), "report": "docs/notes.md"}),
        ("simplify", {**reply("simplify", "OPTIONAL"), "report": ""}),
        ("qa", {**reply("qa", "PASS"), "report": "old-docs/phases/2/reports/qa.md"}),
    ],
    ids=["changes", "block", "qa-fails", "pass-with-blocker", "other-file", "no-file", "other-folder"],
)
def test_a_lane_that_did_not_pass_fails_the_gate(lane: str, answer: dict[str, Any]) -> None:
    result = run(answers=replies({lane: answer}))["result"]
    assert result["verdict"] == "NEEDS WORK"
    assert result["notPassed"] == [lane]


@pytest.mark.parametrize("verdict", ["APPLY-RECOMMENDED", "OPTIONAL", "DO-NOT-APPLY"])
def test_simplification_advice_never_fails_the_gate(verdict: str) -> None:
    advice = reply("simplify", verdict, ["1. src/a.py:9 use the shared helper"])
    result = run(answers=replies({"simplify": advice}))["result"]
    assert result["verdict"] == "PASS"
    assert result["lanes"][1]["blocking"] == advice["blocking"]


def test_a_windows_report_path_is_accepted() -> None:
    answer = {**reply("qa", "PASS"), "report": "C:\\work\\repo\\docs\\phases\\2\\reports\\qa.md"}
    assert run(answers=replies({"qa": answer}))["result"]["verdict"] == "PASS"
