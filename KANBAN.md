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
    T83[T83 Fitted AC parts] --> T69[T69 AC eye and pad limits]
    T83 --> T39
    T83 --> T77
    T69 --> T80[T80 X035 CI tiles]
    T39 --> T80
    T85[T85 Balanced framing] --> T72
    T80 --> T86[T86 New placement and copper]
    T86 --> T57
    T86 --> T45
    T39[T39 Partial connector faults] --> T79
    T77[T77 X035 node capture] --> T80
    T87[T87 Individual tile reset] --> T78[T78 Onboard programming]
    T78 --> T80
    T80 --> T10c
    T59[T59 CI fabrication checks] --> T10c
    T60[T60 CI power transients] --> T10c
    T57[T57 Routed scan timing] --> T45[T45 Final CI layout]
    T58[T58 Scan signal integrity] --> T45
    T61[T61 Physical bypasses and oscillator] --> T45
    T45 --> T10c[T10c CI layout release + fab]
    T36[T36 CI rail current and dropout] --> T10c
    T55[T55 CI reset margins] --> T10c
    T45 --> T56[T56 regulator thermal closure]
    T36 --> T56
    T56 --> T10c
    T66[T66 Boundary drive isolation] --> T10c
    T78 --> T10c
    T68[T68 Observe input transitions] --> T10c
    T10c --> T81[T81 Isolated tile bring-up]
    T70[T70 Boot and debug tools] --> T81
    T12[T12 test-hw harness] --> T81
    T81 --> T72[T72 Two links on CI tiles]
    T76[T76 USART and DMA drivers] --> T72
    T72 --> T73[T73 Clock training and cable]
    T72 --> T74[T74 Failure containment]
    T73 --> T79[T79 Link and fault contract]
    T74 --> T79
    T13[T13 Intermittent faults] --> T79
    T72 --> T82[T82 Eight-tile fault tests]
    T72 --> T15[T15 X035 cable reach]
    T79 --> T22b[T22b Product node fab]
    T82 --> T22b
    T15 --> T22b
    T41 --> T22b
    T32[T32 supervisor firmware] --> T12
    T72 --> T41[T41 Tile power measurements]
    T32 --> T41
