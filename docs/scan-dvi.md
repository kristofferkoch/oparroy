# PicoDVI as a scan driver cross-check

The routed boards below are comparison candidates. Use the
[protected 1 MHz delay candidate](x035-delay.md) for current release review.

Keep the centre-fed tree and two source resistor options for bench trials.
The [previous sweep](scan-pairs.md) favours 82 Ω on SRCLK and 91 Ω on
COMMIT when it includes slow commands. PicoDVI gives no support for
counting on those slow commands. Its results constrain a 2 mA surrogate
under specific assumptions. They leave the real 12 mA edge unknown.

## Fixture

Use the [published pad settings, schematic and eight measurements](../datasheets/RP2040/notes/quirks.md)
and the [scan driver](scan-drive.md#model-coverage). Drive complementary
2 mA pads together through 270 Ω each into separate 50 Ω pull-ups to
3.3 V. Add equal shunt capacitance per leg at the GPIO and equal
capacitance per leg at the sink. The two capacitances are sensitivity
variables. The reports give neither value.

Measure 20% to 80% of the settled **differential** swing at the sink,
following [HDMI test 7-4](https://cdn.teledynelecroy.com/files/manuals/qphy-hdmi-om-e.pdf#page=22).
Use one isolated transition. Swapping legs gives the same time for the
other polarity. This approximation omits lane skew, package inductance,
fixture loss, scope response and pattern history. It cannot predict the
spread of the reported modes or their systematic rise/fall difference.

The model gives 903.26 mV peak-to-peak. The published eyes give
[892.32 mV](https://github.com/Wren6991/PicoDVI/blob/34bc82555860de4b35ed87e9383536660f91fcef/img/eye_mask_vga60.png)
and [896.76 mV](https://github.com/Wren6991/PicoDVI/blob/34bc82555860de4b35ed87e9383536660f91fcef/img/eye_mask_720p30.png).
Agreement within 1.3% checks the static divider. Many dynamic models
can produce that same swing.

## Fits

Accept a simulated time within the observed 1.0882–1.1482 ns envelope.
This is a comparison window across lanes, polarities and video modes.
It carries no statistical confidence. Sweep full linear command duration
from 25 to 2200 ps in 25 ps steps at 5 ps maximum transient step.
Cross eight pad and three sink capacitances with both extrapolations of
the static pad curves. Selected matching grid points span these ranges.

| Pad / sink (pF) | Flat tail (ps) | Linear tail (ps) |
| --------------- | -------------: | ---------------: |
| 0 / 0           |      1825–1900 |        1825–1900 |
| 2 / 2           |      1825–1900 |        1825–1900 |
| 5 / 2           |      1750–1825 |        1750–1825 |
| 8 / 2           |      1575–1675 |        1600–1675 |
| 10 / 2          |      1025–1350 |        1375–1500 |
| 10 / 5          |        25–1075 |        1225–1375 |
| 12 / 2          |           none |        1000–1200 |
| 15 / 2          |           none |             none |

For negligible capacitance the measured duration is about 60% of the
command. At 10 / 5 pF the flat-tail model can spend nearly the full
edge charging capacitance even for the fastest tested command. The fit
cannot identify a reliable lower bound. No tested fit exceeds 1.9 ns.

## Routed replay

Carry the GPIO capacitance **before** the source resistor. Leave the
DVI sink and its capacitance behind. This assumes the GPIO capacitance
belongs to the pad rather than the DVI board. Keep the
[existing board, loads, pulse polarities and threshold screen](scan-pairs.md#method).
Use these five representative fits for each tail, each with 4 and 8 pF
scan loads. The 12 mA replay borrows the 2 mA command as a sensitivity
test. It has no independent fixture calibration.

| Pad / DVI sink (pF) | Flat command (ps) | Linear command (ps) |
| ------------------- | ----------------: | ------------------: |
| 0 / 0               |              1875 |                1875 |
| 5 / 2               |              1775 |                1775 |
| 8 / 2               |              1625 |                1625 |
| 10 / 2              |              1225 |                1450 |
| 10 / 5              |               500 |                1300 |

Count a scenario once if either net returns through a sampled threshold
at any receiver on either edge. Excursions are maximum modeled millivolts
outside the rails over all 20 scenarios. Missing clamps and losses limit
their accuracy. A threshold return indicates risk, not a verified extra
clock or a failure probability.

| Drive (mA) | SRCLK / COMMIT (Ω) | Flagged / 20 | SRCLK / COMMIT excursion (mV) |
| ---------- | ------------------ | -----------: | ----------------------------: |
| 2          | 0 / 0              |           20 |                     214 / 205 |
| 2          | 33 / 33            |           20 |                     104 / 105 |
| 2          | 68 / 68            |           20 |                       31 / 54 |
| 2          | 82 / 91            |           17 |                       21 / 40 |
| 2          | 100 / 100          |           20 |                       13 / 36 |
| 2          | 150 / 150          |           20 |                        0 / 17 |
| 2          | 220 / 220          |           20 |                         0 / 0 |
| 12         | 0 / 0              |           17 |                     929 / 809 |
| 12         | 33 / 33            |           20 |                     158 / 231 |
| 12         | 68 / 68            |           20 |                       54 / 91 |
| 12         | 82 / 91            |           20 |                       42 / 69 |
| 12         | 100 / 100          |           20 |                       34 / 67 |
| 12         | 150 / 150          |           20 |                        9 / 51 |
| 12         | 220 / 220          |           20 |                        0 / 17 |

Cross all 14 settings on each net by matching fit and load. The lowest
count is 15/20 with 2 mA and 82 Ω on SRCLK plus 12 mA direct on COMMIT.
The latter reaches 809 mV outside the rails in this model. Prefer
2 mA slow with 82 / 91 Ω for the first bench comparison against 12 mA
with the same resistors. Its three clear cases all use the linear tail
and 4 pF. Probe U23.11 and U23.12 along with both sources. For 5 / 2 pF
and 1775 ps, halving section length and time step to 5 mm and 12.5 ps
preserves all 16 per-net flag decisions at 82 / 91 Ω. Four exact return
counts change. U23 still flags in all eight 12 mA runs.

Source resistance reduces excursions but leaves reversals within the
input band. Evaluate branch damping if bench traces confirm these
returns. Check device hold and setup separately before selecting parts.
This replay only tests waveform integrity.

## Branch damping on the local reset board

Use the [local reset layout](ci-reset-bank.md#local-nfet-comparison)
as a geometry trial. The sampled board SHA-256 is
`adcbcfbf558197d5e47b653812ccbf390e93ac410c1a17d6d653d64d29c45b16`.
Measure SRCLK from U39.29 and COMMIT from U39.32 with
[scan_paths.measure](../boards/ci/scan_paths.py). Each net has three
forks within 61 mm of planar travel from U39. Keep the connections
between these forks direct. Insert an ideal resistor where each of
the four outgoing arms leaves the cluster. The eight resistors share
one value. Each sits before the first half-capacitance of its outgoing
[ladder](../boards/ci/scan_si.py) section. Coordinates give fork
centres in mm. These are electrical split points, not land positions.

| Downstream receivers | SRCLK           | COMMIT           |
| -------------------- | --------------- | ---------------- |
| U17, U19, U22, U29   | F 98.80, 93.85  | B 108.35, 103.50 |
| U23                  | B 107.30, 92.00 | B 110.30, 96.80  |
| U18, U20, U24, U25   | B 113.40, 92.00 | B 110.30, 96.80  |
| U21, U26, U27, U28   | B 113.40, 92.00 | B 111.45, 100.40 |

Replay the [same 20 cases](#routed-replay) per row with
[scan_drive.pulse and pair_metrics](../boards/ci/scan_drive.py) at
250 ns period. Keep COMMIT idle high. Count a pair once if either net
returns through any sampled threshold. Report maximum excursion beyond
either rail and maximum required control delay minus parallel hold
across all 20 cases. Treat timing on flagged waveforms as diagnostic.
Lower required delay eases the hold constraint.

| Drive (mA) | Source Ω (SRCLK / COMMIT) | Each arm Ω | Flags / 20 | Excursion mV (SRCLK / COMMIT) | Control requirement ns |
| ---------- | ------------------------- | ---------- | ---------- | ----------------------------- | ---------------------- |
| 2          | 82 / 91                   | 0          | 17         | 21.4 / 40.2                   | 22.25                  |
| 12         | 82 / 91                   | 0          | 20         | 42.5 / 69.3                   | 16.05                  |
| 12         | 0 / 0                     | 33         | 9          | 68.0 / 100.5                  | 8.00                   |
| 12         | 0 / 0                     | 68         | 10         | 10.8 / 8.8                    | 8.75                   |
| 12         | 33 / 33                   | 33         | 3          | 7.8 / 3.2                     | 9.28                   |
| 12         | 33 / 33                   | 68         | 1          | 5.4 / 2.9                     | 11.45                  |
| 2          | 0 / 0                     | 33         | 11         | 6.9 / 2.9                     | 14.25                  |
| 2          | 0 / 0                     | 68         | 2          | 3.9 / 2.9                     | 15.60                  |

Take 33 Ω at both sources and 68 Ω per arm into placement review.
The single flagged case at 12 mA uses 8 pF loads, zero GPIO capacitance,
the flat tail and a 1.875 ns command. U21.1 returns once on each COMMIT
edge. Halving maximum section length and step from 10 mm and 25 ps
to 5 mm and 12.5 ps removes both flags on this COMMIT replay. Treat
that case as unresolved. The finer run covers only this one waveform.
Compare 33 Ω arms if control hold dominates.

Compare branch lands against the two source lands before the next
route. The arm trial adds eight sites, seven at back-side forks.
Check front-side escapes, vias, return paths and assembly tier before
adopting it. Recheck both shift and control hold on the new copper.
The trial leaves serial timing, pad slew, coupling, package effects
and silicon minimum delays open. Slowing the scan rate alone leaves
the [same-edge hold requirement](scan-pairs.md#method) unchanged.

## Front-side damping trial

Keep all ten 0603 placements on F.Cu. On the
[local reset control](ci-reset-bank.md#local-nfet-comparison), R343
and R348 put 33 Ω in series with U39.29 and U39.32. R344–R347 and
R349–R352 put 68 Ω on the respective arms in the
[fork table](#branch-damping-on-the-local-reset-board). Preserve
the scan order and every serial and parallel assignment. Move OE
and SDO at the source escape and jog SWIO/low2 to clear the COMMIT
via near R352. Fit two [C23140](https://jlcpcb.com/partdetail/C23140)
(Basic) and eight [C27592](https://jlcpcb.com/partdetail/C27592)
(Extended) per board. Both use UNI-ROYAL 0603 parts at ±1%, 100 mW.
The [parts DB](../design/parts_db.py) counts Preferred as Extended.
Check live stock and setup fees before ordering.

```sh
python -m boards.ci.x035_damp_route build/damp
kicad-cli pcb drc build/damp/ac-damp.kicad_pcb
python -m boards.ci.emc --x035 build/damp/ac-damp.kicad_pcb
```

Reviewed PCB SHA-256
`e29daf21b27c96b993f9845742ce11679420a519154a111a9ed30ece84fa7e0e`.
KiCad reports zero violations and opens. Jig paths, via lands,
coupling and oscillator proximity pass their screens. The return
check **exits 1** on 39 reset transfers. No screened track crosses
a plane gap. All 50 scan clock and latch transitions meet 5 mm.
The maxima reach 4.985 mm on SRCLK and 4.975 mm on COMMIT.
Recheck after any movement of copper or bypasses.

| Tree   | Direct mm | Front trial mm | Direct vias | Front trial vias | U39 to source resistor mm |
| ------ | --------: | -------------: | ----------: | ---------------: | ------------------------: |
| SRCLK  |   526.154 |        511.726 |          33 |               31 |                     3.795 |
| COMMIT |   533.634 |        533.582 |          11 |               19 |                     4.142 |

Sum planar copper across six nets per tree, excluding resistor bodies.
The unsplit broadcast estimate in the scan JSON omits the arms.
Use the actual tracks for timing.

For the [routed replay](#routed-replay), measure each of the six nets
separately with [scan_paths.measure](../boards/ci/scan_paths.py).
Combine their edges and pad anchors in one
[ladder](../boards/ci/scan_si.py) per tree. Connect each resistor
between its two pad nodes. Use only the 13 IC inputs as loads.
Drive the U39 pad with 12 mA and zero extra source resistance.
Run the 20 matched cases with the same command fits.

Neither the 10 mm, 25 ps grid nor the 5 mm, 12.5 ps repeat flags
a threshold return. Across both grids SRCLK and COMMIT excursions
reach 8.8 and 5.9 mV respectively. Control delay minus hold must
reach 11.55 ns. The replay assumes ideal resistors and omits pad
parasitics at the resistors. Actual slew, device hold limits and
coupling still need verification. This trial retains the PMOS
power control.

## Default-off layout

The [integrated candidate](../boards/ci/x035_integrated_route.py) keeps
the two damped trees and the scan order. It uses eight
[TPS22919 branches](x035-switch.md#hardware-and-default-state) and the
[smaller reset and button sinks](../design/x035_tps.py). All footprints
sit on the front. Each ON pin faces its pull-down. Join QOD to OUT
at the package and keep the T6 current shunt downstream. Take the
T5 SWIO branch from the probe trace to clear the via antipad.

Use the paired `x035_scan.hpp`. The
[readback test](../tests/test_x035_integrated.py) shifts each of the
256 power masks through the generated map. With OE disabled all
eight ON pins resolve low through the pull-downs. With OE active
the selected tiles turn on. This ideal logic check leaves
[ramp, stale latch and isolation checks](x035-usb.md) open.

```sh
python -m boards.ci.x035_integrated_route build/integrated
board=build/integrated/ac-integrated.kicad_pcb
kicad-cli pcb drc "$board"
python -m boards.ci.scan_damp "$board" hc165.ibs >build/integrated/replay.json
python -m boards.ci.scan_damp "$board" hc165.ibs --fine >build/integrated/fine.json
python -m boards.ci.emc --x035 "$board" >build/integrated/returns.json
python -m boards.ci.bypass "$board" >build/integrated/bypass.json
```

Both grids reproduce the PMOS trial's 20 matched cases without a
threshold return. Retain the 11.55 ns control-delay-minus-hold
requirement. KiCad reports no violations or opens on the 954-footprint
board. The return screen finds no plane gaps. All 27 transfers beyond
5 mm serve [reset nets](ci-reset-bank.md#integrated-reset-routes-without-extra-parts).
The [oscillator review](ci-layout.md#x035-oscillator-and-front-references)
flags the broad area. The smaller pad and trace regions remain clear.
Keep both review items open.

## Reproduction

Use the [centre-fed board and HC165 model](scan-pairs.md#replay).
The projection validates the chosen fits before simulating the board.
Join its SRCLK and COMMIT rows on pad, DVI sink, command, tail and
scan load. Count a pair if either returns column is positive.

```sh
python -m boards.ci.scan_dvi >build/flat.csv
python -m boards.ci.scan_dvi --linear >build/linear.csv
python -m boards.ci.scan_dvi --project build/tree/ac-discrete.kicad_pcb hc165.ibs >build/projection.csv
```
