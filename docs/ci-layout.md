# CI board physical layout

Input to DESIGN.md §6. Covers the placement sketch, scan-chain mapping
freedom, and mechanical/cost envelope. Electrical topology and bit meanings
stay in [scan-plane.md](scan-plane.md); assembly pricing stays in
[pcba-research.md](pcba-research.md).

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
  reference designators and pad-net assignments.

The generated sketch uses **240 × 180 mm** tile-grid placement: four 55 × 55 mm
cells per row around a 50 mm center band. The earlier 320 × 240 mm version was
an area-for-legibility experiment; its 768 cm² area crossed the PCBA
large-board fee threshold described in
[pcba-research.md#ci-board-size-and-cost-snapshot](pcba-research.md#ci-board-size-and-cost-snapshot).
The compact sketch passes the same containment and overlap checks and remains
a placement starting point, not a routed fabrication release.

## Autorouting round trip

`boards/ci/freeroute.py` exports the placed board through pcbnew, runs the
nix-provisioned Freerouting with its GUI and Java display access disabled and one
optimizer thread, and imports the returned session into a separate candidate:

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
  block vias. The boundary connectors also block pours. The USB connector
  allows pours to preserve the In1.Cu return under both data pins. Zone filling remains an autorouted-candidate
  step.
- Every captured decoupling capacitor gets a bounded supply connection and a
  ground-plane via within 4 mm. Local PHY and power-entry routes use direct
  copper when clear and a deterministic 0.25 mm obstacle-avoiding grid path
  otherwise.
- The boundary node's four RP2040 tap paths are at most 20 mm. The boundary
  TVS centroid budget is 10 mm: the 21.4 × 13.7 mm connector courtyards make
  the generic 6 mm budget overlap the connector itself; the generated parts
  sit immediately outside those courtyards.
- USB connector/QFN escapes are individually short and uncoupled; the long
  corridor segments are parallel and covered by the In1.Cu return zone. Pair
  skew is at most 7 mm from the receptacle to the terminators and 4 mm from
  the terminators to the RP2040. Pair spacing changes axis at
  horizontal/vertical turns rather than translating both nets into collinear
  copper. J2 sits at x = 5.85 mm to leave room for VBUS and CC2 inside
  the 0.30 mm board-edge clearance. Check mating access before fabrication.

`python -m design.ci_layout` audits the committed board against these rules
using the capture-path placement map. `tests/test_ci_layout.py` adds mutation
controls and real-pcbnew regeneration/DRC checks.

The pre-routing board's baseline `layout_check` stackup/thickness audit had
zero issues. Its real KiCad DRC baseline had 230 violations (110 silk overlap,
89 silk-over-copper, 27 clearance, four hole clearance) and 499 unconnected
items. These numbers describe the unrouted placement, not a fabrication
candidate.

With the critical copper generated, `python -m design.ci_layout` reports zero
issues. The current real-KiCad baseline is 259 violations: 112 silk overlap,
90 silk-over-copper, 47 dangling-via warnings while the planes remain unfilled,
one silk-edge clearance, five copper clearance, and four hole clearance. The same
499 unconnected items remain for general autorouting.
This is the optimization baseline, not a fabrication release.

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
Reset behavior, transaction length, and observe timing do not depend on the
permutation. This optimization is available, not implemented by the placement
sketch.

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
boundary-cable access, control/LED visibility, and cable bend space. The
placement sketch does not yet define mounting holes.

## Cost priorities

Four-layer area and finish drive bare-board fabrication. Assembly cost is led
by components, unique BOM/feeder lines, setup, and inspection; ordinary SMT
joint count is comparatively cheap. Compaction saves board area and avoids the
large-board surcharge but does not materially change the BOM. See the
[five-board planning estimate](pcba-research.md#ci-board-size-and-cost-snapshot)
for the current snapshot and assumptions.
