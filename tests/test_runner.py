"""The runner scores each criterion, and a missed limit fails that case."""

import json
from pathlib import Path

import pytest

from reliability_lab.cli import execute_plan
from reliability_lab.criteria import Criterion, evaluate_criterion
from reliability_lab.faults import BatteryVoltageSag, SensorDrift, ThermalRunaway
from reliability_lab.profiles import EnvironmentProfile
from reliability_lab.runner import (
    TestCase,
    TestPlan,
    format_json,
    format_report,
    run_case,
    run_plan,
)
from reliability_lab.simulator import SimConfig, simulate
from reliability_lab.writer import write_log


def test_case_result_is_deterministic() -> None:
    case = TestCase(
        id="det-nominal",
        title="Nominal voltage floor",
        suite="performance",
        criteria=(Criterion("battery_voltage_v", "min", "ge", 14.5),),
    )
    first = run_case(case)
    second = run_case(case)
    assert first.passed and second.passed
    assert first.checks[0].observed == second.checks[0].observed


def test_voltage_sag_fails_only_the_voltage_criterion() -> None:
    case = TestCase(
        id="neg-sag",
        title="Sag must breach the healthy voltage floor",
        suite="reliability",
        fault=BatteryVoltageSag(),
        criteria=(
            Criterion("battery_voltage_v", "min", "ge", 14.5),
            Criterion("battery_current_a", "mean", "ge", 20.0, phase="cruise"),
            Criterion("battery_current_a", "mean", "le", 30.0, phase="cruise"),
        ),
    )
    result = run_case(case)
    assert result.passed is False
    voltage, current_low, current_high = result.checks
    assert voltage.passed is False
    assert voltage.observed < 14.5
    assert current_low.passed and current_high.passed
    text = format_report(
        run_plan(TestPlan("negative", (case,)))
    )
    assert "FAIL" in text
    assert "neg-sag" in text
    assert "battery_voltage_v" in text


def test_thermal_runaway_fails_the_temperature_ceiling() -> None:
    case = TestCase(
        id="neg-thermal",
        title="Runaway must exceed the endurance temperature cap",
        suite="reliability",
        fault=ThermalRunaway(),
        criteria=(Criterion("temperature_c", "max", "le", 70.0),),
    )
    result = run_case(case)
    assert result.passed is False
    assert result.checks[0].observed > 70.0


def test_sensor_drift_fails_the_cruise_altitude_cap() -> None:
    case = TestCase(
        id="neg-drift",
        title="Altitude drift must leave the cruise window",
        suite="performance",
        fault=SensorDrift(channel="gps_alt_m", start_s=0.0, rate_per_s=1.0),
        criteria=(Criterion("gps_alt_m", "max", "le", 20.5, phase="cruise"),),
    )
    result = run_case(case)
    assert result.passed is False
    assert result.checks[0].observed > 20.5


def test_failing_plan_returns_status_1_and_json() -> None:
    plan = TestPlan(
        "negative",
        (
            TestCase(
                id="neg-sag",
                title="Voltage floor",
                suite="reliability",
                fault=BatteryVoltageSag(),
                criteria=(Criterion("battery_voltage_v", "min", "ge", 14.5),),
            ),
        ),
    )
    code, text = execute_plan(plan, suite="all", fmt="json")
    assert code == 1
    payload = json.loads(text)
    assert payload["passed"] is False
    assert payload["passed_count"] == 0
    assert payload["cases"][0]["checks"][0]["passed"] is False
    assert "FAIL" in format_report(run_plan(plan))


def test_unknown_suite_is_rejected() -> None:
    plan = TestPlan(
        "tiny",
        (
            TestCase(
                id="only",
                title="One case",
                suite="performance",
                criteria=(Criterion("samples", "count", "eq", 600),),
            ),
        ),
    )
    with pytest.raises(ValueError, match="unknown suite"):
        run_plan(plan, suite="nope")


def test_plan_rejects_duplicate_ids_and_empty_criteria() -> None:
    case = TestCase(
        id="same",
        title="A case",
        suite="performance",
        criteria=(Criterion("samples", "count", "eq", 1),),
    )
    with pytest.raises(ValueError, match="duplicate"):
        TestPlan("dupes", (case, case))
    with pytest.raises(ValueError, match="no pass/fail"):
        TestCase(id="empty", title="Empty", suite="performance", criteria=())
    with pytest.raises(ValueError, match="no cases"):
        TestPlan("empty", ())


def test_unknown_metric_is_rejected() -> None:
    with pytest.raises(ValueError, match="not a float"):
        Criterion("phase", "mean", "ge", 0.0)


def test_empty_phase_window_fails_the_check() -> None:
    case = TestCase(
        id="bad-phase-use",
        title="Criterion asks for samples that the filter drops",
        suite="performance",
        criteria=(Criterion("gps_alt_m", "mean", "ge", 0.0, phase="cruise"),),
    )
    records = simulate(SimConfig(seed=1, profile="nominal", cycles=1, sample_rate_hz=1.0))
    preflight = [record for record in records if record["phase"] == "preflight"]
    check = evaluate_criterion(case.criteria[0], preflight)
    assert check.passed is False
    assert "no samples" in check.detail


def test_custom_environment_is_recorded_and_sets_temperature(tmp_path: Path) -> None:
    environment = EnvironmentProfile("sweep-temp-p40", 40.0, 0.08, 0.50, "Forty degrees.")
    config = SimConfig(seed=1, profile=environment.name, environment=environment, cycles=1, sample_rate_hz=10.0)
    output = tmp_path / "sweep.jsonl"
    records = write_log(output, config, "jsonl")
    assert records[0]["temperature_c"] == 40.0
    meta = json.loads(output.with_suffix(".meta.json").read_text(encoding="utf-8"))
    assert meta["profile"]["name"] == "sweep-temp-p40"
    assert meta["profile"]["ambient_temp_c"] == 40.0


def test_mismatched_environment_name_is_rejected() -> None:
    environment = EnvironmentProfile("other", 25.0, 0.08, 0.50, "Mismatch.")
    with pytest.raises(ValueError, match="does not match"):
        simulate(SimConfig(seed=1, profile="nominal", environment=environment))


def test_json_report_marks_a_pass() -> None:
    case = TestCase(
        id="count",
        title="One cycle has 600 samples",
        suite="performance",
        criteria=(Criterion("samples", "count", "eq", 600),),
    )
    text = format_json(run_plan(TestPlan("counts", (case,))))
    payload = json.loads(text)
    assert payload["passed"] is True
    assert payload["cases"][0]["checks"][0]["observed"] == 600
