"""Seeded fault modes.

A fault is fully described by its dataclass fields. The run seed selects the
underlying noise realization. Battery sag also adds a small seed-dependent
ripple on top of its explicit resistance and offset parameters, defined in
the simulator as ``SAG_RIPPLE_V``.

The same fault parameters and the same seed always produce the same log.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, fields
from typing import ClassVar, Union

from reliability_lab.schema import DRIFT_CHANNELS

Fault = Union["BatteryVoltageSag", "SensorDrift", "ThermalRunaway"]


@dataclass(frozen=True)
class BatteryVoltageSag:
    """Pack terminal voltage drops after onset, without changing the load current.

    The progress fraction ramps from 0 at ``onset_s`` to 1 over ``ramp_s``.
    The added drop is ``current * extra_resistance_ohm * progress + voltage_offset_v * progress``.
    """

    onset_s: float = 15.0
    ramp_s: float = 8.0
    extra_resistance_ohm: float = 0.12
    voltage_offset_v: float = 1.5
    mode: ClassVar[str] = "battery_voltage_sag"
    summary: ClassVar[str] = "Terminal voltage sags under load after onset. Target: battery_voltage_v."

    def __post_init__(self) -> None:
        if self.onset_s < 0:
            raise ValueError("onset_s must be >= 0")
        if self.ramp_s <= 0:
            raise ValueError("ramp_s must be > 0")
        if self.extra_resistance_ohm < 0:
            raise ValueError("extra_resistance_ohm must be >= 0")
        if self.voltage_offset_v < 0:
            raise ValueError("voltage_offset_v must be >= 0")


@dataclass(frozen=True)
class SensorDrift:
    """Add a linear ramp to one telemetry channel. The plant itself is unchanged.

    After ``start_s`` the channel gains ``initial_offset + rate_per_s * (t - start_s)``.
    ``rate_per_s`` is in that channel's own units per second and may be negative.
    """

    channel: str = "imu_accel_x_mps2"
    start_s: float = 10.0
    rate_per_s: float = 0.05
    initial_offset: float = 0.0
    mode: ClassVar[str] = "sensor_drift"
    summary: ClassVar[str] = "Linear drift on one sensor channel. Default target: imu_accel_x_mps2."

    def __post_init__(self) -> None:
        if self.channel not in DRIFT_CHANNELS:
            known = ", ".join(DRIFT_CHANNELS)
            raise ValueError(f"unknown drift channel {self.channel!r}; expected one of: {known}")
        if self.start_s < 0:
            raise ValueError("start_s must be >= 0")


@dataclass(frozen=True)
class ThermalRunaway:
    """Inject accelerating bay heat after onset.

    Extra power is ``heat_w * (exp(min(rate_per_s * elapsed, exp_cap)) - 1)`` watts.
    It couples only into ``temperature_c``.
    """

    onset_s: float = 18.0
    heat_w: float = 40.0
    rate_per_s: float = 0.12
    exp_cap: float = 3.0
    mode: ClassVar[str] = "thermal_runaway"
    summary: ClassVar[str] = "Accelerating bay heat after onset. Target: temperature_c."

    def __post_init__(self) -> None:
        if self.onset_s < 0:
            raise ValueError("onset_s must be >= 0")
        if self.heat_w < 0:
            raise ValueError("heat_w must be >= 0")
        if self.rate_per_s < 0:
            raise ValueError("rate_per_s must be >= 0")
        if self.exp_cap <= 0:
            raise ValueError("exp_cap must be > 0")


FAULT_TYPES: dict[str, type[Fault]] = {
    "battery_voltage_sag": BatteryVoltageSag,
    "sensor_drift": SensorDrift,
    "thermal_runaway": ThermalRunaway,
}


def fault_to_dict(fault: Fault | None) -> dict[str, object] | None:
    """Serialize a fault for the log sidecar. None means no injected fault."""

    if fault is None:
        return None
    payload = asdict(fault)
    payload["mode"] = fault.mode
    return payload


def build_fault(mode: str, params: dict[str, str] | None = None) -> Fault | None:
    """Construct a fault from a mode name and string CLI parameters."""

    supplied = params or {}
    if mode == "none":
        if supplied:
            raise ValueError("fault parameters require a fault mode other than none")
        return None
    try:
        cls = FAULT_TYPES[mode]
    except KeyError:
        known = ", ".join(["none", *FAULT_TYPES])
        raise ValueError(f"unknown fault mode {mode!r}; expected one of: {known}") from None
    return cls(**_coerce_params(cls, supplied))


def _coerce_params(cls: type[Fault], params: dict[str, str]) -> dict[str, object]:
    valid = [field.name for field in fields(cls)]
    unknown = sorted(set(params) - set(valid))
    if unknown:
        raise ValueError(
            f"unknown parameter(s) for {cls.mode}: {', '.join(unknown)}. "
            f"Expected: {', '.join(valid)}"
        )
    overrides: dict[str, object] = {}
    for name, raw in params.items():
        default = getattr(cls, name)
        if isinstance(default, float):
            overrides[name] = float(raw)
        elif isinstance(default, int) and not isinstance(default, bool):
            overrides[name] = int(raw)
        elif isinstance(default, str):
            overrides[name] = str(raw)
        else:
            raise ValueError(f"cannot set parameter {name}")
    return overrides
