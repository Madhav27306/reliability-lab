"""Failure signatures, mitigations, and the Markdown plus chart export."""

from pathlib import Path

import pytest

from reliability_lab.cli import execute_failure_report, main
from reliability_lab.causes import CAUSES
from reliability_lab.faults import BatteryVoltageSag, SensorDrift, ThermalRunaway
from reliability_lab.report import (
    FailureEvent,
    FailureReport,
    build_failure_report,
    classify_pair,
    export_report,
    group_events,
    render_markdown,
)
from reliability_lab.simulator import SimConfig, simulate


def _pair(fault: object) -> tuple[str, str] | None:
    healthy = simulate(SimConfig(seed=42, profile="nominal", cycles=1, sample_rate_hz=10.0))
    faulty = simulate(SimConfig(seed=42, profile="nominal", cycles=1, sample_rate_hz=10.0, fault=fault))  # type: ignore[arg-type]
    return classify_pair(healthy, faulty)


def test_fault_pairs_match_their_signatures() -> None:
    sag = _pair(BatteryVoltageSag())
    drift = _pair(SensorDrift())
    thermal = _pair(ThermalRunaway())
    assert sag is not None and sag[0] == "battery_voltage_sag"
    assert "battery_voltage_v" in sag[1]
    assert drift is not None and drift[0] == "sensor_drift"
    assert "imu_accel_x_mps2" in drift[1]
    assert thermal is not None and thermal[0] == "thermal_runaway"
    assert "temperature_c" in thermal[1]


def test_matching_logs_are_not_failures() -> None:
    healthy = simulate(SimConfig(seed=3, profile="nominal", cycles=1, sample_rate_hz=10.0))
    assert classify_pair(healthy, healthy) is None


def test_markdown_lists_every_mitigation_for_a_synthetic_group(tmp_path: Path) -> None:
    cause = CAUSES["sensor_drift"]
    event = FailureEvent(
        signature="sensor_drift",
        source="fault:sensor_drift",
        profile="nominal",
        seed=1,
        cycles=None,
        evidence="mean delta: imu_accel_x_mps2 +1.0000",
    )
    report = FailureReport(groups=group_events((event,)), censored_units=4)
    text = render_markdown(report, ["failures_by_signature.png"])
    assert text == render_markdown(report, ["failures_by_signature.png"])
    assert "4 life-test units stayed inside their limit" in text
    for step in cause.mitigations:
        assert step in text
    assert "![Failures by root-cause signature](failures_by_signature.png)" in text
    paths = export_report(report, tmp_path)
    names = {path.name for path in paths}
    assert "failure_report.md" in names
    assert "failures_by_signature.png" in names
    assert "cycles_by_signature.png" not in names
    png = tmp_path / "failures_by_signature.png"
    assert png.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")


def test_campaign_groups_faults_and_life_tests(tmp_path: Path) -> None:
    report = build_failure_report()
    counts = {group.signature: group.count for group in report.groups}
    assert counts == {
        "battery_voltage_sag": 1,
        "sensor_drift": 1,
        "thermal_runaway": 1,
        "duty_voltage_wear": 6,
        "thermal_wearout": 8,
    }
    assert report.censored_units == 2
    sources = [event.source for group in report.groups for event in group.events]
    assert "life:duty-0.40" not in sources
    assert "life:duty-0.95" in sources
    wear = next(group for group in report.groups if group.signature == "duty_voltage_wear")
    thermal = next(group for group in report.groups if group.signature == "thermal_wearout")
    assert wear.mean_cycles() is not None and thermal.mean_cycles() is not None
    assert wear.mean_cycles() > thermal.mean_cycles()
    for group in report.groups:
        for step in group.mitigations:
            assert step
    paths = export_report(report, tmp_path)
    text = (tmp_path / "failure_report.md").read_text(encoding="utf-8")
    for signature in counts:
        assert f"`{signature}`" in text
        for step in CAUSES[signature].mitigations:
            assert step in text
    assert (tmp_path / "cycles_by_signature.png").read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
    assert paths[0].name == "failure_report.md"


def test_cli_report_writes_the_markdown(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code = main(["report", "--output-dir", str(tmp_path)])
    captured = capsys.readouterr()
    assert code == 0
    assert "duty_voltage_wear: 6" in captured.out
    assert "thermal_wearout: 8" in captured.out
    assert "failure_report.md" in captured.out
    assert (tmp_path / "failure_report.md").exists()
    summary_code, summary = execute_failure_report(tmp_path)
    assert summary_code == 0
    assert "censored 2" in summary
