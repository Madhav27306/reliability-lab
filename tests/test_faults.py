"""Each fault mode moves its target signal and leaves the plant trace otherwise fixed."""

import pytest

from reliability_lab.faults import BatteryVoltageSag, SensorDrift, ThermalRunaway
from reliability_lab.simulator import SimConfig, simulate


def _with_fault(config: SimConfig, fault: object) -> SimConfig:
    return SimConfig(
        seed=config.seed,
        profile=config.profile,
        cycles=config.cycles,
        sample_rate_hz=config.sample_rate_hz,
        fault=fault,  # type: ignore[arg-type]
    )


def test_battery_voltage_sag_lowers_terminal_voltage(nominal_config: SimConfig) -> None:
    fault = BatteryVoltageSag()
    healthy = simulate(nominal_config)
    sagging = simulate(_with_fault(nominal_config, fault))

    before = [pair for pair in zip(healthy, sagging) if float(pair[0]["t_s"]) <= fault.onset_s]
    after = [pair for pair in zip(healthy, sagging) if float(pair[0]["t_s"]) > fault.onset_s]
    assert before and after
    for healthy_row, fault_row in before:
        assert healthy_row == fault_row

    drops = [float(healthy_row["battery_voltage_v"]) - float(fault_row["battery_voltage_v"]) for healthy_row, fault_row in after]
    assert min(drops) > 0.0
    assert sum(drops) / len(drops) > 0.8
    for healthy_row, fault_row in after:
        assert fault_row["battery_current_a"] == healthy_row["battery_current_a"]
        assert fault_row["temperature_c"] == healthy_row["temperature_c"]


def test_larger_sag_parameters_drop_more_voltage(nominal_config: SimConfig) -> None:
    mild = BatteryVoltageSag(voltage_offset_v=0.4, extra_resistance_ohm=0.02, ramp_s=5.0)
    severe = BatteryVoltageSag(voltage_offset_v=2.0, extra_resistance_ohm=0.20, ramp_s=5.0)
    assert _mean_voltage_drop(nominal_config, severe) > _mean_voltage_drop(nominal_config, mild) + 0.5


def test_sensor_drift_ramps_only_the_selected_channel(nominal_config: SimConfig) -> None:
    fault = SensorDrift()
    healthy = simulate(nominal_config)
    drifting = simulate(_with_fault(nominal_config, fault))

    for healthy_row, fault_row in zip(healthy, drifting):
        timestamp = float(healthy_row["t_s"])
        if timestamp <= fault.start_s:
            assert healthy_row == fault_row
            continue
        expected = fault.initial_offset + fault.rate_per_s * (timestamp - fault.start_s)
        delta = float(fault_row[fault.channel]) - float(healthy_row[fault.channel])
        assert delta == pytest.approx(expected, abs=2e-6)
        assert fault_row["imu_accel_y_mps2"] == healthy_row["imu_accel_y_mps2"]
        assert fault_row["battery_voltage_v"] == healthy_row["battery_voltage_v"]

    end_delta = float(drifting[-1][fault.channel]) - float(healthy[-1][fault.channel])
    assert abs(end_delta) > 0.5


def test_faster_drift_diverges_further(nominal_config: SimConfig) -> None:
    slow = SensorDrift(rate_per_s=0.01, channel="gps_alt_m")
    fast = SensorDrift(rate_per_s=0.20, channel="gps_alt_m")
    slow_delta = _end_delta(nominal_config, slow, slow.channel)
    fast_delta = _end_delta(nominal_config, fast, fast.channel)
    assert abs(fast_delta) > abs(slow_delta) > 0.2


def test_thermal_runaway_raises_bay_temperature(nominal_config: SimConfig) -> None:
    fault = ThermalRunaway()
    healthy = simulate(nominal_config)
    runaway = simulate(_with_fault(nominal_config, fault))

    gaps: list[float] = []
    for healthy_row, fault_row in zip(healthy, runaway):
        timestamp = float(healthy_row["t_s"])
        if timestamp <= fault.onset_s:
            assert healthy_row == fault_row
            continue
        for key in healthy_row:
            if key != "temperature_c":
                assert fault_row[key] == healthy_row[key]
        gaps.append(float(fault_row["temperature_c"]) - float(healthy_row["temperature_c"]))

    assert gaps[0] > 0.0
    assert gaps[-1] > 10.0
    assert gaps[-1] > gaps[len(gaps) // 2] > 0.0


def test_more_runaway_heat_reaches_a_higher_temperature(nominal_config: SimConfig) -> None:
    mild = ThermalRunaway(heat_w=10.0, rate_per_s=0.05)
    severe = ThermalRunaway(heat_w=80.0, rate_per_s=0.20)
    assert _end_delta(nominal_config, severe, "temperature_c") > _end_delta(nominal_config, mild, "temperature_c") + 5.0


def _mean_voltage_drop(config: SimConfig, fault: BatteryVoltageSag) -> float:
    healthy = simulate(config)
    faulty = simulate(_with_fault(config, fault))
    drops = [
        float(healthy_row["battery_voltage_v"]) - float(fault_row["battery_voltage_v"])
        for healthy_row, fault_row in zip(healthy, faulty)
        if float(healthy_row["t_s"]) > fault.onset_s + fault.ramp_s
    ]
    assert drops
    return sum(drops) / len(drops)


def _end_delta(config: SimConfig, fault: object, channel: str) -> float:
    healthy = simulate(config)
    faulty = simulate(_with_fault(config, fault))
    return float(faulty[-1][channel]) - float(healthy[-1][channel])


