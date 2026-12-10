# ReliabilityLab

Reliability harness for a simulated multirotor. One pipeline generates deterministic telemetry, scores it against explicit limits, estimates cycles to failure, and writes a failure-analysis report grouped by root-cause signature.

The vehicle is a scripted model, not a flight controller. Design notes and limits are in [NOTES.md](NOTES.md).

| Phase | What it adds |
| --- | --- |
| 1 | Seeded telemetry, stress profiles, and fault injection (voltage sag, sensor drift, thermal runaway) |
| 2 | Pytest plan with pass/fail limits and sweeps of temperature, vibration, and duty |
| 3 | Failure rate, mean cycles to failure, a Weibull fit, and trend charts |
| 4 | Failure report: signatures, mitigations, Markdown, and charts |

## Layout

```
src/reliability_lab/   simulator, plan runner, life statistics, failure report, CLI
tests/                 pytest suite, including one test per validation case
samples/               example logs from the generate commands
NOTES.md               model assumptions, signature rules, and what this is not
```

Python 3.10+. Runtime dependency: matplotlib. Tests need pytest.

```bash
python3 -m pip install -r requirements.txt
python3 -m pip install -e ".[dev]"
```

`pip install -e .` is enough to get the `reliability-lab` command. `python -m reliability_lab` works with `PYTHONPATH=src` if you skip the install.

## Generate a log

```bash
reliability-lab list-profiles
reliability-lab list-faults
reliability-lab schema

reliability-lab generate \
  --profile nominal \
  --seed 42 \
  --cycles 2 \
  --rate 10 \
  --format jsonl \
  --output samples/nominal_seed42.jsonl

reliability-lab generate \
  --profile hot_high_vibration \
  --seed 7 \
  --cycles 1 \
  --fault battery_voltage_sag \
  --param voltage_offset_v=1.8 \
  --format csv \
  --output samples/hot_sag_seed7.csv
```

Each log is accompanied by a sidecar, `*.meta.json`, containing the schema version, seed, profile, fault parameters, and column list. Sample rows do not repeat that metadata.

`--fault` is `none` (default), `battery_voltage_sag`, `sensor_drift`, or `thermal_runaway`. Repeat `--param key=value` to override any field of that fault. Defaults are the dataclass defaults in `src/reliability_lab/faults.py`.

## Flight cycle

Each cycle is 60 seconds, sampled evenly at `--rate` Hz. State of charge and bay temperature carry from cycle to cycle. GPS position continues.

| Phase | Duration | What the script does |
| --- | --- | --- |
| preflight | 4 s | On the pad, motors at idle |
| takeoff | 8 s | Climb to 20 m |
| cruise | 28 s | East at 6 m/s, altitude held |
| maneuver | 10 s | Constant-rate left turn |
| landing | 8 s | Descend to the pad |
| cooldown | 2 s | Motors back to idle |

Noise is a fixed integer hash of `(seed, sample index, channel)`, not `random`. The same inputs reproduce the file bytes.

## Schema

Schema version **1.0.0**. Canonical definition: `src/reliability_lab/schema.py`. One record per sample. JSONL is one JSON object per line, in the column order below. CSV uses the same header and writes floats with 6 digits after the decimal.

| Field | Type | Unit | Meaning |
| --- | --- | --- | --- |
| `t_s` | float | s | Time since run start |
| `cycle` | int | | Flight-cycle index, from 0 |
| `phase` | str | | One of the six phases above |
| `battery_voltage_v` | float | V | Pack terminal voltage |
| `battery_current_a` | float | A | Pack discharge current |
| `motor_rpm_1` .. `motor_rpm_4` | float | rpm | FL, FR, RL, RR motor speed |
| `motor_thrust_n_1` .. `motor_thrust_n_4` | float | N | FL, FR, RL, RR thrust |
| `imu_accel_x_mps2` | float | m/s^2 | Specific force, east (navigation frame) |
| `imu_accel_y_mps2` | float | m/s^2 | Specific force, north |
| `imu_accel_z_mps2` | float | m/s^2 | Specific force, up. About +9.81 at rest |
| `imu_gyro_x_rps` | float | rad/s | Roll rate |
| `imu_gyro_y_rps` | float | rad/s | Pitch rate |
| `imu_gyro_z_rps` | float | rad/s | Yaw rate |
| `gps_lat_deg` | float | deg | Latitude. Home is 37.4275 N |
| `gps_lon_deg` | float | deg | Longitude. Home is 122.1697 W |
| `gps_alt_m` | float | m | Altitude above home |
| `gps_speed_mps` | float | m/s | Scripted ground-speed magnitude |
| `temperature_c` | float | degC | Lumped electronics-bay temperature |
| `vibration_g` | float | g | Vertical vibration component |

IMU axes are navigation-frame (east, north, up), not body axes. Accelerometers read specific force, so a stationary vehicle reports about `+9.81` on `imu_accel_z_mps2`.

## Profiles

| Profile | Ambient | Vibration RMS | Duty cycle |
| --- | --- | --- | --- |
| `nominal` | 25 C | 0.08 g | 0.50 |
| `hot_high_vibration` | 48 C | 1.10 g | 0.80 |
| `cold_soak` | -15 C | 0.12 g | 0.40 |
| `endurance` | 32 C | 0.20 g | 0.60 |
| `max_stress` | 55 C | 1.60 g | 0.95 |

Duty cycle is the fraction of maximum thrust (thrust-to-weight 2.2 at duty 1 and phase factor 1) commanded in each phase. Phase factors scale that command: takeoff 1.00, maneuver 0.86, cruise 0.70, landing 0.60, preflight 0.18, cooldown 0.10.

## Faults

All three faults are parameterized. Until the onset (or drift start) time, the faulty log matches the healthy log for the same seed and profile.

