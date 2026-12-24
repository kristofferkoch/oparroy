# AC cable startup and slew

**Keep both 10 cm and 3 m in qualification.** Short leads put slightly
more peak current through the shared bias. The 3 m corner consumes more
timing margin. Neither length clears the [28 placements](x035-ac.md#one-node)
for fabrication. Two findings apply at both ends of the range.

- The first training high can disappear. Allow the first 0x55 for
  baseline recovery. Check the remaining training interval in firmware.
- A fast imposed edge demands more current than the output rating.
  Measure the loaded U2 edge and clamp current before accepting D5/D6.

Run `uv run python -m design.x035_ac_screen` and
`uv run pytest -q tests/test_x035_ac*.py` in the dev shell.
The [trial database](../design/x035_ac_parts.py) binds all 28 positions
to 14 order codes with stock snapshots and [vendor sheets](../datasheets/README.md#x035-ac-trial).
Keep the watchdog BAT54S order separate. Recheck stock, land patterns
and the final assembly BOM before ordering.

## Two active channels

The [ngspice screen](../design/x035_ac_screen.py) closes each send contact
onto its corresponding receive contact through a separate
[3365 span](cable-reach.md#1-cable-and-model). Both drivers switch together
from steady high with one local ground and a stiff supply. This stresses
the common D9 anode. It omits independent supplies and ground offsets.
The deck reads the fitted R/C values and diode connections from the DSL.
It substitutes ramps for U2, capacitance and leakage for U1 inputs and
stops before U1 outputs. RN1 and the MCU sit outside this analog model.

Reference run at 3.0 V, 25 °C, 1 Mbaud, 22 Ω drive and 5 ns ramps.
D9 current includes both junction capacitances. Use the higher first
peak of the two gates. Spread spans early and
late threshold crossings on both channels after the first character.
The mixed case includes the difference in propagation between cables.

| Lengths     | First high peak (V) | D9 peak (mA) | U2 peak per output (mA) | Spread (ns) | 64-bit interval error bound (ns) |
| ----------- | ------------------: | -----------: | ----------------------: | ----------: | -------------------------------: |
| 2 cm        |               1.725 |         8.80 |                    18.3 |        26.1 |                             20.6 |
| 5 cm        |               1.725 |         8.80 |                    18.7 |        26.2 |                             20.6 |
| 10 cm       |               1.725 |         8.78 |                    19.3 |        26.3 |                             20.7 |
| 30 cm       |               1.724 |         8.79 |                    20.8 |        26.7 |                             21.1 |
| 1 m         |               1.722 |         8.62 |                    21.4 |        29.3 |                             23.1 |
| 3 m         |               1.714 |         8.38 |                    21.4 |        42.1 |                             32.9 |
| 10 cm / 3 m |               1.725 |         8.43 |                    21.4 |        58.7 |                             32.9 |

Through 30 cm use a lumped π section with the sheet's L and C per metre.
Above that use 102 Ω and 4.86 ns/m. Split conductor resistance between
ends. The [tests](../tests/test_x035_ac_screen.py) compare both models on
the first two edges at all four short lengths. For the full 10 cm burst,
switching from π with a 2 ns step ceiling to distributed with 0.25 ns
changes spread from 26.26 to 26.34 ns. Resolve short flight times when
running distributed cases. Large steps can make ngspice stall.

## Recovery and timing

After DC idle, C5/C6 must recharge through 470 Ω, the cable source and
D9. The first high falls between the [Nexperia rising limits](../datasheets/74LVC2G17/notes/facts.md).
The receiver can miss both the initial start and the next high.
At 10 cm the bias dips to 0.417 V. Opening D9 drives the gate to
−0.354 V, outside recommended operation.

Use [eight training characters and the extended mark](x035-ac.md#acquire-from-silence),
0xE8 and 0x78. Check pad voltage from idle onward. From bit 10 require
each transition in its first half bit and hold until the next edge.
For rising edges reject a reversal that reaches 1.5 V or lower and
drops at least 0.4 V from a peak of at least 1.3 V. Mirror the test for
falling edges. This catches retriggers at intermediate thresholds.
The nine-bit high stays above 2.63 V from its first midpoint in the
reference cases. Hold needs the falling threshold, not another rise.

Bracket the falling crossings at bits 14 and 78 independently.
The [two-tick budget](two-ports.md#independent-link-clocks) totals
41.7 ns at 48 MHz. The 3 m bound leaves only 8.8 ns for capture
quantization, buffer variation and jitter. It cannot establish a pass.
Check threshold correlation, timer phase and UART handover before sync
at bit 88. The 120 ns spread allowance also includes both buffers.
Their tabulated delay uses different loading and input slew.

At 3.3 V the model gives gates of 0.197–3.248 V at 10 cm and
0.198–3.246 V at 3 m. Table 11 lacks a 3.3 V row. Obtain guaranteed
thresholds over the supply range before using those traces for timing.

## Fixture probes

Add `Trial(probe_pf=...)` at each end of both spans, on the cable side
of the series resistors. Use equal cable lengths and the reference run
above. The added capacitance models a contact and its attached probe.
It excludes lead inductance, switch parasitics and the routed stubs.

| Extra pF per contact | 10 cm spread ns | 10 cm interval error ns | 3 m spread ns | 3 m interval error ns |
| -------------------: | --------------: | ----------------------: | ------------: | --------------------: |
|                    0 |           26.26 |                   20.72 |         42.09 |                 32.97 |
|                    2 |           26.54 |                   20.96 |         42.78 |                 33.71 |
|                   10 |           27.86 |                   21.92 |         45.19 |                 36.21 |
|                   20 |           30.11 |                   23.58 |         48.51 |                 39.57 |
|                   50 |           39.13 |                   30.46 |         57.40 |                 47.86 |

At 3 m, 50 pF exceeds the 41.7 ns interval budget. Even 20 pF leaves
only 2.1 ns before timer and buffer uncertainties. Start with unloaded
contacts and compare a measured low-capacitance probe against that
baseline. None of these cases resolves the ambiguous first high.

For the [GW IBIS replay](x035-ac-ibis.md#reproduction), pass the same
`probe_pf` to the distributed trial with 10 pF per steering junction.
At 10 cm, adding 50 pF at each contact changes the typical falling
peak from 77.10 to 77.75 mA and the fast peak from 149.36 to 150.00 mA.
The local steering load still dominates this peak. These isolated edges
use stiff supplies and cannot qualify simultaneous rail current.

## Output current and model limits

See the [GW IBIS replay](x035-ac-ibis.md) for a vendor-based comparison.
The 150 Ω resistors follow the local steering diodes. They cannot
limit current into those junctions. With 5 Ω imposed drive and a
distributed 10 cm line, the first two edges demand the following
per-output peaks at 40 ps maximum step.

| Ramp (ns) |     1 |     2 |     3 |     5 |
| --------- | ----: | ----: | ----: | ----: |
| Peak (mA) | 70.95 | 41.51 | 30.02 | 20.27 |

The 1 ns case exceeds the 50 mA output limit. It also exceeds 100 mA
for two simultaneous outputs in the same direction. The source model
has no current limiting. This flags an assumption to resolve with a
vendor driver model or measured IV and slew. It does not predict silicon
damage. The model uses these approximations.

- Use fixed 10 pF per junction on [D5–D8](../datasheets/BAT54S/notes/facts.md#hongjiacheng-c7420333)
  and [D9](../datasheets/LBAT54ALT1G/notes/facts.md), 2 pF on
  [D10](../datasheets/RB751V-40/notes/facts.md) and 3.5 pF per
  [TVS](../datasheets/PESD5V0U1BL/notes/facts.md). These are single-bias
  values. Fit the diode equations to forward test points at 25 °C.
  The [D11](../datasheets/BZT52C3V9S/notes/facts.md) slope passes through
  3.9 V at 5 mA. Its sub-knee leakage remains unknown.
- At 2 cm, 10 cm and 3 m pair 5 Ω and 1 ns with +10% coupling,
  −10% reservoirs, 3.5 pF gates and 1 µA sourced into each input.
  Pair 22 Ω and 10 ns with −10% on both capacitor groups, 7 pF
  and 1 µA drawn. These sensitivity cases leave resistance nominal.
  They do not bound process, temperature or capacitance under bias.
- Before release check independent activity, actual code histories,
  package and trace parasitics, hot leakage, contact order, rail decay,
  sustained shorts and ESD residuals. Include D10 inrush into C3.
  A series capacitor passes a ground step. Keep live faults disabled.
