"""The eval cases `claude plugin eval` reads: each is complete, and names only
skills and agents its plugin has. Running them calls a model, so it is not part
of the suite."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from plugin_layout import PLUGINS, component_names

CASES = {
    f"{name}/{case.name}": (name, case)
    for name, root in PLUGINS.items()
    for case in sorted(root.glob("evals/*"))
    if (case / "prompt.md").is_file()
}


def test_the_cases_are_there() -> None:
    assert set(CASES) == {
        "workbench/phased-build-fires-goal-loop",
        "workbench/trivial-request-stays-quiet",
        "agency/security-review-reaches-agent",
    }


@pytest.mark.parametrize("case", CASES)
def test_case_is_complete(case: str) -> None:
    _, folder = CASES[case]
    prompt = (folder / "prompt.md").read_text(encoding="utf-8")
    _, frontmatter, body = prompt.split("---\n", 2)
    assert re.search(r"^allowed_tools: \[[A-Za-z, ]+\]$", frontmatter, re.M)
    assert body.strip()
    graders = list(folder.glob("graders/*.md"))
    assert graders
    for grader in graders:
        assert re.search(r"^type: (tool_used|regex|llm)$", grader.read_text(encoding="utf-8"), re.M)


def graders(case: str) -> str:
    return "".join(p.read_text(encoding="utf-8") for p in CASES[case][1].glob("graders/*.md"))


def test_the_goal_loop_case_expects_a_skill_workbench_has() -> None:
    assert "new-goal-loop" in graders("workbench/phased-build-fires-goal-loop")
    assert "new-goal-loop" in component_names(PLUGINS["workbench"])


def test_the_quiet_case_scores_silence_with_and_without_the_plugin() -> None:
    """Without `arm: both`, a check on the Skill tool is left out of the score."""
    text = graders("workbench/trivial-request-stays-quiet")
    for tool in ("Skill", "Agent"):
        assert f"tool: {tool}\nmin: 0\nmax: 0\narm: both\n" in text
