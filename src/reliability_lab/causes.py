"""Root-cause signatures and the mitigation that goes with each one.

A signature is the pattern that separates one failure from another:

* ``battery_voltage_sag`` — terminal voltage falls and current does not
* ``sensor_drift`` — exactly one sensor channel walks off the healthy trace
* ``thermal_runaway`` — bay temperature runs away and the load trace does not
* ``duty_voltage_wear`` — a healthy pack crosses the voltage floor because the duty is high
* ``thermal_wearout`` — a healthy bay crosses the temperature ceiling under max stress
* ``unclassified`` — the channel pattern matches none of those
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class RootCause:
    """What the signature means and what to change."""

    signature: str
    title: str
    mechanism: str
    mitigations: tuple[str, ...]


CAUSES: dict[str, RootCause] = {
    "battery_voltage_sag": RootCause(
        signature="battery_voltage_sag",
        title="Pack voltage sag",
        mechanism=(
            "Terminal voltage falls after onset while pack current stays on the healthy trace. "
            "The sag model adds internal resistance and a voltage offset. It does not change "
            "battery_current_a, thrust, or temperature."
        ),
        mitigations=(
            "Treat a voltage drop at unchanged current as pack resistance, not a higher load.",
            "Keep takeoff current inside the budget that still clears the 14.5 V floor after the sag offset is applied.",
            "Trip when terminal voltage leaves the healthy trace and land before the sag ramp finishes.",
        ),
    ),
    "sensor_drift": RootCause(
        signature="sensor_drift",
        title="Single-channel sensor drift",
        mechanism=(
            "One sensor channel walks off the healthy log by a ramp. The plant and the other "
            "channels stay put, so the failure is in the measurement, not in the motors or the pack."
        ),
        mitigations=(
            "Compare that channel with the scripted kinematic trace. A one-channel residual is the signature.",
            "Recalibrate the channel or fail over to a second IMU or GPS measurement.",
            "Bound the ramp: after the start time the error is the initial offset plus rate times elapsed time.",
        ),
    ),
    "thermal_runaway": RootCause(
        signature="thermal_runaway",
        title="Bay thermal runaway",
        mechanism=(
            "Bay temperature pulls away from the healthy rise. Voltage, current, and thrust stay "
            "on the healthy trace. The extra heat grows exponentially until it hits the cap."
        ),
        mitigations=(
            "Trip on bay temperature alone. Waiting for a voltage or RPM fault will not see this mode.",
            "Cut the extra heat path once temperature leaves the nominal rise.",
            "Reduce duty after the trip. The load trace itself does not show the fault.",
        ),
    ),
    "duty_voltage_wear": RootCause(
        signature="duty_voltage_wear",
        title="Duty-driven voltage wear",
        mechanism=(
            "A healthy pack, with no injected sag, crosses the 14 V floor because coulomb depletion "
            "and load current are set by duty. Duty 0.40 stays above the floor for the 6-cycle "
            "horizon. Higher duty crosses it sooner."
        ),
        mitigations=(
            "Shorten the mission or lower cruise duty using the measured cycles-to-failure at that duty.",
            "Raise pack capacity if the mission length is fixed.",
            "Do not treat this as the injected sag. Current follows duty here, and it does not follow duty in the sag fault.",
        ),
    ),
    "thermal_wearout": RootCause(
        signature="thermal_wearout",
        title="Max-stress thermal wear-out",
        mechanism=(
            "The built-in max_stress profile (55 C, high vibration, duty 0.95) drives the lumped "
            "bay through 120 C without an injected runaway. Seeds move the crossing by only a "
            "few tenths of a second, so the life distribution is wear-out, not a random failure."
        ),
        mitigations=(
            "Derate duty or raise thermal loss to ambient so the bay stays under 120 C for the mission.",
            "Use a fixed temperature limit as the monitor. The crossing time barely depends on the seed.",
            "Do not wait for the injected-runaway signature. Voltage and thrust are following the high-duty plant, not a single-channel fault.",
        ),
    ),
    "unclassified": RootCause(
        signature="unclassified",
        title="Unclassified channel pattern",
        mechanism=(
            "More than one channel moved, or the single moving channel does not match sag, drift, or runaway."
        ),
        mitigations=(
            "Split the log into single-channel comparisons against the healthy run before choosing a fix.",
            "Do not apply a sag, drift, or thermal mitigation until the moving channels are separated.",
        ),
    ),
}

# Life-test criteria map onto wear signatures. Injected faults are classified from the log.
LIFE_SIGNATURES: dict[str, str] = {
    "battery_voltage_v": "duty_voltage_wear",
    "temperature_c": "thermal_wearout",
}


def cause_for(signature: str) -> RootCause:
    """Return the catalog entry or raise ValueError."""

    try:
        return CAUSES[signature]
    except KeyError:
        known = ", ".join(CAUSES)
        raise ValueError(f"unknown signature {signature!r}; expected one of: {known}") from None


def signature_for_life_metric(metric: str) -> str:
    """Map a life-test failure metric to a wear signature."""

    try:
        return LIFE_SIGNATURES[metric]
    except KeyError:
        known = ", ".join(LIFE_SIGNATURES)
        raise ValueError(f"no life signature for metric {metric!r}; expected one of: {known}") from None
