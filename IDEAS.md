# IDEAS

Loose ideas to revisit. Append; never lose them. Promote into
`KANBAN.md` (a card in Next/Backlog) or `DESIGN.md` when they become
real work — **move**, don't copy. Reference, don't duplicate.

## Protocol

- WS2812-style self-clocked single-wire signaling, closed into a ring —
  settled: ratio-metric PWM cells at 800 kbit/s, positional slot
  addressing via UNIID enumeration, slotted telemetry.
  See DESIGN.md §2 and docs/phy-analysis.md. Frame format
  detail: the node firmware.
- **Upgrade node firmware over the oparroy bus.** Try an A/B layout
  in the [CH32X035's 62 KiB of user flash](datasheets/CH32X035/notes/flash-option-bytes.md).
  Budget 6 KiB for a write-protected bootloader, 27 KiB each for A
  and B, and 2 KiB for redundant boot records. Check both image sizes
  and how the application runs from either address.
  - Update one node at a time. Reach its neighbours from
    [opposite ends](docs/two-ports.md#one-forwarding-rule) while it
    stops forwarding. Write the inactive slot, read it back and verify
    the whole image before acknowledging it to the supervisor.
  - On activation, record a single trial boot under watchdog control.
    Confirm the new slot only after the application exchanges traffic
    with the supervisor. On reset before confirmation, boot the last
    confirmed image. Keep its record intact through interrupted writes.
  - Listen on both ports at reset so the supervisor can request recovery
    before the application runs. If neither image validates, stay in the
    loader and accept a replacement. Keep [two-wire debug](datasheets/CH32X035/notes/sdi-debug.md)
    for provisioning and last-resort recovery. Test power cuts during
    page writes and boot record changes, plus a trial image that hangs.
- **Powerline signalling on a 2-wire `GND + UNREG` bus (v2 derailing).**
  Carry both 5–18 V `UNREG` power and multi-drop 2FSK (or simpler OOK)
  data over just two conductors, with a choke inductor feeding `UNREG`
  from the supply, an RC damper across the bus, and capacitive coupling
  plus ~8 small R/C passives and a tap inductor per node into the
  CH32V003 comparator and TIM2 capture (TIM1 PWM TX). Reopens
  [DESIGN.md#21-ring-power-rail](DESIGN.md#21-ring-power-rail)'s
  "node power never touches UNREG" rule in exchange for 2-wire cabling
  and losing ring forwarding / bypass and positional addressing.
  Coupling budget, ngspice model results (why the RC damper is
  mandatory), BOM and bench plan:
  [docs/powerline-signalling.md](docs/powerline-signalling.md).

## Fault tolerance

- Capacitance characterization of data lines — a node measures line
  capacitance (e.g. charge-time / step-response via the
  comparator) to estimate cable length to its neighbor and to localize
  faults (open, short, water ingress shifts C). Doubles as a ring
  self-survey: each node reports its segment length. Open questions:
  measurement circuit (drive weakly, time the RC with TIM capture?),
  resolution vs. cable-length granularity, interaction with the bypass
  switches' on-capacitance.
- **Impedance probing as fault detection** — during the frame gap
  (line-low break, §2 vsync — the line is guaranteed idle), a node
  briefly drives its segment high then low (weak pull, or the TX
  pin itself) and watches via the comparator whether the line follows.
  Probe source needs no parts: the CH32V003 pads have both weak pull-up
  and pull-down, 35–55 kΩ (datasheets/CH32V003/notes/facts.md,
  gpio-pinout.md) — weak enough that a live far-end driver always wins,
  so no false triggers. Caveat: ring RX pins sit in floating-input mode
  for the OPA path (RM §7.2.10), so probing flips the pin mode
  momentarily — another reason to probe only inside the frame gap.
  A line that floats or responds sluggishly ⇒ far end open / connector
  dead — distinguishes "neighbor silent because bypassed" from
  "neighbor gone". Same family as the capacitance survey above — the
  probe pulse's edge rate *is* a charge-time measurement, so one
  circuit likely serves both. Open questions: probe strength vs
  false-triggering the neighbor's comparator, who probes whom on the
  dual ring (each direction's segment testable independently — §3),
  whether probing fits between frames without stealing ring bandwidth.

## Hardware

- Comparators for RX: threshold selection, hysteresis, glitch filtering.
- **QDM fast mode for CI flash** (parked, against the §6 flash
  fan-out): the muxed single-PIO-channel scheme lands ≈1.6 s total
  flash, wire-bound at 8 nodes. If that ever hurts, the
  QingKeV2 QDM fast mode (debug manual §2.2, extracted in
  `datasheets/CH32V003/notes/sdi-debug.md`) is the reserve — more wire
  bandwidth per PIO channel, no topology change.
- **Blind-pin connector keying** (raised against the §3 connector
  decision): the 2x5 pinout's five grounds leave one expendable —
  blind pin 10 (the cable-edge conductor, so the
  floating stub couples least) on the header and press a polarizing
  plug (3M 3433-class) into the matching socket hole, PC-floppy
  style. GND×4 keeps the power budget (~0.16 Ω/m loop). Redundant on
  the CI board — the shrouded DC3/FC system already keys reverse and
  offset mating — but one future use: dropping to a plain
  unshrouded 2x5 header (~$0.02 vs $0.068, lower profile) on
  production nodes, where the blind pin is the *only* keying. (A
  second use — connector-type discrimination against a debug header —
  died with the settled §6 debug transport: it is intra-board copper,
  no header to discriminate against.) Costs to
  remember: a manual pin-pull the netlist/layout checker can't see,
  one plug per cable end, and the loss of the shroud's retention and
  pin protection on the connector we deliberately yank (§6).

### Differential pairs on the 10-way ribbon

Could [both X035 USARTs](datasheets/CH32X035/notes/ports.md#two-independent-ports)
keep full duplex over the same IDC cable? Repurpose grounds 4 and 8.
Pin order becomes `UNREG GND 3V3 A− A+ GND B+ B− 3V3 GND`. Pin 6
separates the pairs. A legacy board grounds both negative legs.
[3M quotes 172 Ω balanced](datasheets/3M3365/notes/facts.md#electrical-ts-0080-electrical).
Measure this arrangement before choosing termination.

**Power may decide the PHY.** Three returns raise the
[power loop](docs/cable-reach.md#5-power-loop-drop--the-21-check)
from 0.150 to 0.178 Ω/m. With eight 3 m spans fed from one end,
3.3 V at the supervisor and a 3.0 V receiver floor, each node gets
15.6 mA at equal load before connector losses, supply tolerance or
payloads. Even 1.5 V across two 180 Ω loads draws 16.7 mA per node
at UART idle.

LCSC component prices in USD per two-port node for 100 nodes
(2026-12-23). Include one [100 nF](https://www.lcsc.com/product-detail/C14663.html)
per IC and two [180 Ω](https://www.lcsc.com/product-detail/C22828.html)
far-end terminations. Exclude assembly and connectors.

| Candidate                                          | Per node | With four SM712s | Placements with TVS |
| -------------------------------------------------- | -------: | ---------------: | ------------------: |
| Custom low swing                                   |    $0.34 |            $0.47 |                  18 |
| Four half-duplex chips, one per direction per port |    $0.47 |            $0.60 |                  14 |
| Two full-duplex chips, one per port                |    $0.69 |            $0.82 |                  10 |

- **Custom** — use two [XL3485](https://www.lcsc.com/product-detail/C609753.html)
  receivers with drivers disabled. Cascade both gates of one
  [dual inverter](https://www.lcsc.com/product-detail/C7394041.html)
  per port. Drive each leg through [470 Ω](https://www.lcsc.com/product-detail/C23179.html).
  Ideal 3.3 V outputs give 530 mV differential and 5.9 mA total
  line current. Check output resistance, skew and receiver margin.
- **RS-485** — four XL3485s cost $0.13 extra over custom. Fix each
  direction in hardware. Two [SIT3490EESA](https://www.lcsc.com/product-detail/C496618.html)
  save four placements. Allow one [SM712](https://www.lcsc.com/product-detail/C293966.html)
  per pair for pricing only. Verify clamp levels for each circuit.

Try source termination first on the point-to-point RS-485 links to
cut idle current. Check reflections and false crossings at 1 Mbaud
over 3 m with both pairs active. Test open-wire idle, [backfeed into
an unpowered neighbour](docs/x035-bias.md#static-limits) and
[partial ground contact](docs/x035-contacts.md#counterexamples).
Differential reception still needs bounded common-mode voltage.

- **Panel-level provisioning and functional test before depanelization.**
  Program and test every node while its production panel is still rigid and
  registered by the tooling holes. Make a reusable bed-of-nails fixture the
  default: probe per-node debug, power and functional-test pads without adding
  temporary copper to the panel. Extend `design.node_jig` from one board to a
  registered array, and record panel position, MCU UID, assigned variant,
  calibration and test results together.
  - For the [X035 two-wire interface](datasheets/CH32X035/notes/sdi-debug.md),
    probe PC18 data, PC19 clock, programmer-supplied 3V3 and GND. The older
    V003-style SWIO/3V3/GND strip does not expose both X035 debug signals. One
    programmer can select targets sequentially through matched data and clock
    muxes; parallel programming needs independent debug channels. Never tie
    target data lines directly together. Release the signals while changing
    selection or target power.
  - Give each node a switched, current-limited 3V3 feed and a common ground.
    Per-node current measurement catches shorts and provides a first power
    consumption check; independent power control supports recovery cycles and
    keeps one shorted node from collapsing the panel supply. Check backfeed
    through the selected and unselected debug paths.
  - Keep programmers, muxes, power switches and measurement electronics in the
    fixture rather than throwing them away with every panel. Panel rails carry
    only alignment features and any inexpensive probe pads or routing that the
    fixture needs.
  - A routed-rail alternative can connect each node to temporary rail pads or
    a panel connector. Use a defined solid copper-carrying bridge or removable
    programming tongue: mouse-bite drills and router paths must not cut the
    traces. Depanelization must sever every temporary connection on the scrap
    side, with only short intentional stubs left on the product. Pogo-only
    probing avoids these copper and breakaway constraints.
  - Test more than flash verification: exercise both segment interfaces, the
    PHY paths, status LEDs and intended payload signals. Decide whether connector
    tests use fitted headers or fixture contacts, and compare sequential test
    time with the cost of parallel channels. Open mechanical questions are pogo
    count, panel support and alignment on a 0.8 mm array, plus how a failed node
    is marked, reworked and retested without losing its position record.

## Node peripherals

- **Load cell** as a supported sensor type. Interesting because it
  likely wants its own small board: strain-gauge bridge
  excitation + sensitive low-noise analog front end (instrumentation
  amp / 24-bit ADC, HX711-class) that doesn't belong on the ring node
  itself. Node talks to it over I2C/SPI — exercises the §5 I/O
  complement and the "smart peripheral serving cooked data" pattern.
  Open questions: whether the AFE board joins the ring as its own node
  or hangs off a node's local bus; noise/grounding interaction with
  the ring wiring.

- **Capacitive keys on the X035 node.** Prototype two insulated copper
  electrodes on the [free TKEY inputs](datasheets/CH32X035/notes/shared-pads.md#g8r6-touch-candidates).
  Keep traces short and away from switched lines. Compare touched and
  idle readings through the intended cover with both links busy, LEDs
  switching and buzzer active. Check drift, false triggers and pot error
  before considering a third key.

## Firmware library

- **Static-extent `Span<T, N>`** (std::span's fixed-extent form) for
  function signatures whose size is a protocol constant: a wrong-sized
  argument becomes a compile error, and KLEE gets constant bounds and
  trip counts from the type. Deferred when `Array` landed: `const Array<T, N>&` already *is* the sized argument (and converts
  implicitly to `Span`), and the tree had ~one fixed-size Span
  signature site — the telemetry byte in `fuzz/ring.cpp`'s `make_rig`,
  where the name said one byte, the protocol said two, and the type
  said nothing. That's below the threshold for doubling Span's API
  surface (extent parameter, static→dynamic conversion, `subspan`
  return-type arithmetic). Revisit when three concrete signature sites
  exist; the likely sources are the protocol constants (enum.hpp's
  stamp bytes, the 2-byte telemetry).
- `zip` / `enumerate` views over `lib::irange`
  (`firmware/lib/range.hpp`), deferred — add when a consumer appears.
- Narrow size fields (`uint8_t`/`uint16_t` vs `std::size_t`) in
  datastructures to save RAM — as a blanket policy, no: one field per
  container instance saves only ~tens of bytes, struct
  padding can eat it, and RV32 needs explicit zero-extension on every
  byte load, which can *grow* flash in size-heavy loops. Keep
  `std::size_t` in the generic library (`StaticVector`, `Span`).
  Revisit only measurement-driven (`nm --print-size --size-sort`,
  `-fstack-usage`) for hot, replicated structs with capacity ≤ 255 —
  there the saving multiplies.

## Tooling

- Archive external documentation with hash-pinned Nix fetches and retain
  the store paths in a binary cache or GC root. Check redistribution
  terms before sharing cached copies. Keep CI independent of live sites.
- **Bitwuzla backend for klee** (would unlock the full-width soft-runtime
  proof): the node runtime's KLEE proof (firmware/node/klee/runtime.cpp)
  exhausts the width-generic algorithm at 8 bits because the final
  multiplier/divider equivalence query is a hard SAT instance for the
  backends nixpkgs' klee 3.2 ships (measured: Z3 ~110 s for 16-bit
  multiply, no result for 16-bit division or 32-bit anything in 5 min;
  STP slower). Bitwuzla is the backend built for exactly these circuits
  and upstream klee has support for it — a nixpkgs klee built with
  bitwuzla would let the same harness run the actual 32/64-bit libcalls
  over fully symbolic operands instead of proving the template at 8
  bits and unit-testing the width edges.
- **Pinned proof runs for hour-scale proofs**: once proofs grow past CI
  time (a full-width runtime proof under bitwuzla, bigger state
  machines), an 8-hour proof is fine — but CI must not run it. Instead
  the proof runs offline and a commit pins the *result*: the klee
  output (run stats, "0 error files"), the exact inputs (git SHA,
  flake.lock rev, bitcode hash, entry point, klee flags), and the
  verdict. CI then runs only the cheap check — recompute the input hash
  from the tree and compare against the pin — so a source change that
  invalidates a pinned proof fails loudly ("proof stale: re-run and
  re-pin") instead of silently proving yesterday's code. Same
  discipline as the checked-in pins.hpp golden policed by the pytest
  pair, lifted from generation to verification.
- **Content-addressed CI gating**: path-filter CI ("this change
  touches no C++, skip the firmware jobs") is fragile because
  the filter's idea of a gate's inputs drifts from the build's real
  inputs — a missed path skips a gate that should have run, silently.
  The honest version builds the *worktree* from the declared inputs:
  each sub-unit (pytest, firmware host, KLEE/fuzz/sim, rv32ec, lint)
  declares its input file set; the gate key is a hash over exactly
  those files plus flake.lock; and the job's checkout is materialized
  from just those files. An input the declaration forgot is then
  absent from the build tree, so a stale declaration fails loudly
  instead of skipping silently — the same discipline nix already
  enforces per derivation, lifted to the CI job level. Unchanged hash
  ⇒ gate skipped (or replayed green from a previous run). Natural
  companion to the parallel-gate-jobs CI split: each parallel job gets
  its own input hash.
- **Pin-map scarcity lint / auto-assignment** (follows the node pin
  map):
  `check_pin_map` verifies a hand-written binding; it does not yet
  *judge* it. A scarcity pass could warn when a pad with rare
  capabilities (the four OPA inputs, ADC channels, FT pins) is burned
  on a plain GPIO function that any pad could serve — and eventually
  solve the binding itself, PolymorphicBlocks-style (the same steal as
  the pin map's late binding): requests declare constraints, the solver
  picks
  pads, the human reviews the diff. Deferred: at 18 pads the
  assignment is a pleasant puzzle by hand and an explicit binding
  reviews better; revisit when the CI board's supervisor (RP2040, 30
  GPIO) or a second node MCU makes the table big enough to drift.
- **Fanout-driven net-label elision for generated drawings**: when
  generating circuit drawings (feeds the
  docs/prior-art-schematic-gen.md survey
  and whatever renderer follows the dot dump), the highest-fanout nets
  — GND, the power rails — become net labels/symbols instead of drawn
  wires. A pareto cut on fanout keeps the drawing from degenerating
  into a ratsnest around the few nets that touch everything.
- **Layout replication generator** (the producing half of
  channelization; the checker half — sheet-partition and congruence
  contracts over footprint sheetnames — is landed): a pcbnew-side tool
  that takes one laid-out tile and replicates placement (and ideally
  routing) onto the other instances, keyed on the sheetpath metadata.
  Without it the tiled CI board means laying out eight node tiles by
  hand and letting the congruence check catch the drift; with it the
  tiles are congruent by construction and the check audits the tool.
  Routing replication would also unlock a copper congruence check —
  copper carries no sheet metadata, so attribution would go through the
  tile's nets.
- **Layout return-path and stitching checks**: verify, from the routed
  `.kicad_pcb`, that the return path for each switching
  signal (the PHY line drivers' outputs, the watchdog charge pump,
  status LEDs) takes a reasonably direct GND route back to the
  driver's own ground pin — the current loop, not just connectivity.
  Plus a fill-stitching check: GND/other copper fills are adequately
  via-stitched, no large unstitched islands or long thin necks between
  pours. Both are EMI/loop-area concerns DRC doesn't cover.
  **Method ladder settled:** rung 1 = geometric/rule-based
  checks in CI, and that's what this idea builds — at our frequencies
  (800 kbit/s, MCU edge rates → spectrum ≤ ~200 MHz on cm-scale
  copper) the board is deep in the quasi-static regime, loop
  inductance dominates, and the HF return current in a plane flows
  almost directly under the trace, so "direct return path" reduces to
  geometry: plane continuous under switching traces, stitching via
  within N mm of a signal layer change, no unstitched islands.
  Example check family: series-R fanout-1 adjacent to the driver pin
  (slew limiting only works if the R sits between the driver and all
  downstream capacitance; firmware knob on top — CH32V003 GPIO speed
  grades 2/10/30 MHz, pick the slowest that meets PHY timing), plus
  the return-continuity/stitching checks above. Rung 2 = closed-form
  loop inductance / 2.5D extraction (atlc) as design input. Rung 3 =
  PEEC (FastHenry/FastCap → ngspice) for isolated hotspots later —
  first candidate the CI board's USB D+/D- pair (~90 Ω diff,
  12 Mbit/s full-speed). Rung 4 = full-wave (openEMS via gerber2ems /
  pcbmodelgen, or Palace) — not for routine use, but sanity-check a
  few of the rung-1 rules in spots against openEMS/Palace so the
  thresholds aren't pure folklore. Rung 5 = bench: DIY near-field
  H/E probes + spectrum analyzer/SDR over a running ring, TDR/NanoVNA
  for discontinuities (§6 HIL philosophy).
- **Link-LED↔connector pairing check** (raised reviewing the §7
  placement contracts): nothing verifies that each link-status LED
  sits next to *its* connector — the
  [§4.1 antiparallel pair](DESIGN.md#41-fault-detection-and-serviceability)
  lights upstream on pin high and downstream on pin low, so a swapped
  placement makes the node lie about which link is up, and neither the
  part-over-hole contract nor KiCad DRC can see that. `AdjacencyRule`
  could pin LED↔J by refdes, but refdeses die under KiCad's geographic
  renumbering; the robust form derives the pairing from the capture,
  the `terminal_protection_rules` pattern — which needs the capture to
  name the association (Du ↔ the upstream connector) in the first
  place. Same family as the terminal-protection chains: placement
  contracts derived from named parts, not board geography.
- **Technology mapping onto multi-unit packages** — the FPGA-flow
  analogy: synthesis emits primitive gates, the technology
  mapper packs them onto physical cells. Applied here: a capture
  instantiates *logical* primitives (two diodes whose cathodes share a
  net), and a mapping pass binds them onto a physical multi-unit
  package (a BAT54C common-cathode pair) given the constraints —
  shared-net pattern (common-cathode pair → BAT54C, series pair →
  BAT54S, N switches + shared power → 4066-class), per-unit pin
  assignment, and the §7 multi-unit model's same-net rule for shared
  physical pins. What it would buy: fewer unique BOM lines (§6's
  $3.07 per Extended line), less board area, pack-or-don't as a
  late optimization rather than a capture-time decision. Deferred:
  capture stays **concrete and directed** — you bind the package you
  mean (the `Bat54s` class, unit subsets) and the checker verifies,
  instead of a matcher inferring it. Revisit if BOM-line pressure or
  the CI board's switch count makes hand-packing tedious; the settled
  unit model (DESIGN.md §7) is the substrate this would map onto.
- Hardware-in-the-loop CI: self-hosted runner permanently attached to the
  test board?
- Analog simulation of the PHY (line drivers, comparators, bypass
  switches) with ngspice or similar.
- **Emulate the node in QEMU with custom peripheral models**.
  Feasibility analysis: the QingKe V2A core is plain
  RV32EC — no custom ALU instructions (WCH's `XW` extension only
  appears on the bigger V4 cores) — and upstream QEMU's riscv32 target
  supports both E and C, so the CPU side is free; the peripherals are
  the whole cost. No upstream CH32V003 machine in QEMU or Renode.
  Tiers of effort:
  - *Cheap:* stock qemu-system-riscv32 (virt machine) runs RV32EC code
    — CPU-level unit tests of the host-testable protocol code (§8
    factoring) with QEMU's gdb stub. No peripherals, so MMIO-touching
    code stays out.
  - *Expensive:* a real CH32V003 machine in hw/riscv — device models in
    C for PFIC (non-standard, hardware interrupt stacking), RCC, GPIO,
    TIM1/TIM2+DMA, USART, OPA, flash/ESIG. Weeks of QEMU-internals work
    plus a maintenance burden pinned to QEMU releases. Still functional,
    not cycle-accurate: cannot validate the 60-cycles/bit PHY budget
    (§2), and the analog RX chain is outside digital sim entirely.
  - *Middle path:* Renode — purpose-built for this: peripherals as C#
    models, platform as a text .repl file, multi-node wired networks
    natively (fits the ring topology), CI-oriented. No upstream CH32V003
    support found yet either, but far cheaper per peripheral than QEMU.
    HIL (§6) remains ground truth for anything timing-critical regardless.
- **Manifest-checked test coverage** (mined from i2cjak/Backplane's
  `scripts/check.sh`): instead of running checks file by file, generate
  a manifest importing every tracked source file exactly once, then
  mechanically prove the manifest equals the tracked file list — a new
  module that no check imports fails loudly. Oparroy's analogue: a
  conftest/pytest-collected manifest over `src/oparroy/dsl/` modules
  (and the `design/` captures), self-audited against git ls-files.
  Companion to `scripts/check-sparse`, which already audits CI's
  declared inputs the same way.
- **Checklist-gated releases** (mined from i2cjak/Backplane's Review
  tab): a checked-in release checklist plus machine-readable custom
  checks, with release outputs via `git archive` and a manifest.
  Oparroy has `scripts/check-reproducible` but no release gate at all
  yet — file until the first board release is on the horizon.
- **Snapshot-per-action design-history diffing** (mined from
  i2cjak/Backplane): a board/netlist file is text no one reviews by
  reading, so they snapshot KiCad files into a shadow git repo after
  every agent action and color-compare any two versions. If agent-driven
  layout turns become routine (the layout replication generator idea
  above), this checkpoint-sidecar pattern is the proven review surface.
  Their pure-text KiCad S-expression parser (MIT, no pcbnew) is also a
  reference implementation for reading `.kicad_pcb`/`.kicad_sch`
  without KiCad — though oparroy's hand-rolled parser
  (`src/oparroy/dsl/kicad_pcb.py`) already covers that.
- **DNP semantics in the DSL** (spotted wiring the power-domain
  crossing audit): parts captured with `value="DNP"` (the PHY
  frontend's BUF1 Schmitt trigger, the hysteresis leg Rfb) are
  electrically present in the IR — the crossing audit's resistive walk
  traverses them, so T1–T7's `opo` audits a phantom crossing through
  the DNP Rfb and the DiesWith rule counts the DNP BUF1 output as a
  live driver. A first-class not-fitted marker would let the checks
  treat DNP parts as absent; today the captures audit the DNP legs
  as-fitted (the conservative direction) and the declarations say so.

## Related projects to mine

- **i2cjak/Backplane** (github.com/i2cjak/Backplane, MIT) —
  researched. An agentic-hardware hub driving coding agents against
  KiCad/FreeCAD projects with live board/schematic/3D viewers, despite
  the name no hardware backplane or I2C anywhere. Written in Bend 2, a
  dependent-type language pitching compiler-checked laws for AI-written
  code — no adoption fit (no Python target, would sever the pcbnew
  anchor; no freestanding/cross-compile story for the firmware), but
  its laws-plus-proof development model validates oparroy's existing
  verification culture. Mined ideas filed under Tooling above: the
  executable-laws gate, manifest-checked coverage, checklist-gated
  releases, snapshot-per-action design history.
- **Bela platform** (bela.io) — via Bernt. Researched:
  [docs/bela-lessons.md](docs/bela-lessons.md).
  Key transfers: frozen-blob PHY engine (PRU⇒PIO), smart nodes with
  cooked data, hardware node-ID via solder bridges, single firmware
  image with personality by type ID, pogo-pin test jig as a first-class
  deliverable. No public HIL CI found — oparroy's hands-off-HIL goal
  goes beyond them. Open leftover: their licensing pattern (permissive
  protocol + copyleft reference + trademarked name) vs our settled
  plain MIT — revisit only if the standard/tooling framing resonates.
- **Konnect / Konnect-EDA** ([research](docs/konnect-lessons.md)) —
  the original archived KiCad 10 plugin is a static Rust binary driving
  KiCad through the official IPC API, AGPL-3.0; the successor is
  closed-source and commercial. v0.25.0 is the full KiCad 10 MCP
  candidate; v0.26.0-rc.1 is a guided KiCad 11-nightly workflow tested
  on Windows. Key transfers: IPC API as the pcbnew/SWIG escape hatch
  (probe-don't-sniff capabilities, typed failure classification, never
  blind-retry uncertain outcomes); hash-bound defensive round-trips;
  targeted text edits + compare-and-swap; the kicad-jlcpcb-tools feed as
  a no-auth parts catalog (stock-refresh tooling is planned work — see
  KANBAN.md); KiCad demo-corpus conformance tests; lock guards and
  readback for bounded live edits; saved-artifact gates with explicit
  waivers. Practical fit: inspect and clean a copied candidate locally,
  then transfer accepted geometry into deterministic oparroy scripts.
  Non-transfer: AI-driven schematic capture — the DSL stays the source
  of truth.
