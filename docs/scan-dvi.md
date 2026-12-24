# PicoDVI as a scan driver cross-check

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
