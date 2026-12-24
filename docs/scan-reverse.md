# Reverse SRCLK routing trial

## Placement and routing

Repeat the [24-case comparison](x035-discrete.md#scan-search) on the
discrete capture. Every row matches the [search results](x035-discrete-scan.csv).
Keep the centre band and seed 3 pin assignment to isolate the effect of
clock routing. The shortest legal serial order at those sites already
matches the control. Inset saves 3.77 mm of serial length in the estimate
but adds 21 crossings at its best score. The wide placement changes
serial order and adds 31.19 mm. Offset obstructs a ground escape.

Drive SRCLK from U39.29 toward the register that returns SDI. Follow
the data chain backwards along a trunk with short taps. Read the branch
points from the routed copper in source order.

```text
Clock   U39 → U20 → U21 → U28 → U27 → U26 → U25 → U18 → U24 → U23 → U22 → U17 → U29 → U19
Data    U39 ← U20 ← U21 ← U28 ← U27 ← U26 ← U25 ← U18 ← U24 ← U23 ← U22 ← U17 ← U29 ← U19 ← U39
```

Keep the stack, placement, pull resistors, pins, power feeds and data
routes fixed. A 0.05 mm grid search with all other signals fixed leaves
two hops open. Protect the scan routes, clock and debug distribution
and constrain SRCLK vias to the [return regions](x035-discrete.md#reference-transfers).
Release seven competing nets around the trunk. The
[overlay](../boards/ci/candidates/x035-reverse.txt) replaces SRCLK,
T0 SHG_B and sel, T2 BRK_A, ka#b and sel, and T3 SHG_B and SHV_B.
Refill and stitch both outer faces. The control stays the default.

## Copper comparison

Only SRCLK changes among the 16 extracted scan nets. All 12 serial
links have a shorter source-to-capture clock route than source-to-launch
on the reverse layout. The control has five. The longest reverse tap
from the trunk to a register is 3.19 mm.

| Stitched board                       |         Tree |       Reverse |
| ------------------------------------ | -----------: | ------------: |
| SRCLK planar copper (mm)             |       526.15 |        753.99 |
| SRCLK vias                           |           33 |            43 |
| Shortest to longest clock route (mm) | 86.77–193.20 | 101.18–736.24 |
| Total track (mm)                     |    20,030.81 |     20,262.99 |
| Total vias including stitching       |        2,411 |         2,411 |
| Screened transfers                   |          226 |           236 |

Both boards clear KiCad DRC and connectivity, return distance, plane
gaps and the parallel-run screen. The reverse trial retains 1.345 mm
minimum jig clearance. The [control hash](x035-discrete.md#reproduction)
identifies the original board. The reverse board SHA-256 is
`ab7bd016263f2cee91b82d635aa0657599c585b770e83c7f1694055eca832fff`.
Regeneration can change KiCad UUIDs.

## Timing comparison

For a resistor at U39.29 on either layout, see the [source termination sweep](scan-termination.md).

Compare each of the [448 scenarios](scan-drive.md#replay) with the same
model inputs on the other layout. The 15 non-clock nets reproduce the
same simulated edges. Each row below counts scenarios with at least
one reverse threshold crossing on SRCLK. The four serial output
variants repeat each clock simulation. Counts describe this grid only.

| Command ramp | 1 ns | 2 ns | 3 ns | 4 ns | 5 ns | 10 ns | 20 ns | Total |
| ------------ | ---- | ---- | ---- | ---- | ---- | ----- | ----- | ----- |
| Tree         | 64   | 60   | 36   | 32   | 24   | 0     | 0     | 216   |
| Reverse      | 64   | 52   | 48   | 40   | 24   | 12    | 4     | 244   |

Including COMMIT, 228 tree and 288 reverse cases flag. Restrict the
comparison to the 156 pairs where both layouts clear all sampled
threshold checks. For each layout take the tightest of the 12 links
in each case. The reverse trunk reduces the required minimum delay
minus hold in 36 pairs and increases it in 120. Only 20 reverse cases
give negative midpoint skew on every link. In 44 cases none do.

| Worst requirement across matched clear pairs |   Tree | Reverse |
| -------------------------------------------- | -----: | ------: |
| Minimum propagation minus hold (ns)          |  18.42 |   21.18 |
| Maximum propagation plus setup at 4 MHz (ns) | 232.69 |  230.62 |
| Maximum propagation plus setup at 1 MHz (ns) | 982.69 |  980.62 |

Keep the tree. The reverse trunk adds copper and crossings and tightens
the worst hold requirement. Both layouts still need hardware qualification.
These are interconnect budgets. Neither establishes device margin.

## Why the shorter path can cross later

Use the 4 mA curve, a 5 ns command, linear current extension and
8 pF HC595 inputs. Halve the section length to 5 mm and time step
to 12.5 ps for SRCLK. Neither layout recrosses a sampled clock
threshold in this case. Read time in ns from the command start.

| Layout  | Receiver | First 30% bound | First 50% | Final 70% bound |
| ------- | -------- | --------------: | --------: | --------------: |
| Tree    | U20.2    |           6.544 |     9.956 |          14.481 |
| Tree    | U21.2    |           6.531 |     9.914 |          14.456 |
| Tree    | U19.11   |           6.619 |    10.048 |          14.181 |
| Reverse | U20.2    |           4.366 |    16.204 |          18.081 |
| Reverse | U21.2    |           4.991 |    15.714 |          17.819 |
| Reverse | U19.11   |           9.619 |    10.889 |          12.344 |

On the reverse route U20 sees the leading edge first. The signal
then stays near 1.3 V for several ns, inside the threshold window.
U19 at the far end crosses 50% before either U20 or U21. This is
consistent with reflections on the loaded trunk. Physical tap order
alone cannot establish switching order.

At U21 to U20, midpoint skew increases from +0.041 to +0.490 ns.
The clock contribution including both windows grows from 7.95 to
13.09 ns. Adding the same 5.48 ns early data allowance from the
[Q7 reference](scan-drive.md#hold-breakdown) gives 13.43 and 18.57 ns
required minimum clock-to-output minus hold. Only SRCLK uses the
refined grid here. Real switching thresholds, source slew and losses
still need measurement.

## Replay

Run in the dev shell with the [HC165 model](scan-drive.md#replay).
The generator verifies both fixed geometry and assembled signal copper.

```sh
python -m boards.ci.x035_discrete_route build/tree
python -m boards.ci.x035_discrete_route build/reverse --reverse-clock
for dir in build/tree build/reverse
do
    pcb="$dir/ac-discrete.kicad_pcb"
    kicad-cli pcb drc --format json -o "$dir/drc.json" "$pcb"
    python -m boards.ci.emc --x035 "$pcb"
    python -m boards.ci.scan_paths "$pcb" >"$dir/paths.json"
    python -m boards.ci.scan_drive "$pcb" hc165.ibs --jobs 8 >"$dir/sweep.json"
done
```
