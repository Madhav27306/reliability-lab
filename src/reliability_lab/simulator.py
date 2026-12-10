"""Deterministic device-under-test simulator for one multirotor drone.

A run is a sequence of identical flight cycles. Each cycle is 60 seconds:

* preflight, 4 s, on the pad
* takeoff, 8 s, climb to 20 m
* cruise, 28 s, fly east at 6 m/s
* maneuver, 10 s, constant-rate left turn
* landing, 8 s, descend to the pad
* cooldown, 2 s, motors at idle

Battery state of charge and bay temperature carry across cycles. Position
continues from the end of the previous cycle. Every noise term comes from
``det_uniform``, so a seed fully fixes the log on any platform.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from reliability_lab.faults import BatteryVoltageSag, Fault, SensorDrift, ThermalRunaway
from reliability_lab.profiles import EnvironmentProfile, get_profile
from reliability_lab.schema import encode_record

CYCLE_DURATION_S = 60.0
PHASE_WINDOWS: tuple[tuple[str, float, float], ...] = (
    ("preflight", 0.0, 4.0),
    ("takeoff", 4.0, 12.0),
    ("cruise", 12.0, 40.0),
    ("maneuver", 40.0, 50.0),
    ("landing", 50.0, 58.0),
    ("cooldown", 58.0, 60.0),
)
PHASE_THRUST_FACTOR: dict[str, float] = {
    "preflight": 0.18,
    "takeoff": 1.00,
    "cruise": 0.70,
    "maneuver": 0.86,
    "landing": 0.60,
    "cooldown": 0.10,
}

G = 9.80665
MASS_KG = 1.80
PACK_CELLS = 4
CAPACITY_AH = 5.0
R_INT_OHM = 0.035
ELECTRONICS_W = 18.0
W_PER_NEWTON = 28.0
MAX_THRUST_TO_WEIGHT = 2.2
RPM_PER_SQRT_NEWTON = 3900.0
THERMAL_CAP_J_PER_K = 200.0
THERMAL_LOSS_W_PER_K = 1.6
HEAT_FRACTION = 0.12
INITIAL_SOC = 0.96
TEMP_MIN_C = -60.0
TEMP_MAX_C = 250.0
# Peak seed-dependent ripple added on top of the parameterized sag, in volts.
SAG_RIPPLE_V = 0.05

HOME_LAT_DEG = 37.4275
HOME_LON_DEG = -122.1697
METERS_PER_DEG_LAT = 111_320.0
CRUISE_SPEED_MPS = 6.0
CLIMB_ALT_M = 20.0
YAW_RATE_RPS = math.pi / 10.0
NET_EAST_M = CRUISE_SPEED_MPS * 28.0
NET_NORTH_M = 2.0 * CRUISE_SPEED_MPS / YAW_RATE_RPS


@dataclass(frozen=True)
class SimConfig:
    """Everything required to reproduce a run, aside from output format.

    ``profile`` names a built-in environment. Set ``environment`` to run a
    custom stress point (a sweep step) instead. When both are set, the names
    must match.
    """

    seed: int
    profile: str
    cycles: int = 1
    sample_rate_hz: float = 10.0
    fault: Fault | None = None
    environment: EnvironmentProfile | None = None


@dataclass(frozen=True)
class _Kinematics:
    east_m: float
    north_m: float
    alt_m: float
    ve_mps: float
    vn_mps: float
    vu_mps: float
    ae_mps2: float
    an_mps2: float
    au_mps2: float
    yaw_rate_rps: float


def det_uniform(seed: int, index: int, channel: int) -> float:
    """Deterministic value in [-1, 1], independent of the platform RNG."""

    x = (seed & 0xFFFFFFFF) ^ ((index & 0xFFFFFFFF) * 0x9E3779B1)
    x ^= (channel & 0xFFFFFFFF) * 0x85EBCA77
    x &= 0xFFFFFFFF
    x = (x ^ (x >> 16)) * 0x7FEB352D & 0xFFFFFFFF
    x = (x ^ (x >> 15)) * 0x846CA68B & 0xFFFFFFFF
    x = (x ^ (x >> 16)) & 0xFFFFFFFF
    return (x / 4294967295.0) * 2.0 - 1.0


def resolve_profile(config: SimConfig) -> EnvironmentProfile:
    """Return the environment for a run, built-in or an explicit sweep point."""

    if config.environment is None:
        return get_profile(config.profile)
    if config.profile != config.environment.name:
        raise ValueError(
            f"profile name {config.profile!r} does not match environment {config.environment.name!r}"
        )
    return config.environment


def simulate(config: SimConfig) -> list[dict[str, object]]:
    """Generate every telemetry sample for a configuration."""

    _validate_config(config)
    profile = resolve_profile(config)
    sample_count = int(round(config.cycles * CYCLE_DURATION_S * config.sample_rate_hz))
    dt = 1.0 / config.sample_rate_hz
    soc = INITIAL_SOC
    temperature = profile.ambient_temp_c
    records: list[dict[str, object]] = []

    for index in range(sample_count):
        timestamp = round(index * dt, 6)
        raw, current, power_w = _sample(config, profile, timestamp, index, soc, temperature)
        records.append(encode_record(raw))
        soc, temperature = _step(config, profile, timestamp, dt, soc, temperature, current, power_w)

    return records


def _validate_config(config: SimConfig) -> None:
    if isinstance(config.seed, bool) or not isinstance(config.seed, int):
        raise ValueError("seed must be an int")
    if config.cycles < 1:
        raise ValueError("cycles must be >= 1")
    if config.sample_rate_hz <= 0:
        raise ValueError("sample_rate_hz must be > 0")
    resolve_profile(config)


def _sample(
    config: SimConfig,
    profile: EnvironmentProfile,
    timestamp: float,
    index: int,
    soc: float,
    temperature: float,
) -> tuple[dict[str, object], float, float]:
    cycle, cycle_time = _split_time(timestamp)
    phase = _phase_at(cycle_time)
    motion = _kinematics(cycle_time)
    vibration = _vibration(config.seed, index, profile.vibration_g_rms)
    thrusts = _motor_thrusts(config.seed, index, profile, phase, cycle_time)
    rpms = [RPM_PER_SQRT_NEWTON * math.sqrt(thrust) for thrust in thrusts]

    power_w = ELECTRONICS_W + W_PER_NEWTON * sum(thrusts)
    open_circuit = _pack_open_circuit_voltage(soc)
    current = power_w / open_circuit
    voltage = _terminal_voltage(config, timestamp, index, open_circuit, current)

    north_m, east_m, alt_m = _position(config.seed, index, profile, cycle, motion)
    latitude = HOME_LAT_DEG + north_m / METERS_PER_DEG_LAT
    longitude = HOME_LON_DEG + east_m / (METERS_PER_DEG_LAT * math.cos(math.radians(HOME_LAT_DEG)))
    speed = math.sqrt(motion.ve_mps**2 + motion.vn_mps**2 + motion.vu_mps**2)

    raw: dict[str, object] = {
        "t_s": timestamp,
        "cycle": cycle,
        "phase": phase,
        "battery_voltage_v": voltage,
        "battery_current_a": current,
        "motor_rpm_1": rpms[0],
        "motor_rpm_2": rpms[1],
        "motor_rpm_3": rpms[2],
        "motor_rpm_4": rpms[3],
        "motor_thrust_n_1": thrusts[0],
        "motor_thrust_n_2": thrusts[1],
        "motor_thrust_n_3": thrusts[2],
        "motor_thrust_n_4": thrusts[3],
        "imu_accel_x_mps2": motion.ae_mps2 + vibration[0] * G,
        "imu_accel_y_mps2": motion.an_mps2 + vibration[1] * G,
        "imu_accel_z_mps2": G + motion.au_mps2 + vibration[2] * G,
        "imu_gyro_x_rps": 0.15 * vibration[0],
        "imu_gyro_y_rps": 0.15 * vibration[1],
        "imu_gyro_z_rps": motion.yaw_rate_rps + 0.08 * vibration[2],
        "gps_lat_deg": latitude,
        "gps_lon_deg": longitude,
        "gps_alt_m": alt_m,
        "gps_speed_mps": speed,
        "temperature_c": temperature,
        "vibration_g": vibration[2],
    }
    _apply_sensor_drift(config.fault, timestamp, raw)
    return raw, current, power_w


def _step(
    config: SimConfig,
    profile: EnvironmentProfile,
    timestamp: float,
    dt: float,
    soc: float,
    temperature: float,
    current: float,
    power_w: float,
) -> tuple[float, float]:
    heat = current * current * R_INT_OHM + HEAT_FRACTION * power_w
    fault = config.fault
    if isinstance(fault, ThermalRunaway):
        # Evaluate at the end of this step so the next sample already shows the fault
        # once the onset time has been crossed. A step that straddles onset is scaled
        # by the fraction of the step that falls after onset.
        elapsed = (timestamp + dt) - fault.onset_s
        if elapsed > 0.0:
            fraction = 1.0 if timestamp >= fault.onset_s else elapsed / dt
            heat += fraction * fault.heat_w * (math.exp(min(fault.rate_per_s * elapsed, fault.exp_cap)) - 1.0)
    thermal_rate = (heat - THERMAL_LOSS_W_PER_K * (temperature - profile.ambient_temp_c)) / THERMAL_CAP_J_PER_K
    temperature = min(TEMP_MAX_C, max(TEMP_MIN_C, temperature + thermal_rate * dt))
    soc = max(0.0, soc - current * dt / (CAPACITY_AH * 3600.0))
    return soc, temperature


def _split_time(timestamp: float) -> tuple[int, float]:
    cycle = int(timestamp // CYCLE_DURATION_S)
    cycle_time = timestamp - cycle * CYCLE_DURATION_S
    return cycle, cycle_time


def _phase_at(cycle_time: float) -> str:
    for name, start, end in PHASE_WINDOWS:
        if start <= cycle_time < end:
            return name
    return "cooldown"


def _kinematics(cycle_time: float) -> _Kinematics:
    if cycle_time < 4.0:
        return _Kinematics(0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
    if cycle_time < 12.0:
        elapsed = cycle_time - 4.0
        return _Kinematics(0.0, 0.0, CLIMB_ALT_M * elapsed / 8.0, 0.0, 0.0, CLIMB_ALT_M / 8.0, 0.0, 0.0, 0.0, 0.0)
    if cycle_time < 40.0:
        elapsed = cycle_time - 12.0
        return _Kinematics(
            CRUISE_SPEED_MPS * elapsed,
            0.0,
            CLIMB_ALT_M,
            CRUISE_SPEED_MPS,
            0.0,
            0.0,
            0.0,
            0.0,
            0.0,
            0.0,
        )
    if cycle_time < 50.0:
        elapsed = cycle_time - 40.0
        yaw = YAW_RATE_RPS
        east = NET_EAST_M + (CRUISE_SPEED_MPS / yaw) * math.sin(yaw * elapsed)
        north = (CRUISE_SPEED_MPS / yaw) * (1.0 - math.cos(yaw * elapsed))
        return _Kinematics(
            east,
            north,
            CLIMB_ALT_M,
            CRUISE_SPEED_MPS * math.cos(yaw * elapsed),
            CRUISE_SPEED_MPS * math.sin(yaw * elapsed),
            0.0,
            -CRUISE_SPEED_MPS * yaw * math.sin(yaw * elapsed),
            CRUISE_SPEED_MPS * yaw * math.cos(yaw * elapsed),
            0.0,
            yaw,
        )
    if cycle_time < 58.0:
        elapsed = cycle_time - 50.0
        altitude = CLIMB_ALT_M * (1.0 - elapsed / 8.0)
        return _Kinematics(NET_EAST_M, NET_NORTH_M, altitude, 0.0, 0.0, -CLIMB_ALT_M / 8.0, 0.0, 0.0, 0.0, 0.0)
    return _Kinematics(NET_EAST_M, NET_NORTH_M, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0)


def _vibration(seed: int, index: int, vibration_g_rms: float) -> tuple[float, float, float]:
    """Three axis components whose individual long-run RMS equals the profile."""

    # Uniform[-1, 1] has RMS 1/sqrt(3); scale up so the configured RMS is met.
    scale = math.sqrt(3.0) * vibration_g_rms
    return (
        scale * det_uniform(seed, index, 1),
        scale * det_uniform(seed, index, 2),
        scale * det_uniform(seed, index, 3),
    )


def _motor_thrusts(
    seed: int,
    index: int,
    profile: EnvironmentProfile,
    phase: str,
    cycle_time: float,
) -> list[float]:
    max_total = MASS_KG * G * MAX_THRUST_TO_WEIGHT
    total = profile.duty_cycle * max_total * PHASE_THRUST_FACTOR[phase]
    split = 0.0
    if phase == "maneuver":
        split = 0.05 * total * math.sin(YAW_RATE_RPS * (cycle_time - 40.0))
    signed = (split, -split, -split, split)
    thrusts: list[float] = []
    for motor, delta in enumerate(signed):
        ripple = 1.0 + 0.015 * profile.vibration_g_rms * det_uniform(seed, index, 10 + motor)
        thrusts.append(max(0.02, (total / 4.0 + delta) * ripple))
    return thrusts


def _pack_open_circuit_voltage(soc: float) -> float:
    clamped = min(1.0, max(0.0, soc))
    return PACK_CELLS * (3.30 + 0.90 * clamped)


def _terminal_voltage(
    config: SimConfig,
    timestamp: float,
    index: int,
    open_circuit: float,
    current: float,
) -> float:
    resistance = R_INT_OHM
    offset = 0.0
    fault = config.fault
    if isinstance(fault, BatteryVoltageSag) and timestamp >= fault.onset_s:
        progress = min(1.0, (timestamp - fault.onset_s) / fault.ramp_s)
        resistance += fault.extra_resistance_ohm * progress
        offset += fault.voltage_offset_v * progress
        offset -= SAG_RIPPLE_V * progress * det_uniform(config.seed, index, 80)
    return max(0.0, open_circuit - current * resistance - offset)


def _position(
    seed: int,
    index: int,
    profile: EnvironmentProfile,
    cycle: int,
    motion: _Kinematics,
) -> tuple[float, float, float]:
    noise_m = 0.05 + 0.20 * profile.vibration_g_rms
    north = cycle * NET_NORTH_M + motion.north_m + noise_m * det_uniform(seed, index, 20)
    east = cycle * NET_EAST_M + motion.east_m + noise_m * det_uniform(seed, index, 21)
    altitude = motion.alt_m + 0.5 * noise_m * det_uniform(seed, index, 22)
    return north, east, altitude


def _apply_sensor_drift(fault: Fault | None, timestamp: float, raw: dict[str, object]) -> None:
    if not isinstance(fault, SensorDrift) or timestamp < fault.start_s:
        return
    value = float(raw[fault.channel])  # type: ignore[arg-type]
    raw[fault.channel] = value + fault.initial_offset + fault.rate_per_s * (timestamp - fault.start_s)
