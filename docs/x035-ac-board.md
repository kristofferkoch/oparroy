# AC fixture placement comparison

Take the **centre band with seed 0** into routing. Keep both input BOMs
on the same scan map. The four optional arrays save eight fitted parts
but put an extra 66 mm on the raw button nets. Compare escapes and get
an assembly quote before choosing the BOM. Carry offset as a fallback
if the scan crossings cause congestion.

![Centre band and alternative scan paths](x035-ac-board.svg)

## Board boundary

The [physical DSL](../design/x035_ac_board.py) starts with the
[centre-band fixture](ci-layout.md#x035-ci-placement-study). Keep the
240 × 180 mm four-layer outline, mounting exclusions, external connectors,
debug contacts, supervisor island, programming tree, controls and fault
switches. Replace the eight legacy PHYs and both supervisor ports with
nine [two-port networks](x035-ac.md#one-node). Rotate the lower row by
180° with its MCUs. Both BOMs use the west RN1 placement. Only T1, T3,
T5 and T7 change between [singles and filter](x035-input.md#comparison).

- Supply each tile from its own switched rail, including T6 downstream
  of the shunt. Keep its direct SEG7 connection. Move its right probes
  and TVSs clear of the measurement amplifier and ADC.
- Keep J0 and T0/J1 separated by the external cable. Move the first T0
  probe and TVS clear of the connector. Keep the J0 TVSs on SEG0 even
  when the supervisor breaks open. Probe the driver side of the breaks.
- Remove the three old supervisor taps on T0 and SEG1. Retain watchdog
  excitation and observation without a traffic bypass. Leave the routed
  control unchanged. Revisit the four displaced return capacitors
  (ViaC23, ViaC34, ViaC35 and ViaC38) when assigning vias.

## Scan search

Compare [four placements](../design/x035_ac_board.py) of AUX0, AUX1,
AUX2, OBS0 and OBS1. Each group carries its bypass and associated pulls.
Keep tile registers fixed. Use the [scan search](../boards/ci/scan_order.py)
on the transformed KiCad pads. Start from the fitted centre-band map.
Measure placement alone, then minimize directed serial length exactly,
including both supervisor legs. Keep the two 165s last. Anneal only
within each family for 8,000 steps per seed, seeds 0–3, with a 2 mm
penalty per crossing. Keep all nine spares. MCU pins stay fixed.

Run both BOMs independently. Rescore all eight maps per placement on
both boards and minimize the sum of their scores for a common firmware
frame. The [measurements and file hashes](x035-ac-comparison.csv)
include each seed. The [physical maps](x035-ac-pins.csv) list stages
from SDO. Columns A–H map to pins 15, 1–7 on a 595 and 11–14, 3–6 on
a 165. The generated header indexes wire time, with unused TX clocks low.

Lengths below use 45° estimates in mm. The last two columns give the
independent seed ranges for the filter BOM. Control uses the original
scan assignment on the AC board.

| Filter  | Seed | Serial | Max hop | Parallel | Broadcast | Scan total | Crossings | Total range | Crossing range |
| ------- | ---: | -----: | ------: | -------: | --------: | ---------: | --------: | ----------: | -------------: |
| Control |    — |    629 |      77 |     6256 |      1284 |       8168 |       631 |           — |              — |
| Band    |    0 |    629 |      77 |     6208 |      1284 |       8121 |       604 |   8114–8142 |        598–619 |
| Inset   |    0 |    625 |      76 |     6245 |      1280 |       8150 |       614 |   8150–8188 |        614–634 |
| Offset  |    2 |    637 |      91 |     6237 |      1288 |       8162 |       590 |   8162–8208 |        582–592 |
| Wide    |    0 |    660 |      78 |     6374 |      1293 |       8326 |       572 |   8319–8334 |        572–594 |

Band changes 65 of 88 control slots and 12 of 16 observe slots. Use the
matching supervisor header even though the order stays fixed. Inset and
offset also retain the original order. Wide moves
T6 to the head and reverses the observe pair. This cuts the longest
hop from 111 to 78 mm before swapping parallel pins. Wide saves 32
scan crossings over band but adds 206 mm. Offset saves 14 crossings
at the cost of a 91 mm hop. Inset saves 1 mm on the longest hop but
adds both length and crossings. Band wins on both BOMs.

## Resistor trade-off

| Band, shared pins | Sites | Scan mm | Scan crossings | Buttons mm | Filter mm | PWM mm | Signal mm | Signal crossings |
| ----------------- | ----: | ------: | -------------: | ---------: | --------: | -----: | --------: | ---------------: |
| Singles           |   878 |    8203 |            606 |      189.3 |      35.1 |  427.5 |     15108 |             2296 |
| Filter            |   870 |    8121 |            604 |      255.7 |      32.9 |  426.1 |     15171 |             2321 |

Sites include mounting holes and test pads. RN2 uses the existing RN1
ordering code and leaves one isolated element open per input. The
[parts estimate](x035-input.md#comparison) adds USD 0.0464 across
four tiles at the 100-node price basis. No feeder saving is assumed.

The scan estimate includes every pad on each 165 sense net, including
the switched supply trees. The packed version removes rail pads.
Do not count the apparent 82 mm scan saving as shorter signal traces.
The separate signal estimate counts minimum spanning trees once per
net, omitting GND, 5V, UNREG, 3V3 and all 3V3N rails. It counts proper
crossings between distinct nets. On this basis the arrays add 63 mm
and 25 crossings. Neither estimate models obstacles, return paths or vias.

## Replay

Run in the dev shell with an empty output directory.

```sh
uv run python -m boards.ci.x035_ac_search build/ac --jobs 4
for pcb in build/ac/*/*/*.kicad_pcb; do
    kicad-cli pcb drc --format json -o "${pcb%.kicad_pcb}.drc.json" "$pcb"
done
```

Use `--replay` to reuse the saved search files. Each project includes
a netlist, placement map, scan JSON, supervisor header and footprint
library. The JSON records the group moves and SHA-256 digests. The
[generator](../boards/ci/x035_ac_search.py) checks the saved chain,
parallel pin assignment, metrics and connected pads against the DSL.

All ten projects have zero placement DRC violations. Each report lists
499 unconnected items. All boards remain unrouted. The
[shift tests](../tests/test_x035_band_walk.py) exercise the 104-clock
frame, spare handling and reset pulls. They do not establish rail-cut
safety, live fault behavior or scan timing. Resolve bypass policy and
probe loading, then repeat the
[pre-routing comparison](ci-layout.md#before-each-routing-pass) on the
integrated design before generating copper.