```

______________________________________________________________________

## Next

The eight-tile CI board is the first custom [X035](DESIGN.md#5-mcu-platform)
build. A stock board and probe can help check tooling or trace debug
traffic early. Neither gates fabrication. Bring up one isolated CI tile,
then two links, then all eight tiles before ordering product-form nodes.
Reuse V003 simulations and captures as controls. Do not order either
V003 board.

- **T83 — Bind and characterize the AC interface parts.** *Shape: hardware.*
  Use the [fitted orders](design/x035_ac_parts.py). Verify loaded U2 slew
  and D5/D6 junction charge against the [GW replay](docs/x035-ac-ibis.md).
  Obtain Nexperia guidance on repetitive switching peaks for both outputs.
  Confirm land patterns, pulse ratings, D10 inrush, RN1
  element order, U1/U2 thresholds, powered-off paths, steering polarity,
  TVS capacitance and residual voltage. Extract vendor limits and model
  uncertainty. Compare the two package reductions separately.
  **Blocked by:** — · **Unblocks:** T69, T39, T77
- **T85 — Implement balanced UART framing and reacquisition.** Freeze
  the [6b/8b mapping](docs/x035-ac.md#acquire-from-silence), padding,
  filler and marker with host vectors. Test all starting phases, break
  recovery, stale DMA bytes and corrupted symbols. Reproduce missed
  sync without the mark. Allow for a [missed first high](docs/x035-ac-screen.md#recovery-and-timing).
  Bound the 64-bit capture error, mark droop, UART rearming and drift.
  Recompute both branch deadlines with streamed CRC and slot updates.
  **Blocked by:** — · **Unblocks:** T72
- **T70 — Prepare G8R6 boot and recovery tools.** Check the link map
  and RAM bounds. Script two-wire flash, identity read, watchdog restart
  and bad-image recovery. Provide cold and warm reset traces with RAM
  markers and reset flags. Exercise the decoder on known inputs and
  reject incomplete reads. For optional stock-board captures, check
  the [pin allocation](design/x035_pins.py) against the board wiring first.
  **Blocked by:** — · **Unblocks:** T81
- **T76 — Exercise two X035 USARTs with DMA.** Drive two separate
  receive streams and two transmit queues. Test one-shot and repeated
  transfers, partial trains, simultaneous completion and overrun in
  the register model. Check DMA ownership during timer handover and
  ensure recovery on one port keeps the other serving complete frames.
  **Blocked by:** — · **Unblocks:** T72
- **T87 — Qualify individual tile resets.** Start from the
  [local NFET comparison](docs/ci-reset-bank.md#local-nfet-comparison).
  Check A0 settling and close the 39 remote transfers. Compare the
  [T1 pin exchange](docs/fdv-gates.md#t1-reassignment) before rerouting.
  Start with the [2SK3018 and 10 kΩ candidate](docs/x035-usb.md#reset-and-button-sinks).
  Test [unterminated AO3400A and 2SK3018](docs/fdv-gates.md#unterminated-alternatives)
  on U28 with all four sinks switching. Bound high-impedance release
  and quiet-output glitches before choosing one part for both roles.
  Bench the [FDV301N screen](docs/fdv-gates.md) against the 2N7002
  for reset and button sinks. Try 27 and 33 Ω at the 595. Verify
  gate undershoot, loaded high, false turn-on and OE release.
  If U129 wins on placement cost, close its 92 remote transfers,
  SSOP toe coverage and input drive margins.
  Measure PC3 bias, release, pulse width and noise under traffic.
  Compare local filtering with the single-placement option. Test OE
  high, zero frame, stale latch, RUN, USB boot and tile power transitions.
  Reject backfeed and spurious neighbour resets. Drive all 256 masks
  from supervisor firmware using the generated map and preserve every
  other control. Check reset recovery with debug disconnected before
  relying on it for a broken image.
  **Blocked by:** — · **Unblocks:** T78
- **T78 — Qualify autonomous two-wire programming.** Use the
  [onboard RP2040 paths](docs/ci-program.md) for all eight G8R6s.
  Prove RVSWD transactions, UID selection, erase, write, verify and
  bad-image recovery over USB. Reject out-of-range addresses and
  stale requests. Enforce [mutual exclusion](docs/ci-program.md#attach-sequence)
  across USB, scan, debug and fault injection. Test cancellation in
  every phase, queued COMMIT, DMA still driving, timeout, disconnect
  and RUN reset. Bound normal rail droop and discharge before a cut.
  Check GPIO pulls, U128 input thresholds and delay, R333/R1
  levels, target clock bleeds, data turnaround and break before COMMIT.
  Test backfeed and wrong-target writes across commanded transitions.
  Recover interrupted user flash on the same UID after safe detach.
  Check the external fallback with all three links removed.
  **Blocked by:** T87 · **Unblocks:** T80, T10c
- **T32 — Prepare RP2040 supervisor firmware.** Build a
  [safe USB smoke image](docs/ci-bringup.md#supervisor-recovery).
  Verify the continuous scan echo with OE released before the first
  commit. Use the generated scan and programmer headers.
  Default to disarmed with both data and clock floating. Provide
  USB commands, two link endpoints, timestamped capture and fault
  injection. Test the scan zero load, pre-edge SDI sampling, settling
  and earliest valid response in frame N+2. Use the X035 debug pair for
  programming. Keep one-wire SWIO only in the V003 comparison.
  **Blocked by:** — · **Unblocks:** T12, T41

### Shared CI and DSL work

Use the existing board to exercise the review tools. Treat reference
designators and component counts below as V003 regression inputs.
Reapply every release check to the X035 capture before selecting a layout.

- **T58 — Decide scan termination before release.** *Shape: simulation.*
  Replace the [edge sweep](docs/scan-plane.md#routed-edge-screen)
  assumptions with fab stackup, driver, package, clamps, loads and
  return paths. Apply the independent sweeps to fitted parts. Include
  open-drain enable and serial damping. Resolve threshold recrossings
  and settling at every receiver. Reserve damping footprints and probe access
  at SRCLK and COMMIT and repeat timing and return checks after rerouting.
  **Blocked by:** — · **Unblocks:** T45
- **T61 — Close scan and flash bypasses and oscillator clearance.**
  *Shape: implementation.* Run the [physical pin review](docs/ci-layout.md#physical-bypass-pins).
  Route each 595 bypass to pin 16. Pin 10 ties clear high and cannot
  substitute for VCC. Verify both 165 loops too. Assign a capacitor
  to U29.8 and check its return to U29.4. Resolve any shared path
  with measured evidence. Require a clean pin review before choosing
  the final layout. Resolve the [oscillator screen](docs/ci-layout.md#oscillator-proximity)
  findings, including the T3/POT_PWM via at (36.1034, 47.546) mm.
  Test with a removed bypass. Include both debug wires and reference changes
  in the routed review.
  **Blocked by:** — · **Unblocks:** T45
- **T55 — Close CI reset transients and driven-low levels.** *Shape: verification.*
  Start with the [release margins](docs/ci-reset.md#release-corners).
  Bound the load on `oe_n` from the selected stackup and routed trace,
  verify HC thresholds and transition time at the approved rail limits
  and close both [driven-low gaps](docs/ci-reset.md#driven-low-screen).
  Resolve ADC CS low with a supported VOL bound or change the interface.
  Include pull tolerance over temperature and total bank sink current.
  Include U128 on OE. Check rail ramps and supervisor-only resets with old scan outputs
  active. Specify scope limits for the first build.
  **Blocked by:** — · **Unblocks:** T10c
- **T59 — Close CI fabrication and assembly checks.** *Shape: review.*
  Verify SW9 actuator and TP96/97 pogo clearance. Reprice the
  programmer population. Verify the [final PCB markings](docs/ci-layout.md#final-pcb-markings).
  Review plotted mask, paste, silk and copper against the intended
  stackup, finish and assembly tier. Check plotted field clipping
  and pad clearance, connector pin 1, polarity, probe access,
  J2 shell slots, edge clearance and plug fit. Confirm the eight plated
  1.80 × 2.10 mm potentiometer slots with the fab or revise them against
  the tabs and annular rings. Check mounting and fixture clearance,
  board support, panel rails and fiducial needs. Regenerate Gerbers,
  drills, BOM and CPL from the same reviewed board. Match rotations,
  DNP and hand-fit exclusions in the assembly preview. Complete the
  [split-pad review](docs/ci-quote.md#r234-assembly) on T6/FI1/RSH.
  Check stencil area ratio (aperture area divided by the product of
  perimeter and foil thickness) for SUP/U1 and T6/FI1/RSH against the chosen assembly process.
  **Blocked by:** — · **Unblocks:** T10c
- **T60 — Simulate tile power switching and recovery.** *Shape: simulation.*
  Start with the [eight-tile comparison](docs/x035-switch.md#eight-tile-power-comparison).
  Use the [routed TPS22919 board and active-high map](docs/scan-dvi.md#default-off-layout).
  Repeat reset-state and isolation proofs before release.
  Check QOD ground currents and keep TPS22917 as the slower fallback.
  Resolve all-on startup before USB enumeration and during RUN reset.
  Check simultaneous restart on OE release during a cut. Decide
  hardware default-off, pull polarity, zero word and controlled discharge
  together. Define a supervisor-only assembly option.
  Check discharge and backfeed before relying on a power cut.
  Extend the [plug and restart screen](docs/ci-supply.md#x035-plug-and-cut-cycle).
  Sweep cable and source impedance, existing rail load, effective
  capacitance, ESR and gate slew for single and simultaneous tile
  restart. Record peak USB current, 3V3 minimum, regulator recovery
  and reset risk. Include live IO during cut, capacitor discharge and
  brownout cycling. Check the limits from T36 before release. Compare
  gate damping and staggered restart. Decide whether to reserve pads
  before ordering and define scope triggers for bench verification.
  **Blocked by:** — · **Unblocks:** T10c
- **T36 — DSL rail-current budget check.** *Shape: implementation.*
  Validate [supervisor-only USB recovery](docs/x035-usb.md) and compare
  a controlled inlet with direct VBUS before freezing the power entry.
  Supply the [discrete DC screen](docs/ci-supply.md#x035-dc-budget) with
  evidence-backed current intervals for each 3V3 port and state.
  Include U128, the selected clock bleed and programmer activity.
  Track the switched loads under each tile, startup and fault draws.
  Establish the supported source and host limits before and after
  enumeration, bound cable and PCB drop, and prove regulator headroom
  over the supported load range. Resolve any shortfall in the capture
  and document the required supply.
  **Blocked by:** — · **Unblocks:** T56, T10c
- **T8b — Check bypass continuity and watchdog defaults.** *Shape: verification.*
  Check the node capture for bypass-path continuity under single faults
  and assert the watchdog default state. Break a bypass connection and
  invert the default in separate negative controls.
  **Blocked by:** — · **Unblocks:** —
- **T8c — Declare pin and part limits.** *Shape: implementation.*
  Feed the regulator output and MCU input ranges from the parts DB
  into interval containment. Check incompatible and compatible loads.
  **Blocked by:** — · **Unblocks:** —
- **T27b — Check probe registration for the X035 jig.** Obtain the
  actual probe drawing and X035 contact layout. Use the
  [drawing comparison](docs/x035-jig.md#drawing-comparison) for pitch and
  clearance for both debug signals, ground and target reference. Check
  the key, orientation, tolerance stack and mechanical access before
  ordering the jig.
  **Blocked by:** — · **Unblocks:** —
- **T13 — Intermittent-fault strategy.** *Shape: decision.* Protocol
  rerouting and automatic bypass both need a rule for brief outages.
  Compare bypass and rerouting against the
  [two-receiver model](docs/two-ports.md#intermittent-contacts). Choose
  recovery thresholds from measured probe times and flap traces.
  Include time to drain and restage and the cost of withholding service
  from a reachable node. Feed the bounds into the link contract.
  **Blocked by:** — · **Unblocks:** T79

## Backlog

- **T69 — Bound the AC receiver eye and terminal stress.** *Shape: simulation.*
  Extend the [dual loopbacks](docs/x035-ac-screen.md#two-active-channels).
  Keep 2–10 cm as routine cases and 3 m as the reach corner.
  Sweep drivers, bias, leakage, temperature, clamp load, symbol history
  and silence. Check both gates and pads, all threshold crossings and
  per-pulse delay spread with executable limits. Reject a missing
  ground clamp and an unbalanced stream. Qualify passive substitutes
  before live silicon.
  **Blocked by:** T83 · **Unblocks:** T80
- **T39 — Bound floating rails and partial connector faults.** Start
  powered and cut either end under traffic. Include local TX clamps,
  nonzero leakage, both feeds, the probe, shared guard and bias charge.
  Sweep [contact order](docs/x035-contacts.md), bounce and reattachment.
  Measure injection and discharge through restart. Short the blocking
  diode as a control. Keep unsafe sequences out of live fault tests.
  **Blocked by:** T83 · **Unblocks:** T80, T79
- **T77 — Integrate the AC block with the G8R6 node.** Bind both UARTs
  and payload, check pin headers, reset pulls, BOOT, bypasses, indicators
  and probe isolation. Check the actual connector-to-pad paths in the
  flattened netlist. Reject a swapped direction or DC bypass of the capacitor.
  **Blocked by:** T83 · **Unblocks:** T80
- **T86 — Re-place and reroute the revised CI board.** *Shape: layout.*
  Start with the [reset bank trial](docs/ci-reset-bank.md). Preserve
  return coverage and verify oscillator startup under traffic.
  Repeat the [pre-routing comparison](docs/ci-layout.md#before-each-routing-pass)
  including scan order and legal pin swaps.
  Check the [final PCB markings](docs/ci-layout.md#final-pcb-markings).
  Place the TVSs at the contacts and keep clamp returns short. Regenerate
  the route and replay from the revised DSL. Check connectivity, DRC,
  probe access, return paths and coupling. Publish comparable scores
  and the board hash for timing and review.
  **Blocked by:** T80 · **Unblocks:** T57, T45
- **T57 — Check scan timing on routed copper.** *Shape: verification.*
  Measure [all eight scan pad settings](docs/scan-drive.md) and obtain
  3.3 V HC595 models and minimum register delays.
  Apply fitted Nexperia limits and RP2040 timing to the
  [routed budgets](docs/scan-plane.md#routed-edge-screen). Bound skew,
  setup, hold, minimum pulse width and control-to-sense delay at each
  74HC165. Cover the preloaded SDI bit and firmware sample phase. Require
  positive margins at 1 and 4 MHz and a failing injected-skew case.
  Record operating limits for the [supervisor interface](docs/scan-plane.md#6-rp2040-interface).
  **Blocked by:** T86 · **Unblocks:** T45
- **T81 — Bring up one isolated CI tile at a time.** Follow the
  [bench sequence](docs/ci-bringup.md#before-power). Confirm the actual
  population and SEG7 isolation before calling a tile isolated.
  Check cold USB boot and RUN reset via both SW9 and TP96/97 with
  blank and valid flash in both plug orientations. Verify rails, SWD
  fallback and safe scan defaults. Measure both selector paths against
  the [onboard sequence](docs/ci-program.md#attach-sequence) through
  reset, address changes and commanded power cuts. Verify isolation before driving a
  neighbour. Pulse each reset and confirm the seven peers keep running.
  Flash and recover a bad image on each tile, check cold
  and warm RAM markers, reset flags and watchdog restart. Compare all
  three UID words across starts and tiles and log each UID by serial.
  **Blocked by:** T10c, T70, T12 · **Unblocks:** T72
- **T72 — Run two independent links through one CI tile.** Verify
  local loopback and DMA handover before connecting independently
  clocked neighbours. Stream different sequences on all four DMA
  channels simultaneously. Compare one-shot and repeated transfers.
  Time recovery from partial trains, simultaneous completion and overrun
  while checking every byte on the healthy port. Measure queue high
  water, relay delay, payload headroom and current. Retain a digital
  PWM comparison path.
  **Blocked by:** T81, T76, T85 · **Unblocks:** T73, T74, T82, T15, T41
- **T73 — Measure link training and latch skew.** Train PA3 in
  parallel on each span, verify the [timing assumptions](docs/two-ports.md#timing-screen)
  at 48 and 36 ticks per bit and sweep drift, supply, 3 m wiring and
  neighbour activity. Remove training as a control. Measure errors,
  worst forwarding delay, settle time and retraining interval. Feed
  measured bounds into the eight-node model. Compare PWM if margins fail.
  **Blocked by:** T72 · **Unblocks:** T79
- **T74 — Bound a failed neighbour's impact.** Inject a silent or
  stuck transmitter, continuous garbage and valid-looking oversized
  trains while servicing the opposite port. Verify quarantine, clamp
  limits, watchdog recovery and bounded CPU use. Compare with a
  V003 scanning relay and the independent bypass where available.
  **Blocked by:** T72 · **Unblocks:** T79
- **T79 — Freeze link and fault requirements.** *Shape: decision.*
  Confirm or revise balanced coding and bypass policy from the two-link
  evidence. Specify normal and degraded deadlines, latch skew, retry
  semantics and intermittent fault hysteresis. Require convergence
  across reconnects, a failed neighbour and every single cable cut.
  Sweep mid-frame cuts, resets and independent clocks. Check every
  forwarded bit under DMA bursts, including consecutive full frames
  at the shortest legal gap. Reject partial writes and stale replies.
  Compare recurring cost and board area, including protection.
  **Blocked by:** T73, T74, T39, T13 · **Unblocks:** T22b
- **T80 — Integrate eight AC-coupled tiles and both supervisor ports.**
  Qualify the [full AC study](docs/x035-ac-board.md#board-boundary) for
  each role. Define rework links or selective population to open both
  direct T6–T7 SEG7 lanes. Check the default-pass breaks without a
  working supervisor. Settle traffic bypass, measure the
  [probe load](docs/x035-ac-screen.md#fixture-probes), price the 0603 BOM
  and recheck the shared supply under dual-port traffic. Preserve test access
  for the candidate link and bypass paths. Update scan controls,
  two-wire programming, power domains, observation points and the
  measurement shunt. Verify reset equivalence, trace every control and
  reject a V003 pin map. Regenerate fixtures and repeat the electrical
  and physical reviews against the same board hash.
  **Blocked by:** T69, T39, T77, T78 · **Unblocks:** T86, T10c
- **T7bd — DSL connection sugar.** Use only as the
  flat style proves tedious: `chain()` over
  `Input`/`Output`/`InOut`-tagged ports (the ring *is* a chain; `InOut`
  is the tapped RX-in-bypass semantics, §4) — requires port direction
  tags on scalar ports — named connections naming nets, a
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
  **Blocked by:** T57, T58, T61, T86 · **Unblocks:** T56, T10c
- **T56 — Close CI regulator thermal and stability margins.**
  *Shape: design review.* Use the approved rail budget and final filled
  board. Review [U30 and the selected TLV1117LV](docs/ci-supply.md#x035-dc-budget)
  including loaded ground current, input headroom, effective capacitance,
  tab-connected copper, necks, vias and plane spreading. Specify ambient,
  demonstrate margin below 125 °C and define load-step acceptance
  limits before ordering. Keep the AMS1117 analysis on the V003 control.
  **Blocked by:** T36, T45 · **Unblocks:** T10c
- **T66 — Protect the cut boundary tile from stimulus.** Check
  [tap paths](docs/instrumented-ci.md#5-boundary-node--taps-and-watchdog-defeat)
  through cut, decay and restart. Replace the 7 mA and 12 mA
  assumptions in the crossing declarations with verified limits.
  Bound per-pin and aggregate injection with live ring and defeat.
  Isolate drives or enforce the [command sequence](design/ci_boundary.py)
  in firmware. Test conflicting commands with protection disabled and restored.
  **Blocked by:** — · **Unblocks:** T10c
- **T68 — Check all 16 observe inputs.** *Shape: verification.*
  Compare [watchdog and rail transitions](docs/scan-plane.md#observe-input-screen)
  against the fitted Nexperia 74HC165D limits. Include both Schmitt
  stuffing options and rails held near threshold by backfeed. Measure
  the stalled ramp, condition inputs as needed and define valid capture
  times and scope limits.
  **Blocked by:** — · **Unblocks:** T10c
- **T10c — Release the X035 CI board.** *Shape: chore — needs a human.*
  Close the [first-power review](docs/ci-bringup.md#decisions-before-ordering)
  against the board under order. Review both port circuits,
  programming isolation, power switching,
  scan timing, assembly and independent supervisor recovery against
  design limits and simulations. Match Gerbers, drills, BOM, placement
  and physical checks to one board hash. Review the order before fab.
  **Blocked by:** T36, T45, T55, T56, T59, T60, T66, T68, T78, T80 ·
  **Unblocks:** T81
- **T22b — Release the product-form X035 node.** *Shape: chore — needs a human.*
  Verify the layout against the tested tile, debug jig, connector and
  enclosure. Resolve any circuit changes from CI testing before ordering.
  Repeat cable, fault and power checks on assembled units.
  **Blocked by:** T79, T82, T15, T41 · **Unblocks:** —
- **T12 — `test-hw` harness.** Script local runs against the supervisor.
  Check command sequencing, timeouts, traces and safe shutdown with a
  simulated target before enabling tile power.
  **Blocked by:** T32 · **Unblocks:** T81
- **T82 — Exercise all eight CI tiles.** Flash the full board through
  the harness, inject every supported fault and check ring behaviour
  and recovery. CI-platform integration is a later card.
  **Blocked by:** T72 · **Unblocks:** T22b
- **T15 — Verify the 3 m X035 segment target.** *Shape: research.*
  Sweep cable length, skew, far-end rail voltage, overshoot and errors
  with independent endpoints. If the design retains bypass, test two
  adjacent 3 m spans with the intervening node off.
  **Blocked by:** T72 · **Unblocks:** T22b
- **T41 — Reconcile X035 tile power.** *Shape: research.*
  Calibrate the measurement chain. Compare boot, two-wire programming,
  idle, concurrent relay, inrush and cut-state currents with the budget.
  Measure clamp paths separately from the supply shunt.
  **Blocked by:** T72, T32 · **Unblocks:** T22b
