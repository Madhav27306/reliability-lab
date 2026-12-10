"""Stress, environmental, and accelerated-life sweep cases.

Each sweep steps one axis, or the accelerated-life grid steps all three, and
attaches numeric limits for that point. Limits are mission specs for this
simulated vehicle at seed 42 and 10 Hz, not a fit to a single noisy sample.
"""

from __future__ import annotations

import math

from reliability_lab.criteria import Criterion
from reliability_lab.profiles import EnvironmentProfile
from reliability_lab.runner import TestCase
from reliability_lab.simulator import G

TEMPERATURES_C: tuple[float, ...] = (-15.0, 0.0, 25.0, 40.0, 55.0)
VIBRATION_G_RMS: tuple[float, ...] = (0.05, 0.20, 0.50, 1.00, 1.60)
DUTY_CYCLES: tuple[float, ...] = (0.30, 0.45, 0.60, 0.75, 0.90)

# Cruise-current and per-motor thrust windows at the duty steps above.
# Nominal vibration and 25 C. The windows sit around the scripted load, wide
# enough for the small thrust ripple and narrow enough that a neighboring
# duty step does not pass.
DUTY_CURRENT_A: dict[float, tuple[float, float]] = {
    0.30: (13.5, 16.5),
    0.45: (20.0, 24.0),
    0.60: (26.5, 31.5),
    0.75: (33.0, 39.0),
    0.90: (40.0, 46.0),
}
DUTY_THRUST_N: dict[float, tuple[float, float]] = {
    0.30: (1.85, 2.25),
    0.45: (2.75, 3.35),
    0.60: (3.70, 4.45),
    0.75: (4.60, 5.55),
    0.90: (5.55, 6.70),
}

LIFE_TEMPERATURES_C: tuple[float, ...] = (40.0, 55.0)
LIFE_VIBRATION_G_RMS: tuple[float, ...] = (0.80, 1.60)
LIFE_DUTY_CYCLES: tuple[float, ...] = (0.75, 0.95)
LIFE_CYCLES = 3

HELD_AMBIENT_C = 25.0
HELD_VIBRATION_G = 0.08
HELD_DUTY = 0.50
SEED = 42
RATE_HZ = 10.0


def temperature_cases(*, suite: str) -> tuple[TestCase, ...]:
    """Ambient sweep with vibration and duty held at the nominal point."""

    cases = []
    for ambient in TEMPERATURES_C:
        name = f"env-temp-{_signed(ambient)}c"
        cases.append(
            _case(
                case_id=name,
                title=f"Ambient {ambient:.0f} C with nominal vibration and duty",
                suite=suite,
                ambient=ambient,
                vibration=HELD_VIBRATION_G,
                duty=HELD_DUTY,
                description=f"Temperature sweep point at {ambient:.0f} C.",
                criteria=_temperature_criteria(ambient),
            )
        )
    return tuple(cases)


def vibration_cases(*, suite: str) -> tuple[TestCase, ...]:
    """Vibration-RMS sweep with ambient and duty held at the nominal point."""

    cases = []
    for vibration in VIBRATION_G_RMS:
        name = f"env-vib-{vibration:.2f}g"
        cases.append(
            _case(
                case_id=name,
                title=f"Vibration {vibration:.2f} g RMS at 25 C and duty 0.50",
                suite=suite,
                ambient=HELD_AMBIENT_C,
                vibration=vibration,
                duty=HELD_DUTY,
                description=f"Vibration sweep point at {vibration:.2f} g RMS.",
                criteria=_vibration_criteria(vibration),
            )
        )
    return tuple(cases)


def duty_cases(*, suite: str) -> tuple[TestCase, ...]:
    """Duty-cycle sweep with ambient and vibration held at the nominal point."""

    cases = []
    for duty in DUTY_CYCLES:
        name = f"stress-duty-{duty:.2f}"
        current_low, current_high = DUTY_CURRENT_A[duty]
        thrust_low, thrust_high = DUTY_THRUST_N[duty]
        cases.append(
            _case(
                case_id=name,
                title=f"Duty cycle {duty:.2f} at 25 C and 0.08 g RMS",
                suite=suite,
                ambient=HELD_AMBIENT_C,
                vibration=HELD_VIBRATION_G,
                duty=duty,
                description=f"Duty-cycle sweep point at {duty:.2f} of maximum thrust.",
                criteria=_duty_criteria(current_low, current_high, thrust_low, thrust_high),
            )
        )
    return tuple(cases)


def accelerated_life_cases(*, suite: str) -> tuple[TestCase, ...]:
    """Combined hot, high-vibration, high-duty corners run for three cycles."""

    cases = []
    for ambient in LIFE_TEMPERATURES_C:
        for vibration in LIFE_VIBRATION_G_RMS:
            for duty in LIFE_DUTY_CYCLES:
                name = f"life-t{ambient:.0f}-v{vibration:.2f}-d{duty:.2f}"
                cases.append(
                    _case(
                        case_id=name,
                        title=(
                            f"Accelerated life at {ambient:.0f} C, {vibration:.2f} g RMS, "
                            f"duty {duty:.2f}, {LIFE_CYCLES} cycles"
                        ),
                        suite=suite,
                        ambient=ambient,
                        vibration=vibration,
                        duty=duty,
                        description=(
                            "Accelerated-life corner: elevated temperature, vibration, and duty "
                            f"for {LIFE_CYCLES} flight cycles."
                        ),
                        criteria=_life_criteria(ambient, vibration),
                        cycles=LIFE_CYCLES,
                    )
                )
    return tuple(cases)


