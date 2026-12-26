# CI board physical layout

Input to DESIGN.md §6. Covers the placement sketch, scan-chain mapping
freedom, and mechanical/cost envelope. Electrical topology and bit meanings
stay in [scan-plane.md](scan-plane.md); assembly pricing stays in
[pcba-research.md](pcba-research.md).

## Final PCB markings

See the [protected assembly review](x035-dfm.md#front-legend) for LED
text sizes and the three ground vias inside the white fields.

The [integrated generator](../boards/ci/x035_integrated_route.py) puts
**oparroy CI board** in 3.15 mm front copper lettering with 0.48 mm
strokes. One solder mask opening exposes the letters and spaces.
Keep the front ground fill outside the window. Leave the inner
reference intact and the lettering free of paste. The selected
[board finish](https://jlcpcb.com/help/article/jlcpcb-surface-finish)
also covers exposed lettering.

Print **v1**, **S/N** and the 28 × 6 mm serial box in white below
the name. The separate 22 × 5 mm solid rectangle has **scratch and
sniff** underneath. Keep both boxes clear of vias and components.
Check pen access and ink adhesion after assembly. Tile roles and
bus labels live on Dwgs.User.

On `382ed5c3b4a1` the [quote](ci-quote.md#integrated-x035-quote) has 948
visible footprint fields. The front plot uses 0.15, 0.16, 0.20 and
0.28 mm strokes. The rear has no printed legend. These counts belong to the
integrated comparison; recheck the [current delay candidate](x035-delay.md)
before ordering. Check the
[supplier's legend rules](https://jlcpcb.com/capabilities/Capabilities)
against the final plots. Inspect polarity and pin one in the assembly
preview, especially U39 at the 1/56 corner.

## 3D assembly

The [X035 CI generator](../design/x035_full.py) embeds the STEP models
in the PCB. Copy the `.kicad_pcb` alone for 3D review. Keep its matching
project for layout work and DRC. The stock library calls the X035
3.9 × 9.9 mm, 0.635 mm pitch body SSOP-28. The footprint calls it QSOP-28.
Bare test pads and mounting holes have no component body.

The legacy V003 board uses KiCad's compressed STEP library in the pinned
environment. Keep [models](../boards/ci/models) beside that board.

Run `scripts/ci-models` to rebuild the four local models with uv. The script
uses the drawings indexed in the [USB-C](../datasheets/HC-TYPE-C-16P-01A/notes/facts.md),
[potentiometer](../datasheets/RK09K/notes/facts.md),
[button](../datasheets/TS-1187A/notes/facts.md) and
[buzzer](../datasheets/PKLCS1212E/notes/facts.md) notes.
Use these models for placement review. Colors, stamped features, contact
bends and internal details are approximate. Check mating clearances against
the drawings before cutting an enclosure.

## Before each routing pass

Compare placement, serial order and parallel pin assignment together.
Moving a register toward its loads can lengthen the chain or move a clock
branch away from its return path. Start each pass from the design under
review. Reuse a comparison for a routing retry only while its inputs and
constraints still match.

1. **Establish the baseline.** Generate the [placement sketch](#placement-sketch)
   from the current capture. Check netlist parity and the placement map.
   Record the revision, PCB and map hashes, outline, stackup, fixed
   components, keepouts and routing constraints. Preserve connector and
   probe access, isolation boundaries, and room for power and return vias.
1. **List legal permutations.** Keep logical names, tile identity, pull
   networks and reset levels intact. Recheck the scan protocol against
   [the chain architecture](scan-plane.md#1-architecture-one-daisy-chain).
   Keep the 165s together at the output end for contiguous readout. Swap
   595 outputs only with 595 outputs and 165 inputs only with 165 inputs.
   Account for spares. Revisit these rules if the architecture changes.
1. **Compare alternatives.** Use the [scan search](#scan-chain-mapping-freedom)
   (`python -m boards.ci.scan_order`) at fixed positions and with trial
   moves. Move the register, its bypass and associated pulls as a group.
   Check the actual supply pin and its return. Compare the original,
   placement alone, order alone, order plus pin swaps, and the combined
   trial. Use the same seeds, step
   budget and scoring weights across placements. Repeat with several
   seeds and report the range.
1. **Shortlist candidates.** Report serial length, longest hop, parallel
   and broadcast lengths, and estimated crossings separately. Inspect
   congestion around escapes, clock branches and sensitive circuits.
   Keep the baseline in contention. Record the moves, order, physical
   pin map and reason for choosing or rejecting each finalist in the PR.
1. **Apply through the DSL.** Encode the selected order and assignments in
   capture. Regenerate the netlist and supervisor bit map from that data.
   Check every named control and observation through a complete shift,
   latch and readback. Verify spare handling and reset equivalence.
   Regenerate placement, labels and fixed copper that depend on adjacency.
   Rebuild stale routing snapshots when their inputs change.
1. **Verify on copper.** Route the baseline and finalists under the same
   rules and effort. [Refill and score](#autorouted-baseline-and-score)
   each board. Review opens, DRC, return paths, bypass loops, coupling,
   vias, real trace lengths and [scan timing](scan-plane.md#routed-edge-screen).
   Archive the comparison with the routed results. Mark missing checks
   explicitly. A shorter estimate alone cannot qualify a layout.

### Why compare the stages separately?

On review board `597240bd0650`, moving the three AUX and two OBS groups
alone raises estimated serial length from 1,192 to 1,251 mm. Reordering
at those positions brings it down to 744 mm. With pin swaps, seeds 0–3
at 8,000 steps and 2 mm per crossing give 8,493–8,545 mm of estimated
scan wiring and 801–835 straight-line intersections, against 11,877 mm
and 1,626 originally.
The broadcast estimate **increases** from 1,416 to 1,446 mm. These are
placement estimates for that capture. Derive fresh candidates for the
next design.

## X035 CI placement study

Start from the [routed 0603 fixture](x035-discrete.md).
Compare the [AC input cell](x035-input.md) and the [full AC fixture](x035-ac-board.md)
separately. The generator below retains the legacy cable interface as a control.

Run `uv run python -m design.x035_full build/x035-ci` in the dev shell.
Use a dedicated output directory. Regeneration replaces the project,
board, netlist, reference map and bundled footprints. Open
`x035-ci-placement.kicad_pro` and enable the Drawings layer for tile
names. All electrical sites are on the front. Keep J0, T0/J1 and USB
at the legacy connector positions.

The 240 × 180 mm outline has 4 mm corner radii. Six 3.2 mm non-plated
holes accept M3 feet or standoffs. From the upper left, the centres lie
at x = 6, 120 and 234 mm on both y = 6 and 174 mm. Use the two middle
supports to reduce flex along the long edges. Reserve a 9 × 9 mm square
at each centre for hardware. KiCad blocks tracks, vias and fills on all
four layers. The placement test excludes other footprints from each
square. Check the actual washer and foot dimensions before ordering.

[The generator](../design/x035_full.py) combines the [local clusters](#x035-local-placement),
[peripheral sites](../design/x035_periphery.py) and
[clock tree](../design/x035_clock.py) with the retained fixture parts.
Move the supervisor island 17 mm right and 40 mm down as a unit to clear
the boundary tile. Keep the crystal, QSPI flash and local bypasses in
their relative positions. Assign ViaC28 to flash pin 8. The auxiliary
and observe bypasses face pin 16. Revisit stitching after routing.

The layout preserves fixture net names. PA3 and PB4 receive on
`opa_p` and `opa_p_b`. PB3 and PA2 drive `txa_drv` and `txb_drv`.
Drop the V003 feedback, divider and supervisor OPA output tap. Keep
the bypass as a control. Trial PB6 drives the watchdog and PB7 senses
selection on CI only. Confirm the assignment in firmware before use.
The data and clock gates share the address lines and expose a test
enable. The pull-down alone cannot qualify power-loss isolation.

Treat this as a placement study. The V003 power-domain proofs do not
transfer. Resolve the receiver and unpowered-neighbour limits, debug
interlock and connector access before release. Run the
[pre-routing comparison](#before-each-routing-pass) on the completed
electrical capture. An empty DRC violations list leaves the separate
unconnected-items report open.

### Spread the X035 scan groups

Use the centre-band placement from seed 1 for the
[X035 CI board](#x035-ci-placement-study). The
[physical map](../design/x035_band.py) fixes the order, pins and
positions without rerunning the search. Keep the clustered capture
as the starting point for comparisons.
The [experiment](../boards/ci/x035_spread.py) moves the three AUX and
two OBS registers with their bypass capacitors and associated pulls.
`prior` adapts the earlier placement to the X035 keepouts. `band` spreads
the registers through the centre band. `wide` separates the two observe
registers horizontally. Replay the two finalists in separate directories.

```sh
uv run python -m boards.ci.x035_spread build/scan-band band --seed 1
uv run python -m boards.ci.x035_spread build/scan-wide wide --seed 2
```

On board `77742f63ca70`, hold the other 604 footprints fixed. For each
placement, take the shortest legal serial order and anneal same-family
parallel pins for 8,000 steps with seeds 0–3 and 2 mm per crossing.
Total includes serial, parallel and broadcast estimates. Crossings count
straight scan chords only. Values are rounded.

| Placement | Longest hop (mm) | Broadcast (mm) |    Total (mm) | Crossings |
| --------- | ---------------: | -------------: | ------------: | --------: |
| Clustered |              154 |          1,325 | 10,092–10,125 |   884–933 |
| Prior     |              104 |          1,436 |   8,279–8,343 |   669–680 |
| Band      |               77 |          1,284 |   8,128–8,192 |   615–637 |
| Wide      |               93 |          1,309 |   8,215–8,263 |   587–611 |

The selected board estimates 8,128 mm and 626 crossings. Wide seed 2
saves 39 crossings but adds 99 mm and increases the longest hop from
77 to 93 mm. Keep it as a routing comparison. Use the
[supervisor indices](scan-plane.md#x035-centre-band) from the main
generator. Trial outputs carry experimental assignments only.
Follow the [routing comparison](#before-each-routing-pass) before
drawing conclusions about copper.

### X035 scan and flash copper

Build the routed centre-band candidate in a scratch directory. Regeneration
overwrites manual edits. The placement generator remains separate.

```sh
out=build/x035-route
uv run python -m boards.ci.x035_route "$out"
pcb="$out/x035-ci-placement.kicad_pcb"
kicad-cli pcb drc --format json -o "$out/drc.json" "$pcb"
uv run python -m boards.ci.scan_paths "$pcb" > "$out/paths.json"
uv run python -m boards.ci.scan_si "$pcb" > "$out/timing.json"
uv run python -m boards.ci.bypass "$pcb" > "$out/bypass.json"
```

The [generator](../boards/ci/x035_route.py) has three stages.

- `--stage fixed` builds the DSL placement, In1.Cu ground, In2.Cu 3V3,
  regulator, local power, measurement and supervisor routes. Each scan
  register and the flash has a 0.5 mm front bypass trace and a
  0.60/0.30 mm feed via between the pads. Each ground pad has its own via.
- `--stage signals` adds the [saved routes](../boards/ci/candidates/x035-route.txt)
  and refills the planes. The search uses both outer layers, 0.15 mm
  signal traces and 0.45/0.20 mm vias. The snapshot groups tracks and
  vias by net in KiCad internal units. [Replay](../boards/ci/x035_copper.py)
  checks the fixed geometry and snapshot hashes before adding copper.
  Repeat the [comparison](#before-each-routing-pass) and rebuild the
  routes when the geometry changes.
  After replay, [cleanup](#automatic-route-cleanup) runs before refill.
- `--stage stitched` (default) also pours and stitches outer ground.

The [bypass review](../boards/ci/bypass.py) checks 14 local loops and
flags signal copper in the oscillator review area on the routed board.
Inspect the supervisor escapes there. The [edge screen](scan-plane.md#routed-edge-screen)
reports threshold recrossings. Device timing margins, reference changes
at signal vias and plane current distribution still need review before
fabrication.

### Automatic route cleanup

The [cleanup pass](../boards/ci/cleanup.py) reads both outer layers after
[signal replay](#x035-scan-and-flash-copper). Inspect
`x035-ci-placement.cleanup.json` beside the saved PCB. It reports edits
by net and measures vias, trace segments and planar length on the board
before and after cleanup. Both counts include fixed copper and exclude
the later outer ground stitches. The route snapshot remains unchanged.

Search runs of up to nine tracks and vias between points on the same
layer. Stop at forks or width changes. Try straight and 45° paths with
up to two bends. Prefer removing vias, then saving length. Keep a change
only if it removes vias without increasing length or saves more than
0.1 mm. Repeat until a sweep makes no edits. Check new segments against
pad and track shapes, via lands and track keepouts. Preserve intermediate
contacts, including taps that do not split a track into two segments.

Only unlocked snapshot copper can move. Preserve the scan trees and
serial links, OE, USB, oscillator, flash, measurement ADC and the four
cable clamp routes. The fixed geometry hash ties the search to this
outline and stackup. Recheck KiCad DRC and connectivity on the stitched
board, then compare [return paths](#x035-return-paths) and
[oscillator proximity](#oscillator-proximity) against the input routes.
Local shortcuts do not prove global optimality or signal integrity.

### X035 clock and latch distribution

Run SRCLK and COMMIT to the centre band before branching. Keep the
[serial order and bit map](../design/x035_band.py). The four arms feed
U19/U29/U17/U22, U23, U24/U20/U18/U25 and U28/U21/U27/U26 on board
`6d48b19615d7`. The first forks sit 45.2 and 51.9 mm along the traces
from U37.29 and U37.32. The receiver path spread drops from 172.9 to
102.4 mm on SRCLK and from 163.1 to 118.3 mm on COMMIT compared with
`66157fd535e9`. The two trees cost 25 extra vias and 182 mm more track.

Use the [routed edge screen](scan-plane.md#routed-edge-screen) to compare
timing. At zero added series resistance, sampled reversals across both
directions and all receivers fall from 2,840 to 704 over 128 cases.
All 64 cases with 1 ns supervisor ramps still flag a return. All 64 at
5 ns clear the sampled thresholds. At 4 MHz the tightest interstage
setup budget rises from 233.36 to 236.89 ns and the largest required
delay minus hold falls from 11.04 to 8.99 ns. Probe U22.11 and U23.11
on SRCLK and U23.12 on COMMIT. Verify actual slew, hold and return paths
before release. A slower shift rate alone cannot fix a double clock.

### X035 return paths

After [generating copper](#x035-scan-and-flash-copper), screen the saved
fills. The command writes the board hash and returns nonzero on missing
connections, plane gaps or distant transfers.

```sh
uv run python -m boards.ci.emc --x035 "$pcb" > "$out/returns.json"
```

The [centre-band placement](../design/x035_full.py) keeps ViaC28 at
the flash and places 37 other 100 nF parts at layer changes. Each uses
a 1 mm trace from each pad to its own plane via. An eligible bypass has
both 3V3 and GND pads and is fitted. Measure to the **farther** pad
centre from the signal via. Keep the 5 mm placement target separate
from actual plane connectivity and loop impedance.

Board `0aeb7c394996` covers all 233 layer changes on the 71 monitored
nets. The farthest is T2/swio at (119.75, 88.75) mm, 4.998 mm from
the farther C94 pad. This is nominal layout geometry. Verify return
current on hardware.

| Transitions beyond 5 mm | Baseline | Rerouted | Six caps moved | Eight caps added |
| ----------------------- | -------: | -------: | -------------: | ---------------: |
| Debug data and selects  |       55 |       16 |             11 |                0 |
| Debug clocks            |       23 |       12 |             10 |                0 |
| Serial scan             |       21 |        7 |              4 |                0 |
| Output enable           |        4 |        2 |              0 |                0 |
| SRCLK, COMMIT and ADC   |        0 |        0 |              0 |                0 |
| Total                   |      103 |       37 |             25 |                0 |

Compare the [cleanup baseline](#automatic-route-cleanup) `8a5243a4d1b8`,
fixed-capacitor reroute `80c70c773f24` and six moves `2fa58e539f98`.
For the last pass, move C101 to SWIO, C103 to the AUX1 link and C107
to T1. Keep the dedicated bypasses fixed. Route the debug pairs toward
their probe pads and share the new 100 nF parts as follows.

| References          | Nearest transitions                            |
| ------------------- | ---------------------------------------------- |
| C109                | 11 on the T1 serial link and T1/T2 debug pairs |
| C110                | 1 on swio_a0                                   |
| C111                | 2 on T2 debug                                  |
| C112 and C113       | 5 on T3 debug                                  |
| C114, C115 and C116 | 2 each on T5, T6 and T7 debug                  |

Compared with `2fa58e539f98`, the board adds 318.67 mm of planar
copper and 19 vias before ground stitching. The T0 serial link grows
from 61.43 to 100.98 mm and T3 from 80.08 to 94.05 mm. Keep 480.93 mm
and 12 transitions on OE in the [reset review](ci-reset.md#release-corners).

The [edge screen](scan-plane.md#routed-edge-screen) at 4 MHz with zero
added series resistance gives 236.46 ns minimum setup budget, down from
236.59 ns. The largest required delay minus hold stays at 9.21 ns.
SRCLK and COMMIT retain their trees and 328 and 336 sampled reversals
respectively. Both clear at the 5 ns supervisor ramp.
Check the [supervisor pad configuration](scan-plane.md#6-rp2040-interface)
and measure both edges on hardware before release.

### Supervisor recovery

Use this map for the [programmable board](ci-program.md) and its
[discrete control](x035-discrete.md#reproduction) with U39.
Confirm the [bring-up checks](ci-bringup.md#before-power) first.
**Do not use the older TP60–TP70 map. Its RUN number is a tile supply here.**
Use the front test pads. Coordinates are millimetres
from the upper left, with y increasing downwards. The placement test
checks 1.5 mm square exposed lands and 1.25 mm radial clearance from
each probe axis to other footprint boxes. Verify the actual tip and
fixture tolerances before use.

| Pad   |    x |     y | Connection                            |
| ----- | ---: | ----: | ------------------------------------- |
| TP96  | 81.5 |    84 | BOOTSEL through R80 (1 kΩ) to QSPI_SS |
| TP97  | 84.5 |    84 | Ground for BOOTSEL                    |
| TP98  | 55.5 |   104 | Probe ground                          |
| TP99  |   52 |  98.5 | RUN, U39.26                           |
| TP100 | 57.5 | 100.4 | SWCLK, U39.24                         |
| TP101 | 54.6 | 98.35 | SWDIO, U39.25                         |
| TP102 | 58.5 |   104 | 3V3 target reference, sense only      |

Verify RUN isolation from 3V3 on the unpowered board. Legacy boards and
earlier X035 layouts tie RUN high. Connect ground first and leave
probe power disconnected. Use the board supply. Let the
[internal RUN pull-up](../datasheets/RP2040/notes/flash-crystal.md#reset-run-and-bootsel-wiring)
release reset. Pull TP99 low with an open drain to reset U39 alone.
For forced USB recovery, hold RUN low, press SW9 or bridge TP96 to TP97
and release RUN. Release BOOTSEL after USB enumeration. The discrete
control has only the pads. Follow the
[bench checks](scan-plane.md#8-bench-verify-additions).

The tile probe uses TP1 for clock, TP2 for data and TP3 for enable.
Only the discrete control leaves GPIO12 disconnected. On the programmable
board [remove the three programmer links for that assembly](ci-program.md#external-recovery) before driving
the common contacts. Keep the probe
isolated until the [selector conditions](x035-debug.md#trace-contract)
hold. The test contacts alone cannot enforce them.

### Tile probe and monitor contacts

Read the selector at the board. A requested address alone cannot
confirm which tile the switches connect. Use high impedance inputs on
TP103–TP106 and sense RUN on TP99, 3V3 on TP102 and the selected tile's
local supply on its own `Tn/TP1`. Use TP98 for ground. The global TP1
is the probe clock. Key the rail contact to the physical tile.

| Pad   |      x |      y | Connection |
| ----- | -----: | -----: | ---------- |
| TP1   |     91 |     81 | SDI clock  |
| TP2   |  88.75 |   91.9 | SWIO data  |
| TP3   |     91 |     99 | SDI enable |
| TP103 |     91 | 105.55 | swio_a0    |
| TP104 |   87.5 |  96.95 | swio_a1    |
| TP105 | 132.85 |    101 | swio_a2    |
| TP106 |     91 |  120.8 | oe_n       |

All four monitor contacts land on existing traces.
Include pad, fixture and monitor
capacitance when checking selector settling. Verify shutdown delay,
power-off leakage and break-before-make on the assembled jig before
connecting a live probe.

## X035 local placement

Run `uv run python -m design.x035_array build/x035-placement` in the dev
shell. Use a scratch directory. Regeneration replaces the
`x035-ci-clusters` project, board and netlist there. The generator uses
the CI stackup and the Default and LocalPower rules. It leaves the
[legacy sketch](#placement-sketch) alone.

Each cell holds the G8R6, bypass pair, BOOT bias, top-emitting indicators
and seven probe pads. The return row rotates each cluster 180° on the
front. Only GND crosses cells. Separate VDD nets reserve the power cuts.
The open UART and debug ports stop at each cluster. The 50 mm centre band
is empty. Add the cable interface, switching, payloads, injection, scan,
debug selection, supervisor, supply and mechanics before the
[pre-routing comparison](#before-each-routing-pass). Keep this sketch
out of fabrication.

## Placement sketch

`boards/ci/grid-layout.py` generates a deterministic first placement through
pcbnew. It is an editable starting point, not an autorouted or fabrication-
ready layout. For the boundary tile's signal-flow model, component roles, and
refdes-linked placement order, use [t0-layout.md](t0-layout.md).

- T0–T3 run left-to-right across the top; T7–T4 run left-to-right across the
  bottom, so logical ring order follows a horseshoe. Bottom tiles mirror their
  local X coordinates but remain on the front, preserving single-side SMT.
- Every tile centers its MCU, keeps decoupling adjacent, orders the PHY along
  the signal path, and groups watchdog, fault-injection, test-point, payload,
  and LED functions into local zones.
- Each tile's 74HC595 and its pull-downs form an inner-edge array. The center
  carries the supervisor, power, SWIO/debug trees, and AUX/OBS stages.
- The generator keys placement to `placement-map.json` capture paths, rejects
  stale maps, checks board containment and footprint overlap, and preserves
  reference designators and pad-net assignments. Only the USB shell and
  courtyard may extend past the left edge. The generator packs visible
  reference and comment fields around footprint boxes with 1.00 mm letters
  and 0.15 mm strokes. Review label association in dense areas before release.

The generated sketch uses **240 × 180 mm** tile-grid placement: four 55 × 55 mm
cells per row around a 50 mm center band. The earlier 320 × 240 mm version was
an area-for-legibility experiment; its 768 cm² area crossed the PCBA
large-board fee threshold described in
[pcba-research.md#ci-board-size-and-cost-snapshot](pcba-research.md#ci-board-size-and-cost-snapshot).
The compact sketch passes the same containment and overlap checks and remains
a placement starting point, not a routed fabrication release.

## Autorouting round trip

`boards/ci/freeroute.py` exports the placed board through pcbnew, runs the
nix-provisioned Freerouting with its GUI and Java display access disabled, one
fanout pass and no optimizer, and imports the returned session into a separate candidate:

```sh
python boards/ci/freeroute.py
```

The default input is `boards/ci/oparroy-ci.kicad_pcb`; the default output is
`boards/ci/oparroy-ci-autorouted.kicad_pcb`. Use `--output` to choose another
candidate, `--passes` to bound routing effort, and `--timeout` to bound the
router process. DSN and SES intermediates are temporary. The command byte-checks
the input throughout the round trip and atomically replaces only the candidate
after a successful SES import.

A nonzero router exit, a missing or empty SES, or a KiCad export/import failure
leaves the candidate untouched and reports the failure. After saving, the command
reloads the candidate and reports KiCad's unconnected pad-pair count. An
incomplete route keeps its candidate for inspection and exits nonzero.

`tests/test_ci_freerouting.py` exercises the real round trip on the two-pad
`tests/fixtures/freerouting-fixture.kicad_pcb`. Its negative controls cover an
unrouted session, a failing router process, and rejection of an output path that
aliases the input.

## Routing constraints and critical copper

`design/ci_pcb.py` owns the four-layer constraint pair. In addition to the
Default and Power classes, LocalPower carries the switched tile rails and the
RP2040 core rail, Tap carries the four dense instrumentation stubs, and USB
carries both sides of the 27 Ω termination pair. Power vias are 0.60/0.30 mm;
LocalPower and Tap use 0.45/0.20 mm escapes. USB uses 0.20 mm tracks with a
0.15 mm edge-to-edge gap (0.35 mm center spacing) over In1.Cu. This is the
nominal 90 Ω geometry target, not a field-solver impedance certification.
Power clearance is 0.15 mm so 0.50 mm VBUS copper can escape the USB-C
receptacle's fine-pitch pads.

`boards/ci/grid-layout.py` owns the `critical-routes` group and regenerates it
without touching other routing objects:

- In1.Cu carries a board-outline GND return zone and In2.Cu the 3V3 plane. A
  separate F.Cu 3V3 pour surrounds the regulator tab. Connector rule areas
  block vias. Keep both inner planes under the boundary connectors for
  the scan traces. Block pours only on the outer faces there. The USB connector
  allows pours to preserve the In1.Cu return under both data pins. The
  candidate scoring step fills the zones. Both inner planes use solid
  pad connections, 0.15 mm clearance and 0.15 mm minimum copper width.
- Connect GND and 3V3 before exporting fixed copper. Reuse an accessible
  same-net via within 1.8 mm or search radially for a new 0.60/0.30 mm
  through via. Route the boundary TVS ground before its cable signal,
  take the IDC supply between pad rows to clear the via keepout, and
  bend the back-side boundary tap around the RP2040 pin 33 supply via.
  After a fresh fill, the layout test requires every GND and 3V3 pad
  to reach its plane and each plane to have a single filled outline.
  Switched tile supplies and the RP2040 core rail are separate nets.
  Check that every core supply pad reaches RP2040 VREG_OUT pin 45 even
  when each local capacitor already reaches its individual pin.
- Every captured decoupling capacitor gets a bounded supply connection and a
  ground-plane via within 4 mm. Local PHY and power-entry routes use direct
  copper when clear and a deterministic 0.25 mm obstacle-avoiding grid path
  otherwise. On the RP2040, a 3V3 trace may narrow to 0.20 mm only
  between a pad center and a via on the same net within 2 mm. The main
  rail stays at 0.50 mm. Via drills stay off SMT lands.
- The [layout rules](../design/ci_layout.py) bound pad-center distance,
  routed length, trace squares and layer changes for each bypass. The
  RP2040 has twelve pin-specific checks. Each supply pad must lie within
  5 mm of its capacitor and reach it within 8 mm of copper, 20 squares
  and two layer changes. Core supply paths stay within 3 mm and ten
  squares on F.Cu. IO pins 1, 10, 33 and 42 also keep their front-side
  paths. Each supervisor capacitor must reach a ground via within
  1.25 mm. A nearer pin on the same rail cannot substitute.
  The other budgets preserve the tile, scan, injection and regulator
  placements by group. These limits catch regressions and serve as layout
  targets. They do not establish acceptable transient response.
- The boundary node's four RP2040 tap paths are at most 20 mm. The boundary
  TVS centroid budget is 10 mm: the 21.4 × 13.7 mm connector courtyards make
  the generic 6 mm budget overlap the connector itself; the generated parts
  sit immediately outside those courtyards.
- USB connector/QFN escapes are individually short and uncoupled; the long
  corridor segments are parallel and covered by the In1.Cu return zone. Pair
  skew is at most 7 mm from the receptacle to the terminators and 4 mm from
  the terminators to the RP2040. J2 faces the left edge at −90°. Its
  3.5 mm center offset puts the F.Fab mouth 0.175 mm beyond the edge.
  Confirm plug insertion, solder coverage on the shorter GND and VBUS
  lands, and assembly of the four shell slots before fabrication.
- The crystal, series resistor and load capacitors sit beside the RP2040
  oscillator pins. Rotate U29 by −45° to shorten the clock and longest
  data route. The oscillator and all six QSPI signals stay on F.Cu, with
  no vias. Review their return planes before release.
- Route U28 pins 6–9 and 15–18 north on F.Cu. The first group clears
  the IO10 supply via. The second fits between the crystal load and
  the RX_B tap. Pin 32 carries the latch south past the IO33 bypass.
  The nine ends are connection points for the autorouter. Check that
  they reach their destinations after importing the routing session.
- Fix the two AUX links, the OBS link and the six same-row tile links.
  Eight stay on F.Cu. The T0 to T1 link runs under the USB trunk on
  B.Cu with a reference transfer beside each stage's 3V3 bypass.

`python -m design.ci_layout` audits the committed board against these rules
using the capture-path placement map. `tests/test_ci_layout.py` adds mutation
controls and real-pcbnew regeneration/DRC checks.

With only the critical copper generated, the layout audit reports zero
issues. Before zone fill KiCad flags plane vias as dangling. Refill the
zones before reviewing those findings. KiCad's unconnected list stops
at 499 items on this board. Use the reloaded board's connectivity
count after filling to judge routing progress. A clean clearance report
still leaves general routing and physical review outstanding.

## Autorouted baseline and score

Run from the repository root inside the nix shell. Use a fresh directory per
candidate so a failed command cannot mix new files with an old score.

```sh
uv run python -m boards.ci.score build/ci/baseline --passes 1 --timeout 1200
```

The baseline uses one fanout pass and one routing pass. The command
isolates Freerouting settings in the temporary workspace and saves the
router transcript as `router.log`. Use `--max-items 64` to bound a partial
trial to 64 autorouter items after fanout. The command locks existing tracks
and vias in memory before DSN export. KiCad
marks them fixed in the DSN and retains them on session import. Each run saves
a separate board, project rules, placement map and local footprint library,
refills zones with
KiCad DRC, and plots each copper layer with the outline. Open the four SVGs
from the top side. Compare candidates using these outputs:

- `score.json` records the input hashes, KiCad version, router options and
  timeout, DRC counts, layout issues, missing source copper, filled zones,
  vias, per-net and total track lengths, and absolute USB length differences.
  Lengths include arcs and branches and exclude via barrels. Missing copper
  counts changed or absent primitives, so a split segment counts as changed.
  `via_land_conflicts` lists via drills that touch SMT lands, including
  same-net holes that pass clearance DRC. These fail the score because the
  assembly process assumes unfilled vias.
- `score.json` also records each bypass under `decoupling`. Follow the
  shortest explicit supply path between pad centers. Sum length divided
  by width over its tracks to get squares, proportional to DC resistance
  for uniform copper thickness. Count layer changes separately. The
  ground metric stops at the first ground via. This estimate excludes
  plane spreading, barrel resistance, inductance and capacitor parasitics.
  It cannot predict frequency-dependent impedance.
- `drc.json` contains KiCad's item descriptions, positions and identifiers.
  KiCad can truncate the unconnected list at 499. Use `unconnected_pairs` in
  the score, recounted from the saved board's connectivity after fill.

Use `--source path/to/board.kicad_pcb` to route another placement with its
matching project and sibling placement map. Use `--candidate path/to/routed.kicad_pcb`
to score an existing candidate against the source without invoking Freerouting.
Its router settings are unknown and appear as `null`.

Exit 1 retains the review artifacts when any DRC finding, open connection,
layout issue or missing source copper remains. Exit 2 signals command failure.
A zero exit covers these automated checks only. Review mechanical fit,
assembly and fabrication constraints separately.

## Single-ended return paths

The [return-path tests](../tests/test_ci_emc.py) refill the CI board
and check 35 nets. They cover 17 scan signals, six QSPI lines, three
oscillator nets, both sections of the USB pair, three ADC SPI lines,
the amplifier output and the filtered ADC input.
The scan set includes the shift clock, latch, output enable, serial input
and output, and every link between stages. The [score](../boards/ci/score.py)
runs the same checks on each saved routing candidate. Inspect
`score.json` under `return_paths` before comparing via count or total
length.

- `incomplete` lists missing nets and signals whose pads do not share a
  copper island. The score fails on incomplete coverage. The placement
  test checks all fixed links, allows the latch escape to end short of
  its receivers and reports the other unrouted signals separately.
- `plane_crossings` gives one location per affected segment or arc.
  Compare its centerline against actual filled GND on In1.Cu for F.Cu,
  and filled 3V3 on In2.Cu for B.Cu. The signal via's own clearance
  opening gets a local exception at its endpoint when that net continues
  on both faces. Follow connected straight segments through bends inside that
  clearance on the same face. The exception extends 0.20 mm past the via
  copper and stops at the first endpoint outside it.
  Missing pours and signal tracks on inner layers also fail.
- `stitched_bridges` records exceptions to `plane_crossings` with the
  coordinates of both GND vias. For a straight F.Cu segment, two vias must
  bracket the gap on the same side of the trace, within 1 mm laterally and
  2 mm longitudinally of the witness. Require uninterrupted 0.15 mm wide
  strips of filled GND between vias on F.Cu and from each via perpendicular
  to the extended trace centerline on In1.Cu. In1.Cu must form one GND
  island. Any uncovered gap outside the bracket still fails. This screening
  allowance applies only to coplanar returns over GND gaps.
- `transfers` lists signal vias touching tracks on both outer layers.
  The adjacent reference changes from GND to 3V3. Look for a declared
  3V3 bypass with both pad centers within 5 mm of the transition. Report
  the closest candidate by its farther pad. A ground stitching via alone
  cannot bridge these different nets. A missing or more distant bypass
  fails the screening budget.

The CI board uses thirty 100 nF 0603 stitching capacitors. C70–C76 and
C82–C99 serve the scan bus. C77–C81 serve the ADC bus. Each land has
a 0.5 mm wide trace to a plane via. The [copper check](../boards/ci/copper.py)
requires a straight trace at most 1.5 mm long and verifies that the via
reaches the corresponding inner fill. The placement map identifies these
parts by their ViaC capture names. Keep package decoupling separate.
Check the actual VCC pin on each 595 because its reset input also ties
to 3V3 and can be closer to the designated capacitor.

Treat 5 mm as an initial placement target. Move the transition toward a
bypass or keep the signal on F.Cu over continuous GND. Review long detours
around slots and the bypass's own plane connections. These geometric
checks do not measure return current, loop inductance or radiated emissions.

## Routed copper checks

These screens run on the saved candidate. The placement thresholds
are project review limits. Verify edge behaviour and accuracy on hardware.

- [Measurement](../boards/ci/measurement.py) rebuilds connectivity with
  the R234 terminal bridges disabled. On the bare board, each sense land
  connects only to its U102 input on F.Cu. The force lands reach Q13.3
  and the switched load respectively. A same-net copper short defeats
  Kelvin sensing even when KiCad DRC passes. C61.1 connects directly to
  U101.3 over 1.8625 mm of F.Cu with a 2 mm budget. Keep the entire
  filtered net on F.Cu. See the [split-land review](ci-quote.md#r234-assembly).
- [Cable protection](../boards/ci/copper.py) requires a direct F.Cu
  feed of at most 6 mm from J1 or J3 to D1–D4 before any tap.
  SEG0_B branches at D2. J3 routes continue without branches to R96
  and R99. Each clamp needs a direct ground escape of at most 2 mm
  to a via in the filled ground plane. See
  [TI's ESD layout guide](https://www.ti.com/lit/an/slva680a/slva680a.pdf).
- The [parallel-run check](../boards/ci/coupling.py) merges contiguous, collinear
  segments of equal width. Screen same-layer runs alongside scan trunks,
  QSPI and ADC SPI over at least 25 mm of projected overlap. Require
  0.30 mm edge clearance between clocks and 0.20 mm otherwise, rounded
  to the nearest micrometre. This misses arcs, near-parallel runs and
  coupling through the stackup. Evaluate the actual receiver waveforms
  before sign-off. See [TI's layout guide](https://www.ti.com/lit/an/scaa082a/scaa082a.pdf).
- The [copper neck check](../boards/ci/copper.py) erodes the actual inner fills by
  0.25 mm. A second region of at least 1 mm² flags a bottleneck below
  0.50 mm or a disconnected island. Erode outer ground by 0.15 mm and
  try to stitch each residual region of at least 1 mm² without a local
  connection to In1.Cu. Flag any such region of at least 10 mm² left
  without a connection. This complements the path-length check. See
  [TI's discussion of ground fingers](https://www.ti.com/lit/an/snaa408/snaa408.pdf#page=11).

## Finishing a routed CI candidate

Run `python -m boards.ci.stitch input.kicad_pcb output.kicad_pcb` on a
routed copy. Feed the output to the candidate scoring step
with `--candidate` to refill, run DRC and check return paths before review.

Both outer GND pours remove isolated islands, leave 0.45 mm to other nets
and yield to the regulator tab. Through vias (0.60/0.30 mm) tie the pours
to In1.Cu. A 12 mm grid includes edge rows 2 mm in from the board edges.
The grid skips sites within 0.8 mm of pad, track, via, rule area or
regulator pour bounding boxes.

KiCad fills both faces. On each face the stitcher samples filled copper
at 0.2 mm pitch and counts horizontal and vertical steps to the nearest
GND via centre. Slots force a detour. Starting at the most distant
eligible sites, it adds vias for paths over 14 mm and updates distances
after each hole. Both faces share those holes. Supplemental sites keep
the 2 mm inset and the same pad, via and zone exclusions. They follow
actual track shapes with 0.50 mm from centre to track edge (0.30 mm
radius, 0.15 mm clearance and 0.05 mm margin). This leaves room beside
diagonal traces. Refill and repeat until no eligible site exceeds the
budget. A via can ground a previously isolated strip on the opposite face.

The 14 mm threshold controls placement. Narrow necks can fall between
samples, pads and tracks can shorten paths, and keepouts can prevent
a stitch near a tip. Inspect the scored refill and the return report.
The geometric screen cannot predict radiated emissions.

## Replay the fully routed review board

From the repository root inside the dev shell, use fresh output paths.

```sh
mkdir -p build/ci-pcba
uv run --frozen python -m boards.ci.replay build/ci-pcba/review.kicad_pcb
uv run --frozen python -m boards.ci.score build/ci-pcba/review \
  --candidate build/ci-pcba/review.kicad_pcb
```

The [score](#autorouted-baseline-and-score) exits 0 for the filled
KiCad 10.0.9 candidate with SHA-256 prefix `f4b5160f0bf9` and 2,088 vias.
All 71 scan and 17 ADC reference changes meet the 5 mm budget. This
includes the eight previously distant `oe_n` changes. The dense channels
at U8, U10 and U14 require local track or via moves to fit C94, C95 and
C99. Keep fabrication on hold pending timing, device bypass, power and
assembly review.

The [scan](../boards/ci/candidates/scan-route.txt) and
[other](../boards/ci/candidates/other-route.txt) snapshots store the extra
escape, autorouted and hand-finished copper. Each `@ net` header starts a
group. Track rows give `F|B width x1 y1 x2 y2 uuid` and through vias give
`V diameter drill x y uuid`. Dimensions use integer nanometres. A trailing
`locked` preserves a locked item. Replay regenerates the outer GND pours
and stitching after adding the copper. The input hashes bind this route
to one generated board. After placement or routing changes, review the
delta against the new fixed tracks, recheck capture parity, refill and
rescore before updating the hashes and regression baseline.

## Interactive routing candidates

`boards/ci/candidates/` preserves the two independent KiCad editing sessions as
geometry inputs for autorouting and optimization:

- `interactive.kicad_pcb` contains the broader interactive routing session;
  `interactive.kicad_pro` preserves its accompanying design-rule edits.
- `interactive-t0.kicad_pcb` contains the boundary-tile cleanup, including
  direct 45° routes and local placement adjustments.

These candidates are fixed snapshots. The placement and critical-routing
generator owns only `boards/ci/oparroy-ci.kicad_pcb`; transfer accepted geometry
into deterministic routing rules before promoting it to that board.

## Scan-chain mapping freedom

The scan chain's logical signals do not require a particular physical stage
order or `QA…QH` / 165-input assignment. Tile identity and signal names are
stable; chain position and parallel-bit position are layout degrees of freedom.
The present captured order and bit map remain authoritative until a
layout-derived mapping replaces them.

If placement optimization uses that freedom, the chosen mapping becomes
explicit DSL data and regenerates both the netlist and the supervisor's named
bit map. The PCB must not become an undocumented second source of truth.
The transaction stays at 104 clocks. Changing the adjacency of two
stages can change their setup and hold margins.

Compare the current placement with the [five-stage trial](../boards/ci/candidates/scan-moves.json)
in a dev shell. Pass a PCB with its placement map in the same directory.
Omit `--moves` to keep all footprints fixed.

```sh
python -m boards.ci.scan_order boards/ci/oparroy-ci.kicad_pcb \
  --moves boards/ci/candidates/scan-moves.json --steps 8000 --seed 0
```

The trial explores a 2 mm grid for U8–U12 with quarter turns and moves
C1–C5 and the associated pull-downs with them. The JSON stores one
candidate as `reference → [x mm, y mm, angle degrees]`. The command
checks moved footprint boxes against each other, other packages, a 2 mm
edge margin, rule areas and the regulator tab region. It changes only an
in-memory copy. The reported pin keys use stage names and physical pin
numbers. The proposed net names preserve signal identity, including spares.

Compare `baseline`, `placement_only`, `reordered` and `candidate`.
The [search](../boards/ci/scan_order.py) minimizes serial length exactly
for fixed positions by dynamic programming over the remaining stages.
It includes SDO and SDI and keeps the two 165s last for contiguous
readout. Simulated annealing then swaps parallel signals within the
595 outputs or within the 165 inputs. It keeps the best score seen.
The seed controls the swap sequence.

Lengths assume unobstructed horizontal, vertical and 45° travel. Parallel
and broadcast nets use minimum spanning trees on all pads, including
pull-downs. Crossings count proper intersections between straight lines
joining the selected pad pairs. The search charges 2 mm per crossing
as a heuristic. Inspect the separate length and crossing totals. Board
obstacles, layer changes, other nets and electrical limits can change
the ranking. Recheck stage bypass loops, routing, reset, timing and
signal integrity before adopting a mapping.

## Board-size and enclosure target

**Use 240 × 180 mm for the first-spin placement target.** That is 432 cm², 44%
less area than the original sketch, and below the 650 cm² PCBA large-board
threshold. Further compaction remains optional; the threshold and the actual
enclosure, not that exact aspect ratio, are the constraints.

There is no AliExpress enclosure standard. Nominal **250 × 200 × 100 mm** and
**300 × 250 × 100 mm** ABS junction/instrument boxes recur across generic
vendors and established enclosure ranges
([generic ABS series](https://m.made-in-china.com/product/Durable-Waterproof-ABS-Plastic-Enclosure-for-Outdoor-Electronics-2248266685.html),
[BERNSTEIN enclosure range](https://www.bernstein-ltd.co.uk/products/detail.aspx?CW_CODE=0077)).
Use these as size classes, not as evidence that every listing shares internal
geometry.

- **240 × 180 mm PCB in a nominal 300 × 250 × 100 mm case** is the first-spin
  target. The nominal difference leaves 60 × 70 mm total perimeter allowance.
- **200 × 160 mm PCB in a nominal 250 × 200 × 100 mm case** is the smaller
  alternative if further compaction succeeds.

The quoted case dimensions are external. Select the actual enclosure before
freezing the board outline, mounting holes, or connector keepouts; verify its
internal dimensions, mounting-boss pattern, lid intrusion, standoffs, USB and
boundary-cable access, control/LED visibility, and cable bend space. Treat the
[X035 mounting pattern](#x035-ci-placement-study) as a bench fixture until the
case bosses match.

## Conservative CI routing

Use `--conservative` to restrict the autorouter's new copper while keeping
the smaller vias in the fixed routes. For a short comparison, run:

```sh
uv run python -m boards.ci.score build/ci/conservative --conservative --max-items 64
```

KiCad exports both via sizes in the DSN. Freerouting can choose 0.45/0.20 mm
vias on GND and 3V3 despite their 0.60/0.30 mm class settings. This mode
offers only 0.60/0.30 mm vias for new copper, updates the LocalPower and Tap
via rules in the temporary DSN, and retains the fixed wiring and its
0.45/0.20 mm padstack. A changed class map or unlocked wiring stops the run.
Freerouting uses strict DRC. Disable automatic neckdown, narrowed starts
and vias inside or touching pads. Inspect `dsn_edits` and `router.options`
in `score.json` for the exact settings. Check `via_land_conflicts` on the
imported board, since fixed copper can already contain same-net drills
inside SMT lands.

## Cost priorities

Four-layer area and finish drive bare-board fabrication. Assembly cost is led
by components, unique BOM/feeder lines, setup, and inspection; ordinary SMT
joint count is comparatively cheap. Compaction saves board area and avoids the
large-board surcharge but does not materially change the BOM. See the
[CI prototype quote](pcba-research.md#ci-prototype-quote)
for the current snapshot and assumptions.

## Reserve both inner planes

After connecting GND and 3V3, start a routing trial from the fixed copper:

```sh
uv run python -m boards.ci.score build/ci/outer --outer-only --passes 6 --timeout 4800
```

This mode includes the conservative via and clearance settings. It skips
automatic fanout and marks In1.Cu and In2.Cu as power layers in the temporary
DSN. It omits the local front regulator pour from the DSN so the router
cannot treat it as a board-wide supply. KiCad retains and refills that pour.
The importer rejects inner-layer tracks. Through vias remain available.
Add `--max-items 300` to bound a trial. Check the saved board after refill
for open pairs, DRC violations and gaps in the return path.

## Physical bypass pins

Run this separate release check on the filled review PCB. Keep its
`placement-map.json` alongside it. The command reads the saved fill
without running a new pour. It writes JSON with the board hash and
exits 1 for any issue.

```sh
python -m boards.ci.bypass PATH/TO/oparroy-ci.kicad_pcb > bypass.json
```

The existing scan placement screen accepts any supply pad on the
package. Pin 10 of a 595 is a clear input strapped to 3V3. A short
track to that pad can mask a missing route to VCC. The
[physical review](../boards/ci/bypass.py) applies the same distance,
length, squares and via budgets specifically to pin 16 of each 595
and 165. It follows ground from pin 8, even when another input also
ties to GND. U29 requires its own assigned bypass at pin 8 with
ground at pin 4. A nearby signal return capacitor does not satisfy
that requirement.

For each IC and assigned 100 nF capacitor, `escapes` records the
first reachable via center and explicit track cost for each pad.
Require one connected outline per inner plane and the via center
inside that net's fill. A null `explicit.supply` means no path
through tracks and vias alone. A plane can still connect the pads.
`ground_gap_mm` is the straight-line separation of the two ground
vias. It excludes plane detours, via depth and package paths. Review
current spreading, loop impedance and coupling separately.

### Protected delay board

Run the command above on `build/delay/ac-efuse.kicad_pcb` after
[replaying the candidate](x035-delay.md#reproduction). On board
`d0fc718aa79a`, KiCad 10.0.9 reports zero violations and zero opens
under the project rules. The physical review still exits 1.

Of 34 loops, all 13 register pairs U17–U29 / C12–C24 pass the pin
screen. Pin 16 reaches the capacitor on the front with no intervening
via and at most 2.501 mm and 5.001 squares of track. Each capacitor
ground reaches a via in 1 mm. The largest ground via separation is
12.269 mm. The flash and 18 AC buffers also pass.

The [centerline search](../src/oparroy/dsl/layout_check.py) misses
eight escapes because the endpoints sit 0.0375 mm off the IC centers
and 0.020 mm off the capacitor centers. Keep those flags visible.
Use [address_paths_mm](../boards/ci/address_bypass.py) on the same
hash to check the route from track endpoints inside each actual land.
Require front tracks at least 0.15 mm wide, an escape within 2 mm to a
via in the intended fill and an unbroken 0.4 mm wide path along each
plane section. These geometry limits guard against routing regressions.

| Pair        | Pin 5 / cap 1 escapes (mm) | Supply between lands or vias | Pin 2 / cap 2 escapes (mm) | Ground between vias |
| ----------- | -------------------------- | ---------------------------- | -------------------------- | ------------------- |
| U138 / C182 | 1.000 / 0.700              | 1.530 mm In2                 | 1.090 / 0.700              | 7.002 mm In1        |
| U139 / C183 | 1.614 / 0.700              | 0.849 mm front               | 1.849 / 0.700              | 4.342 mm In1        |

U139.5 reaches the edge of C183.1 directly. Its plane escapes are
separate branches. Use U139.2 even though U139.3 also connects to GND.
U138.5 and C182.1 use separate vias at (122.2, 105.6) and (122.5,
104.1) mm. The 3V3 fill covers the full strip between them.
The straight ground corridor clips a void. Route the measurement through
(120.71, 103.55) mm on In1. These lengths exclude pad spreading and
barrels. Retain both loops for the attended prototype on the measured
geometry. Scope [simultaneous switching](x035-delay.md#clear-drive)
at U138.5 against U138.2 before relying on the select outputs. Stop
on a rail excursion outside 3.2–3.4 V or unintended programming grant.
The screen cannot establish inductance or ripple.

### Schmitt prototype return review

Use only the saved fills of the [1,095-footprint board](x035-delay.md)
`d0fc718aa79ac27df3ef5cc1e81d02845bb910c2ce70454bba72743128db500a`.
Retain the routing for **attended, isolated bench characterization**.
Keep the raw flags and hold wider operation until measurements establish
margin. A connected signal and a nearby return are separate checks.

Run the [standard screen](x035-delay.md#reproduction),
`python -m boards.ci.emc --x035 "$pcb" --contacts-only` and the
[wide cable sweep](x035-efuse.md#delay-board-cable-sweep). All three
report findings. None shows disconnected pads, plane gaps or stitched
exceptions.

- Of 385 transfers on 216 standard nets, all 27 beyond 5 mm match the
  [reset waiver](ci-reset-bank.md#protected-prototype-waiver) by net,
  coordinate and maximum distance. Retain its scope limits.
- The 18 transmit contacts contribute 63 distant transfers out of 67.
  These belong to the 36-net cable screen with 111 distant transfers out
  of 118. The farthest is SEG4_B at (224.2, 47.1) mm, 37.78 mm from
  the farther C20 pad. All 91 cable pairs and their impedance samples
  match the previous 47 Ω replay. All transitions have a model pair.
- The largest 350 MHz magnitude is 4.448 Ω. Across the 10–700 MHz
  sweep, 39 pairs exceed the illustrative 5 Ω limit. SEG8_B reaches
  19.153 Ω at 680 MHz. The nearest bypass distance alone misses this
  risk. Leave both external cables disconnected for initial power.
  Before enabling concurrent traffic, scope loaded transitions on
  SEG4_B and SEG8_B against local ground at each end. Check threshold
  recrossing, rail bounce and [capture timing](x035-ac-screen.md#capture-interval)
  first with one active link. Stop on an extra edge, capture slip or
  rail excursion. Revisit the return layout if these checks fail.

#### Observation taps

The standard screen omits the parallel sense branches. To repeat
the supplementary screen, pass the union of the pad nets of R437–R452
and all fitted 100 nF capacitor references to
[`emc._screen`](../boards/ci/emc.py) on the loaded PCB. Group transfers
by `Zobs` prefix, `/sel` and `/3V3N` suffixes. All 32 nets connect.
No stitched exception applies.

- The sixteen resistor outputs have no adjacent-plane gap. Eight of
  sixteen transfers exceed 5 mm. The farthest is on the U21.3
  branch at 10.53 mm.
  The eight upstream selectors have 64 distant transfers of 87 and no
  plane gap. Keep the [Schmitt sampling limits](x035-electrical.md#schmitt-inputs-and-backfeed)
  and check the pin voltages around load release. The 10 kΩ parts
  limit current downstream only.
- The eight switched power nets have 78 distant transfers of 105.
  Applying the signal screen to the entire rail copper also finds
  eight segments over six local openings. Four enter the 2.101 mm
  clearance boxes at RV1–RV4 pin 1. The remaining four meet the
  0.751 mm clearance boxes of two T7/3V3N vias at (125.3, 108.3)
  and (47.1, 147.0) mm. Each opening surrounds its own rail pad
  or via. These checks include power feeds beyond the taps. They
  cannot bound rail drop or high-frequency current spreading.
  Scope T1, T3, T5 and T7 at the tile bypass and the observe input
  during staged enables, load removal and scan bursts. Follow the
  [power limits](x035-electrical.md#power-and-restart)
  and stop on rebound or a false observation. Do not extend the reset
  waiver to these routes.

## Oscillator proximity

The [physical review](#physical-bypass-pins) reports `oscillator` on
the same board hash. Enclose the copper pads of Y1, C16, C17, R73 and
U28 pins 20 and 21 and every route on the three oscillator nets in
one axis-aligned rectangle. Expand each side by 0.5 mm as a provisional
review margin. Check tracks and vias on every layer with KiCad's
rectangle hit test. Exempt only the oscillator nets, GND, 3V3 and
SUP/dvdd. Check the fitted parts and expected pad nets before relying
on the result.

Inspect each `intrusions` row by net, layer and endpoints in mm.
A via can enter the area even if its center lies outside. Any unshielded
hit blocks a clean review. The rectangle includes empty corners.
For a front-only oscillator on this four-layer stack, report a B.Cu
track under `shielded` only if one saved In1 GND island covers its
entire projected copper inside the rectangle. Subtract the filled ground
from the rectangle and intersect the gaps with the trace polygon, rounded
outward to 1 µm tolerance. A slot clipping one edge counts. Keep vias,
pads and same-layer signals under review. Missing or fragmented ground
disables the exception. Refill before running the check. Establish actual
coupling and startup margin separately. This screen leaves connectivity to
the [return-path review](#single-ended-return-paths).

### X035 oscillator and front references

Keep the broad [oscillator screen](#oscillator-proximity) as a review
flag. Its single box overlaps the RP2040 debug and PWM escape pads.
For each hit, `near_pad_group_or_trace` checks a second set of shapes on
all layers. Enclose each part's oscillator pads together, including
the whole crystal pad group and the pair of RP2040 oscillator pads.
Expand each box by 0.5 mm and check the same clearance against the
copper shapes of XIN, XOUT and the crystal feedback route.

Also check `nearby_pads` for foreign lands inside the local margin.
This includes disconnected GPIO pads. The screen omits mechanical
holes and the same power and oscillator nets as the route check.

For each track or via in the broad window, `projected_clearance_mm`
measures the shortest planar gap from its copper edge to the nearest
unexpanded pad group box or oscillator trace. `nearest_group_or_trace`
names that target. Keep the separate local test because the expanded
boxes include square corners. Projected overlap gives zero even when
a ground plane separates the layers.

On the [protected delay board](#protected-delay-board), 22 broad hits
remain. None enters the 0.5 mm local margin and no foreign pad enters
it. Of 16 front segments the nearest is T3/POT_PWM at 0.625 mm. Of
three vias and three rear segments dbg_rx comes closest at 0.718 and
0.844 mm respectively. Seven of nine shielded rear segments enter the
projected margin on PLANE/chain_aux0, srclk_1, prog_request and
sup_swdio. Include active 1 MHz scan and programming requests in the
startup comparison below. Keep the broad flag visible. The local
clearance and In1 shielding support an attended startup trial. Stop
on a missed start, clock loss or spontaneous reset. Repeat the layout
review on any change to those routes or the reference fill.

On [integrated board](scan-dvi.md#default-off-layout) `4a0c835237b7`,
23 broad hits remain for review. None enters the local margin and
`nearby_pads` is empty. The closest front trace among 17 is T3/POT_PWM
at 0.625 mm from XIN and the U39 oscillator pin group. Of three vias
and three rear segments under review, dbg_rx comes closest at 0.718
and 0.844 mm respectively. Six additional rear segments have full
In1 ground coverage. Three of those enter the projected local margin,
two on sup_swdio and one on PLANE/chain_aux0. Prioritize T3 PWM and
debug traffic in the startup comparison below.

On board `ce30d0f5190b`, Y1 faces the RP2040 with its input pad.
The load capacitors sit on opposite sides of Y1. XIN runs 5.63 mm,
XOUT 1.87 mm and the feedback trace 6.62 mm. Compare 8.77, 2.01
and 4.42 mm on `71deca765611`. The feedback trace passes between the
crystal lands. The rear OE branch steps around the load capacitor
and adds 0.497 mm to U22.13 and U23.13. The other 16 scan trees
retain their extracted paths.

The broad count falls from 39 to 17. Thirteen hits are the RP2040
escapes for debug RX, SWCLK, two PWM outputs and the tile 0 analog
input. Three are rear OE segments at the left edge. One is the
supervisor injection switch trace at the lower left. No signal via,
track or foreign pad enters the 0.5 mm local margin. Keep the broad
flag visible. Compare startup and frequency through cold plug, RUN
release and tile restart with PWM, scan and probe traffic idle and
active. Check a buffered clock output to avoid loading XIN.
Geometry alone cannot establish startup or coupling margin.

The [placement generator](../design/x035_full.py) packs 1 mm high
front references with 0.15 mm strokes around the parts and probe pads.
The six mounting holes have no silk reference. Use the placement map
to confirm labels in dense groups. Check the plotted mask and silk
alongside the [assembly checks](ci-quote.md#economic-pcba).
