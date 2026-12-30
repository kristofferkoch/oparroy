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
- **Self-hosted node buck on the 2-wire powerline bus** (extends the
  `GND + UNREG` powerline idea above): bootstrap the MCU from `UNREG`
  through a series resistor and ~3.9 V zener (`BZT52C3V9S`), then have
  the MCU's own PWM drive a discrete PMOS buck back to its 3.3 V rail,
  closed by ADC (V003) or on-chip comparator (X035). Bootstrap budget,
  handover traps, V003 timer/OPA sharing with the 2FSK modem and BOM
  trade-off:
  [self-hosted buck](docs/powerline-signalling.md#10-self-hosted-node-buck-from-unreg).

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

- **Modular plug/jack connector instead of 2x5 IDC — but not 8P8C
  ("RJ45").** An RJ45-shaped jack invites plugging a node into an
  Ethernet switch (or PoE injector, 48 V) by mistake, and invites
  users to cable nodes with Cat5 patch leads assuming Ethernet.
  Non-RJ or non-8P8C modular shapes keep the field-mateable plug/jack
  ergonomics without that collision:

  - *6P6C / 6P4C (RJ11/RJ12 footprint):* no Ethernet collision, and
    POTS confusion itself is mostly moot (residual hazard is live
    legacy/VoIP lines carrying ~48 V talk battery, ~90 Vrms ring).
    The binding limit is contact count: holding `UNREG`, 2×`3V3`,
    `A`, `B` and ≥2 GND already takes 8 contacts. Six contacts must
    drop `UNREG` (giving up the raw 5–18 V payload rail), a `3V3`
    leg, or a ground return.
  - *Keyed/latching small-signal connectors:* GX12/GX16 aviation
    plugs (4–5 pin, metal shell doubles as shield/ESD path, latched,
    clearly neither Ethernet nor phone), M8/M12 A-coded (industrial
    sensor/IO-Link look — fits a sensor node, 4–5 pins, needs cable-side
    pin budget), or JST XH / Molex Micro-Fit / pluggable spring terminal
    blocks (field-wireable without crimp tooling).
  - *Do we need all five grounds? Not for normal DC drop — they mostly
    buy geometry and fault margin.* On 28 AWG (0.214 Ω/m per wire,
    [power loop](docs/cable-reach.md#5-power-loop-drop--the-21-check)),
    loop R with 2×`3V3` is 0.150 Ω/m at 5 GND, **0.178 Ω/m at 3 GND**,
    and 0.214 Ω/m at 2 GND. At the worst-case 8×3 m one-ended feed
    (break next to the supervisor; effective loop 16.2 / 19.3 / 23.1 Ω):
    - 5 GND: 0.16 V drop at 10 mA/node, 0.32 V at 20 mA; ~37 mA/node
      to the 2.7 V MCU floor.
    - 3 GND: 0.19 V drop at 10 mA (3.11 V far end), 0.39 V at 20 mA
      (2.91 V — under a 3.0 V target, above the 2.7 V MCU floor);
      ~31 mA/node to the 2.7 V floor.
    - 2 GND: 0.23 V at 10 mA (3.07 V), 0.46 V at 20 mA (2.84 V);
      ~26 mA/node to the 2.7 V floor.
      What five grounds actually buy:
    - *Exact G-S-G geometry:* 3M specs Z0 = 102 Ω and C = 47.5 pF/m
      only for ground-signal-ground (and 172 Ω / 26.7 pF/m for a
      balanced pair) — the numbers the 12 m protected reach and
      noise sims use. With 3 GNDs in an 8-contact pinout like
      `UNREG, GND, 3V3, A, GND, B, 3V3, GND`, A and B still sit
      between GND and another return and share central GND(5), and
      `UNREG` stays at the cable edge behind GND(2) — but their outer
      neighbor is `3V3` (G-S-3V3) instead of GND, so Z0/C and crosstalk
      want a re-run of `circuits/cable-reach` plus a cable check
      (decoupled 3V3 is an AC return, but carries load-step ripple).
    - *Open-ground fault margin:* losing 1 of 5 GNDs raises loop R
      from 0.150 to 0.161 Ω/m (+7%); losing 1 of 3 raises it to
      0.214 Ω/m (+20%, 0.462 V drop at 20 mA → 2.84 V far end).
    - *Payload ground return:* loads on `UNREG` (e.g. radar modules)
      return their current over GND too, so fewer GNDs means more
      shared ground bounce between adjacent nodes. On Cat5 24 AWG
      instead of 28 AWG, per-wire R drops (~0.084 vs 0.214 Ω/m class),
      easing all of these drop numbers — at the price of 8P8C's
      Ethernet/PoE misplug protection review.
  - Open questions: whether G-S-3V3 in the 8-contact pinout (or
    `UNREG, GND, A, GND, B, GND, 3V3, GND` with 1×`3V3` + 4 GND at
    0.268 Ω/m) preserves the 3 m (and 10–12 m stretch) reach margins;
    latching retention vs. the deliberate "connectors are the fragile
    element under test" friction fit ([test board](DESIGN.md#6-test-board));
    cost delta vs. the $0.31/node IDC pair, and whether headers stay
    SMD-back-side hand-soldered post-PCBA (JLCPCB front-only placement
    constraint).

- **Drop `3V3` from the cable — power every node from `UNREG` through a
  local regulator.** Reopens the [power headroom / payload rail split](DESIGN.md#5-mcu-platform)
  ("node power and ring logic never touch UNREG"; regulation as a
  per-payload cost, not a per-node tax) in exchange for removing the
  2×`3V3` conductors:

  - *The 6-contact sweet spot:* `UNREG, GND, A, GND, B, GND` (1 UNREG,
    3 GND, `A`, `B`) gives **true G-S-G** for both data wires on
    3M 3365/6 ribbon — `A` flanked by GND(2,4), `B` by GND(4,6), A–B
    separated by GND(4), and `UNREG` quarantined at the cable edge next
    to GND(2). Compare the 8-contact 3.3 V pinouts above, which could
    only reach G-S-3V3. With 8 contacts, 2×`UNREG` + 4 GND in
    `UNREG, GND, A, GND, B, GND, UNREG, GND` gives 0.160 Ω/m loop R and
    also keeps G-S-G and `UNREG` away from data. Caveat: off-the-shelf
    6P6C cords are silver-satin flat cable, not 3M 3365 ribbon, so use
    6-way ribbon or characterize the modular cord's own Z0/C before
    reusing the 102 Ω / 47.5 pF/m numbers.
  - *Power-drop headroom improves with bus voltage:* node load is
    ~10–20 mA at 3.3 V (~33–66 mW). At a 12 V bus and ~85% buck
    efficiency that draws ~3.2–6.5 mA from the cable (plus buck Iq)
    instead of 10–20 mA on `3V3`, and the drop budget is set by the
    buck's VIN_min rather than the 2.7–3.0 V logic-rail margin. Loop R
    for 1×`UNREG` + 3 GND is 0.285 Ω/m (effective 30.8 Ω over the 8×3 m
    one-ended feed → only ~0.12–0.25 V far-end drop at ~4–8 mA/node).
    A 5 V bus is tighter: ~8–17 mA/node gives ~0.25–0.5 V drop, landing
    at ~4.5–4.75 V at the far end — close to a 4.2–4.5 V VIN_min under
    load, so a 9–12 V feed is much more relaxed. Larger `UNREG` current
    from payload surges still returns over the same GND conductors.
  - *Costs and coupling risks:* a 5–18 V-input buck needs a ≥20–24 V
    rated part (the ≤20 V cheap-buck ceiling is what capped `UNREG` at
    18 V — hot-plug ringing argues for 24 V parts), plus inductor, caps
    and feedback divider: ballpark +$0.3–0.8 and ~5–6 placements per
    node (verify on LCSC), plus JLCPCB Extended BOM-line risk on
    buck/inductor. Ring power is no longer isolated from payload power:
    a payload surge or short on `UNREG` now browns out the ring itself,
    a shorted node regulator can drag `UNREG` down for all nodes, and
    per-node switching ripple sits next to the VDD/2 comparator RX
    (±13 mV offset sensitivity). In exchange, every node gets a stiff
    local 3.3 V rail independent of its position on the loop (no
    voltage gradient along the ring, reset at local regulator dropout
    instead of slow rail sag). Buck Iq adds to idle and bypassed-node
    draw on every node.
  - Open questions: 6P6C silver-satin vs. 6-way ribbon Z0/C and
    crosstalk; per-node input inrush and LC hot-plug ringing on a
    5–18 V bus fed down long cable inductance (input TVS vs. series R
    or soft-start per node); local buck start-up timing vs. watchdog
    and bypass state at power-on; behavior when one node's input
    shorts — fuse/current-limit cost per node vs. the status quo where
    a shorted 3V3 node also drags the shared rail down.
  - *Local regulator BOM & self-hosted variant verdict (CH32X035):*
    verified LCSC parts + Economic PCBA joint fees (snapshot 2026-12-27)
    favour a small integrated synchronous buck IC — e.g. 40 V, 2 MHz PFM
    `SY8301ABC` (40 V VIN covers 5–18 V `UNREG`, ~$0.26 IC+passives
    component cost, 7 placements, clean ~1 ms soft-start from UVLO with
    no R+zener bootstrap) or ultra-cheap `MT2492` (~$0.13 set, 12 V bus
    only — 17 V abs max, 6 V EN max needs divider). An MCU-bootstrapped
    self-hosted discrete PMOS buck (R + zener bootstrap, TIM1 PWM on
    `PB11`, ADC feedback, comparator/PWM brake trip) is fully analyzed
    too but loses on component cost (~$0.34–0.38), ~26 placements and
    efficiency; bootstrap R+zener also fails at a 5 V `UNREG` bus. Both
    options, pin/brake mappings, handover traps and bench plan:
    [docs/unreg-local-buck.md](docs/unreg-local-buck.md).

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

## Low power

Power-saving candidates for solar/battery-fed multi-node installations
and remote masters. The current-draw breakdown, circuit math and silicon
constraints behind these bullets are in
[docs/low-power.md](docs/low-power.md); they are candidates, not settled
design.

- **Synchronized Stop duty cycle on X035 with the local buck left in
  PFM.** Keep each node's 3.3 V buck enabled at µA-class `Iq` and put the
  MCU in Stop (~75 µA typ without IWDG). Wake both link ports via EXTI on
  `rx_a` (PA3) and `rx_b` (PB4) from supervisor wake/training bursts sent
  from the chain ends, then run one batched slotted exchange per wake
  window. Holding VDD on avoids unpowered-pad backfeed and ~20+ ms cold
  boot. Verify `STOP_RST=1`, IWDG's effect on Stop current and post-wake
  SDK bits:
  [candidate modes](docs/low-power.md#candidate-power-saving-modes-and-verification-plan).
- **Gate AC guard/bias and status LEDs during Stop rather than
  redesigning the bias with an LDO.** Power LED (~1.3 mA) plus the AC
  guard divider (~0.74 mA) keep a 75 µA Stop node near ~2.1 mA if left on.
  Switching off the AC block's VDD feed removes its divider burn without
  losing the `guard` bleed path that `R11/R12` provides; use a switch
  whose ramp precharges `C3`/`C4` within the `0x55` training window (a
  default-slew `TPS22919` is ~ms-class and needs accounting for). DNP or
  switch the always-on power LED and hold working/link LEDs off or Hi-Z:
  [bias gating](docs/low-power.md#preferred-bias-saving-approach-switch-bias-with-the-receiver).
- **Power V003's `VDD/2` divider from a GPIO instead of enlarging its
  resistors.** Driving the top of `Rth1` low during sleep drops the 165 µA
  threshold-divider draw to ~0 µA while keeping the 10k/10k values that
  set the 5 kΩ Thevenin source impedance. Avoid unbuffered MΩ dividers
  (leakage/noise sensitivity) and external rail splitters on 3.3 V:
  [threshold references](docs/low-power.md#bias-networks-and-threshold-references).
- **Feed remote nodes over `UNREG` at 9–18 V (12 V nominal) with a PFM
  synchronous local buck and high-value feedback resistors.** Extends the
  [drop-`3V3` cable idea](#hardware): `SY8301ABC`-class 40 V PFM buck has
  22 µA typ `Iq` (~0.26 mW at 12 V) and 1 ms soft-start, versus 5–11 mA
  ground current for an `AMS1117` or 600 µA Force-PWM overhead on a
  cheaper force-PWM buck. Size feedback resistors in the 10 kΩ–1 MΩ
  guidance band (~25 µA bleed at 100 kΩ/32 kΩ) and measure light-load PFM
  efficiency on the bench:
  [power delivery](docs/low-power.md#power-delivery-for-solar-and-battery-systems).
- **Gate payloads and sensors behind load switches, and report events
  through slots or reserved AC control bytes — no extra IRQ wire.** A
  ~3 mA radar or ~80 mA mmWave sensor dwarfs MCU sleep current; power them
  through `TPS22919`-class switches (≤0.8 µA shutdown current) switched
  off or duty-cycled per wake window. Wake local logic on GPIO EXTI
  (buttons PA6/PA7 or a payload wake pin) and report with an urgent flag
  in the existing telemetry slot; reserve an in-band push option for an
  implemented `0x33`/`0xCC` control character between AC trains. True µs
  trips stay on local hardware paths (timer brake):
  [interrupt options](docs/low-power.md#node-to-master-interrupts).
- **Split long-distance remote backhaul from short local sensor spans.**
  Keep single-ended 470 Ω spans within their 10 m protected / 12 m best
  reach (≤3 m target) using node re-timing, feed power over 12 V `UNREG`,
  and put a differential trunk or local buffered storage between distant
  sensor clusters and a remote master:
  [reach limits](docs/low-power.md#reach-limits-for-remote-links).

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

- **Cheap presence radar on the node.** Two tiers of off-the-shelf
  module, very different node impact (ballpark module specs to verify
  against vendor datasheets before any design commitment):

  - *Microwave Doppler (RCWL-0516 class, ~$1–2, ~3.18 GHz CW):* ~3 mA
    supply draw fits the ring current budget, but its 4–28 V input
    range wants the unregulated input / 5 V rail rather than 3V3
    directly. Digital OUT is a simple thresholded-motion pin — hangs
    off spare `PC1` (FT) or the `PC7` test pad on the V003 node with
    zero pin-map disruption (check OUT logic level is 3.3 V-safe),
    reported as a presence bit (and optional motion-rate counter)
    inside the existing 2-byte telemetry slot. Analog IF envelope into
    an ADC channel would give raw doppler amplitude/rate for local
    signal processing, at the cost of a free ADC pad (`pot` holds
    ADC_IN6).
  - *mmWave presence (HLK-LD2410 class, ~$3–5, 24 GHz FMCW):* detects
    stationary people where Doppler sees only motion, and serves cooked
    presence + distance over UART or a dedicated presence-out GPIO
    (the "smart peripheral serving cooked data" pattern). Costs: ~5 V
    supply and ~80 mA-class draw — an order of magnitude over the
    per-node power-loop budget ([power loop](docs/cable-reach.md)) at
    full ring span count — plus UART RX on V003 (hardware USART_RX
    defaults to `PD6`, occupied by `pot`; otherwise software RX or a
    timer-capture RX on a spare pin, or just use the module's digital
    presence-out GPIO and skip the UART).

  Open questions: node-on-board module vs. local peripheral header
  (radar antenna keep-out wants the board edge and a non-metallic cover,
  same mounting story as capacitive keys); false triggers from ring
  800 kbit/s edges, buzzer PWM, and LED multiplexing (test with both
  links busy and buzzer active, as for the capacitive keys); whether
  Doppler-only is enough for the target application or stationary
  presence justifies LD2410-class power; how a presence byte shares or
  widens `slot_bits` without disturbing the occupancy marker.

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
  Companion to `scripts/check-sparse`, which rehearses gates against
  their declared `source` subsets and declared artifact inputs, catching
  hard missing-file dependencies without proving manifest completeness
  against `git ls-files`.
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
