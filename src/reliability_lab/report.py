"""Group simulator and life-test failures by root-cause signature and write the report.

Fault signatures come from a channel-by-channel comparison with a healthy log
of the same seed and profile. Life-test signatures come from which limit the
unit crossed. Censored units are counted and are not failures.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

import matplotlib

matplotlib.use("Agg", force=True)
import matplotlib.pyplot as plt

from reliability_lab.causes import CAUSES, cause_for, signature_for_life_metric
from reliability_lab.faults import BatteryVoltageSag, SensorDrift, ThermalRunaway
from reliability_lab.lifetime import duty_voltage_specs, run_life_trial, thermal_wearout_specs
from reliability_lab.schema import COLUMNS
from reliability_lab.simulator import SimConfig, simulate

# Mean absolute delta above this, in the channel's own units, counts as a move.
# Healthy and faulty logs share a seed, so untouched channels match exactly.
MOVE_THRESHOLD = 1e-3
_INK = "#1f4e79"
_GRID = "#d0d5dd"
_COMPARED_CHANNELS = tuple(
    column.name for column in COLUMNS if column.kind == "float" and column.name != "t_s"
)


@dataclass(frozen=True)
class FailureEvent:
    """One failed unit or one injected fault."""

    signature: str
    source: str
    profile: str
    seed: int
    cycles: float | None
    evidence: str

    def __post_init__(self) -> None:
        cause_for(self.signature)
        if not self.source:
            raise ValueError("failure source must not be empty")
        if not self.evidence:
            raise ValueError("failure evidence must not be empty")
        if self.cycles is not None and (not math.isfinite(self.cycles) or self.cycles <= 0):
            raise ValueError("cycles must be a finite number > 0")
        if isinstance(self.seed, bool) or not isinstance(self.seed, int):
            raise ValueError("seed must be an int")


@dataclass(frozen=True)
class FailureGroup:
    """Every event that shares one signature, plus the mitigation for that signature."""

    signature: str
    title: str
    mechanism: str
    mitigations: tuple[str, ...]
    events: tuple[FailureEvent, ...]

    def __post_init__(self) -> None:
        events = tuple(self.events)
        object.__setattr__(self, "events", events)
        if not events:
            raise ValueError(f"{self.signature} has no failures")
        if any(event.signature != self.signature for event in events):
            raise ValueError(f"{self.signature} group contains another signature")

    @property
    def count(self) -> int:
        return len(self.events)

    def mean_cycles(self) -> float | None:
        times = [event.cycles for event in self.events if event.cycles is not None]
        if not times:
            return None
        return sum(times) / len(times)


@dataclass(frozen=True)
class FailureReport:
    """Grouped failures and the number of life-test units that survived."""

    groups: tuple[FailureGroup, ...]
    censored_units: int

    @property
    def failure_count(self) -> int:
        return sum(group.count for group in self.groups)


def channel_deltas(
    healthy: Sequence[dict[str, object]],
    faulty: Sequence[dict[str, object]],
) -> dict[str, float]:
    """Mean of faulty minus healthy for each compared channel."""

    if len(healthy) != len(faulty) or not healthy:
        raise ValueError("healthy and faulty logs must be non-empty and the same length")
    deltas: dict[str, float] = {}
    count = len(healthy)
    for name in _COMPARED_CHANNELS:
        total = 0.0
        for left, right in zip(healthy, faulty):
            total += float(right[name]) - float(left[name])
        deltas[name] = total / count
    return deltas


def classify_pair(
    healthy: Sequence[dict[str, object]],
    faulty: Sequence[dict[str, object]],
) -> tuple[str, str] | None:
    """Return ``(signature, evidence)`` or None when the logs match.

    Sag, drift, and runaway each move a different set of channels. Anything else
    is ``unclassified``.
    """

    deltas = channel_deltas(healthy, faulty)
    moved = {name: delta for name, delta in deltas.items() if abs(delta) >= MOVE_THRESHOLD}
    if not moved:
        return None
    evidence = "mean delta: " + ", ".join(f"{name} {moved[name]:+.4f}" for name in sorted(moved))
    if set(moved) == {"battery_voltage_v"} and moved["battery_voltage_v"] < 0:
        return "battery_voltage_sag", evidence
    if set(moved) == {"temperature_c"} and moved["temperature_c"] > 0:
        return "thermal_runaway", evidence
    if len(moved) == 1:
        name = next(iter(moved))
        if name not in {"battery_voltage_v", "battery_current_a", "temperature_c"}:
            return "sensor_drift", evidence
    return "unclassified", evidence


def group_events(events: Sequence[FailureEvent]) -> tuple[FailureGroup, ...]:
    """Group events in catalog order. Empty signatures are left out."""

    buckets: dict[str, list[FailureEvent]] = {signature: [] for signature in CAUSES}
    for event in events:
        cause_for(event.signature)
        buckets[event.signature].append(event)
    groups = []
    for signature, cause in CAUSES.items():
        found = buckets[signature]
        if not found:
            continue
        groups.append(
            FailureGroup(
                signature=signature,
                title=cause.title,
                mechanism=cause.mechanism,
                mitigations=cause.mitigations,
                events=tuple(found),
            )
        )
    return tuple(groups)


def build_failure_report() -> FailureReport:
    """Run the fault comparisons and both life studies, then group the failures."""

    fault_events = _fault_events()
    life_events, censored = _life_events()
    return FailureReport(groups=group_events((*fault_events, *life_events)), censored_units=censored)


def render_markdown(report: FailureReport, chart_names: Sequence[str] = ()) -> str:
    """Markdown report. Chart names are paths relative to the markdown file."""

    lines = [
        "# Failure-analysis report",
        "",
        (
            f"{report.failure_count} failures in {len(report.groups)} root-cause signatures. "
            f"{report.censored_units} life-test units stayed inside their limit and are not failures."
        ),
        "",
        "| Signature | Title | Failures | Mean cycles |",
        "| --- | --- | ---: | ---: |",
    ]
    if not report.groups:
        lines.append("| none | No failures | 0 | n/a |")
    for group in report.groups:
        mean = group.mean_cycles()
        mean_text = "n/a" if mean is None else f"{mean:.3f}"
        lines.append(f"| `{group.signature}` | {group.title} | {group.count} | {mean_text} |")
    lines.append("")
    for group in report.groups:
        lines.extend(_group_section(group))
    for name in chart_names:
        lines.append(f"![{_chart_alt(name)}]({name})")
        lines.append("")
    lines.append(
        "Signatures are assigned from the telemetry pattern, not from the name of the injected fault alone. "
        "Life-test units that never cross their limit are censored."
    )
    lines.append("")
    return "\n".join(lines)


def export_report(report: FailureReport, output_dir: Path | str) -> list[Path]:
    """Write ``failure_report.md`` and the signature charts. Returns the paths."""

    directory = Path(output_dir)
    directory.mkdir(parents=True, exist_ok=True)
    charts = export_failure_charts(report, directory)
    markdown = render_markdown(report, [path.name for path in charts])
    report_path = directory / "failure_report.md"
    report_path.write_text(markdown, encoding="utf-8")
    return [report_path, *charts]


def export_failure_charts(report: FailureReport, output_dir: Path | str) -> list[Path]:
    """Bar charts of failure count and, when life times exist, mean cycles."""

    if report.failure_count == 0:
        return []
    directory = Path(output_dir)
    directory.mkdir(parents=True, exist_ok=True)
    written = []
    counts = directory / "failures_by_signature.png"
    plot_signature_counts(report.groups, counts)
    written.append(counts)
    if any(group.mean_cycles() is not None for group in report.groups):
        cycles = directory / "cycles_by_signature.png"
        plot_signature_life(report.groups, cycles)
        written.append(cycles)
    return written


def plot_signature_counts(groups: Sequence[FailureGroup], path: Path | str) -> None:
    """Horizontal bar of how many failures fell in each signature."""

    if not groups:
        raise ValueError("count chart needs at least one signature")
    labels = [group.signature for group in groups]
    counts = [group.count for group in groups]
    fig, ax = _figure(height=0.55 * len(groups) + 1.6)
    ax.barh(labels, counts, color=_INK)
    ax.invert_yaxis()
    ax.set_xlabel("Failures")
    ax.set_title("Failures by root-cause signature")
    _finish(fig, ax, path)


def plot_signature_life(groups: Sequence[FailureGroup], path: Path | str) -> None:
    """Mean cycles to failure for signatures that record a life time."""

    timed = [(group.signature, group.mean_cycles()) for group in groups if group.mean_cycles() is not None]
    if not timed:
        raise ValueError("life chart needs a signature with cycle times")
    labels = [signature for signature, _mean in timed]
    means = [mean for _signature, mean in timed]
    fig, ax = _figure(height=0.55 * len(timed) + 1.6)
    ax.barh(labels, means, color=_INK)
    ax.invert_yaxis()
    ax.set_xlabel("Mean cycles to failure")
    ax.set_title("Life by root-cause signature")
    _finish(fig, ax, path)


def format_report_summary(report: FailureReport) -> str:
    """Short text summary for the CLI."""

    lines = [
        f"failures {report.failure_count}  signatures {len(report.groups)}  censored {report.censored_units}"
    ]
    for group in report.groups:
        lines.append(f"  {group.signature}: {group.count}")
    return "\n".join(lines)


def _fault_events() -> tuple[FailureEvent, ...]:
    healthy = simulate(SimConfig(seed=42, profile="nominal", cycles=1, sample_rate_hz=10.0))
    events = []
    for fault in (BatteryVoltageSag(), SensorDrift(), ThermalRunaway()):
        faulty = simulate(
            SimConfig(seed=42, profile="nominal", cycles=1, sample_rate_hz=10.0, fault=fault)
        )
        classified = classify_pair(healthy, faulty)
        if classified is None:
            raise RuntimeError(f"{fault.mode} did not move any channel")
        signature, evidence = classified
        events.append(
            FailureEvent(
                signature=signature,
                source=f"fault:{fault.mode}",
                profile="nominal",
                seed=42,
                cycles=None,
                evidence=evidence,
            )
        )
    return tuple(events)


def _life_events() -> tuple[tuple[FailureEvent, ...], int]:
    events: list[FailureEvent] = []
    censored = 0
    for spec in (*duty_voltage_specs(), *thermal_wearout_specs()):
        signature = signature_for_life_metric(spec.criterion.metric)
        for seed in spec.seeds:
            observation = run_life_trial(spec, seed)
            if not observation.failed:
                censored += 1
                continue
            events.append(
                FailureEvent(
                    signature=signature,
                    source=f"life:{observation.group}",
                    profile=spec.profile,
                    seed=seed,
                    cycles=observation.cycles,
                    evidence=(
                        f"{observation.group} seed {seed} crossed the limit at "
                        f"{observation.cycles:.3f} cycles"
                    ),
                )
            )
    return tuple(events), censored


def _group_section(group: FailureGroup) -> list[str]:
    lines = [
        f"## {group.title}",
        "",
        f"Signature `{group.signature}`. {group.count} failure{'s' if group.count != 1 else ''}.",
        "",
        group.mechanism,
        "",
        "Evidence:",
        "",
    ]
    shown = group.events[:12]
    for event in shown:
        lines.append(f"- `{event.source}` ({event.profile}, seed {event.seed}): {event.evidence}")
    hidden = group.count - len(shown)
    if hidden:
        lines.append(f"- {hidden} more")
    lines.extend(["", "Mitigations:", ""])
    for step in group.mitigations:
        lines.append(f"- {step}")
    lines.append("")
    return lines


def _chart_alt(name: str) -> str:
    if "cycles" in name:
        return "Mean cycles to failure by root-cause signature"
    return "Failures by root-cause signature"


def _figure(height: float):
    fig, ax = plt.subplots(figsize=(7.2, max(2.8, height)), constrained_layout=True)
    fig.patch.set_facecolor("white")
    ax.set_facecolor("white")
    return fig, ax


def _finish(fig, ax, path: Path | str) -> None:
    ax.grid(True, axis="x", color=_GRID, linewidth=0.6)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    fig.savefig(path, dpi=120)
    plt.close(fig)
