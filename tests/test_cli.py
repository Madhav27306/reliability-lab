"""The console entry point generates a log for a named profile."""

import json
from pathlib import Path

from reliability_lab.cli import main
from reliability_lab.writer import read_log


def test_generate_named_profile(tmp_path: Path) -> None:
    output = tmp_path / "nominal.jsonl"
    code = main(
        [
            "generate",
            "--profile",
            "nominal",
            "--seed",
            "42",
            "--cycles",
            "1",
            "--rate",
            "10",
            "--format",
            "jsonl",
            "--output",
            str(output),
        ]
    )
    assert code == 0
    records = read_log(output)
    assert len(records) == 600
    meta = json.loads(output.with_suffix(".meta.json").read_text(encoding="utf-8"))
    assert meta["profile"]["name"] == "nominal"
    assert meta["seed"] == 42
    assert meta["fault"] is None


def test_generate_with_fault_parameters(tmp_path: Path) -> None:
    output = tmp_path / "drift.csv"
    code = main(
        [
            "generate",
            "--profile",
            "cold_soak",
            "--seed",
            "3",
            "--cycles",
            "1",
            "--fault",
            "sensor_drift",
            "--param",
            "channel=gps_alt_m",
            "--param",
            "rate_per_s=0.25",
            "--param",
            "start_s=5",
            "--format",
            "csv",
            "--output",
            str(output),
        ]
    )
    assert code == 0
    meta = json.loads(output.with_suffix(".meta.json").read_text(encoding="utf-8"))
    assert meta["fault"]["mode"] == "sensor_drift"
    assert meta["fault"]["channel"] == "gps_alt_m"
    assert meta["fault"]["rate_per_s"] == 0.25
    assert read_log(output)


def test_list_profiles_includes_built_ins(capsys: object) -> None:
    assert main(["list-profiles"]) == 0
    out = capsys.readouterr().out  # type: ignore[attr-defined]
    for name in ("nominal", "hot_high_vibration", "cold_soak", "endurance", "max_stress"):
        assert name in out


def test_unknown_profile_returns_status_2(tmp_path: Path, capsys: object) -> None:
    code = main(
        [
            "generate",
            "--profile",
            "no-such-profile",
            "--seed",
            "1",
            "--output",
            str(tmp_path / "out.jsonl"),
        ]
    )
    assert code == 2
    assert "unknown profile" in capsys.readouterr().err  # type: ignore[attr-defined]
    assert not (tmp_path / "out.jsonl").exists()
