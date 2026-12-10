"""Phase-2 validation plan: performance, reliability, and profile sweeps.

The shipped plan injects no faults. It is the healthy-device spec. Fault
cases used to prove a criterion can fail live in the runner tests.
"""

from __future__ import annotations

from reliability_lab.criteria import Criterion
from reliability_lab.runner import (
    SUITE_ACCELERATED_LIFE,
    SUITE_ENVIRONMENTAL,
    SUITE_PERFORMANCE,
    SUITE_RELIABILITY,
    SUITE_STRESS,
    TestCase,
    TestPlan,
)
from reliability_lab.sweeps import (
    SEED,
    accelerated_life_cases,
    duty_cases,
    temperature_cases,
    vibration_cases,
)

PLAN_NAME = "phase2-validation"


def validation_plan() -> TestPlan:
    """Full phase-2 plan, in suite order."""

    cases = (
        *performance_cases(),
        reliability_case(),
        *temperature_cases(suite=SUITE_ENVIRONMENTAL),
        *vibration_cases(suite=SUITE_ENVIRONMENTAL),
        *duty_cases(suite=SUITE_STRESS),
        stress_profile_case(),
        *accelerated_life_cases(suite=SUITE_ACCELERATED_LIFE),
    )
    return TestPlan(PLAN_NAME, cases)


def performance_cases() -> tuple[TestCase, ...]:
    """One nominal cycle: track, landing, powertrain, and sensors."""

    common = {"suite": SUITE_PERFORMANCE, "profile": "nominal", "seed": SEED, "cycles": 1}
    return (
        TestCase(
            id="perf-cruise-track",
            title="Cruise holds 20 m and 6 m/s",
            criteria=(
                Criterion("samples", "count", "eq", 280, phase="cruise"),
                Criterion("gps_alt_m", "min", "ge", 19.5, phase="cruise"),
                Criterion("gps_alt_m", "max", "le", 20.5, phase="cruise"),
                Criterion("gps_speed_mps", "min", "ge", 5.9, phase="cruise"),
                Criterion("gps_speed_mps", "max", "le", 6.1, phase="cruise"),
            ),
            **common,
        ),
        TestCase(
            id="perf-takeoff-landing",
            title="Takeoff climbs and landing returns to the pad",
            criteria=(
                Criterion("samples", "count", "eq", 80, phase="takeoff"),
                Criterion("samples", "count", "eq", 80, phase="landing"),
                Criterion("gps_alt_m", "max", "ge", 19.0, phase="takeoff"),
                Criterion("gps_alt_m", "max", "ge", 15.0, phase="landing"),
                Criterion("gps_alt_m", "min", "le", 1.0, phase="landing"),
                Criterion("gps_alt_m", "min", "ge", -0.5, phase="cooldown"),
                Criterion("gps_alt_m", "max", "le", 0.5, phase="cooldown"),
            ),
            **common,
        ),
        TestCase(
            id="perf-powertrain",
            title="Nominal pack voltage, current, thrust, and RPM stay in bounds",
            criteria=(
                Criterion("samples", "count", "eq", 600),
                Criterion("battery_voltage_v", "min", "ge", 14.5),
                Criterion("battery_current_a", "mean", "ge", 30.0, phase="takeoff"),
                Criterion("battery_current_a", "mean", "le", 8.0, phase="cooldown"),
                Criterion("motor_thrust_n_1", "mean", "ge", 3.0, phase="cruise"),
                Criterion("motor_thrust_n_1", "mean", "le", 3.8, phase="cruise"),
                Criterion("motor_rpm_1", "max", "le", 12000),
            ),
            **common,
        ),
        TestCase(
            id="perf-imu-and-vibration",
            title="Preflight specific force, maneuver yaw, and vibration RMS",
            criteria=(
                Criterion("imu_accel_z_mps2", "mean", "ge", 9.4, phase="preflight"),
                Criterion("imu_accel_z_mps2", "mean", "le", 10.2, phase="preflight"),
                Criterion("imu_gyro_z_rps", "mean", "ge", 0.28, phase="maneuver"),
                Criterion("imu_gyro_z_rps", "mean", "le", 0.35, phase="maneuver"),
                Criterion("vibration_g", "rms", "ge", 0.05),
                Criterion("vibration_g", "rms", "le", 0.12),
            ),
            **common,
        ),
    )


def reliability_case() -> TestCase:
    """Two nominal cycles: the pack and the bay stay inside endurance limits."""

    return TestCase(
        id="rel-two-cycle-endurance",
        title="Two nominal cycles keep voltage, temperature, and RPM in spec",
        suite=SUITE_RELIABILITY,
        profile="nominal",
        seed=SEED,
        cycles=2,
        criteria=(
            Criterion("samples", "count", "eq", 1200),
            Criterion("samples", "count", "eq", 560, phase="cruise"),
            Criterion("battery_voltage_v", "min", "ge", 14.5),
            Criterion("battery_voltage_v", "final", "ge", 15.0),
            Criterion("temperature_c", "initial", "ge", 24.99),
            Criterion("temperature_c", "initial", "le", 25.01),
            Criterion("temperature_c", "max", "le", 70.0),
            Criterion("temperature_c", "final", "ge", 45.0),
            Criterion("motor_rpm_1", "max", "le", 12000),
            Criterion("vibration_g", "rms", "ge", 0.05),
            Criterion("vibration_g", "rms", "le", 0.12),
            Criterion("gps_speed_mps", "min", "ge", 5.9, phase="cruise"),
        ),
    )


def stress_profile_case() -> TestCase:
    """Built-in max_stress profile: all three axes at once for one cycle."""

    return TestCase(
        id="stress-profile-max_stress",
        title="Built-in max_stress profile still completes the mission",
        suite=SUITE_STRESS,
        profile="max_stress",
        seed=SEED,
        cycles=1,
        criteria=(
            Criterion("samples", "count", "eq", 600),
            Criterion("gps_speed_mps", "min", "ge", 5.9, phase="cruise"),
            Criterion("gps_speed_mps", "max", "le", 6.1, phase="cruise"),
            Criterion("gps_alt_m", "min", "ge", 19.5, phase="cruise"),
            Criterion("gps_alt_m", "max", "le", 20.5, phase="cruise"),
            Criterion("battery_voltage_v", "min", "ge", 13.5),
            Criterion("battery_current_a", "mean", "ge", 40.0, phase="cruise"),
            Criterion("battery_current_a", "mean", "le", 55.0, phase="cruise"),
            Criterion("temperature_c", "initial", "ge", 54.99),
            Criterion("temperature_c", "initial", "le", 55.01),
            Criterion("temperature_c", "max", "ge", 70.0),
            Criterion("temperature_c", "max", "le", 150.0),
            Criterion("motor_rpm_1", "max", "le", 14000),
            Criterion("vibration_g", "rms", "ge", 1.44),
            Criterion("vibration_g", "rms", "le", 1.76),
        ),
    )
