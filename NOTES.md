# Notes

How ReliabilityLab is put together, and what it deliberately does not do.

## Model

The device under test is a scripted multirotor, not a closed-loop flight controller. Each 60-second cycle is preflight, takeoff, cruise, maneuver, landing, and cooldown. Position and speed come from that script. Battery state of charge and bay temperature carry from cycle to cycle.

* Pack voltage is open-circuit voltage minus current times internal resistance. Cell voltage does not depend on temperature.
* Current is electrical power divided by open-circuit voltage. Power follows thrust, and thrust follows duty cycle and the phase factor.
* Bay temperature is one thermal mass. Heat is I-squared-R plus a fraction of electrical power, minus a loss to ambient.
* IMU axes are navigation frame (east, north, up). At rest the vertical accelerometer reads about +9.81 m/s^2.
* Noise is an integer hash of `(seed, sample index, channel)`. The same inputs reproduce the same file bytes. Logs do not contain a wall-clock timestamp.

Injected faults are applied on top of that plant:

* Battery sag adds resistance and a voltage offset after onset. It does not change current.
* Sensor drift adds a ramp to one channel. It does not change the plant.
* Thermal runaway adds accelerating heat after onset. It changes only temperature.

## Life tests

The duty study holds 25 C and 0.08 g RMS and steps duty through 0.40, 0.60, 0.80, and 0.95. Failure is `min(battery_voltage_v) >= 14` failing. The horizon is 6 cycles. Duty 0.40 survives, so those units are right-censored. Higher duty crosses 14 V sooner.

The thermal study flies the built-in `max_stress` profile until bay temperature exceeds 120 C. Eight seeds (1 through 8) supply the sample. The crossing moves by only a few tenths of a second, so the Weibull shape is very large. That is wear-out, not a random failure time.

Failure time is the end of the first sample whose log prefix fails the criterion, in cycle units (60 seconds). A unit that never fails is censored at the horizon, not at the last sample timestamp.

## Weibull

The fit is a median-rank regression: plotting position `(rank - 0.3) / (n + 0.4)`, then ordinary least squares of `ln(-ln(1-F))` on `ln(cycles)`. Right-censored units adjust the ranks and are not plotted as failures. The fitted mean is `eta * gamma(1 + 1/beta)`.

A fit is reported only when at least three failures occur at different times. Two points always define a line, including a near-vertical line from a one-sample difference, so those fits are omitted. Identical times have no finite slope.

`unit_failure_fraction` is failures divided by units. `failures_per_cycle` is failures divided by total time on test. `mean_cycles_to_failure` is the arithmetic mean of the failed units only. Censored units are not in that mean.

## Failure signatures

The report does not trust the fault name by itself. For an injected fault it subtracts a healthy log of the same seed and profile and looks at which channels moved:

* Only `battery_voltage_v`, and it fell: `battery_voltage_sag`.
* Only `temperature_c`, and it rose: `thermal_runaway`.
* Exactly one other sensor channel: `sensor_drift`.
* Anything else: `unclassified`.

Life-test failures are named from the limit they crossed. The 14 V floor is `duty_voltage_wear`. The 120 C ceiling is `thermal_wearout`. Those two are not the injected sag and runaway faults: in the wear cases the load and the temperature follow the stressed plant, and more than one part of the trace is allowed to move.

Each signature in the report carries the mitigation that matches that mechanism. A sag mitigation is the wrong response to duty wear, because current is unchanged in the sag and it does follow duty in the wear case.

## What this is not

There is no flight controller, no real vehicle log, and no claim that the Weibull parameters transfer to hardware. The thermal mass, the 14 V floor, and the 120 C ceiling are test limits for this model. Phase 4 is the end of this pipeline.
