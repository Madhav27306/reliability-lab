"""Explicit pass/fail checks applied to one telemetry log."""

from __future__ import annotations

import math
from dataclasses import dataclass

from reliability_lab.schema import COLUMNS_BY_NAME, PHASES

STATISTICS = ("min", "max", "mean", "rms", "initial", "final", "count", "abs_max_dev")
COMPARISONS = ("ge", "le", "gt", "lt", "eq")
COMPARISON_SYMBOLS = {"ge": ">=", "le": "<=", "gt": ">", "lt": "<", "eq": "=="}


@dataclass(frozen=True)
class Criterion:
    """One numeric limit on a telemetry statistic.

    ``metric`` is a float schema field, or ``samples`` when ``statistic`` is
    ``count``. ``phase`` restricts the check to one flight phase. ``eq`` passes
    when the absolute error is within ``tolerance``.
    """

    metric: str
    statistic: str
    comparison: str
    limit: float
    phase: str | None = None
    reference: float | None = None
    tolerance: float = 0.0

    def __post_init__(self) -> None:
        if self.statistic not in STATISTICS:
            known = ", ".join(STATISTICS)
            raise ValueError(f"unknown statistic {self.statistic!r}; expected one of: {known}")
        if self.comparison not in COMPARISONS:
            known = ", ".join(COMPARISONS)
            raise ValueError(f"unknown comparison {self.comparison!r}; expected one of: {known}")
        if self.phase is not None and self.phase not in PHASES:
            raise ValueError(f"unknown phase {self.phase!r}")
        if self.tolerance < 0:
            raise ValueError("tolerance must be >= 0")
        if self.statistic == "count":
            if self.metric != "samples":
                raise ValueError("count applies only to the samples metric")
            return
        column = COLUMNS_BY_NAME.get(self.metric)
        if column is None or column.kind != "float":
            raise ValueError(f"metric {self.metric!r} is not a float telemetry field")
        if self.statistic == "abs_max_dev" and self.reference is None:
            raise ValueError("abs_max_dev requires a reference value")

    def label(self) -> str:
        """Short text of the limit, without the observed value."""

        where = f" during {self.phase}" if self.phase else ""
        symbol = COMPARISON_SYMBOLS[self.comparison]
        if self.statistic == "count":
            left = f"sample count{where}"
        elif self.statistic == "abs_max_dev":
            left = f"max |{self.metric} - {self.reference:g}|{where}"
        else:
            left = f"{self.statistic}({self.metric}){where}"
        tolerance = ""
        if self.comparison == "eq" and self.tolerance:
            tolerance = f" +/- {self.tolerance:g}"
        return f"{left} {symbol} {self.limit:g}{tolerance}"


@dataclass(frozen=True)
class CheckResult:
    """Outcome of one criterion against one log."""

    metric: str
    statistic: str
    phase: str | None
    comparison: str
    limit: float
    observed: float
    passed: bool
    detail: str


def evaluate_criterion(criterion: Criterion, records: list[dict[str, object]]) -> CheckResult:
    """Score one criterion. An empty phase window fails the check."""

    selected = [record for record in records if criterion.phase is None or record["phase"] == criterion.phase]
    if not selected:
        return _result(criterion, float("nan"), passed=False, detail=f"{criterion.label()}; no samples")
    observed = _statistic(criterion, selected)
    passed = _compare(observed, criterion.comparison, criterion.limit, criterion.tolerance)
    detail = f"{criterion.label()}; observed {_format_observed(observed, criterion.statistic)}"
    return _result(criterion, observed, passed, detail)


def _result(criterion: Criterion, observed: float, passed: bool, detail: str) -> CheckResult:
    return CheckResult(
        metric=criterion.metric,
        statistic=criterion.statistic,
        phase=criterion.phase,
        comparison=criterion.comparison,
        limit=criterion.limit,
        observed=observed,
        passed=passed,
        detail=detail,
    )


def _statistic(criterion: Criterion, records: list[dict[str, object]]) -> float:
    if criterion.statistic == "count":
        return float(len(records))
    values = [float(record[criterion.metric]) for record in records]
    if criterion.statistic == "min":
        return min(values)
    if criterion.statistic == "max":
        return max(values)
    if criterion.statistic == "mean":
        return sum(values) / len(values)
    if criterion.statistic == "rms":
        return math.sqrt(sum(value * value for value in values) / len(values))
    if criterion.statistic == "initial":
        return values[0]
    if criterion.statistic == "final":
        return values[-1]
    if criterion.statistic == "abs_max_dev":
        reference = float(criterion.reference)
        return max(abs(value - reference) for value in values)
    raise ValueError(f"unknown statistic {criterion.statistic!r}")


def _compare(observed: float, comparison: str, limit: float, tolerance: float) -> bool:
    if not math.isfinite(observed):
        return False
    if comparison == "ge":
        return observed >= limit
    if comparison == "le":
        return observed <= limit
    if comparison == "gt":
        return observed > limit
    if comparison == "lt":
        return observed < limit
    if comparison == "eq":
        return abs(observed - limit) <= tolerance
    raise ValueError(f"unknown comparison {comparison!r}")


def _format_observed(value: float, statistic: str) -> str:
    if statistic == "count":
        return str(int(round(value)))
    return f"{value:.4f}"
