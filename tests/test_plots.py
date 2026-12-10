"""Chart export writes real PNG files for trends and the Weibull plot."""

import math
from pathlib import Path

import pytest

from reliability_lab.plots import export_life_charts
from reliability_lab.stats import LifeObservation, summarize


def _obs(
    group: str,
    stress: float,
    cycles: float,
    failed: bool = True,
    seed: int = 1,
) -> LifeObservation:
    return LifeObservation(
        group=group,
        stress_axis="duty_cycle",
        stress_value=stress,
        seed=seed,
        cycles=cycles,
        failed=failed,
    )


def _png_size(path: Path) -> tuple[int, int]:
    data = path.read_bytes()
    assert data.startswith(b"\x89PNG\r\n\x1a\n")
    assert data[12:16] == b"IHDR"
    width = int.from_bytes(data[16:20], "big")
    height = int.from_bytes(data[20:24], "big")
    return width, height


def test_trend_charts_are_pngs(tmp_path: Path) -> None:
    observations = (
        _obs("duty-0.40", 0.40, 6.0, failed=False, seed=1),
        _obs("duty-0.40", 0.40, 6.0, failed=False, seed=2),
        _obs("duty-0.80", 0.80, 2.5, seed=1),
        _obs("duty-0.80", 0.80, 2.7, seed=2),
        _obs("duty-0.95", 0.95, 1.4, seed=1),
        _obs("duty-0.95", 0.95, 1.6, seed=2),
    )
    summaries = summarize(observations)
    paths = export_life_charts(summaries, observations, tmp_path, "duty")
    names = {path.name for path in paths}
    assert names == {"duty_cycles_to_failure.png", "duty_failure_rate.png"}
    for path in paths:
        width, height = _png_size(path)
        assert width > 200
        assert height > 200
        assert path.stat().st_size > 1000


def test_weibull_chart_uses_the_fitted_line(tmp_path: Path) -> None:
    shape = 2.5
    scale = 8.0
    count = 10
    observations = []
    for index in range(1, count + 1):
        fraction = (index - 0.3) / (count + 0.4)
        time = scale * (-math.log(1.0 - fraction)) ** (1.0 / shape)
        observations.append(
            LifeObservation(
                group="wear",
                stress_axis="ambient_temp_c",
                stress_value=55.0,
                seed=index,
                cycles=time,
                failed=True,
            )
        )
    # A second group gives the failure-rate chart a trend axis as well.
    observations.append(
        LifeObservation(
            group="mild",
            stress_axis="ambient_temp_c",
            stress_value=25.0,
            seed=1,
            cycles=12.0,
            failed=False,
        )
    )
    summaries = summarize(observations)
    paths = export_life_charts(summaries, observations, tmp_path, "thermal")
    weibull = tmp_path / "thermal_weibull.png"
    assert weibull in paths
    width, height = _png_size(weibull)
    assert width > 200 and height > 200
    wear = next(summary for summary in summaries if summary.group == "wear")
    assert wear.weibull is not None
    assert wear.weibull.shape == pytest.approx(shape, rel=1e-6)
    assert wear.weibull.scale == pytest.approx(scale, rel=1e-6)
