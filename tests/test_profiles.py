"""Profile axes show up on the signals they are defined to stress."""

import pytest

from reliability_lab.simulator import SimConfig, simulate


def _mean(records: list[dict[str, object]], key: str) -> float:
    values = [float(record[key]) for record in records]
    return sum(values) / len(values)


def _rms(records: list[dict[str, object]], key: str) -> float:
    values = [float(record[key]) for record in records]
    return (sum(value * value for value in values) / len(values)) ** 0.5


def test_ambient_temperature_is_the_initial_bay_temperature() -> None:
    nominal = simulate(SimConfig(seed=1, profile="nominal", cycles=1, sample_rate_hz=10.0))
    cold = simulate(SimConfig(seed=1, profile="cold_soak", cycles=1, sample_rate_hz=10.0))
    hot = simulate(SimConfig(seed=1, profile="hot_high_vibration", cycles=1, sample_rate_hz=10.0))
    assert nominal[0]["temperature_c"] == 25.0
    assert cold[0]["temperature_c"] == -15.0
    assert hot[0]["temperature_c"] == 48.0
    assert _mean(hot, "temperature_c") > _mean(nominal, "temperature_c") > _mean(cold, "temperature_c")


def test_vibration_profile_sets_the_vibration_rms() -> None:
    nominal = simulate(SimConfig(seed=2, profile="nominal", cycles=1, sample_rate_hz=20.0))
    stressed = simulate(SimConfig(seed=2, profile="max_stress", cycles=1, sample_rate_hz=20.0))
    # nominal is 0.08 g RMS and max_stress is 1.60 g RMS on the vertical component.
    assert _rms(nominal, "vibration_g") == pytest.approx(0.08, abs=0.02)
    assert _rms(stressed, "vibration_g") == pytest.approx(1.60, abs=0.15)
    assert _rms(stressed, "vibration_g") > _rms(nominal, "vibration_g") * 5


def test_duty_cycle_increases_current_and_thrust() -> None:
    nominal = simulate(SimConfig(seed=3, profile="nominal", cycles=1, sample_rate_hz=10.0))
    endurance = simulate(SimConfig(seed=3, profile="endurance", cycles=1, sample_rate_hz=10.0))
    # endurance duty is 0.60 versus 0.50 on nominal, so the electrical load rises.
    assert _mean(endurance, "battery_current_a") > _mean(nominal, "battery_current_a") * 1.10
    assert _mean(endurance, "motor_thrust_n_1") > _mean(nominal, "motor_thrust_n_1") * 1.10


