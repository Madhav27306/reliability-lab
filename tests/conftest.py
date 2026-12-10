"""Shared simulator settings for the phase-1 suite."""

import pytest

from reliability_lab.simulator import SimConfig


@pytest.fixture
def nominal_config() -> SimConfig:
    return SimConfig(seed=42, profile="nominal", cycles=1, sample_rate_hz=10.0)
