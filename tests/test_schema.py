"""Generated logs match the published telemetry schema."""

import json
from pathlib import Path

import pytest

from reliability_lab.schema import COLUMN_NAMES, PHASES, SchemaError, validate_record, validate_series
from reliability_lab.simulator import CYCLE_DURATION_S, SimConfig, simulate
from reliability_lab.writer import read_log, write_log


def test_nominal_series_is_valid(nominal_config: SimConfig) -> None:
    records = simulate(nominal_config)
    validate_series(records)
    assert len(records) == int(nominal_config.sample_rate_hz * CYCLE_DURATION_S)
    assert [record["cycle"] for record in records] == [0] * len(records)
    assert set(record["phase"] for record in records) == set(PHASES)


def test_timestamps_match_the_sample_rate(nominal_config: SimConfig) -> None:
    records = simulate(nominal_config)
    assert records[0]["t_s"] == 0.0
    step = 1.0 / nominal_config.sample_rate_hz
    for index, record in enumerate(records):
        assert record["t_s"] == pytest.approx(index * step, abs=1e-6)
    assert set(records[0]) == set(COLUMN_NAMES)


def test_two_cycles_advance_the_cycle_index() -> None:
    records = simulate(SimConfig(seed=4, profile="nominal", cycles=2, sample_rate_hz=10.0))
    validate_series(records)
    assert records[0]["cycle"] == 0
    assert records[-1]["cycle"] == 1
    assert sum(record["cycle"] == 0 for record in records) == 600
    assert sum(record["cycle"] == 1 for record in records) == 600


@pytest.mark.parametrize("fmt", ["jsonl", "csv"])
def test_written_log_round_trips(nominal_config: SimConfig, tmp_path: Path, fmt: str) -> None:
    path = tmp_path / f"flight.{fmt}"
    written = write_log(path, nominal_config, fmt)
    loaded = read_log(path)
    validate_series(loaded)
    assert loaded == written
    meta = json.loads(path.with_suffix(".meta.json").read_text(encoding="utf-8"))
    assert meta["schema_version"] == "1.0.0"
    assert meta["seed"] == nominal_config.seed
    assert meta["profile"]["name"] == "nominal"
    assert meta["fault"] is None
    assert meta["sample_count"] == len(written)
    assert [column["name"] for column in meta["columns"]] == list(COLUMN_NAMES)


def test_validator_rejects_an_unknown_phase(nominal_config: SimConfig) -> None:
    records = simulate(nominal_config)
    records[0]["phase"] = "warp"
    with pytest.raises(SchemaError, match="phase"):
        validate_record(records[0])


def test_validator_rejects_non_monotonic_time(nominal_config: SimConfig) -> None:
    records = simulate(nominal_config)
    records[5]["t_s"] = float(records[4]["t_s"])
    with pytest.raises(SchemaError, match="strictly increasing"):
        validate_series(records)