**`battery_voltage_sag`** targets `battery_voltage_v`. Load current is unchanged. Progress `p` goes from 0 to 1 over `ramp_s` after `onset_s`.

```
V = V_oc - I * (R_int + extra_resistance_ohm * p) - voltage_offset_v * p + ripple
```

`ripple` is a seed-dependent term in `[-0.05 p, +0.05 p]` volts. Defaults: onset 15 s, ramp 8 s, extra resistance 0.12 ohm, offset 1.5 V.

**`sensor_drift`** adds `initial_offset + rate_per_s * (t - start_s)` to one channel after `start_s`. The default channel is `imu_accel_x_mps2`, default rate `0.05` in that channel's units per second, default start 10 s. `rate_per_s` may be negative. Any float channel except `t_s` is allowed.

**`thermal_runaway`** targets `temperature_c` only. After `onset_s`, extra bay heat is

```
heat_w * (exp(min(rate_per_s * elapsed, exp_cap)) - 1)   watts
```

Defaults: onset 18 s, `heat_w` 40, `rate_per_s` 0.12, `exp_cap` 3.

## Phase 2: test-plan runner

`reliability-lab run-plan` simulates each case and scores every criterion. The process exits 0 when all selected cases pass and 1 when any criterion fails. The same cases are pytest items in `tests/test_validation_plan.py`, so `python3 -m pytest` runs the plan too.

```bash
reliability-lab run-plan
reliability-lab run-plan --suite performance
reliability-lab run-plan --suite accelerated_life --format json
```

Suites:

| Suite | What it runs |
| --- | --- |
| `performance` | One nominal cycle: cruise track, takeoff and landing, powertrain, IMU and vibration |
| `reliability` | Two nominal cycles: voltage floor, bay temperature, RPM |
| `environmental` | Ambient sweep (-15, 0, 25, 40, 55 C) and vibration sweep (0.05 to 1.60 g RMS), other axes held |
| `stress` | Duty-cycle sweep (0.30 to 0.90) plus the built-in `max_stress` profile |
| `accelerated_life` | 2×2×2 grid of 40/55 C, 0.80/1.60 g, duty 0.75/0.95, three cycles each |

Each case carries its own limits (minimum cruise altitude, voltage floor, RMS band, and so on). A criterion is `statistic(signal) compared with a limit`, optionally during one flight phase. The text report prints every criterion with the observed value. Sweep points use `SimConfig.environment` so temperature, vibration, and duty can move independently of the five built-in profiles.

The shipped plan injects no faults. Limits for a healthy run:

* nominal pack voltage stays at or above 14.5 V for one or two cycles
* accelerated-life voltage stays at or above 12.0 V and bay temperature stays at or below 150 C
* cruise altitude stays inside 19.5–20.5 m and cruise speed inside 5.9–6.1 m/s
* measured vibration RMS stays within 10% of the commanded RMS

## Phase 3: statistics and plots

`reliability-lab life-summary` runs two studies and writes PNG charts:

```bash
reliability-lab life-summary --output-dir plots
reliability-lab life-summary --study duty --output-dir plots
```

The duty study holds 25 C and 0.08 g RMS, steps duty through 0.40, 0.60, 0.80, and 0.95, and calls the runner criterion `min(battery_voltage_v) >= 14`. The horizon is 6 cycles. A unit that is still above 14 V is right-censored. The thermal study flies the built-in `max_stress` profile until bay temperature exceeds 120 C. Eight seeds supply the Weibull sample.

For each group the table reports:

* unit failure fraction (failures / units)
* failures per cycle (failures / total time on test)
* mean cycles to failure of the units that failed
* Weibull shape (beta) and scale (eta), from a median-rank regression

A Weibull is reported when a group has at least three failures at different times. Otherwise the shape and scale columns are `n/a`. Charts:

* `duty_cycles_to_failure.png` and `duty_failure_rate.png` for the duty trend
* `thermal_weibull.png` for the temperature-ceiling wear-out plot

Failure time is the end of the first sample whose log prefix fails the criterion, measured in cycle units (60 s).

## Phase 4: failure-analysis report

`reliability-lab report` compares injected faults with a healthy log, runs the duty and thermal life studies, and groups every failure by signature. Each group has a mechanism and a mitigation. Censored life-test units are counted and are not failures.

```bash
reliability-lab report --output-dir reports
```

That writes `reports/failure_report.md`, `reports/failures_by_signature.png`, and `reports/cycles_by_signature.png`.

| Signature | How it is recognized |
| --- | --- |
| `battery_voltage_sag` | Voltage falls and current does not |
| `sensor_drift` | Exactly one sensor channel leaves the healthy trace |
| `thermal_runaway` | Bay temperature runs away and the load trace does not |
| `duty_voltage_wear` | Healthy pack crosses 14 V because duty is high |
| `thermal_wearout` | Healthy bay on `max_stress` crosses 120 C |

On this model the campaign is 17 failures and 2 censored units: one of each injected fault, 6 duty-wear failures (duties 0.60, 0.80, and 0.95, two seeds), 8 thermal-wear failures, and duty 0.40 surviving the horizon.

## Tests

```bash
python3 -m pytest
```

Phase 1 checks determinism, schema validity, and that each fault mode moves its target signal. Phase 2 checks that every validation case passes, that hotter, rougher, and higher-duty sweeps move temperature, vibration RMS, and current in that order, and that voltage sag, sensor drift, and thermal runaway each fail the criterion aimed at that signal. Phase 3 checks the failure-rate and Weibull math on known samples, writes PNG charts, and checks that higher duty reaches the voltage floor sooner. Phase 4 checks that each injected fault and each life-test limit lands in its signature, that the Markdown lists the mitigations, and that the chart files are PNGs.
