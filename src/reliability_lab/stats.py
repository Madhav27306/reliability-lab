"""Failure-rate, mean life, and Weibull summaries for life-test observations.

Cycles are in flight-cycle units (one cycle is 60 seconds of simulated flight).
A right-censored unit survived the horizon, so it has ``failed=False`` and
``cycles`` equal to that horizon.

``unit_failure_fraction`` is failures divided by units.
``failures_per_cycle`` is failures divided by total time on test.
``mean_cycles_to_failure`` is the arithmetic mean of the failed units only.
The Weibull fit is a median-rank regression (a Weibull probability plot),
using adjusted ranks when some units are censored. Shape (beta) and scale
(eta) are in the same cycle units. The fitted mean is ``eta * gamma(1 + 1/beta)``.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Sequence


@dataclass(frozen=True)
class LifeObservation:
    """One unit's time on test."""

    group: str
    stress_axis: str
    stress_value: float
    seed: int
    cycles: float
    failed: bool

    def __post_init__(self) -> None:
        if not self.group:
            raise ValueError("group must not be empty")
        if not self.stress_axis:
            raise ValueError("stress_axis must not be empty")
        if not math.isfinite(self.stress_value):
            raise ValueError("stress_value must be finite")
        if not math.isfinite(self.cycles) or self.cycles <= 0:
            raise ValueError("cycles must be a finite number > 0")
        if not isinstance(self.failed, bool):
            raise ValueError("failed must be a bool")
        if isinstance(self.seed, bool) or not isinstance(self.seed, int):
            raise ValueError("seed must be an int")


@dataclass(frozen=True)
class WeibullFit:
    """Median-rank Weibull fit. Shape is beta, scale is eta in cycles."""

    shape: float
    scale: float
    mean_cycles: float
    n_failures: int
    r_squared: float


@dataclass(frozen=True)
class GroupSummary:
    """Lifetime summary for one stress group."""

    group: str
    stress_axis: str
    stress_value: float
    units: int
    failures: int
    censored: int
    unit_failure_fraction: float
    failures_per_cycle: float
    total_cycles: float
    mean_cycles_to_failure: float | None
    weibull: WeibullFit | None


def unit_failure_fraction(observations: Sequence[LifeObservation]) -> float:
    """Failures divided by the number of units."""

    _require_observations(observations)
    return sum(1 for obs in observations if obs.failed) / len(observations)


def failures_per_cycle(observations: Sequence[LifeObservation]) -> float:
    """Failures divided by total time on test, in failures per cycle."""

    _require_observations(observations)
    return sum(1 for obs in observations if obs.failed) / sum(obs.cycles for obs in observations)


def mean_cycles_to_failure(observations: Sequence[LifeObservation]) -> float | None:
    """Arithmetic mean of failure times. None when every unit is censored."""

    _require_observations(observations)
    times = [obs.cycles for obs in observations if obs.failed]
    if not times:
        return None
    return sum(times) / len(times)


def fit_weibull(observations: Sequence[LifeObservation]) -> WeibullFit | None:
    """Fit a Weibull from the probability plot. None when the slope is undefined.

    At least three failures at different times are required. Two points always
    define a line, including a near-vertical one from a one-sample time
    difference, so those fits are omitted.
    """

    _require_observations(observations)
    points = weibull_points(observations)
    if len(points) < 3:
        return None
    xs = [math.log(time) for time, _fraction in points]
    ys = [math.log(-math.log(1.0 - fraction)) for _time, fraction in points]
    if len(set(xs)) < 2:
        return None
    fitted = _linreg(xs, ys)
    if fitted is None:
        return None
    slope, intercept, r_squared = fitted
    if not math.isfinite(slope) or slope <= 0:
        return None
    scale = math.exp(-intercept / slope)
    shape = slope
    if not (math.isfinite(scale) and scale > 0 and math.isfinite(shape)):
        return None
    mean = scale * math.gamma(1.0 + 1.0 / shape)
    if not math.isfinite(mean):
        return None
    return WeibullFit(
        shape=shape,
        scale=scale,
        mean_cycles=mean,
        n_failures=len(points),
        r_squared=r_squared,
    )


