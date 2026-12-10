"""Command-line entry point for log generation and the validation plan."""

from __future__ import annotations

import argparse
import sys
from dataclasses import fields
from pathlib import Path

from reliability_lab import __version__
from reliability_lab.faults import FAULT_TYPES, build_fault
from reliability_lab.plan import validation_plan
from reliability_lab.profiles import PROFILES
from reliability_lab.runner import PLAN_SUITES, TestPlan, format_json, format_report, run_plan
from reliability_lab.schema import COLUMNS, SCHEMA_VERSION
from reliability_lab.simulator import SimConfig
from reliability_lab.writer import meta_path_for, write_log

SUMMARY_FIELDS = (
    "battery_voltage_v",
    "battery_current_a",
    "motor_rpm_1",
    "motor_thrust_n_1",
    "imu_accel_z_mps2",
    "gps_alt_m",
    "gps_speed_mps",
    "temperature_c",
    "vibration_g",
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="reliability-lab",
        description="Generate drone telemetry and run the phase-2 validation plan.",
    )
    parser.add_argument("--version", action="version", version=f"reliability-lab {__version__}")
    subparsers = parser.add_subparsers(dest="command", required=True)

    generate = subparsers.add_parser("generate", help="Generate a telemetry log for a named profile")
    generate.add_argument("--profile", required=True, help="Profile name. See list-profiles.")
    generate.add_argument("--seed", required=True, type=int, help="Integer seed. Same seed reproduces the log.")
    generate.add_argument("--cycles", type=int, default=1, help="Number of 60-second flight cycles. Default: 1.")
    generate.add_argument("--rate", type=float, default=10.0, dest="sample_rate_hz", help="Sample rate in Hz. Default: 10.")
    generate.add_argument("--format", choices=("jsonl", "csv"), default="jsonl", help="Log format. Default: jsonl.")
    generate.add_argument("--output", required=True, help="Output .jsonl or .csv path.")
    generate.add_argument(
        "--fault",
        choices=("none", *FAULT_TYPES),
        default="none",
        help="Fault mode to inject. Default: none.",
    )
    generate.add_argument(
        "--param",
        action="append",
        default=[],
        metavar="KEY=VALUE",
        help="Override one fault parameter. Repeat for each parameter.",
    )

    run_plan_parser = subparsers.add_parser(
        "run-plan",
        help="Run performance, reliability, and profile-sweep cases",
    )
    run_plan_parser.add_argument(
        "--suite",
        default="all",
        help=f"Suite to run. One of: all, {', '.join(PLAN_SUITES)}. Default: all.",
    )
    run_plan_parser.add_argument(
        "--format",
        choices=("text", "json"),
        default="text",
        help="Report format. Default: text.",
    )

    subparsers.add_parser("list-profiles", help="List environmental and stress profiles")
    subparsers.add_parser("list-faults", help="List fault modes and their parameters")
    subparsers.add_parser("schema", help="Print the telemetry sample schema")
    return parser


def main(argv: list[str] | None = None) -> int:
    """Run the CLI. Returns a process status code."""

    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "generate":
            return _generate(args)
        if args.command == "run-plan":
            return _run_plan(args)
        if args.command == "list-profiles":
            return _list_profiles()
        if args.command == "list-faults":
            return _list_faults()
        if args.command == "schema":
            return _print_schema()
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    parser.error(f"unknown command {args.command}")
    return 2


def _generate(args: argparse.Namespace) -> int:
    fault = build_fault(args.fault, _parse_params(args.param))
    config = SimConfig(
        seed=args.seed,
        profile=args.profile,
        cycles=args.cycles,
        sample_rate_hz=args.sample_rate_hz,
        fault=fault,
    )
    output = Path(args.output)
    records = write_log(output, config, args.format)
    duration = records[-1]["t_s"] if records else 0.0
    print(f"wrote {len(records)} samples ({duration} s) to {output}")
    print(f"metadata: {meta_path_for(output)}")
    print(_summarize(records))
    return 0


def execute_plan(plan: TestPlan | None = None, suite: str = "all", fmt: str = "text") -> tuple[int, str]:
    """Run a plan and return ``(status, report)``. Status is 0 on pass and 1 on fail."""

    if fmt not in ("text", "json"):
        raise ValueError(f"unsupported report format {fmt!r}; expected text or json")
    selected = validation_plan() if plan is None else plan
    result = run_plan(selected, suite)
    body = format_json(result) if fmt == "json" else format_report(result)
    return (0 if result.passed else 1), body


def _run_plan(args: argparse.Namespace) -> int:
    code, text = execute_plan(suite=args.suite, fmt=args.format)
    print(text, end="" if text.endswith("\n") else "\n")
    return code


def _parse_params(items: list[str]) -> dict[str, str]:
    params: dict[str, str] = {}
    for item in items:
        if "=" not in item:
            raise ValueError(f"fault parameter {item!r} must be key=value")
        key, value = item.split("=", 1)
        key = key.strip()
        if not key:
            raise ValueError(f"fault parameter {item!r} is missing a name")
        if key in params:
            raise ValueError(f"fault parameter {key!r} was given more than once")
        params[key] = value.strip()
    return params


def _summarize(records: list[dict[str, object]]) -> str:
    lines = []
    for name in SUMMARY_FIELDS:
        values = [float(record[name]) for record in records]  # type: ignore[arg-type]
        average = sum(values) / len(values)
        lines.append(f"  {name}: mean={average:.4f} min={min(values):.4f} max={max(values):.4f}")
    return "\n".join(lines)


def _list_profiles() -> int:
    for profile in PROFILES.values():
        print(
            f"{profile.name}: ambient={profile.ambient_temp_c:.1f} C, "
            f"vibration={profile.vibration_g_rms:.2f} g RMS, duty={profile.duty_cycle:.2f}"
        )
        print(f"  {profile.description}")
    return 0


def _list_faults() -> int:
    print("none: No injected fault.")
    for name, cls in FAULT_TYPES.items():
        print(f"{name}: {cls.summary}")
        for field in fields(cls):
            print(f"  {field.name}={getattr(cls, field.name)}")
    return 0


def _print_schema() -> int:
    print(f"schema {SCHEMA_VERSION}")
    for column in COLUMNS:
        unit = f" [{column.unit}]" if column.unit else ""
        print(f"{column.name}{unit} ({column.kind}): {column.description}")
    return 0
