"""Export lifetime trend and Weibull charts with matplotlib."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Sequence

import matplotlib

matplotlib.use("Agg", force=True)
import matplotlib.pyplot as plt

from reliability_lab.stats import GroupSummary, LifeObservation, weibull_points

AXIS_LABELS = {
    "duty_cycle": "Duty cycle",
    "ambient_temp_c": "Ambient temperature (C)",
    "vibration_g_rms": "Vibration (g RMS)",
}

_INK = "#1f4e79"
_ACCENT = "#c45c26"
_GRID = "#d0d5dd"


def export_life_charts(
    summaries: Sequence[GroupSummary],
    observations: Sequence[LifeObservation],
    output_dir: Path | str,
    stem: str,
) -> list[Path]:
    """Write the trend charts, and a Weibull chart when a group has a fit.

    The cycles chart is written when at least two groups have a mean.
    The failure-rate chart is written when there are at least two groups.
    The Weibull chart uses the fitted group with the most failures.
    """

    if not summaries:
        raise ValueError("no group summaries to plot")
    directory = Path(output_dir)
    directory.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []

    means = [summary for summary in summaries if summary.mean_cycles_to_failure is not None]
    if len(means) >= 2:
        path = directory / f"{stem}_cycles_to_failure.png"
        plot_cycles_to_failure(means, path)
        written.append(path)
    if len(summaries) >= 2:
        path = directory / f"{stem}_failure_rate.png"
        plot_failure_rate(summaries, path)
        written.append(path)

    fitted = [summary for summary in summaries if summary.weibull is not None]
    if fitted:
        chosen = max(fitted, key=lambda summary: (summary.weibull.n_failures, summary.group))  # type: ignore[union-attr]
        group_obs = [obs for obs in observations if obs.group == chosen.group]
        path = directory / f"{stem}_weibull.png"
        plot_weibull(group_obs, chosen, path)
        written.append(path)
    if not written:
        raise ValueError("life charts need two groups or a Weibull fit")
    return written


def plot_cycles_to_failure(summaries: Sequence[GroupSummary], path: Path | str) -> None:
    """Mean cycles to failure against the stress value."""

    points = [summary for summary in summaries if summary.mean_cycles_to_failure is not None]
    if len(points) < 2:
        raise ValueError("cycles-to-failure chart needs two groups with failures")
    ordered = sorted(points, key=lambda summary: summary.stress_value)
    fig, ax = _figure()
    ax.plot(
        [summary.stress_value for summary in ordered],
        [summary.mean_cycles_to_failure for summary in ordered],
        color=_INK,
        marker="o",
        linewidth=1.8,
        markersize=6,
    )
    ax.set_xlabel(_axis_label(ordered))
    ax.set_ylabel("Mean cycles to failure")
    ax.set_title("Mean cycles to failure")
    _finish(fig, ax, path)


def plot_failure_rate(summaries: Sequence[GroupSummary], path: Path | str) -> None:
    """Unit failure fraction and failures per cycle against the stress value."""

    if len(summaries) < 2:
        raise ValueError("failure-rate chart needs two groups")
    ordered = sorted(summaries, key=lambda summary: summary.stress_value)
    fig, ax = _figure()
    xs = [summary.stress_value for summary in ordered]
    ax.plot(
        xs,
        [summary.unit_failure_fraction for summary in ordered],
        color=_INK,
        marker="o",
        linewidth=1.8,
        markersize=6,
        label="Unit failure fraction",
    )
    ax.plot(
        xs,
        [summary.failures_per_cycle for summary in ordered],
        color=_ACCENT,
        marker="s",
        linewidth=1.8,
        markersize=5,
        label="Failures per cycle",
    )
    ax.set_xlabel(_axis_label(ordered))
    ax.set_ylabel("Failure rate")
    ax.set_title("Failure rate versus stress")
    highest = max(
        max(summary.unit_failure_fraction for summary in ordered),
        max(summary.failures_per_cycle for summary in ordered),
    )
    ax.set_ylim(-0.05, max(1.05, highest * 1.15))
    ax.legend(frameon=False)
    _finish(fig, ax, path)


def plot_weibull(observations: Sequence[LifeObservation], summary: GroupSummary, path: Path | str) -> None:
    """Weibull probability plot with the fitted line."""

    if summary.weibull is None:
        raise ValueError(f"{summary.group} has no Weibull fit")
    points = weibull_points(observations)
    if len(points) < 3:
        raise ValueError(f"{summary.group} does not have three failure plotting positions")
    xs = [math.log(time) for time, _fraction in points]
    ys = [math.log(-math.log(1.0 - fraction)) for _time, fraction in points]
    fit = summary.weibull
    x_line = [min(xs), max(xs)]
    y_line = [fit.shape * x - fit.shape * math.log(fit.scale) for x in x_line]
    fig, ax = _figure()
    ax.scatter(xs, ys, color=_INK, s=28, zorder=3, label="Failures")
    ax.plot(x_line, y_line, color=_ACCENT, linewidth=1.8, label=f"beta={fit.shape:.2f}, eta={fit.scale:.2f}")
    ax.set_xlabel("ln(cycles to failure)")
    ax.set_ylabel("ln(-ln(1-F))")
    ax.set_title(f"Weibull plot: {summary.group}")
    ax.legend(frameon=False)
    _finish(fig, ax, path)


def _figure():
    fig, ax = plt.subplots(figsize=(7.2, 4.4), constrained_layout=True)
    fig.patch.set_facecolor("white")
    ax.set_facecolor("white")
    return fig, ax


def _finish(fig, ax, path: Path | str) -> None:
    ax.grid(True, color=_GRID, linewidth=0.6)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    fig.savefig(path, dpi=120)
    plt.close(fig)


def _axis_label(summaries: Sequence[GroupSummary]) -> str:
    axes = {summary.stress_axis for summary in summaries}
    if len(axes) == 1:
        axis = next(iter(axes))
        return AXIS_LABELS.get(axis, axis)
    return "Stress"
