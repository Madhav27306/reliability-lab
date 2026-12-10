"""Execute a validation plan against the simulator and collect pass/fail results."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass

from reliability_lab.criteria import CheckResult, Criterion, evaluate_criterion
from reliability_lab.faults import Fault
from reliability_lab.profiles import EnvironmentProfile
from reliability_lab.simulator import SimConfig, simulate

SUITE_PERFORMANCE = "performance"
SUITE_RELIABILITY = "reliability"
SUITE_ENVIRONMENTAL = "environmental"
SUITE_STRESS = "stress"
SUITE_ACCELERATED_LIFE = "accelerated_life"
PLAN_SUITES = (
    SUITE_PERFORMANCE,
    SUITE_RELIABILITY,
    SUITE_ENVIRONMENTAL,
    SUITE_STRESS,
    SUITE_ACCELERATED_LIFE,
)


@dataclass(frozen=True)
class TestCase:
    """One simulator run plus the criteria that decide pass or fail."""

    __test__ = False

    id: str
    title: str
    suite: str
    criteria: tuple[Criterion, ...]
    profile: str = "nominal"
    environment: EnvironmentProfile | None = None
    seed: int = 42
    cycles: int = 1
    sample_rate_hz: float = 10.0
    fault: Fault | None = None

    def __post_init__(self) -> None:
        criteria = tuple(self.criteria)
        object.__setattr__(self, "criteria", criteria)
        if not self.id:
            raise ValueError("test case id must not be empty")
        if not self.title:
            raise ValueError(f"{self.id} is missing a title")
        if self.suite not in PLAN_SUITES:
            known = ", ".join(PLAN_SUITES)
            raise ValueError(f"{self.id} has unknown suite {self.suite!r}; expected one of: {known}")
        if not criteria:
            raise ValueError(f"{self.id} has no pass/fail criteria")
        if self.cycles < 1:
            raise ValueError(f"{self.id} cycles must be >= 1")
        if self.sample_rate_hz <= 0:
            raise ValueError(f"{self.id} sample_rate_hz must be > 0")
        if isinstance(self.seed, bool) or not isinstance(self.seed, int):
            raise ValueError(f"{self.id} seed must be an int")
        if self.environment is not None and self.environment.name != self.profile:
            raise ValueError(
                f"{self.id} profile {self.profile!r} does not match environment {self.environment.name!r}"
            )


@dataclass(frozen=True)
class TestPlan:
    """Ordered validation cases. Ids are unique."""

    __test__ = False

    name: str
    cases: tuple[TestCase, ...]

    def __post_init__(self) -> None:
        cases = tuple(self.cases)
        object.__setattr__(self, "cases", cases)
        if not self.name:
            raise ValueError("test plan name must not be empty")
        if not cases:
            raise ValueError(f"test plan {self.name!r} has no cases")
        ids = [case.id for case in cases]
        duplicates = sorted({case_id for case_id in ids if ids.count(case_id) > 1})
        if duplicates:
            raise ValueError(f"duplicate test case id(s): {', '.join(duplicates)}")

    def suite_names(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys(case.suite for case in self.cases))


@dataclass(frozen=True)
class CaseResult:
    """Pass/fail for every criterion on one case."""

    case_id: str
    suite: str
    title: str
    passed: bool
    sample_count: int
    checks: tuple[CheckResult, ...]

    def failure_text(self) -> str:
        lines = [f"{'PASS' if self.passed else 'FAIL'} {self.case_id} {self.title}"]
        for check in self.checks:
            mark = "PASS" if check.passed else "FAIL"
            lines.append(f"  {mark} {check.detail}")
        return "\n".join(lines)


@dataclass(frozen=True)
class PlanResult:
    """Aggregate result. The plan passes only when every case passes."""

    plan_name: str
    suite: str
    cases: tuple[CaseResult, ...]

    @property
    def passed(self) -> bool:
        return all(case.passed for case in self.cases)

    @property
    def passed_count(self) -> int:
        return sum(1 for case in self.cases if case.passed)


def run_case(case: TestCase) -> CaseResult:
    """Simulate one case and score each of its criteria."""

    records = simulate(
        SimConfig(
            seed=case.seed,
            profile=case.profile,
            cycles=case.cycles,
            sample_rate_hz=case.sample_rate_hz,
            fault=case.fault,
            environment=case.environment,
        )
    )
    checks = tuple(evaluate_criterion(criterion, records) for criterion in case.criteria)
    return CaseResult(
        case_id=case.id,
        suite=case.suite,
        title=case.title,
        passed=all(check.passed for check in checks),
        sample_count=len(records),
        checks=checks,
    )


def run_plan(plan: TestPlan, suite: str = "all") -> PlanResult:
    """Run every case in a plan, or only one suite. Failures do not stop the run."""

    selected = select_cases(plan, suite)
    return PlanResult(
        plan_name=plan.name,
        suite=suite,
        cases=tuple(run_case(case) for case in selected),
    )


def select_cases(plan: TestPlan, suite: str) -> tuple[TestCase, ...]:
    """Return the cases for ``all`` or one suite name."""

    if suite == "all":
        return plan.cases
    known = set(plan.suite_names())
    if suite not in known:
        names = ", ".join(["all", *plan.suite_names()])
        raise ValueError(f"unknown suite {suite!r}; expected one of: {names}")
    return tuple(case for case in plan.cases if case.suite == suite)


def format_report(result: PlanResult) -> str:
    """Multi-line text report with one line per criterion."""

    status = "PASS" if result.passed else "FAIL"
    lines = [
        f"{result.plan_name}: {status} ({result.passed_count}/{len(result.cases)} cases, suite={result.suite})"
    ]
    for case in result.cases:
        lines.append(case.failure_text())
    return "\n".join(lines)


def format_json(result: PlanResult) -> str:
    """JSON report of the same result."""

    return json.dumps(_plan_payload(result), indent=2) + "\n"


def _plan_payload(result: PlanResult) -> dict[str, object]:
    return {
        "plan": result.plan_name,
        "suite": result.suite,
        "passed": result.passed,
        "case_count": len(result.cases),
        "passed_count": result.passed_count,
        "cases": [_case_payload(case) for case in result.cases],
    }


def _case_payload(case: CaseResult) -> dict[str, object]:
    return {
        "id": case.case_id,
        "suite": case.suite,
        "title": case.title,
        "passed": case.passed,
        "sample_count": case.sample_count,
        "checks": [_check_payload(check) for check in case.checks],
    }


def _check_payload(check: CheckResult) -> dict[str, object]:
    observed: float | None = check.observed if math.isfinite(check.observed) else None
    return {
        "metric": check.metric,
        "statistic": check.statistic,
        "phase": check.phase,
        "comparison": check.comparison,
        "limit": check.limit,
        "observed": observed,
        "passed": check.passed,
        "detail": check.detail,
    }
