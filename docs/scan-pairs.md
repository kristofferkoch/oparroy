# Joint SRCLK and COMMIT termination

See the [PicoDVI fixture replay](scan-dvi.md) for the fast-edge risk and
the revised bench comparison at 2 and 12 mA.

Use 12 mA on both outputs with 82 Ω on SRCLK and 91 Ω on COMMIT
as the first bench trial. Keep the centre-fed tree. This pair gives
the fewest sampled threshold flags and the smallest hold requirements
among the ties. It still flags every 1 and 2 ns case. Test 91 Ω on
both nets to share a value, and 33 Ω on both to reduce the required
delays if the edges prove slow enough. Preserve a direct control.

## Resistor refinement

At 12 mA extend both resistor lists with 75, 82, 91, 120 and 150 Ω.
This gives 144 pairs including 49 from the main sweep. Eight tie at
8/28 matched and 192/392 independent flags. SRCLK takes 82, 91,
100 or 120 Ω and COMMIT takes 91 or 100 Ω. Among the 20 matched
cases clear for each of these pairs, the worst requirements are as
follows for three alternatives.

| SRCLK / COMMIT Ω | Shift hold (ns) | Control hold (ns) | Setup at 4 MHz (ns) |
| ---------------- | --------------: | ----------------: | ------------------: |
| 82 / 91          |           20.44 |             14.98 |              230.48 |
| 91 / 91          |           21.51 |             14.98 |              228.83 |
| 100 / 100        |           22.66 |             16.05 |              228.18 |

At 82 / 91 Ω the minimum last shift to release and release to next
shift gaps are 234.68 and 235.09 ns. The shortest bounded COMMIT low
pulse is 111.12 ns. The largest modeled excursions across all 28 cases
are 70 mV on SRCLK and 89 mV on COMMIT. These figures describe a
model, with device timing and actual voltage stress still unchecked.

Repeat the 2, 3 and 4 ns commands with both extrapolations and loads at
5 mm maximum section length and 12.5 ps steps. Check SRCLK at 82 and
91 Ω and COMMIT at 91 Ω. All 36 classifications agree with the original
grid. In a separate spot check the 12 mA, 33 Ω COMMIT case at 3 ns,
8 pF and linear extension changes from clear to flagged. Treat marginal
results cautiously.

## Main sweep

Rank by the number of matched cases with a threshold return. Check
independent corners and compare both hold requirements to break ties.
No cost weighting or assumed device margin enters this ranking.

| SRCLK mA / Ω | COMMIT mA / Ω | Flags / 28 | Independent / 392 | Shift hold (ns) | Control hold (ns) | Setup (ns) |
| ------------ | ------------- | ---------: | ----------------: | --------------: | ----------------: | ---------: |
| 12 / 0       | 12 / 0        |         13 |               264 |           13.68 |              8.15 |     237.46 |
| 8 / 47       | 12 / 0        |         11 |               230 |           16.99 |              8.15 |     233.99 |
| 12 / 33      | 12 / 33       |         11 |               229 |           15.27 |              9.49 |     235.72 |
| 12 / 68      | 12 / 68       |         10 |               220 |           18.76 |             12.48 |     232.32 |
| 8 / 68       | 12 / 68       |          9 |               211 |           19.26 |             12.48 |     231.72 |
| 12 / 100     | 12 / 100      |          8 |               192 |           22.66 |             15.99 |     228.36 |

Compare timing on the same ten cases that clear all 784 combinations.
Setup gives the smallest 4 MHz allowance for propagation plus setup.
Among the nine ties at eight flags, 12 mA with 100 Ω on both nets
gives the smallest requirements on both hold paths. Across its own
20 clear cases, shift and control hold requirements reach 22.66 and
16.05 ns. Setup allows 228.18 ns. Minimum last shift to COMMIT and
COMMIT to next shift gaps are 231.58 and 234.50 ns. The shortest
bounded low pulse is 110.00 ns.

The nine ties flag all 1 and 2 ns cases and clear every 3, 4, 5,
10 and 20 ns case. All 784 combinations clear the 10 and 20 ns
commands. No pair clears any 1 ns case. These ramps do not map to
the two slew settings without measurement.

## Method

Keep the [centre-fed copper](x035-discrete.md#reproduction), scan
order, pad assignments and supervisor schedule. Insert ideal series
resistors at GPIO18 (SRCLK) and GPIO21 (COMMIT), ahead of the first
trace. Zero means a direct connection. No footprint or escape change
enters the model. SDO follows SRCLK drive with no added resistor.

For each net cross 2, 4, 8 and 12 mA with 0, 10, 22, 33, 47, 68
and 100 Ω. Pair all 28 choices with all 28 choices on the other net.
Reuse the [board-bound SRCLK study](scan-termination.md) and the serial
waveforms. Simulate COMMIT from high, low for 125 ns between command
starts, then high. This reproduces the [load and latch sequence](scan-plane.md#1-architecture-one-daisy-chain).
The earlier SRCLK study starts both nets low. Use its SRCLK results
only for the clock comparison.

Each pair has 28 matched cases. Share the 1, 2, 3, 4, 5, 10 or 20 ns
command, the flat or linear extension of the pad curves, and the 4 or
8 pF HC595 input load. Count a case once if either edge at any input
returns through 30%, 50% or 70% of the supply. Count the two nets
separately as well. For a second screen keep load common and cross
the two sets of 14 ramp and extension choices independently. Count
each union once out of 392. These counts describe sensitivity only.

The [timing checker](scan-plane.md#routed-edge-screen) takes the worst
of four serial-driver combinations. The shift requirement bounds
minimum clock-to-output delay minus hold. The control requirement
bounds the minimum delay from the first 595 latch through the control
and sense path minus the parallel hold time at the last 165 load
release. Both are lower bounds on delays the devices must supply.
Larger requirements are harder to meet. For 1 MHz add 750 ns to the
4 MHz interstage setup budget and each one-period gap around COMMIT.
Neither hold requirement improves.

## Replay

Run with the [HC165 model](scan-drive.md#replay). Adding
`--commit-ohms` selects the compact paired report. The runner adds
zero to both resistor lists, keeps the two drive strengths independent
and emits one row per matched case with the worst serial budgets.
Group rows by both drive and resistance fields. A case flags if either
return count is nonzero. To test independent edge assumptions, pair
each SRCLK return count with each COMMIT return count at the same load.
Use the included setup values for 4 MHz.

```sh
python -m boards.ci.x035_discrete_route build/tree
python -m boards.ci.scan_drive build/tree/ac-discrete.kicad_pcb hc165.ibs \
    --clock-ohms 10 22 33 47 68 100 --commit-ohms 10 22 33 47 68 100 \
    --jobs 8 >build/tree/pairs.json
```

The [model limits](scan-drive.md#model-coverage) apply here. Static
curves do not characterize dynamic drive. The missing HC595 clamps
and trace losses make excursions comparative only. Test at the
receivers with the actual slew bit, probe loading and supply corners.
Verify minimum device delays before claiming timing closure.
