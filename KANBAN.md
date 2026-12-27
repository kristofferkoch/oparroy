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
    T80 --> T57
    T80 --> T45
    T39[T39 Partial connector faults] --> T79
    T77[T77 X035 node capture] --> T80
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
    T87[T87 Two-Pico supervisor rig] --> T12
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
  Check the [fitted parts](docs/x035-ac.md#fitted-component-review) on hardware.
  Confirm land patterns, pulse ratings, [D10 inrush](docs/x035-ac-screen.md#cold-guard-precharge), RN1
  element order, U1/U2 thresholds, powered-off paths, steering polarity,
  TVS capacitance and residual voltage. Extract vendor limits and model
  uncertainty. Compare the two package reductions separately.
  **Blocked by:** — · **Unblocks:** T69, T39, T77
- **T85 — Integrate balanced UART framing and reacquisition.** Bind
  the [block scheduler](firmware/x035/link_scheduler.hpp) to the board's
  capture and mark events. Check stale-DMA flush on break and qualify
  the mark before arming. Allow for a [missed first high](docs/x035-ac-screen.md#recovery-and-timing).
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
- **T76 — Exercise two X035 USARTs with DMA.** Extend the
  [bounded block diagnostic](firmware/x035/README.md#scheduled-ac-link-blocks)
  to independent receive streams and transmit queues. Measure service
  time between blocks and compare with a continuous receive path.
  Check the timer handoff and UART error retention on silicon.
  **Blocked by:** — · **Unblocks:** T72
- **T32 — Prepare RP2040 supervisor firmware.** Build a
  [safe USB smoke image](docs/ci-bringup.md#supervisor-recovery).
  Connect the existing [startup controller](docs/x035-operating.md#supervisor-startup)
  to USB power permission, a timer and the physical scan transport. Verify the
  two-pass echo with storage clear before the first COMMIT and preserve the
  1 µs shift spacing. Use the delay candidate's generated scan and programmer
  headers. Default to disarmed with both data and clock floating. Provide USB
  commands, two link endpoints, timestamped capture and fault injection. Test
  pre-edge SDI sampling, settling and earliest valid response in frame N+2.
  Use the X035 debug pair for programming. Keep one-wire SWIO only in the V003
  comparison.
  **Blocked by:** — · **Unblocks:** T12, T41

### Shared CI and DSL work

Use the existing board to exercise the review tools. Treat reference
designators and component counts below as V003 regression inputs.
Reapply every release check to the X035 capture before selecting a layout.

- **T58 — Review protected scan stress before release.** *Shape: simulation.*
  Start with the [888 routed cases](docs/x035-delay.md#routed-timing-results):
  no sampled threshold recrossings, +8.83 ns worst internal hold margin and
  +527.62 ns worst internal setup margin. Check the sensitivity assumptions
  against the fitted HC594, HCS14 and LVC2G17 parts. Resolve or explicitly
  accept the unguaranteed clear and address driver pulses, modeled at 30.2 mA
  at 3.3 V and 38.6 mA at 3.2 V respectively. Review the omitted
  nonlinear drivers, package parasitics, clamps, coupling and rail bounce.
  Define probe points and scope limits for first-article verification.
  **Blocked by:** — · **Unblocks:** T45
- **T61 — Close delay-board bypasses and oscillator clearance.**
  *Shape: implementation.* Run the [physical pin review](docs/ci-layout.md#physical-bypass-pins)
  on the [protected 1 MHz candidate](docs/x035-delay.md). Verify every HC594
  and 165 loop on any revision. The address pair geometry passes the
  [protected review](docs/ci-layout.md#protected-delay-board). Check
  U138 ripple during simultaneous switching. Resolve the
  [oscillator screen](docs/ci-layout.md#oscillator-proximity) on the same board
  hash and define startup checks under scan, PWM and debug traffic. Test
  startup and a removed bypass on the assembled board.
  **Blocked by:** — · **Unblocks:** T45
- **T55 — Close the remaining CI driven-low gap.** *Shape: verification.*
  The protected HC594 circuit clears stored controls on disable, and the
  [prototype waiver](docs/ci-reset-bank.md#protected-prototype-waiver) covers
  the 27 reviewed reset reference changes. Resolve
  [ADC CS low](docs/ci-reset.md#driven-low-screen) with compatible RP2040 VOL
  and ADC VIL limits at the shared rail, or change the interface. Include pull
  tolerance, total sink current, supply ramps and supervisor-only reset in the
  review. Specify scope limits for the first build; measure actual reset and
  clear behavior during isolated-tile bring-up.
  **Blocked by:** — · **Unblocks:** T10c
- **T59 — Close CI fabrication and assembly checks.** *Shape: review.*
  Use the [five-board handoff](docs/x035-dfm.md#five-board-prototype-handoff).
  Confirm 100 µm foil, U128
  apertures, live inventory including HCS14, SW9 and probe fixture fit.
  Verify stock for the [observe pair](docs/x035-electrical.md#observe-registers)
  before committing the BOM. Reprice all 977 placements. Verify the
  [final PCB markings](docs/ci-layout.md#final-pcb-markings).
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
- **T60 — Close protected tile-power sequencing.** *Shape: simulation.*
  Start with the [eight-tile operating study](docs/x035-operating.md). Its
  staged 5 ms starts keep the heavy modeled rail at 3.263–3.266 V; simultaneous
  starts remain the failing adverse control. Bound the modeled delay-board
  loads and switch slew against fitted parts. Review USB authorization, default-off
  startup, zero COMMIT, storage clear and stale requests. Define rail recovery,
  discharge and backfeed acceptance limits and scope triggers. Measure plug-in,
  restart, brownout and recovery on the assembled board.
  **Blocked by:** — · **Unblocks:** T10c
- **T36 — Close the delay-board rail-current budget.** *Shape: implementation.*
  Start with the [protected operating budget](docs/x035-operating.md#current):
  188.2 mA active and 322.1 mA heavy against the 425 mA low-limit comparison.
  Check address-tree loading and scan activity. Replace planning
  estimates with supported bounds for each 3V3 port and state, including scan,
  programming, link activity, startup and permitted faults. Establish source
  and host limits before and after enumeration, bound cable and PCB drop, and
  prove regulator headroom over the supported load range. Resolve any
  shortfall in the capture and document the required supply.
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
- **T86 — Stand up the Redball CI scheduler and build executor.** *Shape:
  chore — needs a human.* Pull CI platform integration forward from
  [DESIGN.md](DESIGN.md#8-verification-strategy) ahead of board fabrication;
  keep `test-hw` as the local entry point and GitHub Actions `check` plus
  Mergify merge conditions unchanged. Run Redball's Docker Compose
  scheduler from a native arm64 Linux VM (2–4 vCPU, 4 GB RAM, 60 GB disk)
  on `kek-studio`, with `/srv/redball` backed up, VM autostart, Mac Studio
  sleep disabled and restart on power loss, and NTP discipline inside the
  1 s clock-skew gate. Reach it over LAN on `8443` with a cluster CA SAN
  for the VM hostname, `public_base_url` set, `ca.crt` on executors and
  repo polling (`poll_interval`, 30 s default) posting advisory GitHub
  commit statuses via token or App; keep Cloudflare Tunnel optional for
  push webhooks. Fix or work around the arm64 host build of
  `Dockerfile.scheduler` whose `bin` stage labels a host-native executor
  binary as `x86_64-linux`: cross-compile it or serve a native x86_64
  binary plus `.zst` via `served_bin_dir` so `enforce_git_sha`
  self-upgrade never hands `stasjon` arm64 bytes, and verify both served
  ELFs with `file`. Run a native systemd executor on `stasjon`
  (`linux,oparroy-build`, modelled on Redball's `host-runner.md`) running
  `nix develop -c` stages with `private_workspace` and stage-local
  `UV_PROJECT_ENVIRONMENT` so uv never writes a shared `.venv`. Lint
  `redball.toml` (`redball lint`) in CI. **Blocked by:** — · **Unblocks:**
  T88
- **T87 — Build the two-Pico supervisor test rig.** *Shape:
  implementation.* Wire two Raspberry Pi Pico modules at 3.3 V GPIO with
  common GND on a per-port power-switchable USB hub verified with
  `uhubctl` on the USB-controlling node. Pico S runs the board RP2040
  supervisor firmware with the unmodified
  [pin map](firmware/supervisor/pins.hpp) (all 22 assigned GPIOs are on
  Pico headers). Pico G runs PIO/DMA rig firmware over USB CDC on the
  five scan pins (`srclk` GP18, `sdo` GP19, `sdi` GP20, `commit` GP21,
  `oe_n` GP22): a 1 kΩ pull-up on `oe_n` (per `pins.hpp`) and an
  idle-high pull-up on `commit` for the board's OE-off bias, 220–330 Ω series resistors on Pico G-driven
  lines, and paired hub power-cycles to prevent back-powering. Model the
  chain for the [startup bus](docs/x035-operating.md#supervisor-startup):
  sample `sdo` per shift edge, shift out programmable `sdi` with pre-edge
  setup and latch on the `commit` low pulse. Inject stuck, wrong or late
  `sdi`, COMMIT glitches and tri-stated open wires as negative controls,
  and timestamp pins with PIO/DMA at 8 ns ticks to verify the 1 µs shift
  spacing, two-pass echo and storage-clear-before-COMMIT order. Give
  Pico G a fixed USB serial string with udev serial rules (never
  `/dev/ttyACM0`) and flash Pico S through ROM BOOTSEL with `picotool`.
  Optional PIO UART peers on `ring_tx*`/`ring_rx*` emulate digital link
  traffic only. Power switches, analog clear delays, ADC CS levels and
  the AC PHY stay on the CI board. **Blocked by:** — · **Unblocks:** T12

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
- **T57 — Close protected 1 MHz routed timing.** *Shape: verification.*
  Review the [delay candidate's 888 cases](docs/x035-delay.md#routed-timing-results)
  against fitted HC594 and 165 limits and RP2040 controller I/O. Cover the
  1 µs firmware spacing, preloaded SDI bit, sample phase, clock pulse width,
  control-to-sense delay and address settling before programming grant.
  Validate the 5 ns hold assumption and 310 ns launch/setup reserve, or change
  them and rerun the screen. Retain the failing injected-skew control and
  record operating limits for the
  [supervisor interface](docs/scan-plane.md#6-rp2040-interface). Measure loaded
  edges on the assembled board during isolated-tile bring-up.
  **Blocked by:** T80 · **Unblocks:** T45
- **T81 — Bring up one isolated CI tile at a time.** Follow the
  [bench sequence](docs/ci-bringup.md#before-power). Confirm the actual
  population and SEG7 isolation before calling a tile isolated. Check cold USB
  boot and RUN reset via both SW9 and TP96/97 with blank and valid flash in
  both plug orientations. Verify rails, SWD fallback and safe scan defaults.
  Measure loaded scan edges, address settling, regulator stability and
  populated temperatures against the release limits. Exercise every reset mask
  through the generated map, preserve other controls and reject spurious
  neighbour resets through storage clear, RUN, USB boot and tile power
  transitions. Measure both selector paths against the
  [onboard sequence](docs/ci-program.md#attach-sequence), including disarm,
  cancellation, timeout, disconnect and wrong-target rejection. Prove RVSWD
  UID selection, erase, write, verify and bad-image recovery on every tile.
  Check cold and warm RAM markers, reset flags and watchdog restart. Compare
  all three UID words across starts and tiles and log each UID by serial.
  Qualify discharge, backfeed and safe detach before commanded power cuts.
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
- **T80 — Qualify eight AC-coupled tiles and both supervisor ports.**
  Use the [protected 1 MHz capture](docs/x035-delay.md). Qualify the
  [full AC study](docs/x035-ac-board.md#board-boundary) for each role. Check the
  [SEG7 links](docs/x035-delay.md#seg7-isolation) and default-pass breaks
  without a working supervisor. Leave traffic bypass to bench rework.
  Bound the [probe load](docs/x035-ac-screen.md#fixture-probes), price
  the final BOM and recheck the shared supply under dual-port traffic. Preserve
  test access for both link directions. Verify reset
  equivalence, trace every scan, programming, power and observation control,
  and reject a V003 pin map. Repeat electrical and physical reviews against
  the selected board hash.
  **Blocked by:** T69, T39, T77 · **Unblocks:** T57, T45, T10c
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
  Start with the [protected 1 MHz delay candidate](docs/x035-delay.md) and its
  completed placement and routing comparison. Regenerate and rescore it after
  all review changes. Require final fills, capture parity, zero opens, no
  unwaived DRC and reviewed timing margins. Close the cable and contact return
  findings or record a supported disposition; the
  [reset prototype waiver](docs/ci-reset-bank.md#protected-prototype-waiver)
  covers only its listed sites. Compare via count and copper length between
  qualifying candidates. Archive the inputs, score and layer renders for
  fabrication review.
  **Blocked by:** T57, T58, T61, T80 · **Unblocks:** T56, T10c
- **T56 — Close delay-board regulator thermal and stability margins.**
  *Shape: design review.* The [filled-copper study](docs/x035-operating.md#steady-thermal-model)
  estimates 79.1 °C nominal and 90.4 °C reduced-cooling junction temperature for
  the heavy 40 °C case on the delay candidate. The 55 °C limit case
  leaves 4.1 °C with reduced cooling. Repeat it on
  the selected delay PCB with the approved rail budget. Confirm stackup,
  ambient, cooling, effective capacitance and input headroom. Demonstrate
  estimated margin below 125 °C and define load-step acceptance limits before
  ordering. Measure populated temperatures and stability during isolated-tile
  bring-up. Keep the AMS1117 analysis on the V003 control.
  **Blocked by:** T36, T45 · **Unblocks:** T10c
- **T66 — Protect the cut boundary tile from stimulus.** Check
  the [protected cut sequence](docs/x035-electrical.md#attended-cut-procedure)
  on an isolated tile. The earlier supervisor taps are absent. Verify
  guard discharge, PB7 margin and aggregate injection. Enforce the
  [active-high sequence](design/x035_tps.py) in firmware before automated
  cuts. Keep live ring and fault stimulus disabled pending qualification.
  **Blocked by:** — · **Unblocks:** T10c
- **T68 — Check all 16 observe inputs.** *Shape: verification.*
  Verify the [Schmitt inputs](docs/x035-electrical.md#observe-registers)
  with the fitted 10 kΩ arms. Measure injection on unplug and brownout,
  stalled ramps, shared rail rebound and settled capture levels.
  **Blocked by:** — · **Unblocks:** T10c
- **T10c — Release the protected 1 MHz X035 CI board.** *Shape: chore — needs a human.*
  Close the [pre-order review](docs/ci-bringup.md#decisions-before-ordering)
  against the board under order. Review both port circuits, programming
  isolation, power switching, routed scan timing, assembly and independent
  supervisor recovery against design limits and simulations. Match Gerbers,
  drills, BOM, placement and physical checks to one board hash. Review the
  order before fab. First-article electrical measurements and programming
  qualification run during isolated-tile bring-up.
  **Blocked by:** T36, T45, T55, T56, T59, T60, T66, T68, T80 ·
  **Unblocks:** T81
- **T22b — Release the product-form X035 node.** *Shape: chore — needs a human.*
  Verify the layout against the tested tile, debug jig, connector and
  enclosure. Resolve any circuit changes from CI testing before ordering.
  Repeat cable, fault and power checks on assembled units.
  **Blocked by:** T79, T82, T15, T41 · **Unblocks:** —
- **T12 — `test-hw` harness.** Script local runs against the supervisor.
  Check command sequencing, timeouts, traces and safe shutdown against
  the T87 Pico G simulated chain before enabling tile power.
  **Blocked by:** T32, T87 · **Unblocks:** T81, T88
- **T88 — Run the supervisor test rig under Redball.** *Shape:
  implementation.* Add `redball.toml` stages on a single USB-node
  executor tagged `pico-hil` (its one-stage-at-a-time work loop
  serializes rig access): `stasjon` builds and exports `supervisor.uf2`
  from the RP2040 supervisor firmware build plus the pure-Python
  `test-hw` bundle as content-addressed outputs; the USB node flashes
  Pico S via `picotool` and runs `test-hw`, uploading logic-analyzer
  traces and logs as stage artifacts on failure. Support an arm64 USB
  node with host-installed `python3` + `pyserial`, `picotool` and
  `uhubctl` on those bundles rather than `nix develop` (the
  [dev shell](flake.nix) is `x86_64-linux` only). Add a
  `[tags.pico-hil]` janitor block: health checks expected Pico serials
  and the Pico G protocol handshake; repair runs `uhubctl` paired power
  cycles and reflashes a known-good Pico G image. Declare `dry_run` for
  hardware commands, run a nightly soak (`triggers = ["nightly"]`) of
  reset, ROM-recovery and fault loops, and restrict hardware stages to
  trusted refs. Keep the commit status advisory until runtime and flake
  rate justify queue serialization. Proves the Redball HIL loop ahead of
  full-board integration. **Blocked by:** T86, T87, T12 · **Unblocks:** —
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
