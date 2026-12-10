"""Failure rate, mean life, and the Weibull probability-plot fit."""

import math

import pytest

from reliability_lab.stats import (
    LifeObservation,
    failures_per_cycle,
    fit_weibull,
    format_life_summary,
    mean_cycles_to_failure,
    summarize,
    unit_failure_fraction,
    weibull_points,
)


def _obs(cycles: float, failed: bool = True, group: str = "g", stress: float = 1.0, seed: int = 1) -> LifeObservation:
    return LifeObservation(
        group=group,
        stress_axis="duty_cycle",
        stress_value=stress,
        seed=seed,
        cycles=cycles,
        failed=failed,
    )


def test_failure_fraction_rate_and_mean() -> None:
    observations = (
        _obs(2.0, failed=True, seed=1),
        _obs(4.0, failed=True, seed=2),
        _obs(5.0, failed=False, seed=3),
    )
    assert unit_failure_fraction(observations) == pytest.approx(2 / 3)
    assert failures_per_cycle(observations) == pytest.approx(2 / 11)
    assert mean_cycles_to_failure(observations) == pytest.approx(3.0)
    summary = summarize(observations)[0]
    assert summary.failures == 2
    assert summary.censored == 1
    assert summary.total_cycles == pytest.approx(11.0)


def test_mean_is_absent_when_every_unit_is_censored() -> None:
    observations = (_obs(6.0, failed=False, seed=1), _obs(6.0, failed=False, seed=2))
    assert mean_cycles_to_failure(observations) is None
    assert unit_failure_fraction(observations) == 0.0
    assert failures_per_cycle(observations) == 0.0
    assert summarize(observations)[0].weibull is None


def test_weibull_recovers_shape_and_scale_on_median_ranks() -> None:
    shape = 1.7
    scale = 4.0
    count = 8
    observations = []
    for index in range(1, count + 1):
        fraction = (index - 0.3) / (count + 0.4)
        time = scale * (-math.log(1.0 - fraction)) ** (1.0 / shape)
        observations.append(_obs(time, seed=index))
    points = weibull_points(observations)
    assert points[0][1] == pytest.approx((1 - 0.3) / (count + 0.4))
    assert points[-1][1] == pytest.approx((count - 0.3) / (count + 0.4))
    fit = fit_weibull(observations)
    assert fit is not None
    assert fit.shape == pytest.approx(shape, rel=1e-6)
    assert fit.scale == pytest.approx(scale, rel=1e-6)
    assert fit.mean_cycles == pytest.approx(scale * math.gamma(1.0 + 1.0 / shape), rel=1e-6)
    assert fit.r_squared == pytest.approx(1.0, abs=1e-9)


def test_two_failures_are_not_enough_for_a_weibull() -> None:
    assert fit_weibull((_obs(1.0, seed=1), _obs(2.0, seed=2))) is None


def test_identical_failure_times_have_no_weibull_slope() -> None:
    observations = tuple(_obs(3.0, seed=seed) for seed in range(4))
    assert fit_weibull(observations) is None
    summary = summarize(observations)[0]
    assert summary.mean_cycles_to_failure == pytest.approx(3.0)
    assert summary.unit_failure_fraction == 1.0
    text = format_life_summary((summary,))
    assert "n/a" in text
    assert "3.000" in text


def test_censored_unit_still_allows_a_fit() -> None:
    shape = 2.2
    scale = 6.0
    count = 6
    observations = []
    for index in range(1, count + 1):
        fraction = (index - 0.3) / (count + 0.4)
        time = scale * (-math.log(1.0 - fraction)) ** (1.0 / shape)
        observations.append(_obs(time, seed=index))
    observations.append(_obs(30.0, failed=False, seed=99))
    fit = fit_weibull(observations)
    assert fit is not None
    assert fit.shape > 1.0
    assert fit.scale > 0.0


def test_empty_observations_are_rejected() -> None:
    with pytest.raises(ValueError, match="no life observations"):
        summarize(())
    with pytest.raises(ValueError, match="cycles"):
        _obs(0.0)


def test_mixed_stress_in_one_group_is_rejected() -> None:
    with pytest.raises(ValueError, match="mixes stress"):
        summarize((_obs(1.0, stress=0.4, seed=1), _obs(2.0, stress=0.8, seed=2)))
