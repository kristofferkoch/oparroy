# X035 receiver damping study

This pre-layout study evaluates the [594 board](x035-clear.md) with 33 Ω
sources and 68 Ω branches on SRCLK and COMMIT. The storage-clear
and mux address trees have no fitted series resistors. All changes
below are simulated substitutions using board `3b7ca5453e80`. The selected
damping and buffering feed the [routed 1 MHz delay candidate](x035-delay.md);
use that candidate's results for release review.

## Reproduce

Generate the [protected layout](x035-efuse.md#protected-layout).
Run the [ngspice screen](../boards/ci/scan_margin.py) with the board
and its matching reference map in the same directory.

```sh
board=build/protected/ac-efuse.kicad_pcb
python -m boards.ci.scan_margin "$board" >build/screen.json
python -m boards.ci.scan_margin "$board" --fine --address-study >build/a0.json
```

The extractor checks the pad sets and fitted parts against the DSL.
It models all branches and stubs with the [scan ladder](../boards/ci/scan_si.py),
65 Ω, 6 ps/mm, 1.6 mm via barrels and 0.5 pF extra per via. The
lossless sections are at most 10 mm with 25 ps time steps. Fine mode
halves both. Each simulation applies one linear step from a settled
state for 98 ns. A falling step is the DC complement by linearity.
Count each net, load, ramp and drive combination once if any receiver
recrosses a sampled threshold. These counts have no probability weight.

For clocks and clear, sample 30%, 50% and 70% of 3.3 V. For the
selects at 3.2 V, use 0.96 V, 1.68 V and 2.4 V in both directions
with the fitted 47 kΩ pull-down. Record the largest backward voltage
movement within the whole input band too. Small reversals between
sampled thresholds still matter. A flag alone cannot prove a false
edge inside the device.

## Fitted versus receiver resistors

The paired experiment inserts 150 Ω at **each IC input** on the
selected net, immediately before the assumed input capacitance.
Measure at the input after the resistor. Keep the original source
and branch resistors. Use 1 and 5 ns ramps throughout.

| Net           | Inputs | Copper pF | Fitted flags | Input resistor flags |
| ------------- | -----: | --------: | -----------: | -------------------: |
| SRCLK         |     13 |      67.3 |         4/42 |                 0/42 |
| COMMIT        |     13 |      62.5 |         5/42 |                 0/42 |
| Storage clear |     12 |      53.1 |         8/12 |                 0/12 |
| swio_a0       |     12 |      50.5 |         9/18 |                 1/18 |
| swio_a1       |      6 |      25.4 |         8/18 |                 0/18 |
| swio_a2       |      3 |      11.5 |         1/18 |                 0/18 |

Clock drivers span 20, 35 and 50 Ω with uniform 4 through 10 pF
loads in 1 pF steps. Clear uses 20 and 50 Ω with 4, 8 and 10 pF.
Select drivers span 50, 100 and 150 Ω with 2, 4 and 6 pF per input.
These are sensitivity assumptions. The [UMW switch data](../datasheets/SN74LVC1G3157/notes/umw.md)
give analog terminal capacitances. Do not substitute those for the
select input. The select model excludes probe capacitance.

Changing R354 alone to 150 Ω leaves 2/42 SRCLK flags. Changing R362
alone to 120 Ω leaves 2/42 COMMIT flags. Both lengthen settling.
A single 33 or 68 Ω resistor at the clear source still leaves all six
fast-edge cases flagged. Keep the existing clock resistor values for
the next comparison.

Receiver isolation reduces worst clear reversal from 737 mV to
less than 1 mV. Across the paired cases the last modeled threshold
crossing moves from 15.1 to 14.9 ns on clear, 27.2 to 28.9 ns on
SRCLK and 26.4 to 28.1 ns on COMMIT. The 38 additional clock and
clear resistors would require new footprints and routing. Validate
the rerouted branches and serial hold before adopting the change.
A longer firmware startup delay cannot repair a same-edge hold failure.

## Address drive

The 12 loads on swio_a0 reach 90 pF total at just 3.3 pF each.
The [switch limit](../datasheets/SN74LVC1G3157/notes/umw.md) is
10 ns/V. Check the time from the first to the final threshold across
the whole band and across each of twelve 120 mV slices. The slice
test counts dwell and reversals and rounds outward to adjacent
samples. It cannot bound the instantaneous slope.

With 150 Ω at each input and the original driver range, swio_a0
still exceeds 10 ns/V in 4/18 whole-band cases and 11/18 slice
cases. Even swio_a1 exceeds it in 3/18 slice cases. A clean
threshold count cannot establish slew compliance.

The fine address sweep varies effective driver resistance as well as
receiver resistance. For swio_a0, use 25, 50, 75, 100 and 150 Ω
drivers with 150, 220, 330 and 470 Ω input resistors. Cross-check
the lighter nets at 25 and 50 Ω with 150 and 220 Ω input resistors.
Keep both ramps and all three loads. At 75 Ω on swio_a0, even 470 Ω
at the inputs leaves two of six cases over the slice limit.

| Candidate at 25 and 50 Ω drive | Worst swio_a0 slice | Worst swio_a1 slice | Worst swio_a2 slice | Sampled returns |
| ------------------------------ | ------------------: | ------------------: | ------------------: | --------------: |
| 150 Ω per input                |           7.50 ns/V |           4.59 ns/V |           2.50 ns/V |            0/36 |
| 220 Ω per input                |           7.19 ns/V |           4.48 ns/V |           2.92 ns/V |            0/36 |

## Next layout decision

Evaluate 150 Ω at the IC end of all six nets and a non-inverting
buffer for the three address outputs. This option uses one resistor
value at 59 inputs. Preserve a defined low address on reset. Confirm
the buffer's actual rising and falling drive at 3.2–3.4 V with the
loaded tree before picking a part. The 25 and 50 Ω cases describe a
target for comparison. No fitted HC594 drive guarantee follows from
them. Include buffer delay in the address settling time before
programming grant.

First measure U19 pin 7 and the far swio_a0 switch inputs with a
low-capacitance probe. Check loaded clear at U129 pin 8 and the far
594s. Check U22 pin 11 and U27 pin 12 with the programming request
held and released. Cross-check scan timing at 1 and 4 MHz. Real
transmission loss, package inductance, clamp currents, crosstalk,
process variation, mixed loads and the extra resistor fanout copper
can all change the ranking. Keep fabrication on hold until the
selected layout passes the [release review](ci-bringup.md).
