"""Write and read CSV and JSONL telemetry logs, plus a JSON sidecar."""

from __future__ import annotations

import csv
import json
from dataclasses import asdict
from pathlib import Path

from reliability_lab.faults import fault_to_dict
from reliability_lab.profiles import get_profile
from reliability_lab.schema import (
    COLUMN_NAMES,
    COLUMNS,
    SCHEMA_VERSION,
    coerce_record,
    validate_series,
)
from reliability_lab.simulator import CYCLE_DURATION_S, SimConfig, simulate


def meta_path_for(log_path: Path) -> Path:
    """Sidecar path: ``flight.jsonl`` -> ``flight.meta.json``."""

    return Path(log_path).with_suffix(".meta.json")


def build_meta(config: SimConfig, sample_count: int, fmt: str) -> dict[str, object]:
    """Run metadata. Wall-clock time is omitted so the sidecar stays reproducible."""

    profile = get_profile(config.profile)
    return {
        "schema_version": SCHEMA_VERSION,
        "format": fmt,
        "seed": config.seed,
        "cycles": config.cycles,
        "sample_rate_hz": config.sample_rate_hz,
        "sample_count": sample_count,
        "duration_s": config.cycles * CYCLE_DURATION_S,
        "profile": asdict(profile),
        "fault": fault_to_dict(config.fault),
        "columns": [
            {"name": column.name, "kind": column.kind, "unit": column.unit, "description": column.description}
            for column in COLUMNS
        ],
    }


def write_log(path: Path | str, config: SimConfig, fmt: str) -> list[dict[str, object]]:
    """Simulate a run and write the log plus its sidecar. Returns the samples."""

    if fmt not in ("jsonl", "csv"):
        raise ValueError(f"unsupported format {fmt!r}; expected jsonl or csv")
    records = simulate(config)
    validate_series(records)
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    if fmt == "jsonl":
        _write_jsonl(output, records)
    else:
        _write_csv(output, records)
    sidecar = meta_path_for(output)
    sidecar.write_text(json.dumps(build_meta(config, len(records), fmt), indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return records


def read_log(path: Path | str) -> list[dict[str, object]]:
    """Load a CSV or JSONL log and validate it against the schema."""

    source = Path(path)
    suffix = source.suffix.lower()
    if suffix == ".jsonl":
        records = _read_jsonl(source)
    elif suffix == ".csv":
        records = _read_csv(source)
    else:
        raise ValueError(f"unsupported log suffix {source.suffix!r}; expected .jsonl or .csv")
    validate_series(records)
    return records


def _write_jsonl(path: Path, records: list[dict[str, object]]) -> None:
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        for record in records:
            handle.write(json.dumps(record, separators=(",", ":"), allow_nan=False))
            handle.write("\n")


def _write_csv(path: Path, records: list[dict[str, object]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(COLUMN_NAMES), lineterminator="\n")
        writer.writeheader()
        for record in records:
            writer.writerow(_csv_row(record))


def _csv_row(record: dict[str, object]) -> dict[str, object]:
    row: dict[str, object] = {}
    for name in COLUMN_NAMES:
        value = record[name]
        if isinstance(value, float):
            row[name] = f"{value:.6f}"
        else:
            row[name] = value
    return row


def _read_jsonl(path: Path) -> list[dict[str, object]]:
    records: list[dict[str, object]] = []
    with path.open(encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            text = line.strip()
            if not text:
                continue
            try:
                raw = json.loads(text)
            except json.JSONDecodeError as exc:
                raise ValueError(f"{path}:{line_number}: invalid JSON") from exc
            if not isinstance(raw, dict):
                raise ValueError(f"{path}:{line_number}: sample must be an object")
            records.append(coerce_record(raw))
    return records


def _read_csv(path: Path) -> list[dict[str, object]]:
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise ValueError(f"{path}: missing header")
        header = tuple(reader.fieldnames)
        if header != COLUMN_NAMES:
            raise ValueError(f"{path}: header does not match the schema column order")
        return [coerce_record(row) for row in reader]
