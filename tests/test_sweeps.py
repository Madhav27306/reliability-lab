"""Sweep grids cover temperature, vibration, duty cycle, and accelerated life."""

from reliability_lab.runner import (
    SUITE_ACCELERATED_LIFE,
    SUITE_ENVIRONMENTAL,
    SUITE_STRESS,
    run_case,
)
from reliability_lab.sweeps import (
    DUTY_CYCLES,
    LIFE_CYCLES,
    TEMPERATURES_C,
    VIBRATION_G_RMS,
    accelerated_life_cases,
    duty_cases,
    temperature_cases,
    vibration_cases,
)


def _observed(result: object, metric: str, statistic: str, comparison: str) -> float:
    matches = [
        check
        for check in result.checks  # type: ignore[attr-defined]
        if check.metric == metric and check.statistic == statistic and check.comparison == comparison
    ]
    assert len(matches) == 1
    return float(matches[0].observed)


def test_sweep_axes_match_the_grids() -> None:
    temperatures = temperature_cases(suite=SUITE_ENVIRONMENTAL)
    vibrations = vibration_cases(suite=SUITE_ENVIRONMENTAL)
    duties = duty_cases(suite=SUITE_STRESS)
    life = accelerated_life_cases(suite=SUITE_ACCELERATED_LIFE)

    assert [case.environment.ambient_temp_c for case in temperatures] == list(TEMPERATURES_C)  # type: ignore[union-attr]
    assert [case.environment.vibration_g_rms for case in vibrations] == list(VIBRATION_G_RMS)  # type: ignore[union-attr]
    assert [case.environment.duty_cycle for case in duties] == list(DUTY_CYCLES)  # type: ignore[union-attr]
    assert len(life) == 8
    assert {case.cycles for case in life} == {LIFE_CYCLES}
    assert {case.environment.ambient_temp_c for case in life} == {40.0, 55.0}  # type: ignore[union-attr]
    assert {case.environment.vibration_g_rms for case in life} == {0.80, 1.60}  # type: ignore[union-attr]
    assert {case.environment.duty_cycle for case in life} == {0.75, 0.95}  # type: ignore[union-attr]


def test_hotter_ambient_raises_mean_bay_temperature() -> None:
    means = []
    for case in temperature_cases(suite=SUITE_ENVIRONMENTAL):
        result = run_case(case)
        assert result.passed, result.failure_text()
        means.append(_observed(result, "temperature_c", "mean", "ge"))
    assert means == sorted(means)
    assert means[-1] > means[0] + 60.0


def test_higher_vibration_raises_measured_rms() -> None:
    measured = []
    for case in vibration_cases(suite=SUITE_ENVIRONMENTAL):
        result = run_case(case)
        assert result.passed, result.failure_text()
        measured.append(_observed(result, "vibration_g", "rms", "ge"))
    assert measured == sorted(measured)
    assert measured[-1] > measured[0] * 10


def test_higher_duty_raises_cruise_current() -> None:
    currents = []
    for case in duty_cases(suite=SUITE_STRESS):
        result = run_case(case)
        assert result.passed, result.failure_text()
        currents.append(_observed(result, "battery_current_a", "mean", "ge"))
    assert currents == sorted(currents)
    assert currents[-1] > currents[0] * 2