def _case(
    *,
    case_id: str,
    title: str,
    suite: str,
    ambient: float,
    vibration: float,
    duty: float,
    description: str,
    criteria: tuple[Criterion, ...],
    cycles: int = 1,
) -> TestCase:
    environment = EnvironmentProfile(case_id, ambient, vibration, duty, description)
    return TestCase(
        id=case_id,
        title=title,
        suite=suite,
        criteria=criteria,
        profile=environment.name,
        environment=environment,
        seed=SEED,
        cycles=cycles,
        sample_rate_hz=RATE_HZ,
    )


def _temperature_criteria(ambient: float) -> tuple[Criterion, ...]:
    return (
        Criterion("samples", "count", "eq", 600),
        Criterion("temperature_c", "initial", "ge", ambient - 0.01),
        Criterion("temperature_c", "initial", "le", ambient + 0.01),
        Criterion("temperature_c", "min", "ge", ambient - 0.01),
        Criterion("temperature_c", "max", "ge", ambient + 10.0),
        Criterion("temperature_c", "max", "le", ambient + 25.0),
        Criterion("temperature_c", "mean", "ge", ambient + 5.0),
        Criterion("temperature_c", "mean", "le", ambient + 20.0),
        Criterion("battery_voltage_v", "min", "ge", 14.5),
        Criterion("vibration_g", "rms", "ge", 0.072),
        Criterion("vibration_g", "rms", "le", 0.088),
        Criterion("battery_current_a", "mean", "ge", 22.0, phase="cruise"),
        Criterion("battery_current_a", "mean", "le", 26.0, phase="cruise"),
    )


def _vibration_criteria(vibration: float) -> tuple[Criterion, ...]:
    peak = math.sqrt(3.0) * vibration * G + 0.01
    return (
        Criterion("samples", "count", "eq", 600),
        Criterion("vibration_g", "rms", "ge", vibration * 0.90),
        Criterion("vibration_g", "rms", "le", vibration * 1.10),
        Criterion("imu_accel_z_mps2", "abs_max_dev", "le", peak, reference=G),
        Criterion("temperature_c", "initial", "ge", HELD_AMBIENT_C - 0.01),
        Criterion("temperature_c", "initial", "le", HELD_AMBIENT_C + 0.01),
        Criterion("battery_current_a", "mean", "ge", 22.0, phase="cruise"),
        Criterion("battery_current_a", "mean", "le", 26.0, phase="cruise"),
        Criterion("battery_voltage_v", "min", "ge", 14.5),
    )


def _duty_criteria(
    current_low: float,
    current_high: float,
    thrust_low: float,
    thrust_high: float,
) -> tuple[Criterion, ...]:
    return (
        Criterion("samples", "count", "eq", 600),
        Criterion("battery_current_a", "mean", "ge", current_low, phase="cruise"),
        Criterion("battery_current_a", "mean", "le", current_high, phase="cruise"),
        Criterion("motor_thrust_n_1", "mean", "ge", thrust_low, phase="cruise"),
        Criterion("motor_thrust_n_1", "mean", "le", thrust_high, phase="cruise"),
        Criterion("battery_voltage_v", "min", "ge", 13.5),
        Criterion("motor_rpm_1", "max", "le", 14000),
        Criterion("temperature_c", "initial", "ge", HELD_AMBIENT_C - 0.01),
        Criterion("temperature_c", "initial", "le", HELD_AMBIENT_C + 0.01),
        Criterion("vibration_g", "rms", "ge", 0.072),
        Criterion("vibration_g", "rms", "le", 0.088),
        Criterion("gps_speed_mps", "min", "ge", 5.9, phase="cruise"),
        Criterion("gps_speed_mps", "max", "le", 6.1, phase="cruise"),
    )


def _life_criteria(ambient: float, vibration: float) -> tuple[Criterion, ...]:
    return (
        Criterion("samples", "count", "eq", 1800),
        Criterion("samples", "count", "eq", 840, phase="cruise"),
        Criterion("gps_speed_mps", "min", "ge", 5.9, phase="cruise"),
        Criterion("gps_speed_mps", "max", "le", 6.1, phase="cruise"),
        Criterion("gps_alt_m", "min", "ge", 19.5, phase="cruise"),
        Criterion("gps_alt_m", "max", "le", 20.5, phase="cruise"),
        Criterion("battery_voltage_v", "min", "ge", 12.0),
        Criterion("battery_voltage_v", "final", "ge", 14.0),
        Criterion("temperature_c", "initial", "ge", ambient - 0.01),
        Criterion("temperature_c", "initial", "le", ambient + 0.01),
        Criterion("temperature_c", "max", "ge", ambient + 45.0),
        Criterion("temperature_c", "max", "le", 150.0),
        Criterion("motor_rpm_1", "max", "le", 14000),
        Criterion("vibration_g", "rms", "ge", vibration * 0.90),
        Criterion("vibration_g", "rms", "le", vibration * 1.10),
    )


def _signed(value: float) -> str:
    number = abs(value)
    text = f"{number:.0f}"
    return f"m{text}" if value < 0 else f"p{text}"
