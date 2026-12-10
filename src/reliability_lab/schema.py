"""Telemetry log schema for the simulated drone.

This module is the canonical description of every sample written by the
simulator. JSONL and CSV logs contain the same fields. A sidecar
``*.meta.json`` file stores the seed, profile, and fault parameters; those
values are not repeated on each row.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Mapping

SCHEMA_VERSION = "1.0.0"
FLOAT_DECIMALS = 6

PHASES = (
    "preflight",
    "takeoff",
    "cruise",
    "maneuver",
    "landing",
    "cooldown",
)


@dataclass(frozen=True)
class Column:
    """One telemetry field."""

    name: str
    kind: str
    unit: str
    description: str
    minimum: float | None = None
    maximum: float | None = None


COLUMNS: tuple[Column, ...] = (
    Column("t_s", "float", "s", "Time since the start of the run.", 0.0, None),
    Column("cycle", "int", "", "Flight-cycle index, starting at 0.", 0.0, None),
    Column(
        "phase",
        "str",
        "",
        "Flight phase: preflight, takeoff, cruise, maneuver, landing, or cooldown.",
    ),
    Column("battery_voltage_v", "float", "V", "Battery pack terminal voltage.", 0.0, 30.0),
    Column("battery_current_a", "float", "A", "Battery pack discharge current.", 0.0, 400.0),
    Column("motor_rpm_1", "float", "rpm", "Front-left motor speed.", 0.0, 40000.0),
    Column("motor_rpm_2", "float", "rpm", "Front-right motor speed.", 0.0, 40000.0),
    Column("motor_rpm_3", "float", "rpm", "Rear-left motor speed.", 0.0, 40000.0),
    Column("motor_rpm_4", "float", "rpm", "Rear-right motor speed.", 0.0, 40000.0),
    Column("motor_thrust_n_1", "float", "N", "Front-left motor thrust.", 0.0, 80.0),
    Column("motor_thrust_n_2", "float", "N", "Front-right motor thrust.", 0.0, 80.0),
    Column("motor_thrust_n_3", "float", "N", "Rear-left motor thrust.", 0.0, 80.0),
    Column("motor_thrust_n_4", "float", "N", "Rear-right motor thrust.", 0.0, 80.0),
    Column(
        "imu_accel_x_mps2",
        "float",
        "m/s^2",
        "Navigation-frame specific force, east axis, including vibration.",
        -150.0,
        150.0,
    ),
    Column(
        "imu_accel_y_mps2",
        "float",
        "m/s^2",
        "Navigation-frame specific force, north axis, including vibration.",
        -150.0,
        150.0,
    ),
    Column(
        "imu_accel_z_mps2",
        "float",
        "m/s^2",
        "Navigation-frame specific force, up axis. About +9.81 m/s^2 at rest.",
        -150.0,
        150.0,
    ),
    Column("imu_gyro_x_rps", "float", "rad/s", "Roll-rate gyro.", -50.0, 50.0),
    Column("imu_gyro_y_rps", "float", "rad/s", "Pitch-rate gyro.", -50.0, 50.0),
    Column("imu_gyro_z_rps", "float", "rad/s", "Yaw-rate gyro.", -50.0, 50.0),
    Column("gps_lat_deg", "float", "deg", "GPS latitude.", -90.0, 90.0),
    Column("gps_lon_deg", "float", "deg", "GPS longitude.", -180.0, 180.0),
    Column("gps_alt_m", "float", "m", "GPS altitude above the simulated home.", -100.0, 2000.0),
    Column("gps_speed_mps", "float", "m/s", "Scripted ground-speed magnitude.", 0.0, 100.0),
    Column("temperature_c", "float", "degC", "Lumped electronics-bay temperature.", -80.0, 400.0),
    Column(
        "vibration_g",
        "float",
        "g",
        "Vertical vibration component. Its long-run RMS matches the active profile.",
        -30.0,
        30.0,
    ),
)

COLUMN_NAMES: tuple[str, ...] = tuple(column.name for column in COLUMNS)
COLUMNS_BY_NAME: dict[str, Column] = {column.name: column for column in COLUMNS}

# Sensor-drift may target any measured signal except the time base.
DRIFT_CHANNELS: tuple[str, ...] = tuple(
    column.name for column in COLUMNS if column.kind == "float" and column.name != "t_s"
)


class SchemaError(ValueError):
    """A telemetry record or series violates the published schema."""


def canonicalize_float(value: float) -> float:
    """Round a float to the schema's decimal text and parse it back.

    CSV and JSONL then store the same value for a given sample.
    """

    return float(f"{float(value):.{FLOAT_DECIMALS}f}")


def encode_record(record: Mapping[str, object]) -> dict[str, object]:
    """Return a record limited to schema columns, with floats canonicalized."""

    encoded: dict[str, object] = {}
    for column in COLUMNS:
        if column.name not in record:
            raise SchemaError(f"record is missing {column.name}")
        value = record[column.name]
        if column.kind == "float":
            encoded[column.name] = canonicalize_float(float(value))  # type: ignore[arg-type]
        elif column.kind == "int":
            if isinstance(value, bool) or not isinstance(value, int):
                raise SchemaError(f"{column.name} must be an int")
            encoded[column.name] = value
        else:
            encoded[column.name] = str(value)
    return encoded


def coerce_record(raw: Mapping[str, object]) -> dict[str, object]:
    """Parse a JSON or CSV row into schema types."""

    coerced: dict[str, object] = {}
    for column in COLUMNS:
        if column.name not in raw:
            raise SchemaError(f"record is missing {column.name}")
        value = raw[column.name]
        if column.kind == "float":
            coerced[column.name] = float(value)  # type: ignore[arg-type]
        elif column.kind == "int":
            if isinstance(value, bool):
                raise SchemaError(f"{column.name} must be an int")
            coerced[column.name] = int(value)  # type: ignore[arg-type]
        else:
            coerced[column.name] = str(value)
    extra = set(raw) - set(COLUMN_NAMES)
    if extra:
        raise SchemaError(f"unexpected field(s): {', '.join(sorted(extra))}")
    return coerced


def validate_record(record: Mapping[str, object]) -> None:
    """Raise SchemaError if a single sample is missing, mistyped, or out of range."""

    extra = set(record) - set(COLUMN_NAMES)
    if extra:
        raise SchemaError(f"unexpected field(s): {', '.join(sorted(extra))}")
    for column in COLUMNS:
        if column.name not in record:
            raise SchemaError(f"record is missing {column.name}")
        value = record[column.name]
        if column.kind == "float":
            if isinstance(value, bool) or not isinstance(value, float):
                raise SchemaError(f"{column.name} must be a float")
            if not math.isfinite(value):
                raise SchemaError(f"{column.name} must be finite")
            if column.minimum is not None and value < column.minimum:
                raise SchemaError(f"{column.name} {value} is below {column.minimum}")
            if column.maximum is not None and value > column.maximum:
                raise SchemaError(f"{column.name} {value} is above {column.maximum}")
        elif column.kind == "int":
            if isinstance(value, bool) or not isinstance(value, int):
                raise SchemaError(f"{column.name} must be an int")
            if column.minimum is not None and value < column.minimum:
                raise SchemaError(f"{column.name} {value} is below {column.minimum}")
        elif column.name == "phase" and value not in PHASES:
            raise SchemaError(f"unknown phase {value!r}")


def validate_series(records: list[dict[str, object]]) -> None:
    """Validate each sample and require strictly increasing time."""

    if not records:
        raise SchemaError("log has no samples")
    previous_t: float | None = None
    for index, record in enumerate(records):
        try:
            validate_record(record)
        except SchemaError as exc:
            raise SchemaError(f"sample {index}: {exc}") from exc
        timestamp = float(record["t_s"])  # type: ignore[arg-type]
        if previous_t is not None and timestamp <= previous_t:
            raise SchemaError(f"sample {index}: t_s is not strictly increasing")
        previous_t = timestamp
