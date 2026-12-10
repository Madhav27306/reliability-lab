"""Same seed, profile, and fault must reproduce the log byte for byte."""

from pathlib import Path

import pytest

from reliability_lab.faults import BatteryVoltageSag, SensorDrift, ThermalRunaway
from reliability_lab.simulator import SimConfig, simulate
from reliability_lab.writer import read_log, write_log


def test_same_seed_produces_identical_records(nominal_config: SimConfig) -> None:
    assert simulate(nominal_config) == simulate(nominal_config)


def test_same_seed_produces_identical_files(nominal_config: SimConfig, tmp_path: Path) -> None:
    first = tmp_path / "first.jsonl"
    second = tmp_path / "second.jsonl"
    write_log(first, nominal_config, "jsonl")
    write_log(second, nominal_config, "jsonl")
    assert first.read_bytes() == second.read_bytes()
    assert first.with_suffix(".meta.json").read_bytes() == second.with_suffix(".meta.json").read_bytes()


def test_csv_bytes_are_stable(nominal_config: SimConfig, tmp_path: Path) -> None:
    first = tmp_path / "first.csv"
    second = tmp_path / "second.csv"
    write_log(first, nominal_config, "csv")
    write_log(second, nominal_config, "csv")
    assert first.read_bytes() == second.read_bytes()


def test_jsonl_and_csv_hold_the_same_samples(nominal_config: SimConfig, tmp_path: Path) -> None:
    jsonl_path = tmp_path / "log.jsonl"
    csv_path = tmp_path / "log.csv"
    write_log(jsonl_path, nominal_config, "jsonl")
    write_log(csv_path, nominal_config, "csv")
    assert read_log(jsonl_path) == read_log(csv_path)


def test_different_seed_changes_the_log(nominal_config: SimConfig) -> None:
    other = SimConfig(
        seed=nominal_config.seed + 1,
        profile=nominal_config.profile,
        cycles=nominal_config.cycles,
        sample_rate_hz=nominal_config.sample_rate_hz,
    )
    assert simulate(nominal_config) != simulate(other)


@pytest.mark.parametrize(
    "fault",
    [BatteryVoltageSag(), SensorDrift(), ThermalRunaway()],
)
def test_fault_injection_is_deterministic(nominal_config: SimConfig, fault: object, tmp_path: Path) -> None:
    config = SimConfig(
        seed=nominal_config.seed,
        profile=nominal_config.profile,
        cycles=nominal_config.cycles,
        sample_rate_hz=nominal_config.sample_rate_hz,
        fault=fault,  # type: ignore[arg-type]
    )
    assert simulate(config) == simulate(config)
    first = tmp_path / "a.jsonl"
    second = tmp_path / "b.jsonl"
    write_log(first, config, "jsonl")
    write_log(second, config, "jsonl")
    assert first.read_bytes() == second.read_bytes()
