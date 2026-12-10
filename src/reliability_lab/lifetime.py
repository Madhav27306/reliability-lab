"""Run the simulator until a runner criterion fails, and record cycles to failure.

Failure time is the end of the first sample whose log prefix fails the
criterion, in cycle units. The criterion must be monotonic: a failing prefix
stays failing when more samples are appended. ``min`` floors and ``max``
ceilings are monotonic. The criterion applies to the whole log, not one phase.

A unit that never fails inside ``max_cycles`` is right-censored at that horizon.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from reliability_lab.criteria import Criterion, evaluate_criterion
from reliability_lab.profiles import EnvironmentProfile
from reliability_lab.simulator import CYCLE_DURATION_S, SimConfig, simulate
from reliability_lab.stats import LifeObservation

DUTY_VOLTAGE_FLOOR_V = 14.0
DUTY_HORIZON_CYCLES = 6
DUTY_LEVELS: tuple[float, ...] = (0.40, 0.60, 0.80, 0.95)
THERMAL_CEILING_C = 120.0
THERMAL_HORIZON_CYCLES = 3
THERMAL_SEEDS: tuple[int, ...] = tuple(range(1, 9))

DUTY_STUDY_NOTE = (
    "Duty sweep at 25 C and 0.08 g RMS. "
    f"Failure is battery voltage below {DUTY_VOLTAGE_FLOOR_V:.1f} V. "
    f"Horizon is {DUTY_HORIZON_CYCLES} cycles."
)
THERMAL_STUDY_NOTE = (
    "Built-in max_stress profile, eight seeds. "
    f"Failure is bay temperature above {THERMAL_CEILING_C:.0f} C. "
    f"Horizon is {THERMAL_HORIZON_CYCLES} cycles."
)


@dataclass(frozen=True)
class LifeSpec:
    """One stress group: several seeds, one failure criterion, one horizon."""

    group: str
    stress_axis: str
    stress_value: float
    criterion: Criterion
    profile: str
    seeds: tuple[int, ...]
    max_cycles: int
    environment: EnvironmentProfile | None = None
    sample_rate_hz: float = 10.0

    def __post_init__(self) -> None:
        seeds = tuple(self.seeds)
        object.__setattr__(self, "seeds", seeds)
        if not self.group:
            raise ValueError("life spec group must not be empty")
        if not self.stress_axis:
            raise ValueError("stress_axis must not be empty")
        if not seeds:
            raise ValueError(f"{self.group} has no seeds")
        if any(isinstance(seed, bool) or not isinstance(seed, int) for seed in seeds):
            raise ValueError(f"{self.group} seeds must be ints")
        if self.max_cycles < 1:
            raise ValueError(f"{self.group} max_cycles must be >= 1")
        if self.sample_rate_hz <= 0:
            raise ValueError(f"{self.group} sample_rate_hz must be > 0")
        if self.criterion.phase is not None:
            raise ValueError(f"{self.group} life criterion cannot be limited to one phase")
        if self.environment is not None and self.environment.name != self.profile:
            raise ValueError(
                f"{self.group} profile {self.profile!r} does not match environment {self.environment.name!r}"
            )


def duty_voltage_specs() -> tuple[LifeSpec, ...]:
    """Voltage-floor life test across duty cycle. Low duty often survives the horizon."""

    specs = []
    for duty in DUTY_LEVELS:
        group = f"duty-{duty:.2f}"
        environment = EnvironmentProfile(
            group,
            25.0,
            0.08,
            duty,
            f"Life-test duty {duty:.2f} at 25 C and 0.08 g RMS.",
        )
        specs.append(
            LifeSpec(
                group=group,
                stress_axis="duty_cycle",
                stress_value=duty,
                criterion=Criterion("battery_voltage_v", "min", "ge", DUTY_VOLTAGE_FLOOR_V),
                profile=group,
                environment=environment,
                seeds=(1, 42),
                max_cycles=DUTY_HORIZON_CYCLES,
            )
        )
    return tuple(specs)


def thermal_wearout_specs() -> tuple[LifeSpec, ...]:
    """Temperature-ceiling life test on max_stress. Seeds move the crossing slightly."""

    return (
        LifeSpec(
            group="thermal-max-stress",
            stress_axis="ambient_temp_c",
            stress_value=55.0,
            criterion=Criterion("temperature_c", "max", "le", THERMAL_CEILING_C),
            profile="max_stress",
            seeds=THERMAL_SEEDS,
            max_cycles=THERMAL_HORIZON_CYCLES,
        ),
    )


def run_life_study(specs: Sequence[LifeSpec]) -> tuple[LifeObservation, ...]:
    """Simulate every seed in every spec."""

    if not specs:
        raise ValueError("life study has no specs")
    return tuple(run_life_trial(spec, seed) for spec in specs for seed in spec.seeds)


def run_life_trial(spec: LifeSpec, seed: int) -> LifeObservation:
    """Simulate one unit and score the failure criterion with the runner."""

    if seed not in spec.seeds:
        raise ValueError(f"seed {seed} is not part of {spec.group}")
    records = simulate(
        SimConfig(
            seed=seed,
            profile=spec.profile,
            cycles=spec.max_cycles,
            sample_rate_hz=spec.sample_rate_hz,
            environment=spec.environment,
        )
    )
    length = first_failing_length(records, spec.criterion)
    if length is None:
        cycles = float(spec.max_cycles)
        failed = False
    else:
        dt = 1.0 / spec.sample_rate_hz
        cycles = (float(records[length - 1]["t_s"]) + dt) / CYCLE_DURATION_S
        failed = True
    return LifeObservation(
        group=spec.group,
        stress_axis=spec.stress_axis,
        stress_value=spec.stress_value,
        seed=seed,
        cycles=cycles,
        failed=failed,
    )


def first_failing_length(records: list[dict[str, object]], criterion: Criterion) -> int | None:
    """Smallest prefix length that fails, or None if the full log passes.

    Binary search is valid only for monotonic criteria.
    """

    if not records:
        raise ValueError("log is empty")
    if evaluate_criterion(criterion, records).passed:
        return None
    low = 1
    high = len(records)
    while low < high:
        mid = (low + high) // 2
        if evaluate_criterion(criterion, records[:mid]).passed:
            low = mid + 1
        else:
            high = mid
    return low
