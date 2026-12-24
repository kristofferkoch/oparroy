# SRCLK source termination

See the [paired SRCLK and COMMIT study](scan-pairs.md) for independent drive and termination settings.

## Experiment

Use the [two routed boards](scan-reverse.md#copper-comparison) without
placement or routing changes. Insert an ideal resistor between the RP2040
GPIO18 pad model and the first SRCLK copper at U39.29. At 0 Ω connect
the pad directly. The nonlinear pad current still depends on voltage at
the GPIO side of the resistor. Leave COMMIT, SDO and the register
drivers unchanged. A physical resistor would add one placement and
require a new escape, placement review and routing checks.

Sweep 0, 10, 22, 33, 47, 68 and 100 Ω. The external resistance adds to
a driver whose impedance varies with current and drive setting. The
65 Ω line assumption applies to each unloaded section. Taps, receiver
loads, vias and branches change the impedance seen by the driver.

At each resistance on each layout use all four drive curves, seven
command ramps, both current extrapolations and both HC595 loads from
the [pad study](scan-drive.md#model-coverage). This gives 112 distinct
clock cases. Cross each with the four Q7S scenarios to evaluate setup
and hold on all 12 links at 1 and 4 MHz. Reuse the original 0 Ω
waveforms and all non-clock edges from the two board-bound sweeps.
Recompute the timing budgets and compare the controls with the original
reports. The runs use the same conservative [hold terms](scan-plane.md#routed-edge-screen).

## Clock and timing results

Count one case if any of the 13 SRCLK receivers crosses back through
30%, 50% or 70% of 3.3 V on either edge. Each drive column counts
28 cases. The total counts 112. The four Q7S variants share the same
clock waveform. Counts describe this grid only.

| Layout  |   Ω | 2 mA | 4 mA | 8 mA | 12 mA | Total | Hold (ns) | Setup (ns) |
| ------- | --: | ---: | ---: | ---: | ----: | ----: | --------: | ---------: |
| Tree    |   0 |   13 |   14 |   14 |    13 |    54 |     18.42 |     232.69 |
| Tree    |  10 |   12 |   15 |   14 |    13 |    54 |     19.14 |     231.87 |
| Tree    |  22 |   13 |   14 |   11 |    12 |    50 |     20.11 |     230.97 |
| Tree    |  33 |   11 |   11 |   12 |    11 |    45 |     21.09 |     229.92 |
| Tree    |  47 |   10 |   12 |    9 |    12 |    43 |     22.59 |     228.55 |
| Tree    |  68 |    9 |    9 |    9 |    10 |    37 |     25.01 |     226.09 |
| Tree    | 100 |   10 |    8 |    8 |     8 |    34 |     29.05 |     222.00 |
| Reverse |   0 |   19 |   16 |   14 |    12 |    61 |     20.87 |     231.10 |
| Reverse |  10 |   19 |   18 |   11 |     8 |    56 |     21.44 |     230.47 |
| Reverse |  22 |   17 |   13 |   11 |    13 |    54 |     22.06 |     229.42 |
| Reverse |  33 |   16 |   16 |    5 |     8 |    45 |     23.09 |     227.94 |
| Reverse |  47 |   18 |   17 |    8 |     4 |    47 |     25.49 |     226.17 |
| Reverse |  68 |   16 |   18 |   20 |    16 |    70 |     29.38 |     222.20 |
| Reverse | 100 |   10 |    4 |   12 |    20 |    46 |     33.05 |     218.33 |

The timing columns compare the same 24 clock cases that clear every
sampled threshold check across both layouts and all seven resistances.
Use all four Q7S variants. Hold gives the largest required minimum
propagation minus hold. Lower is better. Setup gives the smallest
allowable propagation plus setup at 4 MHz. Higher is better.
At 1 MHz add 750 ns to setup. Hold stays unchanged. A flagged
waveform can invalidate a single-edge budget.

## What the resistor changes

Repeat 36 clock cases at 5 mm maximum section length and 12.5 ps
step. Use both layouts, the 4, 8 and 12 mA curves, 0, 22, 33, 47,
68 and 100 Ω, a 5 ns command, linear extension and 8 pF HC595 inputs.
The refined and nominal runs agree on which cases flag. Keep the
original data waveforms. These examples use 8 mA.

| Layout  |   Ω | Peak beyond rails (mV) | Largest reversal inside band (mV) | U21 to U20 required delay minus hold (ns) |
| ------- | --: | ---------------------: | --------------------------------: | ----------------------------------------: |
| Tree    |   0 |                    171 |                                 0 |                                      9.49 |
| Tree    |  33 |                     19 |                                 8 |                                     13.90 |
| Tree    |  68 |                      9 |                               \<1 |                                     18.65 |
| Reverse |   0 |                   1196 |                               104 |                                     17.73 |
| Reverse |  33 |                      6 |                                66 |                                     18.74 |
| Reverse |  68 |                      2 |                                64 |                                   Flagged |

Peak excursion takes the maximum outside 0 to 3.3 V across all
receivers and both polarities. The HC595 loads omit input clamps and
the line model omits loss, so these values compare damping only.
They cannot establish actual pin stress.

For the reversal metric, normalize each polarity as an upward edge.
Clip to 30–70% of 3.3 V, then measure the largest drop from a previous
maximum in the first 55 ns. This catches motion between the three
sampled thresholds. At 33 Ω on the reverse trunk, U20 rises to about
1.32 V then falls to 1.26 V. The plateau stays between the 30% and
50% thresholds. At 68 Ω it moves across the 30% threshold. The
reverse trunk can therefore flag more often even as overshoot falls.

## Bench shortlist

Keep the centre-fed tree as the default. Compare 0, 22 and 33 Ω on the
tree at 8 mA before committing a resistor to the BOM. The reverse trunk
has a useful region near 33 Ω at 8 mA and 47 Ω at 12 mA. Its best
SRCLK count alone gives an incomplete comparison.

| Layout  | Drive |   Ω | SRCLK flags / 28 | Any flags / 28 | Hold (ns) | Setup (ns) |
| ------- | ----: | --: | ---------------: | -------------: | --------: | ---------: |
| Tree    |  8 mA |   0 |               14 |             14 |     13.90 |     237.23 |
| Tree    |  8 mA |  22 |               11 |             12 |     14.88 |     236.23 |
| Tree    |  8 mA |  33 |               12 |             14 |     15.69 |     235.42 |
| Tree    |  8 mA |  47 |                9 |             12 |     16.99 |     233.99 |
| Reverse |  8 mA |   0 |               14 |             18 |     17.52 |     234.01 |
| Reverse |  8 mA |  33 |                5 |             12 |     17.94 |     234.16 |
| Tree    | 12 mA |   0 |               13 |             14 |     13.68 |     237.46 |
| Reverse | 12 mA |   0 |               12 |             18 |     15.95 |     235.83 |
| Reverse | 12 mA |  47 |                4 |             14 |     19.04 |     233.03 |

Each drive has seven matched clear clock cases here. Compare timing
within a drive. COMMIT accounts for all additional flags. Changing
only SRCLK leaves that waveform unchanged. Among the 28 cases at
8 mA, the reverse trunk with 33 Ω flags only at 1 and 2 ns. At 12 mA
with 47 Ω the same holds. The other four-flag combination, reverse
at 4 mA with 100 Ω, requires 30.60 ns on its matched hold screen.

The RP2040 slew bit has no verified ramp mapping. Neither register
has a guaranteed minimum delay at 3.3 V here. These figures cannot
qualify production settings. Probe the near and far receivers on
both edges and check COMMIT separately. Include the resistor footprint
and its escape in any new copper extraction.

## Replay

Generate the boards as in the [reverse trial](scan-reverse.md#replay).
Use the same private HC165 file. The sweep always includes the direct
control and records each value under `clock_series_ohm`.

```sh
for dir in build/tree build/reverse
do
    python -m boards.ci.scan_drive "$dir/ac-discrete.kicad_pcb" hc165.ibs \
        --clock-ohms 10 22 33 47 68 100 --jobs 8 >"$dir/termination.json"
done
```
