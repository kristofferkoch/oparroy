# GW output current during AC link switching

See the [resistor placement and diode comparison](x035-ac-protection.md)
for the proposed launch change.

The [1 ns, 5 Ω trial](x035-ac-screen.md#output-current-and-model-limits)
applies a deliberately strong source. Neither number comes from the
buffer sheet. The 71 mA result warrants checking. The
[GW model](../datasheets/74LVC2G17/notes/ibis.md) also predicts brief
peaks above 50 mA, including under the vendor's timing load.

## External pin current

Drive both channels together with identical 10 cm cables and 10 pF
per D5/D6 junction. Take the larger magnitude across pins 4 and 6
in each direction. Each edge starts at DC equilibrium. The last column
uses pin 4 with the separate 50 pF and 500 Ω timing load.

| IBIS column    | Fall (mA) | Rise (mA) | Time above 50 mA, fall / rise (ns) | Timing load, fall / rise (mA) |
| -------------- | --------: | --------: | ---------------------------------: | ----------------------------: |
| Slow, 3.0 V    |      38.5 |      34.6 |                              0 / 0 |                   46.1 / 40.1 |
| Typical, 3.3 V |      77.1 |      63.2 |                        0.71 / 0.62 |                   97.1 / 77.9 |
| Fast, 3.6 V    |     149.4 |     119.2 |                        0.66 / 0.76 |                 198.4 / 151.1 |

These are paired process, temperature and voltage corners. Changing
the supply alone does not select a different column. Keep the external
diode models at 25 °C. Resolve the actual temperature range separately.

At typical drive, 2 cm, 10 cm and 3 m all give 77–78 mA falling.
D5 and D6 load the pins directly, ahead of the 150 Ω resistors.
Changing the assumed capacitance of **each** junction to 5 pF and 2 pF
gives 54.7 and 30.4 mA falling at 10 cm. The [10 pF figure](../datasheets/BAT54S/notes/facts.md#hongjiacheng-c7420333)
is a maximum at one reverse bias. Neither junction stays at that bias.
The smaller values are sensitivities.

**Keep qualification open.** The [output rating](../datasheets/74LVC2G17/notes/facts.md)
gives no switching pulse exception. The timing fixture comparison shows
why a peak-only test cannot establish damage. It does not authorize
exceeding the rating. Obtain Nexperia's repetitive pulse guidance for
both outputs, confirm the package revision and measure loaded slew
with a known probe capacitance. Characterize D5/D6 charge versus bias
before selecting lower-capacitance steering or moving the resistors.
Do not infer VCC or ground current by summing output peaks.

## Reproduction

Run `uv run python -m design.x035_ac_ibis /path/to/lvc2g17.ibs` in
the dev shell with a private copy of the [specified revision](../datasheets/74LVC2G17/notes/ibis.md).
The [replay](../design/x035_ac_ibis.py) checks the file digest before
parsing the fixed selectors, units and fixtures. CI checks the load and
file rejection. Vendor replay requires the separate file.

For each waveform sample solve two simultaneous die current balances.
For fixture voltage F, die voltage V and supply S the equation is

```text
ku × Iup(S − V) + kd × Idown(V) = (F − V)/50 Ω − Ccomp × dV/dt
```

Use adjacent sample slopes and linear interpolation. Replay the two
50 Ω loads without package parasitics. The worst difference at the
original sample times across all twelve traces is 32.2 mV or less.
The 40 mV rejection threshold is a numerical check on reconstruction.
The same waveforms supply the coefficients, so replay cannot validate
the underlying silicon model.

Include pin R/L/C for the timing load and the shared AC circuit.
Use distributed lines, stiff rails, isolated 25 ns windows and a 3 ps
step ceiling. Sum sampled intervals above 50 mA in magnitude. Tightening
the ceiling to 1 ps at 10 cm changes peak currents by less than 0.1 mA.
The output model omits shared rail inductance, supply bounce, thermal
stress and cumulative damage. Rerun with measured loads before release.
