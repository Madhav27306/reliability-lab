"""Named environmental and load profiles.

Each profile sets the three stress axes the simulator accepts:

* ``ambient_temp_c`` — air temperature the bay exchanges heat with
* ``vibration_g_rms`` — RMS of each vibration axis, in g
* ``duty_cycle`` — fraction of the maximum thrust used as the phase command
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class EnvironmentProfile:
    """Stress and environment settings applied for a whole run."""

    name: str
    ambient_temp_c: float
    vibration_g_rms: float
    duty_cycle: float
    description: str

    def __post_init__(self) -> None:
        if not self.name:
            raise ValueError("profile name must not be empty")
        if self.vibration_g_rms < 0:
            raise ValueError("vibration_g_rms must be >= 0")
        if not 0 < self.duty_cycle <= 1:
            raise ValueError("duty_cycle must be in the interval (0, 1]")


def _profile(
    name: str,
    ambient_temp_c: float,
    vibration_g_rms: float,
    duty_cycle: float,
    description: str,
) -> EnvironmentProfile:
    return EnvironmentProfile(name, ambient_temp_c, vibration_g_rms, duty_cycle, description)


_ALL: tuple[EnvironmentProfile, ...] = (
    _profile(
        "nominal",
        25.0,
        0.08,
        0.50,
        "Moderate lab day: room temperature, light vibration, half throttle.",
    ),
    _profile(
        "hot_high_vibration",
        48.0,
        1.10,
        0.80,
        "Hot bay with strong vibration and a high throttle duty cycle.",
    ),
    _profile(
        "cold_soak",
        -15.0,
        0.12,
        0.40,
        "Cold-soaked pack, light vibration, reduced throttle.",
    ),
    _profile(
        "endurance",
        32.0,
        0.20,
        0.60,
        "Warm endurance profile at a sustained cruise duty cycle.",
    ),
    _profile(
        "max_stress",
        55.0,
        1.60,
        0.95,
        "Combined high temperature, vibration, and near-maximum duty cycle.",
    ),
)

PROFILES: dict[str, EnvironmentProfile] = {profile.name: profile for profile in _ALL}


def get_profile(name: str) -> EnvironmentProfile:
    """Return a built-in profile or raise ValueError."""

    try:
        return PROFILES[name]
    except KeyError:
        known = ", ".join(PROFILES)
        raise ValueError(f"unknown profile {name!r}; expected one of: {known}") from None
