# AC input tile placement

Start the full-board comparison with **west-west-filter** and keep
**west-west-singles** as the discrete control. Both put the buffers
and their shared protection west of the MCU. The second pack saves
two placements while keeping the PWM filter local. Check the extra
button wiring against the actual assembly quote before choosing it.

![Three buffer placements and three payload options](x035-input.svg)

## Electrical boundary

The [input capture](../design/x035_input.py) takes the first input
cell from the [X035 fixture](../design/x035_full.py). Keep the MCU,
seven probes, LEDs, buttons, pot, overrides, power switch, two return
capacitors, watchdog and local 595 with its pulls. Replace the complete
legacy PHY with the [28-site AC network](x035-ac.md#one-node). Use
all four TVSs here to exercise the proposed fit on an internal cell.
The extra 1.5 mm probe pads represent the four cable contacts.

| Face  | Direction | Path from source to sink                  |
| ----- | --------- | ----------------------------------------- |
| Left  | A in      | SEG1_A / TPA1 → R3 → C5 → U1 → PA3        |
| Left  | B out     | PA2 → U2 → R1 → TPA2 / SEG1_B             |
| Right | A out     | PB3 → U2 → R2 → TPA3 → SWAB → SEG2_A      |
| Right | B in      | SEG2_B → SWBB → TPA4 → R4 → C6 → U1 → PB4 |

Names in the table are DSL references. The right-hand probes sit on
the tile side of the breaks. The short-to-rail switches stay on the
segment side. Feed both buffers, RN1 and the human inputs from switched
3V3N. Keep the fault switches and scan stage on 3V3. Preserve the
[centre-band map](scan-plane.md#x035-centre-band), including the
preceding tile's KA_CUT output. BTN_B, POT_SEL, SHV_B and local KA_CUT
arrive from another stage. Expose sel and 3V3N to remote observation.

PB6 still excites the watchdog through the cut switch and PB7 senses
sel. This candidate has **no electrical bypass**. The watchdog is
observable but cannot switch traffic. Preserve the routed fixture as
the bypass control. The flattened physical study inherits no power-cut
or reset proofs. Qualify the [driver current](x035-ac-ibis.md), probe
loading, rail cuts and bypass policy before live tests or fabrication.

## Comparison

The [generator](../design/x035_input_layout.py) produces 18 combinations.
Keep the 55 mm cell, MCU, probe strip, controls, fault switches and
595 fixed. West keeps both buffer groups together. Split moves TX
to the lower right. South moves both below the MCU, moves the LEDs
left and shifts the scan pull row down 3 mm. The second name locates
RN1 west or east of the MCU. The final name selects the payload.

| Interface | RN1  | UART mm | Guard mm | Total mm | Crossings |
| --------- | ---- | ------: | -------: | -------: | --------: |
| West      | West |    51.2 |     24.2 |    967.7 |       110 |
| West      | East |    70.8 |     24.2 |    987.2 |       130 |
| Split     | West |    74.8 |     54.9 |   1027.0 |       150 |
| Split     | East |    78.7 |     54.9 |   1030.9 |       150 |
| South     | West |    73.2 |     24.2 |   1057.1 |       177 |
| South     | East |    60.1 |     24.2 |   1044.0 |       171 |

Hold the three payload singles fixed above. Below, hold the west
interface and west RN1 fixed. RN2 reuses C110924. It puts the PWM
resistor on pins 1–8 and the button pulls on 2–7 and 3–6. Leave both
ends of 4–5 open. Keep the three 1 kΩ MCU series resistors.

| Payload | Sites | Filter mm | Buttons mm | Total mm | Crossings |
| ------- | ----: | --------: | ---------: | -------: | --------: |
| Singles |    95 |       8.4 |       46.3 |    967.7 |       110 |
| Filter  |    93 |       8.0 |       62.7 |    983.7 |       115 |
| Buttons |    93 |      14.0 |       53.6 |    980.5 |       115 |

Sites include unpopulated copper probe pads. The delta is two fitted
components. At the [100-node price basis](x035-ac.md#assembly-comparison)
one pack adds USD 0.0116 in parts over three singles. Four such tiles
save eight placements. Remaining discrete loads elsewhere still need
their feeder. Reprice the complete board at assembly quantities.

Sum Euclidean minimum spanning trees of distinct pad centres per net.
Exclude ground and both supply rails. Count proper intersections between
trees on different nets. Exclude external lengths past the cell.
UART covers the four MCU-side nets. Filter covers H1_filt. Buttons
includes both raw switch nets. The maximum buffer supply-to-bypass
distance is 2.3 mm and output-to-clamp distance is 3.2 mm.
These estimates omit obstacles, fanout vias, planes and layer changes.
Repeat the [comparison before routing](ci-layout.md#before-each-routing-pass)
with the other cells and scan permutations.

## Reproduce

In the dev shell, use a new output directory.

```sh
uv run python -m design.x035_input_layout build/input
uv run pytest -q tests/test_x035_input.py
for pcb in build/input/*/*.kicad_pcb; do
    kicad-cli pcb drc --format json -o "${pcb%.kicad_pcb}.drc.json" "$pcb"
done
```

Open a variant's x035-input.kicad_pro. The adjacent JSON maps DSL
paths to annotated references. The parent comparison.json contains
unrounded metrics. The 55 mm outline marks the cell boundary only.
All 18 boards have zero KiCad DRC violations and **196 unconnected
items each**. No signal or plane copper has been routed.
