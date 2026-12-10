"""Pytest executes every phase-2 validation case against the simulator."""

import json

import pytest

from reliability_lab.cli import execute_plan, main
from reliability_lab.plan import PLAN_NAME, validation_plan
from reliability_lab.runner import PLAN_SUITES, run_case

PLAN = validation_plan()


def test_plan_covers_every_suite_and_injects_no_faults() -> None:
    assert PLAN.name == PLAN_NAME
    assert PLAN.suite_names() == PLAN_SUITES
    assert all(case.fault is None for case in PLAN.cases)
    assert len(PLAN.cases) == 4 + 1 + 5 + 5 + 5 + 1 + 8


@pytest.mark.parametrize("case", PLAN.cases, ids=[case.id for case in PLAN.cases])
def test_validation_case(case: object) -> None:
    result = run_case(case)  # type: ignore[arg-type]
    assert result.passed, result.failure_text()


def test_cli_run_plan_passes(capsys: pytest.CaptureFixture[str]) -> None:
    code = main(["run-plan", "--suite", "performance"])
    captured = capsys.readouterr()
    assert code == 0
    assert "phase2-validation: PASS" in captured.out
    assert "perf-cruise-track" in captured.out
    assert "life-t55" not in captured.out


def test_cli_run_plan_json_and_unknown_suite(capsys: pytest.CaptureFixture[str]) -> None:
    code, text = execute_plan(PLAN, suite="reliability", fmt="json")
    payload = json.loads(text)
    assert code == 0
    assert payload["passed"] is True
    assert payload["case_count"] == 1
    assert payload["cases"][0]["id"] == "rel-two-cycle-endurance"

    status = main(["run-plan", "--suite", "no-such-suite"])
    captured = capsys.readouterr()
    assert status == 2
    assert "unknown suite" in captured.err
