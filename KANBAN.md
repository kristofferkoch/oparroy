# KANBAN

The **single home for planned work** — the execution view over oparroy's
planning. Each card carries its own description; IDEAS.md is the
not-yet-ready stash, and DESIGN.md holds settled design decisions and
open design questions. When ordering matters, KANBAN wins.

Dormant in spirit until the project opens up, but cards are written in
final form from day one so pickup works the same then as now.

Each card is a **vertical slice** — thin end-to-end through the layers it
touches (DSL → firmware → board → test), completable as one change.
Cards that aren't slices (a DESIGN decision, research, a chore) carry a
**`Shape:`** tag so the picker knows.

## How to pick up work

1. Take the top card in **Next** that fits your context. Next is the set
   of cards with no unbuilt blockers; within Next, higher = higher
   leverage.
1. The change that ships a card **deletes the card** from this file —
   shipped cards are dropped, not moved into a Done column (git history
   is the durable archive). There is no In Progress column either.
1. On shipping, promote any newly-unblocked Backlog card into **Next**.

**If a card grows beyond one change, split it first** (T##a, T##b, …).
Never leave a card half-landed.

## Dependency graph

Critical paths only — every card also carries its own
`Blocked by:`/`Unblocks:`.

```mermaid
graph TD
    T69[T69 Power-off interface] --> T72[T72 Two-link fixture]
    T70[T70 G8R6 boot and debug] --> T72
    T71[T71 Reassignment and retries] --> T75[T75 Platform decision]
    T72 --> T73[T73 Clock training and cable]
    T72 --> T74[T74 Failure containment]
    T73 --> T75
    T74 --> T75
    T45b[T45b Scan returns] --> T45[T45 Final CI layout]
    T59[T59 CI fabrication checks] --> T10c
    T60[T60 CI power transients] --> T10c
    T57[T57 Routed scan timing] --> T45
    T58[T58 Scan signal integrity] --> T45
    T61[T61 Physical bypasses and oscillator] --> T45
    T45 --> T10c[T10c CI layout release + fab]
    T36[T36 CI rail current and dropout] --> T10c
    T55[T55 CI reset margins] --> T10c
    T45 --> T56[T56 regulator thermal closure]
    T36 --> T56
    T56 --> T10c
    T65[T65 Supervisor reset access] --> T10c
    T66[T66 Boundary drive isolation] --> T10c
    T67[T67 SWIO power and timing] --> T10c
    T68[T68 Observe input transitions] --> T10c
    T10c -->|validate node on CI tiles| T22b[T22b node board fab]
    T10c --> T12[T12 test-hw harness]
    T10c --> T15[T15 cable reach: bench + §2 adoption]
    T32[T32 supervisor firmware] --> T12
```

______________________________________________________________________

## Next

Prioritize the [two-port experiments](docs/two-ports.md) for the
platform decision. Keep the V003 cards as the comparison path. Track
the eventual choice in DESIGN.md before replacing any board baseline.

- **T69 — Close power-off limits for one X035 cable.** *Shape: simulation.*
  Capture the [receiver candidate](docs/two-ports.md#electrical-veto)
  and compare direct pins. Include both TX and RX, disconnected inputs,
  remote idle high, leakage, shared ground offset, ramp and lost ground.
  Derive pull bounds and the 3 m eye from part limits. Reject any
  unbounded pad voltage. Publish fitted count and recurring cost including
  protection and supply parts. **Blocked by:** — · **Unblocks:** T72
- **T70 — Boot and recover one G8R6.** Bring up a stock board with
  the project toolchain. Prove reset, link map, RAM bounds, two-wire
  flash, independent watchdog restart, identity read and recovery from
  a bad image. Check USART2/3, capture timer, DMA, debug, LEDs and
  payload together in the pin allocator, including physical aliases.
  Record any change to the CI programming tree.
  **Blocked by:** — · **Unblocks:** T72
- **T71 — Break a write during branch reassignment.** *Shape: verification.*
  Extend the [two-port model](tests/test_two_ports.py) to drop each byte
  of a write and reply. Reconnect during staged map changes and reset a
  node after apply. Require fresh inventory, one parent, no wrong-ID
  writes and no partial commits. Demonstrate the lost-acknowledgement
  counterexample, bound expiry and define safe retry semantics for
  non-idempotent actions. **Blocked by:** — · **Unblocks:** T75
- **T62 — Model read and write paths across the ring.** *Shape: verification.*
  Build a deterministic event model of the
  [dual ring](DESIGN.md#3-ring-topology-and-bypass) with independent clocks,
  one selected RX per node, both TX wires, bounded queues, watchdog bypass
  and a supervisor schedule. Start with eight nodes and all nine cable cuts.
  Trace a command and a fresh reply per surviving UNIID. In a two-node
  spur the inner node ignores the outer node's reply while listening to
  the supervisor. Reproduce that failure and compare scheduled RX turnaround
  with symmetric rebroadcast. Report convergence time or a repeating loop.
  Inject opens, reconnects and resets mid-frame. Check that commands never
  reach the wrong actuator and incomplete frames never commit outputs.
  Compare the real RX, node and TX code against an independent expectation.
  For every legal frame and supported clock skew, each healthy hop preserves
  frame length and every untouched bit. The supervisor must receive exactly
  the expected rewritten frame. Exercise repeated full ENUM frames at the
  minimum gap and catch a dropped trailer or a discarded FIFO tail.
  **Blocked by:** — · **Unblocks:** —
- **T45b — Close CI scan return paths.** *Shape: implementation.*
  Start from the [replayed review candidate](docs/ci-layout.md#replay-the-fully-routed-review-board). The
  [return screen](docs/ci-layout.md#single-ended-return-paths) flags
  23 of 71 scan reference changes beyond the 5 mm bypass target. Start with
  the eight on `oe_n`. Remove unnecessary layer swaps, prefer F.Cu over
  GND and move remaining transitions near a verified plane connection.
  Check the bypass loop and score after each change. Keep zero opens,
  DRC findings and plane crossings. Resolve each exception with evidence
  and a regression test. Retain the default limit elsewhere.
  **Blocked by:** — · **Unblocks:** T45
- **T57 — Check scan timing on routed copper.** *Shape: verification.*
  Apply fitted Nexperia limits and RP2040 timing to the
  [routed budgets](docs/scan-plane.md#routed-edge-screen). Bound skew,
  setup, hold, minimum pulse width and control-to-sense delay at each
  74HC165. Cover the preloaded SDI bit and firmware sample phase. Require
  positive margins at 1 and 4 MHz and a failing injected-skew case.
  Record operating limits for the [supervisor interface](docs/scan-plane.md#6-rp2040-interface).
  **Blocked by:** — · **Unblocks:** T45
- **T58 — Decide scan termination before release.** *Shape: simulation.*
  Replace the [edge sweep](docs/scan-plane.md#routed-edge-screen)
  assumptions with fab stackup, driver, package, clamps, loads and
  return paths. Vary driver and receiver corners independently. Include
  open-drain enable and serial damping. Resolve threshold recrossings
  and settling at every receiver. If needed, add resistor footprints
  near the drivers and repeat timing and return checks after rerouting.
  **Blocked by:** — · **Unblocks:** T45
- **T61 — Close scan and flash bypasses and oscillator clearance.**
  *Shape: implementation.* Run the [physical pin review](docs/ci-layout.md#physical-bypass-pins).
  Route each 595 bypass to pin 16. Pin 10 ties clear high and cannot
  substitute for VCC. Verify both 165 loops too. Assign a capacitor
  to U29.8 and check its return to U29.4. Resolve any shared path
  with measured evidence. Require a clean pin review before choosing
  the final layout. Check switching tracks and vias near
  Y1, its load network and the oscillator pins, starting with the
  T3/POT_PWM via at (36.1034, 47.546) mm. Test with a removed bypass
  and a switching trace through the oscillator area. Include SWIO
  and debug reference changes in the routed review.
  **Blocked by:** — · **Unblocks:** T45
- **T55 — Close CI reset transients and driven-low levels.** *Shape: verification.*
  Start with the [release margins](docs/ci-reset.md#release-corners).
  Bound the load on `oe_n` from the selected stackup and routed trace,
  verify HC thresholds and transition time at the approved rail limits
  and check both RP2040 outputs against the receiver low thresholds.
  Resolve ADC CS low with a supported VOL bound or change the interface.
  Include pull tolerance over temperature and total bank sink current.
  Check rail ramps and supervisor-only resets with old scan outputs
  active. Specify scope limits for the first build.
  **Blocked by:** — · **Unblocks:** T10c
- **T59 — Close CI fabrication and assembly checks.** *Shape: review.*
  Review plotted mask, paste, silk and copper against the intended
  stackup, finish and assembly tier. Resolve the 199 undersized legends
  on the stitched trial. Check connector pin 1, polarity, probe access,
  J2 shell slots, edge clearance and plug fit. Confirm the eight plated
  1.80 × 2.10 mm potentiometer slots with the fab or revise them against
  the tabs and annular rings. Check mounting and fixture clearance,
  board support, panel rails and fiducial needs. Regenerate Gerbers,
  drills, BOM and CPL from the same reviewed board. Match rotations,
  DNP and hand-fit exclusions in the assembly preview. Complete the
  [R234 split-pad review](docs/ci-quote.md#r234-assembly). Check stencil
  area ratio (aperture area divided by the product of perimeter and
  foil thickness) for U28 and R234 against the chosen assembly process.
  **Blocked by:** — · **Unblocks:** T10c
- **T60 — Simulate tile power switching and recovery.** *Shape: simulation.*
  Sweep cable and source impedance, existing rail load, effective
  capacitance, ESR and gate slew for single and simultaneous tile
  restart. Record peak USB current, 3V3 minimum, regulator recovery
  and reset risk. Include live IO during cut, capacitor discharge and
  brownout cycling. Check the limits from T36 before release. Compare
  gate damping and staggered restart. Decide whether to reserve pads
  before ordering and define scope triggers for bench verification.
  **Blocked by:** — · **Unblocks:** T10c
- **T36 — DSL rail-current budget check.** *Shape: implementation.*
  Supply the [DC screen](docs/ci-supply.md#load-evidence) with
  evidence-backed current intervals for each 3V3 port and state.
  Track the switched loads under each tile, startup and fault draws.
  Verify that capture changes invalidate affected budgets.
  Establish the supported source and host limits before and after
  enumeration, bound cable and PCB drop, and prove regulator headroom
  over the supported load range. Resolve any shortfall in the capture
  and document the required supply.
  **Blocked by:** — · **Unblocks:** T56, T10c
- **T32 — Supervisor firmware (RP2040).** The RP2040 image that makes
  the CI board scriptable: USB CDC command channel to the host (the
  T12 harness is its client); the PIO SWIO flash engine — pipelined
  round-robin through the flash mux, ≈1.6 s for all 8 nodes (§6); the
  scan-chain driver — shift/latch primitives plus the
  [reset-state load at boot](docs/scan-plane.md#4-power-on-reset-the-constructed-zero-state-proof-input).
  Test that a command latched in frame N returns its settled response
  in N+2 at the earliest. Allow settling before the next capture and
  sample SDI before each rising shift edge. Include PIO logic-analyzer
  capture + glitch stimulus on the boundary node's taps (§6).
  Developed against a stock Pico-class board from the first commit —
  the PIO programs and scan driver are board-agnostic — so it does not
  wait for T10c hardware. **Stack undecided:** bringup and rapid
  development in MicroPython first (the supervisor pin map emits
  `firmware/supervisor/pins.py` for exactly this), the freestanding
  C++ image when things screw down later (`pins.hpp` is emitted
  alongside). **Blocked by:** — · **Unblocks:** T12
- **T8 — DSL constraint checking: board-level property checks.**
  Partially shipped: range-carrying typed ports, the per-net
  interval-containment check, and waivers-as-data are landed
  (DESIGN.md §7). Remaining: **bypass-path continuity under
  single-fault models** and **watchdog default-state assertions** —
  both inspect board-level topology (the bypass switch, the
  supervisor) that only the node-board capture provides. Also
  **pin/part-level ranges**: a regulator's output range, an MCU pin's
  input range — declarations fed by the T7c parts DB, extending ranges
  beyond scalar ports (port arrays, bundles). Promoted to Next: the
  node-board capture it inspects has landed.
  **Blocked by:** — · **Unblocks:** —
- **T27 — Node programming jig.** The bench deliverable of the §6
  programming flow: a pogo jig targeting the node board's
  TP1/TP2/TP3 (SWIO/3V3/GND) strip, a WCH-LinkE driving — **the probe
  powers the board**, jig 3V3 never from the ring (brick recovery is a
  power cycle through reset, quirks). Flashes the single node image,
  writes the option bytes — **USER.RST_MODE=11b on every node** (PD7
  ships as NRST; `minichlink -D` rewrites the option-byte region, so
  it lands before the personality write) plus the personality **Data0**
  type byte where a board carries one — and reads the
  factory UNIID at flash time and logs it against the handwritten
  unit serial (§7 checklist). Bring-up measurements on first
  silicon, via the jig: the real EXTEN_CTR reset value (quirks.md
  §OPA — RM v1.9 contradicts itself) and the OPO→TIM2_CH1 capture
  band placement at the §6 opo/PD4 tap (the §2 measured block's
  low-band shortfall makes it a contract input). Bela lesson
  (docs/bela-lessons.md §5): the test rig is a first-class
  deliverable with its own schedule risk — budget for it. Promoted to
  Next: the jig targets the landed node board.
  **Blocked by:** — · **Unblocks:** —
- **T63a — Preserve port limits through annotation.** *Shape: implementation.*
  `Circuit.renamed()` copies port membership but drops `source` and `sink`
  in `_add_net`. Preserve both ranges. Check that the same incompatible
  connection fails validation before and after renaming and a compatible
  connection passes both times.
  **Blocked by:** — · **Unblocks:** —
- **T63b — Route nested instrumentation through parent ports.**
  *Shape: implementation.* For a tile at `GRP/T0`, `apply_transforms`
  binds escaped controls and taps directly to top-level nets. Reproduce
  the `flatten()` lookup failure. Bind through each enclosing circuit
  and verify that the returned board handles connect to the intended
  pins after flattening. Include siblings and the existing depth-one case.
  **Blocked by:** — · **Unblocks:** —
- **T64 — Gate executable DSL laws in CI.** *Shape: verification.*
  Follow i2cjak/Backplane's `LAWS.bend` and `PROOF.bend` pattern. Give
  reset-state equivalence, validation rules and flattening and annotation
  identities stable names in one executable suite. Reuse pytest against
  the real DSL. Run the suite as a dedicated CI gate and prove it fails
  when a law loses its test or a guard is disabled. Document the rule
  that agents may add laws but may never weaken or delete them.
  **Blocked by:** — · **Unblocks:** —
- **T13 — Intermittent-fault strategy.** *Shape: decision.* Protocol
  re-route vs hardware auto-bypass vs both (DESIGN.md §3, §9).
  **Postponed:** the decision is unratifiable before the
  substrate it polices exists — no frame format, no firmware
  prototype, no node schematic. PR #6's analysis
  (`docs/intermittent-fault-strategy.md`, on the retained
  branch `t13-intermittent-fault-strategy`; PR closed unmerged) is
  the starting point on pickup: it recommends a layered split —
  protocol re-route with anti-flap hysteresis for segment faults, the
  §4 charge-pump bypass for MCU death, deliberate self-bypass as the
  escalation rung, no new hardware. Open questions recorded in PR
  #6's closing discussion, to be answered before ratification:
  hysteresis observability under one-direction RX source select,
  flap-latch semantics on subsequent faults, flap contagion between
  adjacent nodes, escalation-command delivery over the flapping
  fabric, and ring-level convergence as a proof obligation. Direction
  to design for, landed with the ENUM slice: **protocol-level
  keepalive** — a healthy line
  is never silent longer than ~1 s — so silence is an unambiguous
  fault signal and flip policy keys on edge presence, not decode
  quality. T5's detection hooks: supervisor frame-echo comparison,
  illegal-cell detection, and the pull-down-parked idle-low segment
  (§2 measured block). Promoted to Next: the personality firmware it
  waited on has landed. **Blocked by:** — · **Unblocks:** —

## Backlog

- **T72 — Run two independent links through one G8R6.** Use the
  qualified interface between independently clocked endpoints and
  a middle node. Reuse supervisor tooling for capture. Stream different
  sequences on all four DMA channels simultaneously and check every
  byte. Measure queue high water, relay delay, payload headroom and
  current. Retain a digital PWM comparison path.
  **Blocked by:** T69, T70 · **Unblocks:** T73, T74
- **T73 — Measure link training and latch skew.** Train PA3 in
  parallel on each span, verify the [timing assumptions](docs/two-ports.md#timing-screen)
  at 48 and 36 ticks per bit and sweep drift, supply, 3 m wiring and
  neighbour activity. Remove training as a control. Measure errors,
  worst forwarding delay, settle time and retraining interval. Feed
  measured bounds into the eight-node model. Compare PWM if margins fail.
  **Blocked by:** T72 · **Unblocks:** T75
- **T74 — Bound a failed neighbour's impact.** Inject a silent or
  stuck transmitter, continuous garbage and valid-looking oversized
  trains while servicing the opposite port. Verify quarantine, clamp
  limits, watchdog recovery and bounded CPU use. Compare with a
  V003 scanning relay and the independent bypass where available.
  **Blocked by:** T72 · **Unblocks:** T75
- **T75 — Select node architecture and replan CI.** *Shape: decision.*
  Decide bypass removal, always-active ports and coding separately.
  Compare assembled area, cost, surviving service and reset behaviour.
  Specify normal and degraded deadlines, permitted sample skew and
  power-fault coverage. Record the choice in DESIGN.md. If changing MCU,
  replace superseded V003 cards here with slices for startup, drivers,
  node capture, physical verification, dual-wire debug fan-out,
  supervisor harness, layout and fault acceptance. Retain reusable
  [verification work](docs/two-ports.md#what-carries-over).
  **Blocked by:** T71, T73, T74 · **Unblocks:** platform-specific rollout
- **T7bd — DSL connection sugar.** Split out of T7b; added only as the
  flat style proves tedious: `chain()` over
  `Input`/`Output`/`InOut`-tagged ports (the ring *is* a chain; `InOut`
  is the tapped RX-in-bypass semantics, §4) — requires port direction
  tags on T7ba's ports — named connections naming nets, a
  lexically-scoped `with`-block for implicit power/ground (scope stays
  explicit — the no-implicit-global-circuit rule holds). **Blocked
  by:** — · **Unblocks:** T26
- **T26 — DSL review views: block + detail.** *Shape:
  implementation.* Follow-up of T21
  (docs/prior-art-schematic-gen.md — borrow the layout
  engine, build only the view extraction, never build a
  placement/routing engine). **Block view first**: one box per
  subcircuit instance (`Part.path` carries the metadata), ports / port
  arrays / bundles as box pins, bundles as single thick wires; then
  the **detail view** — one subcircuit's parts and nets, direction
  hints from KiCad `PinType`, `power:`-symbol nets collapsed to named
  stubs, series passives optionally collapsed into labeled wire
  segments. Layout engine: **grandalf** first (EPL-1.0 — depend
  unmodified via uv, never vendored into this MIT tree; its shipped
  routers are straight/spline only, so orthogonal routing is patched
  in), ELK/elkjs the quality fallback with native port / hyperedge /
  orthogonal support. Symbol graphics from KiCad library geometry —
  extend `kicadlib.py` to read drawing primitives (SKiDL's
  `generate_svg()` symbol→netlistsvg-skin conversion is the prior
  art); generic boxes with pin names suffice until then. Output static
  SVG, golden-tested like the netlist emitter's byte-identical
  goldens; not `.kicad_sch` — editable output is SKiDL's trap and buys
  review nothing. T7bd's port direction tags are the block view's
  natural input. **Blocked by:** T7bd · **Unblocks:** —
- **T45 — Select the final CI layout.** *Shape: design review.*
  Run the [pre-routing comparison](docs/ci-layout.md#before-each-routing-pass)
  on the revised capture. Regenerate and rescore the selected four-layer
  candidate after all scan changes. Require final fills, capture parity,
  zero opens, no unwaived DRC, layout or return issues and reviewed
  timing margins.
  Compare via count and copper length between qualifying candidates.
  Archive the inputs, score and layer renders for fabrication review.
  **Blocked by:** T45b, T57, T58, T61 · **Unblocks:** T56, T10c
- **T56 — Close CI regulator thermal and stability margins.**
  *Shape: design review.* Use the approved rail budget and final filled
  board. The routed candidate gives U21 only
  221 mm² of total front thermal-zone fill. The
  [AMS1117 thermal example](datasheets/AMS1117/notes/facts.md#electrical-quick-table)
  uses 2500 mm² for 55 °C/W. Measure tab-connected copper, necks,
  vias and plane spreading. Bound dissipation including quiescent
  current, specify maximum ambient and demonstrate junction margin
  below 125 °C. Resolve the
  [ceramic output stability risk](datasheets/AMS1117/notes/quirks.md)
  with a supported capacitor/regulator combination or a documented
  rework path and load-step acceptance limits before ordering.
  **Blocked by:** T36, T45 · **Unblocks:** T10c
- **T65 — Provide supervisor reset and recovery access.** U28.26
  ties RUN to 3V3. BOOTSEL reaches only the fitted R71.2 pad and SWD
  has no breakout. Isolate RUN from the rail, expose RUN, BOOTSEL
  through R71 and GND, and verify probe clearance. Reject a direct
  RUN supply tie in the netlist test. Specify [independent reset](docs/scan-plane.md#8-bench-verify-additions)
  with tiles powered and forced USB recovery with a valid flash image.
  **Blocked by:** — · **Unblocks:** T10c
- **T66 — Protect the cut boundary tile from stimulus.** Check
  [tap paths](docs/instrumented-ci.md#5-boundary-node--taps-and-watchdog-defeat)
  through cut, decay and restart. Replace the 7 mA and 12 mA
  assumptions in the crossing declarations with verified limits.
  Bound per-pin and aggregate injection with live ring and defeat.
  Isolate drives or enforce sequencing. Test conflicting commands
  with the protection disabled and restored.
  **Blocked by:** — · **Unblocks:** T10c
- **T67 — Verify SWIO power isolation and turnaround.** Sweep all
  [tree paths](docs/scan-plane.md#5-the-swio-flash-mux-a-3157-binary-tree)
  with selected and deselected cuts, all tiles off and address changes.
  Bound PD1 injection and rail decay. Check pulse widths at both ends
  using routed loads and fitted switch limits. Test a stuck high
  driver and added capacitance. Resolve isolation and pull-ups before fab.
  **Blocked by:** — · **Unblocks:** T10c
- **T68 — Check all 16 observe inputs.** *Shape: verification.*
  Compare [watchdog and rail transitions](docs/scan-plane.md#7-electrical-notes)
  against the fitted Nexperia 74HC165D limits. Include both Schmitt
  stuffing options and rails held near threshold by backfeed. Exercise
  a stalled ramp, condition inputs as needed and define valid capture
  times and scope limits.
  **Blocked by:** — · **Unblocks:** T10c
- **T10c — CI board layout release + fab.** Split from T10. *Shape:
  chore — the fab step needs a human.* Review the optimized 4-layer
  candidate and finish silkscreen self-documentation (DESIGN.md §6:
  connector pinout voltages, test-point labels — layout-checkable per
  §7). Bench-verify at the cheapest rework stage (post-SMT,
  pre-through-hole — docs/bela-lessons.md §5): the §6 CI flash fan-out
  (deselected-port noise margin with the per-node 10 kΩ pull-ups
  fitted, SDI false-trigger recovery — a false-triggered node drives
  its own stub and must resync clean on reselect) plus the
  docs/instrumented-ci.md §10 and docs/scan-plane.md §8 lists, before
  the control plane is committed. Fabs **first**, ahead of the
  standalone node board. On the fully populated CI board, verify
  scan and ADC reset levels, input current, rail droop, regulator
  temperature and load-step stability against the release limits.
  **Blocked by:** T36, T45, T55, T56, T59, T60, T65, T66, T67, T68 ·
  **Unblocks:** T12, T15, T41, T22b after bench validation
- **T22b — Node board fab.** *Shape: chore — needs a human.* Split
  from T22: everything past the settled design. BAT54S verified
  2026-10-04: KEXIN C369929, Extended tier, 1,181 in stock at
  $0.0158 @1 — the parts DB now binds it (`design/parts_db.py`); the
  never-queried TWGMC C727126 listing is dropped. Remaining: re-check
  C22385222 header stock before ordering (buy-ahead deferred); the
  node board's silkscreen nudges and JLCPCB's NPTH-to-copper
  capability check at quote time (fab-prep leftovers inherited from
  the node-board design — the board's DRC violations, over a hundred
  including the status-LED holes inside the connector courtyards,
  stay deliberately unfixed until then), then fab via JLCPCB (§6):
  assemble 2, the minimum; blanks hand-solderable.
  Hold fabrication until bench tests on the CI board's eight tiles
  validate the node design. **Blocked by:** T10c and node validation
  on the CI board · **Unblocks:** —
- **T12 — `test-hw` harness.** Local, scriptable test runs against the
  bench board: flash all nodes, inject faults, assert ring behavior.
  CI-platform integration is a later card. **Blocked by:** T10c,
  T32 ·
  **Unblocks:** —
- **T15 — Verify the [3 m segment target](DESIGN.md#3-ring-topology-and-bypass).**
  *Shape: research.* Test 3365/10 from short jumpers through 3 m. Check
  bit errors, capture margin, comparator offset and overshoot on the
  boundary node. Use a separate two-span fixture for one bypassed node
  with up to 3 m on each side. The CI board has one cable insertion point.
  Compare with the [reach model](docs/cable-reach.md#1-cable-and-model)
  including the intermediate RX and TX resistors. Measure far-end 3V3
  under load with the power loop open at one end. Record supported
  current and length limits and resolve the design question.
  **Blocked by:** T10c · **Unblocks:** —
- **T39 — Partial-connector phantom power: sim + fault-model
  decision.** *Shape: research.* The deliberate per-node power cut
  already covers VCC-lost-with-IO-live (bounded back-feed,
  [instrumented-ci.md §3](docs/instrumented-ci.md#3-per-node-power-cut--and-the-tile-rail-split);
  the §10 bench-verify list measures it directly), and
  [cable-reach §5](docs/cable-reach.md#5-power-loop-drop--the-21-check)
  covers a full power-loop break. Not covered: **partial contact
  loss** — a node's GND (or 3V3) pin open while its A/B IO pins stay
  connected, phantom-powering the node through its ESD clamps onto a
  floating rail. The connector pinout's interleaved redundant GNDs
  (DESIGN.md §3) mitigate but don't eliminate it (multi-pin fretting,
  cable-side strand break). Work: an ngspice bench in the phy-segment
  capture modeling the floating-GND node
  (`circuits/lib/ch32v003.spi` already models the clamp diodes),
  asserting decode margin on the bypass route — the sim precursor of
  the §10 back-feed bench item — then the fault-model decision: a
  GND-cut position in the §6 fault complement, or a recorded DESIGN.md
  note on why the redundant-GND pinout suffices.
  **Blocked by:** — · **Unblocks:** —
- **T41 — Tile power reconciliation (bench half).** *Shape: research.*
  On the fabbed CI board: supervisor burst-capture firmware for the
  measurement tile ([instrumented-ci.md §12](docs/instrumented-ci.md#12-tile-power-measurement-chain);
  extends T32's scope — PIO SPI + DMA into SRAM,
  USB upload after the burst), then the signature catalog: boot,
  SWIO flash programming, idle-listen vs relaying, per-frame activity
  at 800 kbit/s, the F8-turn-on inrush ([instrumented-ci.md §10](docs/instrumented-ci.md#10-bench-verify-list-feeds-the-test-bench-harness)),
  and the cut-state clamp back-feed. Measure each input resistor drop
  directly. The supply shunt misses clamp current consumed on the
  isolated tile. Check for amplifier clipping on inrush and confirm
  ADC settling at the actual acquisition interval. Compare injection to
  [§3's ≈5.7 mA bound](docs/instrumented-ci.md#3-per-node-power-cut--and-the-tile-rail-split).
  Reconcile against the rail budget (`design/ci_power.py`; T36's
  machine-checked successor) and record the measured numbers where
  the budget can cite them. **Blocked by:** T10c, T32 ·
  **Unblocks:** —