def weibull_points(observations: Sequence[LifeObservation]) -> list[tuple[float, float]]:
    """Return ``(cycles, median-rank F)`` for each failure, in time order."""

    _require_observations(observations)
    ordered = sorted(observations, key=lambda obs: (obs.cycles, 0 if obs.failed else 1))
    count = len(ordered)
    rank = 0.0
    points: list[tuple[float, float]] = []
    for index, obs in enumerate(ordered):
        if not obs.failed:
            continue
        remaining = count - index
        rank = rank + (count + 1.0 - rank) / (1.0 + remaining)
        fraction = (rank - 0.3) / (count + 0.4)
        if obs.cycles > 0 and 0.0 < fraction < 1.0:
            points.append((obs.cycles, fraction))
    return points


def summarize(observations: Sequence[LifeObservation]) -> tuple[GroupSummary, ...]:
    """Summarize each group in the order it first appears."""

    _require_observations(observations)
    order: list[str] = []
    buckets: dict[str, list[LifeObservation]] = {}
    for obs in observations:
        if obs.group not in buckets:
            order.append(obs.group)
            buckets[obs.group] = []
        buckets[obs.group].append(obs)
    return tuple(_summarize_group(name, buckets[name]) for name in order)


def format_life_summary(summaries: Sequence[GroupSummary]) -> str:
    """Fixed-width text table. Missing means and fits are ``n/a``."""

    if not summaries:
        raise ValueError("no group summaries")
    lines = [
        f"{'group':<20} {'units':>5} {'failed':>6} {'cens':>5} "
        f"{'fail_frac':>9} {'per_cycle':>10} {'mean_ctf':>10} {'w_shape':>10} {'w_scale':>10}"
    ]
    for summary in summaries:
        mean = "n/a" if summary.mean_cycles_to_failure is None else f"{summary.mean_cycles_to_failure:.3f}"
        if summary.weibull is None:
            shape = "n/a"
            scale = "n/a"
        else:
            shape = f"{summary.weibull.shape:.3f}"
            scale = f"{summary.weibull.scale:.3f}"
        lines.append(
            f"{summary.group:<20} {summary.units:5d} {summary.failures:6d} {summary.censored:5d} "
            f"{summary.unit_failure_fraction:9.3f} {summary.failures_per_cycle:10.4f} "
            f"{mean:>10} {shape:>10} {scale:>10}"
        )
    return "\n".join(lines)


def _summarize_group(name: str, observations: list[LifeObservation]) -> GroupSummary:
    axes = {obs.stress_axis for obs in observations}
    values = {obs.stress_value for obs in observations}
    if len(axes) != 1 or len(values) != 1:
        raise ValueError(f"group {name!r} mixes stress axis or stress value")
    failures = sum(1 for obs in observations if obs.failed)
    return GroupSummary(
        group=name,
        stress_axis=next(iter(axes)),
        stress_value=next(iter(values)),
        units=len(observations),
        failures=failures,
        censored=len(observations) - failures,
        unit_failure_fraction=unit_failure_fraction(observations),
        failures_per_cycle=failures_per_cycle(observations),
        total_cycles=sum(obs.cycles for obs in observations),
        mean_cycles_to_failure=mean_cycles_to_failure(observations),
        weibull=fit_weibull(observations),
    )


def _require_observations(observations: Sequence[LifeObservation]) -> None:
    if not observations:
        raise ValueError("no life observations")


def _linreg(xs: list[float], ys: list[float]) -> tuple[float, float, float] | None:
    count = len(xs)
    mean_x = sum(xs) / count
    mean_y = sum(ys) / count
    variance = sum((x - mean_x) ** 2 for x in xs)
    if variance <= 1e-18:
        return None
    covariance = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys))
    slope = covariance / variance
    intercept = mean_y - slope * mean_x
    ss_tot = sum((y - mean_y) ** 2 for y in ys)
    ss_res = sum((y - (intercept + slope * x)) ** 2 for x, y in zip(xs, ys))
    r_squared = 1.0 if ss_tot <= 1e-18 else 1.0 - ss_res / ss_tot
    return slope, intercept, r_squared
