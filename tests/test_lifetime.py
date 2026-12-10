"""Life tests take failure time from the simulator and the runner criteria."""

from pathlib import Path

import pytest

from reliability_lab.cli import execute_life_summary, main
from reliability_lab.criteria import Criterion, evaluate_criterion
from reliability_lab.lifetime import (
    DUTY_VOLTAGE_FLOOR_V,
    LifeSpec,
    duty_voltage_specs,
    first_failing_length,
    run_life_study,
    run_life_trial,
    thermal_wearout_specs,
)
from reliability_lab.simulator import SimConfig, simulate
from reliability_lab.stats import summarize


def test_nominal_voltage_floor_fails_during_cycle_six() -> None:
    spec = next(item for item in duty_voltage_specs() if item.stress_value == 0.40)
    # The 0.40 duty horizon is 6 cycles and should still be above 14 V.
    censored = run_life_trial(spec, seed=42)
    assert censored.failed is False
    assert censored.cycles == spec.max_cycles

    longer = LifeSpec(
        group="nominal-floor",
        stress_axis="duty_cycle",
        stress_value=0.50,
        criterion=Criterion("battery_voltage_v", "min", "ge", DUTY_VOLTAGE_FLOOR_V),
        profile="nominal",
        seeds=(42,),
        max_cycles=8,
    )
    failed = run_life_trial(longer, seed=42)
    assert failed.failed is True
    # First sample below 14 V ends at t = 304.1 s, which is 5.0683 cycles.
    assert failed.cycles == pytest.approx(304.1 / 60.0, abs=1e-6)

    records = simulate(SimConfig(seed=42, profile="nominal", cycles=8, sample_rate_hz=10.0))
    length = first_failing_length(records, longer.criterion)
    assert length is not None
    assert evaluate_passes(records[: length - 1], longer.criterion)
    assert not evaluate_passes(records[:length], longer.criterion)


def test_repeated_trial_matches() -> None:
    spec = thermal_wearout_specs()[0]
    assert run_life_trial(spec, seed=1) == run_life_trial(spec, seed=1)


def test_higher_duty_fails_sooner_and_low_duty_is_censored() -> None:
    summaries = {item.group: item for item in summarize(run_life_study(duty_voltage_specs()))}
    assert summaries["duty-0.40"].failures == 0
    assert summaries["duty-0.40"].unit_failure_fraction == 0.0
    assert summaries["duty-0.40"].mean_cycles_to_failure is None
    means = [
        summaries["duty-0.60"].mean_cycles_to_failure,
        summaries["duty-0.80"].mean_cycles_to_failure,
        summaries["duty-0.95"].mean_cycles_to_failure,
    ]
    assert all(mean is not None for mean in means)
    assert means[0] > means[1] > means[2]
    assert summaries["duty-0.95"].unit_failure_fraction == 1.0
    assert summaries["duty-0.95"].failures_per_cycle > summaries["duty-0.60"].failures_per_cycle


def test_thermal_wearout_has_a_weibull_fit() -> None:
    summary = summarize(run_life_study(thermal_wearout_specs()))[0]
    assert summary.failures == summary.units
    assert summary.mean_cycles_to_failure is not None
    assert 1.5 < summary.mean_cycles_to_failure < 2.2
    assert summary.weibull is not None
    assert summary.weibull.shape > 1.0
    assert 1.5 < summary.weibull.scale < 2.2


def test_cli_writes_the_duty_charts(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code = main(["life-summary", "--study", "duty", "--output-dir", str(tmp_path)])
    captured = capsys.readouterr()
    assert code == 0
    assert "duty-0.40" in captured.out
    assert "duty-0.95" in captured.out
    assert "mean_ctf" in captured.out
    for name in ("duty_cycles_to_failure.png", "duty_failure_rate.png"):
        path = tmp_path / name
        assert path.exists()
        assert path.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
    text_code, text = execute_life_summary(tmp_path, study="duty")
    assert text_code == 0
    assert "Failure is battery voltage below 14.0 V" in text


def evaluate_passes(records: list[dict[str, object]], criterion: Criterion) -> bool:
    return evaluate_criterion(criterion, records).passed
