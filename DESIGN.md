# DESIGN

Settled design decisions, plus §9 for decided-to-be-decided questions
that aren't yet work cards. Sections marked TBD are open.

Settled:

- Project and protocol name: **oparroy**
- License: **MIT**
- Design capture: **home-rolled DSL** (not SKiDL) — owns its IR, emits
  KiCad netlists, constraint checks, firmware headers, simulation netlists
- Test board: **8 ring nodes + 1 supervisor**, **full fault injection**
  (per-segment open/short, per-node power cut, keep-alive cut — all scriptable)
- CI: **local script first** (`test-hw` style target), CI platform
  integration deferred until the board exists
- Node firmware language: **freestanding C++ — no standard library**,
  zero-cost abstractions only (RAII, typed volatile structs over
  memory-mapped I/O), under an aviation-grade rule set (§8)
- Tool provisioning: **nix flake** for everything non-Python (SDCC/GCC
  toolchains, KLEE/clang, ngspice, KiCad, provers); **uv** for Python
  deps — see §8
- Python tooling: **3.14, uv, ruff (strict), ty, pytest** — package
  scaffold: `src/oparroy/` layout, ruff `ALL` (formatter-conflicts
  off), ty, pytest wired via pre-commit
- **Node MCU — [CH32X035](#5-mcu-platform)**. Target the G8R6 for
  bring-up. Use the [RP2040 supervisor](#rp2040-supervisor) on the bench.
- **Links under test** — [two independent ports](docs/two-ports.md)
  per node. Prototype [single-ended AC coupling](docs/x035-ac.md) with
  balanced UART characters and five ground returns.
- PCBA: **JLCPCB** assembles the [CI prototypes](#6-test-board). Fallback
  for unstocked parts is PCBWay partial-turnkey
- Firmware build system: **Meson + ninja** — §8
- Ring power rail: **3.3 V, one rail** for signaling and node power;
  regulation is per-payload, never per-node — §2.1

## 1. Overview

oparroy connects a chain of low-cost nodes to both ends of a supervisor.
Every surviving node must remain readable and writable after a single
connector or MCU failure. The X035 prototype gives each neighbour a
separate transmit and receive path. A broken link can then leave two
branches, each reached from its own supervisor port.

The [MCU decision](#5-mcu-platform) governs new work. The physical
layer, receiver selection, external bypass, pin assignments and CI
tile details below describe the V003 implementation wherever they
depend on its peripherals. Keep those results as a comparison. They
cannot establish X035 timing, electrical safety or release readiness.

Design drivers, in priority order:

1. **Node cost — the central design principle.** Extremely low per-node
   cost outranks every other concern; all other drivers are achieved
   *subject to* it (sub-3-NOK MCU class, minimal external parts). Every
   feature that adds per-node parts or board area must argue for its
   existence against this driver. Note the asymmetry: **supervisor and
   test infrastructure may cost freely** — cost discipline applies to
   the replicated node, not to the one-off tooling around it.
1. **Resilience**: no single connector failure (permanent or intermittent)
   or single MCU failure partitions the ring.
1. **Repairability**: when a fault does occur, it is visually locatable
   to node and segment without instruments (§4.1).
1. **Testability**: hands-off hardware-in-the-loop testing from day one.

## 2. Physical layer

> The PWM analysis below describes the V003. Test the [X035 links](docs/two-ports.md) independently.

V003 implementation (full analysis in
[docs/phy-analysis.md](docs/phy-analysis.md)). 800 kbit/s confirmed by
simulation (measured block below); bench confirmation lands with the
test board. Break length is a firmware/timer decision: the analog side
owes only fast, chatter-free settling to idle, which tb_fault shows.

- **Line coding: WS2812-style duty-coded PWM cells with ratio-metric
  decode.** Fixed bit cell, high-then-low; `0` = short high pulse
  (~1/3 cell, T0H ≈ 0.40 µs), `1` = long high pulse (~2/3 cell,
  T1H ≈ 0.80 µs). The spec is the *ratio* — high-time/period against
  the cell midpoint — not absolute times: the coding tolerates ~±25 %
  node-clock error, so HSI-only nodes (±2.2 % worst case, no crystal —
  §5) sit an order of magnitude inside budget. The wire signal stays
  WS2812-compatible, so COTS decoders, test gear, and RP2040 PIO
  reference code work unmodified.
- **Bit rate: 800 kbit/s anchor** (1.25 µs cell = 60 timer ticks at
  48 MHz; capture resolution 20.8 ns). The rate is a free parameter —
  the ceiling is comparator response and cable reach (§9), not the
  timers — but at 800 k the OPA (12 MHz GBW, 7.7 V/µs) is nowhere near
  the bottleneck and COTS WS2812 tooling applies. Frame/latch marker:
  line-low break, ≥ 50 µs baseline (WS2812's reset is the upper
  reference; MCU nodes may go shorter once bench confirms — the
  vsync semantics below ride on the break either way).
- **Signaling: 3.3 V single-ended**, push-pull at VDD per segment,
  idle low. RX threshold = VDD/2 divider on an OPA negative input. The
  OPA has no documented hysteresis: glitch rejection comes from the
  TIM2 input digital filter (ICxF) plus ratio-decode margins, not
  analog feedback. Simulation confirmed this
  (`circuits/phy-segment/tb_noise.cir`): zero spurious rxout edges
  under ringing (lseg ≤ 1 µH × cseg ≤ 470 pF) and under ±250 mV-class
  capacitive crosstalk at ±13 mV comparator offset; worst high-time
  error ~1.2 ns against a ≥ 100 ns decode-margin budget. ICxF fCK_INT
  N=8 is free insurance (its ~167 ns delay is edge-symmetric and
  cancels in the ratio). The feedback-resistor fallback (OPO = PD4)
  stays unpopulated.
- **RX path:** OPA comparator routed *internally* to TIM2 CH1 — no
  GPIO spent on the comparator output. TIM2 PWM-input mode (CH1+CH2
  pair, hardware counter reset) captures per-bit period and high-time;
  DMA channels 5/7 stream captures into an SRAM ring buffer. Per-bit
  ISRs are ruled out: 60 cycles/bit at 800 kbit/s leaves nothing after
  PFIC entry; decode runs per burst, amortized ~10 cycles/bit
  ([opa.md](datasheets/CH32V003/notes/opa.md),
  [timers.md](datasheets/CH32V003/notes/timers.md),
  [dma.md](datasheets/CH32V003/notes/dma.md)).
- **TX path:** TIM1 PWM + DMA streaming compare values against a fixed
  cell period (fallback: SPI + DMA with bit-to-symbol encoding, which
  frees TIM1 for application PWM per §5's I/O complement). TIM1's
  brake input is reserved as a hardware TX-kill for the watchdog /
  babbling-idiot story (§3, §4).
- **Re-timing: per-bit cut-through regeneration, slot rewrite on the
  fly** (user decision, superseding the initial store-and-forward
  baseline). Every node decodes upstream bits and
  re-synthesizes the TX waveform from its own timer — snapped to
  nominal T0H/T1H — after a small, bounded pipeline delay, so decode
  jitter is per-hop (~one timer tick), never cumulative
  (*regeneration*, not topology, is what bounds jitter; WS2812 chains
  reshape too, but oparroy's re-timing is explicit and
  firmware-controlled, not entrusted to a chip's internal reshaping).
  A node streams the frame through bit-by-bit and only intercepts its
  own slot — reads command bits, substitutes telemetry bits — as it
  passes: the WS2812/EtherCAT shape. Ring circulation ≈ one frame
  time + N×pipeline delay (~0.6 ms, ~1.6 kHz full-ring update at
  8 nodes) instead of N×frame-time. **Buffering policy**:
  the pipeline is deep enough to relax the CPU budget — order 8–16
  cells, processed in bursts off DMA half-transfer interrupts — and
  hard-bounded so ring DMA buffers stay **≤ 256 B of the 2 KB SRAM**,
  statically allocated (≈8 B/cell RX + 2 B/cell TX): some buffering to
  buy CPU slack, never enough to become a RAM problem. The node
  locates its slot by discovery (addressing, below); ENUM frames are
  pre-sized so stamping is a slot
  rewrite, never an insertion. The trade: per-hop frame filtering is
  lost — a corrupt frame is already downstream before a CRC could
  reject it — so containment moves to illegal-cell detection (period
  outside 0.9–1.6 µs ⇒ stop regenerating, force the line idle), a
  **frame-length cap** (a stream of legal cells past `frame_max_bits`
  = 2048 without a break — 2× the pre-sized ENUM maximum — is a
  babbling idiot too, contained the same way: Mute until the next
  break), the TIM1-brake TX-kill and hardware bypass (§3, §4), and
  supervisor-side CRC/sequence checks (feeds the §9 intermittent-fault
  policy).
  Fallback rung: if the per-bit loop doesn't close timing on-target,
  degrade to store-and-forward (decided with measurements on-target).
  Closure discipline: the supervisor is the only frame originator and
  drainer; echo mismatch ⇒ fault.
- **Addressing: positional, discovered — no solder bridges, no
  per-node address data.** Position in the ring *is* the address. The
  supervisor enumerates with one circulation of an ENUM frame that
  each node stamps with its factory 96-bit UNIID (ESIG — see
  [flash-option-bytes.md](datasheets/CH32V003/notes/flash-option-bytes.md))
  plus a type byte; the position ↔ UNIID map rebuilds automatically
  when a node is
  replaced. Slot location is **find-first-empty-slot discovery**: an
  ENUM slot is 105 bits — a leading **occupancy marker** bit, then the
  104-bit stamp (96-bit UNIID + type byte) — the supervisor originates
  all-zero slots (marker 0 = empty), and each node claims the first
  marker-0 slot streaming past. The marker is what keeps discovery
  inside the 1:1 per-bit cut-through contract: emptiness of a whole
  slot is only known at its last bit, but the slot's first bit must be
  emitted in real time — the marker decides with zero lookahead, so
  stamping stays a slot rewrite with no added latency or buffering.
  Solder-bridge IDs (Trill-style, bela-lessons §2) lose on
  pin budget (≥2 GPIO on an 18-GPIO part) and per-node parts — the §1
  cost driver. One firmware image, personality by type byte in flash
  (option-byte Data0 — node firmware).
- **Full ENUM framing.** Send eight 105-bit slots followed by one
  sacrificial zero cell. Its rising edge completes the final payload
  capture. The next break discards the trailer's unpaired high time.
  Each node regenerates the zero after decoding bit 840. Without it
  the stream loses one cell per hop. The
  [wire regression](firmware/protocol/test_enum_wire.cpp) compares
  three consecutive frames at each of eight hops with equal clocks,
  one TX pop per cell and 48 idle cells between frames. This tests
  the fixed-size ENUM personality only. At 40 idle cells the next
  marker reaches the first hop eight pops early and discards its FIFO
  tail. A slower TX clock or delayed DMA refill can also leave a tail.
  Bound those cases before relying on enumeration.
- **Telemetry: slotted in the circulating frame, not polled.** Each
  node writes its own slot as the frame passes, with inputs sampled at
  the vsync latch (below) — synchronous sampling in the ring's
  timebase (bela-lessons §1), deterministic latency (~1.6 kHz
  full-ring update at 8 nodes, cut-through — see re-timing above), no
  poll round-trips. The frame sequence counter is the timestamp.
  Frame format detail is node-firmware scope (KANBAN.md).
- **Ring-wide latch: the frame gap is a vsync — WS2812's "global
  shutter" in both directions**. The line-low break that marks frame
  start drives two synchronized actions at every node:
  (a) **apply** the command outputs received in the previous frame,
  from a double buffer — LED/buzzer state never changes mid-frame, so
  patterns don't tear across positions; (b) **sample** inputs, so
  every telemetry slot in frame k holds values from the same latch
  instant L_k, tagged by the frame sequence counter. Effect is
  simultaneous even though data delivery is positional: the break
  itself propagates around the ring, so inter-node skew = accumulated
  pipeline delay, ≤ N×depth ≈ 160 µs at the baseline — bounded,
  sub-perceptual for human interface, tight enough for correlated
  multi-node sensing (button chords, gestures, accelerometer arrays).
  Cost: one double-buffer stage per node (bytes, inside the 256 B
  ring-buffer cap); the break detector already exists to reset the bit
  counter, so the latch event is free.

Rejected codings (analysis doc §1): pulse-distance (data-dependent
slot timing, longer average cell); Manchester (doubles the transition
rate, no benefit for comparator RX); USART-async (two HSI ends bust
the async sampling budget — kept as fallback only if bench testing
kills the comparator-RX path).

Measured (ngspice — benches in `circuits/phy-segment/`, models in
`circuits/lib/ch32v003.spi`):

- **Decode margins (tb_decode)** — 24 combos (segment capacitance
  47 pF–1 nF × comparator offset ±13 mV × bypass/inserted switch
  path), each scanned at four capture-slice placements. Every cell
  lands ≥ 178 ns from the decode midpoint at the center Schmitt band
  (1.30/1.15 V, centered near the ~0.37×VDD typical — the modeling
  choice) and ≥ 158 ns at the highest datasheet-legal band (VT+/VT− =
  1.68/1.53 V, DS0 §3.3.9 T3-16), ≥ 145 ns at the pessimistic VDD/2
  slice — but only ≥ 70 ns at the lowest legal band (0.91/0.76 V),
  short of the contracted 100 ns while still correct-side. The
  internal OPO→TIM2_CH1 route's thresholds are undocumented
  ([quirks.md](datasheets/CH32V003/notes/quirks.md) §OPA), so the real
  band placement is a bring-up measurement (the §6 opo tap on PD4
  exists for exactly this); sensitivity is ~27 ns per 100 mV of
  band-center shift, set by the comparator's 7.7 V/µs slew. Period
  1249–1251 ns at every slice — a healthy segment never trips the
  0.9–1.6 µs illegal-cell detector. Margins are flat vs capacitance
  (±3 ns across 47 pF→1 nF) and vs offset (< 2 ns): the binding effect
  is the slew (~230 ns edge-symmetric delay, ~50 ns
  pattern-dependent), not drive strength vs segment C.
- **No analog hysteresis (tb_noise)** — see the signaling bullet
  above; zero spurious edges under ringing and 250 mV-class crosstalk.
- **Connector faults (tb_fault)** — short to GND/VCC parks the line
  static and chatter-free (idle-high is distinguishable from a
  dead-quiet segment). An open segment requires the MCU's internal
  weak pull-down (35–55 kΩ, DS0 §3.3.9 T3-16) enabled on the OPA
  inputs: the severed line then parks idle-low, comparator static
  ≤ 33 µs even at 1 nF (~12× inside the 2-frame flip budget, §3), at
  zero BOM cost. Without it the line floats to a leakage-decided state
  — static in sim, but a chatter hazard on real silicon.

Open: drive strength vs cable (§9),
exact frame format (node firmware).

### 2.1 Ring power rail

Decided: **the ring distributes a single 3.3 V rail** — it is both the
signaling rail (the §2 push-pull, VDD/2-threshold PHY) and node power.
No per-node regulator: the CH32V003 runs 2.7–5.5 V straight off the
rail ([power-reset.md](datasheets/CH32V003/notes/power-reset.md)), and
every §4 watchdog / §2 PHY bench plus the §7 protection sizing is
already characterized at 3.3 V.

- **5 V rail rejected**: the MCU could run at 5 V directly, but
  nothing else follows. The always-on SN74LVC1G3157 at 5 V VCC has
  VIH ≈ 0.7×VDD = 3.5 V — unreachable from a 3.3 V sel driver (§4) — and
  §5's sensor payloads (I2C accelerometer class, 3.6 V max) need 3.3 V
  regardless, so 5 V moves regulation onto the sensor instead of
  removing it. WS2812 *electrical* compatibility isn't bought either: a
  5 V-powered strip wants VIH ≈ 3.5 V, and §6 already rules WS2812 LEDs
  off the board (Standard-PCBA tier); the wire stays WS2812-compatible
  in coding regardless (§2).
- **Power headroom**: node loads are tens of mA (MCU ~4 mA at 48 MHz,
  GPIO-driven plain LEDs, small piezo), and the power loop is driven as
  a loop (§3), so a 3.3 V rail holds ample margin against the MCU's
  2.7 V floor. A future power-hungry payload carries its own regulator —
  a per-payload cost, not a per-node tax (§1). If the loop drop budget
  ever busts — check lands with the §9 cable numbers, worst case a
  connector break turning the loop into a long spur — the fix is
  supervisor-side power injection at a second tap (§1: supervisors may
  cost freely), not a higher rail.
- **Unregulated payload rail**: alongside 3.3 V, the bus carries a raw
  **5–18 V** rail for payloads that outgrow tens of mA — anything with
  its own buck converter. The 18 V cap comes from
  the cheap-buck ceiling: commodity buck regulators typically spec
  ≤ 20 V max input. Node power and ring logic never touch it — nodes
  stay on 3.3 V, regulation stays per-payload (§1) — it is plain
  copper on the bus (§3 pinout) until a payload uses it.

## 3. Ring topology and bypass

> Keep the cable and fault goals. The selectable receiver below belongs to the V003.

**Keep the two physical directions while evaluating recovery.** A runs
clockwise and B counter-clockwise. Each cable carries both. Each node
listens to one input at a time. The [OPA selector](datasheets/CH32V003/notes/opa.md)
switches between PA2 (A) and PD7 (B). Keep both weak pull-downs enabled
to park open inputs low.

**Symmetric rebroadcast fails the read/write requirement.** Consider
a cut after Y in this branch of the ring.

```text
A   supervisor ──► X ──► Y   ×
B   supervisor ◄── X ◄── Y   ×
```

X listens to A and transmits the same rewritten stream both ways.
Y receives the command and drives a reply on B. X ignores that reply
while A remains active. Waiting for silence on A never fixes this.
Even on an intact ring with all nodes listening to A, the B drain sees
only the first node's rewrite. Comparing the drains as identical echoes
would flag healthy traffic.

**Recovery candidate.** Keep normal circulation on A. On loss of a
valid return, stop normal traffic and let outstanding transfers expire.
Treat the two supervisor ports as the roots of separate chains. Try
one transaction at a time, with complete packets and only the TX toward
the intended neighbor active. This requires changing the firmware's
[paired TX streams](firmware/node/tx.cpp).

1. Probe each port at increasing distances from one through eight.
   An idle node scans its two inputs during a training preamble. A
   relay decrements the remaining hop count and forwards the request.
1. After transmitting, the relay selects the opposite input and waits
   for the matching reply. At one hop remaining, the recipient replies
   with its UNIID, sequence and sample. Each waiting relay forwards the
   reply toward the requesting port. The supervisor grants the turn.
   No node needs to know where the break is.
1. A timeout ends that search for this pass. Let all relays time out
   before the next transaction. A timeout can also mean packet loss.
   Check coverage against known identities before declaring recovery.
1. Address subsequent commands by port and distance with the expected
   UNIID. A replacement must reject a command for the previous occupant.
   A lost reply leaves command execution uncertain. Restrict retries to
   idempotent writes until duplicate suppression is defined.

The [packet model](tests/test_ring_recovery.py) exercises all nine
single cable cuts and every initial RX selection for eight nodes.
It checks fresh telemetry and addressed writes with no prior map.
Removing B leaves the nearest A branch able to receive a write but
unable to return its result. With the present fixed-direction drivers,
removing B also leaves the other branch without a command path.

A transaction at distance d costs 2d packet transfers. Polling all
eight nodes costs 40 transfers for a 4+4 split or 72 for an 8+0 split,
excluding discovery, guards and timeouts. This is a degraded service
candidate. Measure its update rate separately from normal circulation.

The interruption sweep in the same model uses a
provisional 20-byte packet (kind, 16-bit sequence, hop count or sample,
96-bit UNIID, CRC32). Follow the longest path from each port at every
cut. At each byte of each outward and return hop, open for one byte
and reconnect, or reset the receiving node. Compare visited positions,
committed sequence at every actuator and a subsequent fresh read against
the physical path. A reset discards the receive prefix and relay grant.
The supervisor stays up. The experiment assumes packet boundaries, a
preamble covering both scan windows, and enough quiet time to flush
pending work. Validate those assumptions against clock skew and DMA
backlog. Exercise reconnect during discovery and return to normal
circulation before claiming firmware recovery.

A single missing byte with traffic on either side can lose the reply
after a successful write. Edge presence alone cannot confirm service.
Keep silence detection separate from the supervisor's sequence and
integrity checks. A timeout alone cannot locate a bad link or justify
self-bypass. Require a complete valid command before output commit.
The [frame gap](#2-physical-layer) alone cannot distinguish a latch
from a disconnected cable.

**Intermittent contact.** The [selector model](tests/test_ring_recovery.py)
separates the [poll loop](firmware/node/rx.cpp) from the scheduled
turnaround candidate. The [silence threshold](firmware/protocol/rx.hpp)
is 120,000 local ticks (2.5 ms at 48 MHz). Only the selected input can
advance the capture DMA. Progress wins a tie with the timeout, even
when the decoder cannot use the pulse. Overcapture restarts the timer
too. Two quiet inputs alternate at each timeout because a flip resets
the timestamp. Poll and reconfiguration delays can extend each dwell.

- A pulse on A every 2.5 ms can pin selection to A while B carries
  traffic. After a flip to B, a repaired A remains invisible while B
  stays active. Counting clean frames on A requires a visit to A.
- With ideal polling, a full A burst starting 3 ms after boot fits
  in the first B dwell. Repeat it every second and the selector misses
  it every time, since 400 dwells restore the same phase. A one-second
  keepalive alone gives no acquisition bound.
- With X listening to an active origin, Y's reply and silence on B
  produce the same observations at X. An echo of X's own rewrite
  cannot establish Y's health. Even with scheduled turnaround, losing
  the last request byte and losing the first reply byte can produce
  the same timeout with opposite actuator outcomes.

These traces assume ideal polls and stable clocks. They leave the
[recovery policy](#9-open-design-questions) open. Test a bounded probe
schedule under skew before selecting hysteresis or escalating to bypass.

Per-node cost: no parts; +1 wire +1 connector contact per segment; +2
GPIO per node (PD7 as RX_B — already an OPP input — plus one TX_B pin).
The §5 pin budget lands at ~16–17 of 18, verified at pin-map time
(§7 pin map). The design target is **at most 3 m per segment**
on 3365/10 ribbon. Longer cables fall outside the single-fault requirement.
An active node drives one span. One bypassed node joins two spans through
its RX resistor, switch and TX resistor. Verify that path with up to 3 m
on each side before claiming single-fault reach.

Segment connector (supersedes the earlier 6-pin pinout): **two 10-pin
2.54 mm 2x5 IDC box headers per node** on
10-way 1.27 mm-pitch 28 AWG ribbon (3M 3365/10 or generic UL2651) —
the AVR-ISP shape, the deepest-stocked IDC system there is. Pricing
fetched 2026-09-29 (LCSC @100): header C22385222 $0.069 + cable-side
socket C8373 $0.084 → **$0.31 of connectors per node**; the 2.0 mm
and 1.27 mm-pitch IDC systems run 2–4× that on thin stock, and the
1.27 mm system has no 28 AWG cable at all (0.635 mm ribbon is
30 AWG, a third off the power budget) — §1's cost driver outranks
the larger footprint. The dual-row IDC straddle lands odd conductors
in one row and even in the other, so the conductor order

```
UNREG, GND, 3V3, GND, A, GND, B, GND, 3V3, GND
```

makes row 2 a solid ground row with every conductor ground-flanked —
the datasheet G-S-G configuration behind the reach model's
102 Ω / 47.5 pF/m numbers
([docs/cable-reach.md](docs/cable-reach.md)) —
and quarantines UNREG at the cable edge, away from both data wires.
Both faces share one pinout by wire identity: pin 5 is the ring-A
data wire, pin 7 the ring-B one, whichever face you look at; naming
stays node-centric (RX_A/TX_A = this node's ring-A
receive/transmit). Two 3V3 conductors and five grounds give a
[power loop](docs/cable-reach.md#5-power-loop-drop--the-21-check)
of about 0.15 Ω/m. Power enters a
node from both directions — the power loop above. The header is **SMD
on the board's back side**, hand-soldered post-PCBA:
JLCPCB places the front only — single-side SMT keeps the Economic
tier (§6) — and the front stays flat as the enclosure-wall mount
face. No stocked SMD box header carries anchor pegs or hold-downs, so
the gull-wing joints alone take the mating load — unmating is
in-plane shear, the gentle direction — and the through-hole variant
(C2977596) stays in the parts DB note as the high-pull-force
fallback. The cable-side socket vise-presses onto the ribbon, no
crimp tooling. Friction fit is deliberate: connectors remain the
fragile element under test (§6) — the shroud only keys against
reverse insertion.

**Fault coverage.** The [watchdog](#4-node-watchdog--bypass) bypasses
only A. An MCU failure and a connector open use different recovery paths.

- Permanent connector open cuts both wires at one boundary. The packet
  model covers a stable cut. Firmware and bench validation remain open.
- Intermittent opens need a bounded retry and rejoin policy.
- A short on one data wire can leave the other wire active across the
  boundary. Verify this asymmetric case separately. Shared supply shorts
  fall outside the packet model.
- Dead MCU (no clock, outputs floating) — §4 charge-pump bypass on
  ring A; ring B lost at that node, coverage by A.
- Hung MCU — same path: keep-alive stops, bypass engages.
- MCU transmitting garbage (babbling idiot) — §2 containment
  (illegal-cell stop, frame-length cap), TIM1 brake kills both TX
  channels, §4 bypass follows.

Rejected:

- **Per-node switch only** — a connector open darkens every node
  downstream of the break back to the supervisor's drain; fails §1
  driver 2 outright.
- **Skip-one wires (N→N+2)** — whole-connector-yank coverage needs
  physically separate skip assemblies leaping a node: 2× pitch halves
  the §9 reach budget on the engaged path, and avoiding permanent
  double drive-loading costs +1 SPDT per node. Sharing the connector
  instead cuts coverage to single-contact faults. Equal-or-less
  coverage for worse mechanics.

## 4. Node watchdog / bypass

> This is the V003 bypass control. The [X035 experiment](docs/x035-node.md) tests whether the external bypass is necessary.

Decided: an **edge-sensitive charge pump** holds a normally-on analog
switch open; when the MCU stops strobing, the switch relaxes closed
and RX→TX bypass engages. The window-watchdog supervisor
IC candidate is rejected on cost/inventory (below). Both candidates
live as standalone subcircuits with ngspice testbenches:

- `circuits/watchdog-chargepump/` — **chosen**.
  [BAT54S](datasheets/BAT54S/)-class dual Schottky pump (Cp=22n,
  Rs=220, Cs=10n, Rb=47k, τ=0.47 ms) driven by a 20 kHz MCU keep-alive;
  its `sel` output drives the switch select.
- `circuits/watchdog-supervisor/` — the rejected TPS3430-class window
  watchdog, kept as the quantified record of what the money would have
  bought.

Switch: [SN74LVC1G3157](datasheets/SN74LVC1G3157/) SPDT (facts in
[its notes](datasheets/SN74LVC1G3157/notes/facts.md)). COM = downstream,
B1 = upstream — bypass is the default, sel low —, B2 = node TX. The
node's RX tap stays connected in bypass: a dead node keeps listening
(listen-only); bypass cuts TX only.

Requirement (unchanged): RX→TX bypass is the **default state**; the MCU
must actively deassert it. Semi-passive — no firmware in the bypass
path itself.

The standalone node simulation sweeps the UMW select limits of
0.99 V and 2.4 V. The separate watchdog benches use 0.99 V and 2.31 V.

- **Engage speed**: the [standalone node simulation](tests/test_node_capture.py)
  puts `sel` below 0.99 V in 0.48 ms when PD3 goes high impedance
  or stays low. If PD3 sticks high on a rising edge, Cp also feeds
  the pump diode and the crossing takes 1.66 ms. These are nominal
  simulations with a 3.3 MΩ pull-up on select. The test checks ring A
  continuity with the rail intact at both [UMW select limits](datasheets/SN74LVC1G3157/notes/umw.md).
  A broken bypass component or connector can still open the path.
- **Missed-pulse tolerance**: one dropped 50 µs keep-alive cycle droops
  sel only to ~2.5 V, still above the 2.31 V VIH edge — no spurious
  engage.
- **Glitch immunity**: the Rs·Cp input filter makes narrow (100 ns)
  glitches transfer nothing.
- **Accepted hazard**: a µs-wide *periodic* waveform is a false
  keep-alive (sel ~2.9 V with a Hi-Z dead driver, ~1.3 V mid-band with
  a stuck-low driver). Anchored in tb_glitch phase 2.

Window vs timeout — the window property is traded away on a
cost/inventory argument (JLCPCB, 2026-09-26): window-watchdog ICs are
not inventory-viable — TPS3430 $1.50 VSON-10, TPS3435 ≥$2.50, MAX6369
$1.92, each more than the CH32V003 itself ($0.29, §1) — and the stocked
timeout-only supervisors (TPS3823 $0.25, STWD100 $0.37) add nothing
over discrete. Candidate A is ~$0.01 of Basic-class discretes. What the
money would have bought, measured in candidate B's benches: one dropped
strobe costs only a bounded 1.51 ms self-recovering bypass blip (A
instead tolerates the drop silently and engages ~0.5 ms late when
strobes stop for real; B's timeout engage is 1.49 ms after the last
strobe); an early edge latches the fault ~0.2 µs after the offending
edge, vs A's analog droop; a 3.3 kHz glitch train after MCU death
cannot service the window (the first glitch resets the ramp unjudged —
engage slips to 1.70 ms — every later glitch is an early edge that
re-sets the latch); and the select output snaps rail-to-rail, with no
10 ns/V input-rate violation.

Known spec violation, accepted: A's slow sel ramp breaks the switch's
10 ns/V input-rate spec ([SCES424O](datasheets/SN74LVC1G3157/) §5.4) —
≤500 µA ΔICC while dwelling ~0.4 ms in the 0.99–2.31 V band, once per
fault event. A 74LVC1G17 Schmitt buffer on sel fixes it for one
Extended BOM line if the bench disagrees. Insurance on the node
board: a **DNP 74LVC1G17 footprint in the sel path, bridged by a
fitted 0 Ω** — the fix becomes a resistor swap, not a respin.

Power: bypass switch + watchdog run from the **always-on ring rail**,
not the per-node switchable rail — the 1G3157 has no Ioff /
partial-power-down spec. Shaped §3; still constrains the §6 test
board.

### 4.1 Fault detection and serviceability

Fault tolerance keeps the ring alive; detection and repairability make
failures findable and fixable. Per-node status LEDs, sized for field
diagnosis without instruments:

- **Power LED** — passive, lit whenever the node is powered
- **Working LED** — MCU-driven heartbeat; off (or blinking an error
  pattern) when firmware is hung/dead. Pairs with the watchdog: bypass
  engaged ⇒ working LED dark ⇒ the failed node is visually obvious
- **Per-connector status LED** — one per ring connector, showing link
  status on that segment (activity / no-signal / error, encoding TBD).
  Points repair at the exact failed segment or connector, which is the
  whole point of the bypass wiring.

Hardware note: per-connector status should ideally be driven by the
link/PHY hardware (comparator activity detect) rather than firmware
alone, so LEDs still tell the truth when the MCU is dead. GPIO/LED
count feeds the MCU requirements in §5 and the test board in §6 — on
the board these LEDs double as test observability, but they are a
product feature, not board-only debug.

Status-LED delivery on the node board: the four status LEDs are
**reverse-mount 1206 parts on the front** (XINGLIGHT XL-3216-FB series
— parts DB), emitting through routed holes in the PCB to the
**back — the connector side, where a viewer stands**. The LED pads
stay on the front, so single-sided assembly and the flat
enclosure-wall face are untouched, and the back's copper set stays
exactly the two segment connectors (§7 checklist). One series covers
all four positions; the per-connector link pair is the 570 nm
yellow-green (the series' 525 nm true green has Vf 3.4 V, undrivable
from a 3.3 V GPIO), and the working LED is the 588 nm yellow so the
roles stay visually distinct — red = power, yellow = working, green =
link. Layout-checkable (§7): each status LED sits over its routed
hole. The CI board's tiles carry the same roles in the series'
top-emitting siblings (parts DB `led-1206-*`) on the plain 1206 land
pattern: the bench board's viewer stands over the component side, so
light-pipe holes would shine the wrong way (`design/ci_tiles.py`,
datasheets/XL-3216).

Per-connector LED drive: **firmware-driven**, confirmed against the
hardware-activity ideal above — the watchdog plus working LED already
flag a dead node, and the CI board observes truth through
the §6 supervisor taps, so per-node activity hardware doesn't survive
the §1 cost driver. The two connector LEDs merge onto **one GPIO as
an antiparallel pair** with a shared series R: pin high lights
upstream, low lights downstream, Hi-Z dark, a kHz toggle lights both
at half brightness. That frees PC1 (an FT pin) and one resistor; the
cost is firmware encoding complexity and the loss of independent
steady states. The activity/no-signal/error encoding itself stays
firmware scope (the §4.1 TBD above).

## 5. MCU platform

**Use CH32X035 for the node.** Start with the
[CH32X035G8R6](datasheets/CH32X035/notes/facts.md) in QSOP28.
Two independent receivers let a relay hear the child while retaining
the parent link. The V003 multiplexer can miss a returning reply while
listening upstream. See the [routing experiment](docs/two-ports.md#one-forwarding-rule)
and [pin and DMA assignments](datasheets/CH32X035/notes/ports.md).

Keep QSOP28 for the node and eight-tile fixture. Of the
[seven X035 packages](datasheets/CH32X035/notes/ports.md#package-comparison),
it has the smallest body that preserves both default UARTs, external
reset, BOOT, two-wire debug and the full demonstrator payload. Eleven
unused leads reflect which functions WCH bonds out. The smaller TSSOP20
saves $0.0178 per node at the [listed LCSC tiers](docs/mcu-research.md#low-cost-candidates-for-simultaneous-reception)
but loses the USART3 pair, buzzer and diagnostic TX pins. QFN28
loses [independent hardware reset](docs/ci-program.md#individual-reset-options). Revisit C8T6 if
the payload needs more pins. Recheck the [assembly quote](docs/ci-quote.md)
before ordering.

Use the [CI supervisor](docs/ci-program.md) to program all eight G8R6s
over USB, one tile at a time. Keep direct recovery contacts on each
tile. Provide a momentary BOOTSEL button and parallel fixture contacts
for the supervisor.

The laboratory fixture serializes [programming and commanded cuts](docs/ci-program.md#attach-sequence)
in supervisor firmware. Keep the OE inhibit and local bleeds. Accept
the residual risk of unexpected local supply failure during programming.
Do not require independent power-loss detection for this operating mode.
Keep the stricter [external jig](docs/x035-debug.md#trace-contract)
as a separate option. Provide individual tile reset without cycling power.

Use USART2 on the left and USART3 on the right on each CI tile.
Measure clock acquisition, sustained relay cost, latch skew and the
effect of a stalled or unpowered neighbour. Start with the
[Schmitt receiver and 6b/8b trial](docs/x035-ac.md).
Qualify the fitted parts, timing and need for a bypass before release.
Include protection, supply parts and assembly in the per-node cost.
The V003 price cannot establish that budget.

Preserve the V003 captures, firmware and proofs as regression fixtures.
Keep X035 startup, pin headers and board outputs separate. Reuse the
[fault scenarios and supervisor tooling](docs/two-ports.md#what-carries-over).
The X035 requires two debug signals. Provide clock and bidirectional
data selection with isolation during tile power cuts. Qualify the
power-off interface before live cut tests. The eight-tile X035 CI board
is the bring-up board and the first custom fabrication. Revise the
capture and review the interface and layout before ordering. An optional
[stock board and probe](datasheets/CH32X035/notes/ports.md#optional-c8t6-evaluation-board)
can exercise programming and short-wire loopback in parallel. Bring up
one CI tile first, then two adjacent links, then the ring. Use the CI
measurements to design product-form nodes. Leave the V003 layouts unfabricated.

- **Supervisor MCU: RP2040** ($0.70–1.00, LCSC **C2040**, JLCPCB
  Extended) — PIO is the re-timing PHY engine and golden-reference
  transceiver for characterizing the CH32V003's analog-RX path; also
  ring supervisor on the test board (§6). Unavoidably QFN-56, so the
  X-ray fee is budgeted. Explicitly **not** the node part at ~3× the
  node budget (§1).
- **Toolchains** — GCC RISC-V for the node, GCC Arm for the supervisor
  and clang/LLVM for the host checks. Verify the instruction set,
  ABI, reset vector and memory map independently for each target.
- **Clock** — begin with the X035 internal oscillator. Test the
  [per-link timing budget](docs/two-ports.md#independent-link-clocks)
  over drift and temperature. The V003 PLL and duty-code margins
  apply only to the comparison build.
- **8051-class ruled out**: the freestanding-C++ decision (§8) needs
  GCC/clang and SDCC is C-only. The recalled sub-3-NOK Silabs part —
  most plausibly EFM8BB1 at launch-era pricing, per
  [docs/mcu-research.md](docs/mcu-research.md) —
  is excluded on toolchain grounds, not price. No current Silabs
  listing is sub-3-NOK anyway.

Full comparison remains in
[docs/mcu-research.md](docs/mcu-research.md).

V003 comparison requirements (retain as a checklist for
any future node-MCU revisit):

- Analog comparator (RX) — or a PIO/programmable engine that makes a
  comparator unnecessary
- Timer with capture or PCA for edge timing (RX decode / TX encode)
- Fast enough core/peripherals for the target bit rate
- Flash/RAM budget TBD
- Toolchain: GCC/clang (freestanding C++, §8) — 8051/SDCC excluded

Node I/O complement — peripherals a node may carry, and what each
demands of the MCU:

- Inputs: potentiometer (ADC), button / button matrix (GPIO, matrix
  scan pins), capacitive touch (dedicated capsense peripheral, or
  comparator/timer-based implementation), I2C accelerometer (I2C
  controller or bit-bang)
- Outputs: LED (GPIO/PWM), buzzer (timer/PWM)

So the MCU checklist grows by: ADC, enough GPIO for a small key matrix,
capsense capability (dedicated or constructible from the comparator +
timers), I2C, and a spare PWM channel. The test board (§6) should
populate nodes with a mix of these so protocol testing carries real
application traffic.

## 6. Test board

Use individual 0603 resistors for the [CI fixture](docs/x035-discrete.md),
including the UART pulls and input filters. Accept the extra placements
to avoid depending on stock of isolated resistor arrays.

> Retain the fault coverage goals. The existing tile, SWIO and scan wiring describe the V003 board. See the [X035 migration](#5-mcu-platform) before changing hardware.

Decided: **8 ring nodes + 1 supervisor** (supervisor = MCU or USB bridge
that can power-cycle nodes, inject faults, collect debug UART).
**Full fault injection**: per-segment open/short switches, per-node
power cut, keep-alive cut — everything scriptable from the supervisor so
test runs are fully hands-off (design below). Board-level overview:
[docs/ci-block-diagram.md](docs/ci-block-diagram.md) — the whole board
as blocks and wires, drawn from this section.

Dual role: the CI board is also the **demonstrator**. Beyond hands-off
test runs, it must show the protocol to a human — so the tiles carry
real human-facing I/O from the §5
complement: **all eight tiles, four input alternating with four output
around the ring** — a potentiometer and two buttons on input tiles,
LEDs and a buzzer on output tiles, the boundary tile an output tile —
with one exception: tile 6 trades its output payload for the
power-measurement chain
([instrumented-ci.md §12](docs/instrumented-ci.md#12-tile-power-measurement-chain))
— so test traffic
*is* application traffic (§5). Properties this exploits for demos: the
§4.1 status LEDs already narrate ring health visually, and the §2
vsync latch makes multi-node LED/buzzer patterns tear-free — a fault
injection live on stage (yank the boundary connector, watch the
bypass LEDs and
the ring carry on) is the demo. Constraint: the human I/O must never
be required for operation — every input is also drivable/readable
scriptably, so the hands-off CI role is unaffected by a knob being in
the wrong position. Board-design consequence: human inputs are
**overridable from the supervisor** (the fault-injection paragraph
below): the potentiometer's wiper goes through an analog mux so the
supervisor can substitute its own filtered-PWM voltage during scripted
runs (same injection pattern as the fault muxes), and buttons parallel
a supervisor-driven N-FET.

Board fabrication: the CI/test board is **4-layer** — the
fault-injection muxes and per-node debug plumbing want the routing
room, and the §1 cost driver doesn't apply to test infrastructure.
Node-board stackup settled separately (§9): **2-layer, 0.8 mm**.

[Compare placement, scan order and pin assignments](docs/ci-layout.md#before-each-routing-pass)
before each routing pass. The deterministic horseshoe placement supplies
the baseline. Select the layout on routed evidence and keep the chosen
mapping in the DSL. The **240 × 180 mm** outline stays below the
PCBA large-board threshold. The mechanical target is a nominal
300 × 250 × 100 mm ABS enclosure, pending selection of the actual case.

For the first CI revision, fabricate **five boards and assemble all five**
with JLCPCB Economic PCBA, top side only, with ENIG. The
[checkout quote](docs/pcba-research.md#ci-prototype-quote) fits the R&D
budget. Prioritize routing quality, test coverage and easy rework on this
board. Focus value engineering on recurring standalone node cost.

Fabricate the CI board first. Validate the eight node tiles on the bench
before fabricating the standalone node board. The standalone proof uses
two assemblies, single-sided placement, hand-soldered back-side headers
and pogo programming.

Assembly constraints:

- Minimize unique parts and reuse them across tiles. Standard charges
  feeder loading on both Basic and Extended parts.
- Keep single-side SMT and plain LEDs to preserve the Economic option.
- QFN packages incur a per-board X-ray fee — TSSOP CH32V003 (§5);
  RP2040 is unavoidably QFN.
- PCB fab minimum is 5 even when assembling 2 — spare blanks come free.
- VOEC-registered: Norwegian VAT settled at checkout.
- Fallback for anything JLCPCB can't stock: **PCBWay partial-turnkey**
  (1-pc MOQ, true consignment), at 2–4× the price.
- Third-party population is acceptable: consignment and Extended-line
  fees are just money — what the design avoids is hand-soldering
  jellybean passives ourselves at volume.

Consequence: **part selection is
inventory-driven** — prefer parts the assembler stocks; anything
outside their library costs setup fees or hand-soldering. The DSL
parts DB tracks assembler-stock status (§7).

Node programming: nodes program **post-SMT over SWIO** — the
CH32V003's single-wire debug on PD1 is the only way in (no factory
bootloader; [quirks.md](datasheets/CH32V003/notes/quirks.md)
§Debug), and PD1 is the pin map's one hard reservation. Flow:
JLCPCB places the front; each board then lands on a **pogo jig**
(the bela-lessons first-class deliverable) where a **WCH-LinkE** —
the official probe; clones hit flash-unlock walls (quirks) —
flashes the single node image plus the personality type byte where
a board carries one. The same session writes the option bytes
([flash-option-bytes.md](datasheets/CH32V003/notes/flash-option-bytes.md)):
**USER.RST_MODE=11b on every node** (NRST disabled — fresh parts ship
RST_MODE=10b with PD7 as NRST, and the pin map spends PD7 as the
ring-B OPP1 input; [quirks.md](datasheets/CH32V003/notes/quirks.md)
§GPIO) plus the personality **Data0** where a board carries one.
`minichlink -D` does the RST_MODE write over the WCH-LinkE; it
rewrites the option-byte region, so it lands before (or alongside)
the Data0 write, never after. Option bytes survive image reflashes,
so the §6 CI flash fan-out below never repeats this. **The programmer
powers the board**: brick
recovery is a power cycle through reset (quirks), so the jig's 3V3
comes from the WCH-LinkE, never the ring, and the board exposes a
**SWIO + GND + 3V3 pad strip** for it (§7 checklist). Positional
addressing (§2) means **no per-node-unique data** — one image,
no serial numbers burned; the factory UNIID (ESIG) is read at flash
time and logged against the handwritten unit serial (§7 checklist).
The back-side connectors go on *after* programming — the bela
rework-stage ordering.

CI flash fan-out: **the flash-busy time of all eight nodes must
overlap** — programming time dominates test time, and the
floor per node is silicon flash-busy, not transport: 256 fast pages
(64 B) at 2.4–3.1 ms each ≈ 0.8 s
([flash-option-bytes.md](datasheets/CH32V003/notes/flash-option-bytes.md)).
Serializing that busy time — one shared probe doing node after node —
puts ~7 s of dead time in front of test runs that themselves measure
in milliseconds. Mechanism: **one PIO SWIO channel through an analog
mux to the selected node**, pipelined round-robin — stream a page
(16 words ≈ 0.7 ms of wire), kick the page program, switch the mux to
the next node while the first is busy; poll the status registers
round-robin. Legal because SWIO has
no inter-packet timing requirement: the protocol is host-paced
(minichlink already inserts USB-scale gaps between packets), so the
mux may dwell anywhere between transactions. One channel keeps
~4 nodes' flash pipelines full (3 ms busy vs 0.7 ms wire per page);
with 8 nodes the wire becomes the bottleneck and total flash time is
≈ max(8 × 0.2 s transport, 0.8 s busy) ≈ 1.6 s — the requirement is
met, with QDM fast mode (§2.2) in reserve. The mux is a low-Ron
analog switch (74LVC1G3157-class, already a stocked BOM line;
analog switches are bidirectional, which half-duplex SWIO needs);
deselected nodes idle SWIO high on a **per-node 10 kΩ pull-up,
target side of each mux port**: the 003's internal weak pull-up
(35–55 kΩ, 45 typ — DS0 §3.3.9) holds DC with ~5× margin
against mux off-leakage (~6 µA worst case → 0.33 V droop) but is
soft against capacitive coupling from the seven other switching
channels, and the external resistor also covers the 002/4/5/6
variants whose SWIO mandates one (quirks). Bus-keepers rejected:
they hold *last state* on a line that must idle *high*, power up
undefined, and this rig power-cycles nodes for brick recovery — a
keeper latched low wedges SWIO. A second pull-up (4.7–10 kΩ) sits
on the mux **common port**: rise time after a turnaround release is
RC on the common net, and at HSI/3 = 8 MHz (T = 125 ns) the
internal pull-up alone (τ ≈ 1.4 µs on ~30 pF) is an order too slow.
Bench-verify on the CI board: deselected-port SDI false-trigger —
a node so triggered drives its own disconnected stub, harmless
until reselected, recovered by session-start resync. PIO bitbang
proven by PicoRVD (quirks §Debug). Per-node power switching (brick recovery)
is required regardless. Live SWIO debugging is single-target by
nature: the mux simply **parks on the DUT** for the GDB session, no
switching overhead. Caveat for live-ring debugging: halting a node
starves its watchdog, so the §4 bypass engages around it — the
designated debug DUT below carries a defeat bit for exactly this.
Programmer tooling (minichlink-class) joins the flake with the node
firmware.

CI control plane ([docs/scan-plane.md](docs/scan-plane.md) — settled
design: topology, bit maps, POR discipline, SWIO mux pick): **all slow
control and observe on the CI board is one daisy-chained shift
register with a global latch/capture clock** — 11 × 74HC595 control
stages (one per-tile slice, three supervisor-side aux stages; 79 bits:
mux selects, per-node power switches, fault-injection switches,
human-I/O overrides, the SWIO tree select — the measurement tile's
slice drives only its power-cut bit, seven outputs spare) plus 2 × 74HC165 observe
stages (per-tile `sel` and `3V3N`). Five RP2040 pins (clock, data out,
data in, commit, /OE) drive the whole board; chain length scales with
the fault-injection complement instead of consuming GPIO, and every
actuator is one bit — no I2C addressing, no bus contention, fully
deterministic. Reset state is a **constructed all-zeros** (the 595
storage register has no silicon POR state): /OE held high with
pull-downs defining every control line until firmware shifts and
latches the zero word — those levels are the reset-state equivalence
proof's inputs.

The [protected X035 board](docs/x035-delay.md) retains the frame with
eleven HC594 control stages and two SN74HCS165DR observe stages.
Each tile rail and watchdog selector feeds its Schmitt input through a
separate 10 kΩ resistor to limit injection during supply loss.

Fault-injection design
([docs/instrumented-ci.md](docs/instrumented-ci.md)
— the transform list the transform machinery encodes and the CI
capture consumes): every segment wire gets a scriptable four-state
injector — pass / open / short-to-GND / short-to-3V3 — built from
three SN74LVC1G3157 SPDTs (one series break, two 470 Ω-legged
shunts; every latched bit pattern is electrically safe, no
interlocks), placed once per segment on the intra-board copper at each
tile's downstream boundary — the measurement tile
([instrumented-ci.md §12](docs/instrumented-ci.md#12-tile-power-measurement-chain))
excepted: it carries no injector, leaving its downstream segment the
ring's one uninstrumented segment — plus the same on the supervisor's
originator port. Inter-tile segments are board copper, not cable —
the one exception is the supervisor→tile-0 segment (the boundary
node's RX segment), which carries a §3 connector pair: the demo's
yankable connector and the cable-reach bench's insertion point
([docs/cable-reach.md](docs/cable-reach.md)) — long 3365 reels
substitute for the short jumper, with far-end overshoot measured on
the boundary node's PIO taps.
**V003 per-node power cut** uses a P-FET high-side switch (AO3401A-class)
splitting the tile's 3.3 V into an always domain (bypass switch,
injectors — the §4 no-Ioff constraint) and a node domain (MCU, status
LEDs, payload); it doubles as the brick-recovery power cycle. The
**clock-kill fault class does not exist on this node** — HSI-only
(§5), NRST option-byte-disabled at provisioning
(above; [quirks](datasheets/CH32V003/notes/quirks.md)) — and resolves to the
power cut (dead), a series switch on the keep-alive strobe (hung:
watchdog bypass engages with the MCU alive and observable), and SWIO
halt on the debug DUT. Control rides the shift-register plane under
one invariant: **bit 0 = the plain-board state on every control
bit**, so the reset-state load is all-zeros — these levels are the
reset-state equivalence proof's inputs. Human-I/O overrides: the pot
wiper through a 3157 substitution mux (supervisor drives filtered
PWM), buttons paralleled by 2N7002-class N-FETs (optocoupler
rejected — the board is common-ground). The boundary node's four
taps (`opa_p`, `TX_A#b` post-injector, comparator-out, RX_B after Rbr) carry **no series
resistors** — stimulus drives against the segment's existing 470 Ω —
and the watchdog-defeat bit is a 3157 shunt forcing `sel` high. The
doc also carries the residual register (every reset-state difference
from the plain node, enumerated and budgeted) and the bench-verify
list.

Board power and host link: one **USB-C receptacle** is both the power
inlet and the supervisor's host link — the HCTL HC-TYPE-C-16P-01A
(LCSC C2894897; Extended tier, no Basic USB-C receptacle exists). 5 V
in with CC sink pull-downs only (5.1 kΩ Rd ×2), no PD negotiation.
The [CI supply screen](docs/ci-supply.md#dc-limits) leaves host current
and regulator headroom open for the eight tiles, RP2040 and scan plane.
The [X035 supply](docs/ci-supply.md#x035-dc-budget) uses TI TLV1117LV33DCYR
(LCSC C15578, SOT-223). Feed its input through the
[latch-off eFuse](docs/x035-efuse.md). Unplug USB to clear a thermal
latch. Green indicates supervisor power and red follows the fault output.
On the X035 CI board, use [TPS22919 switches](design/x035_tps.py)
with active-high `POWER_ON` bits and 10 kΩ pull-downs. Disabled scan
outputs and a committed zero word both request all eight tiles off.
After USB configuration and source budget checks, start one tile at a
time and require rail recovery before starting the next. Check
[plug-in current](docs/x035-usb.md#plug-in-current) separately.
The V003 control uses AMS1117-3.3 (C6186).
The **3.3 V regulator** feeds the ring rail and all board logic. The architecture is Raspberry
Pi's own: the RP2040 board-design app note's minimal reference design
is the same USB-5 V → 1117-family LDO → 3.3 V rail
(`datasheets/RP2040/notes/power-design.md`, AN §2.1.1). The §2.1
unregulated payload
rail is **omitted on this board**: no 5 V copper past the regulator
input. The power tree is captured in the DSL (`design/ci_power.py`;
the V003 ceramic-vs-tantalum output-cap mismatch and its bench-verify
obligation live in `datasheets/AMS1117/notes/quirks.md`; the per-tile
3V3/3V3N split stays the board capture's transform). The receptacle's
D+/D− wire to the RP2040's USB (it keeps its 12 MHz crystal for
exactly this, §5 — series termination and ~90 Ω differential routing
live at the RP2040 end, `datasheets/RP2040/notes/power-design.md`
AN §2.4.1), so one cable is power, host channel, and debug
transport uplink. The per-node
power-cut switches of the fault complement sit between the rail and
each tile — P-FET high-side per tile (above), so the bypass switch
and the fault injectors stay on the always-on rail per §4 while the
MCU domain is cut.

Runtime debug transport — **settled.** The node's hardware USART TX
(PD5, TX-only — the pin map's `debug_tx`; RX stays unwired) feeds a
**second 8:1 3157 tree ganged to the flash tree's `SWIO_A2..A0`
selects** ([docs/scan-plane.md](docs/scan-plane.md) §5), its root on a
dedicated RP2040 GPIO sampled as a PIO UART RX. Collection is muxed —
one node at a time — which suffices: reports are rare, frames are
tiny, and parking the combined select on one tile *is* the "watch this
node" case. Encoding is dictionary-based (defmt-style): format strings
interned in a non-loaded ELF section, the wire carrying the record
address plus raw binary arguments, the host decoding against the ELF
as the string table — no strings or formatting code on the target
([code-std-cpp.md#1-language-and-toolchain](code-std-cpp.md#1-language-and-toolchain)'s
no-strings rule), and a `consteval` format-string parse makes
placeholder/argument mismatches compile errors. Discipline is
**emit-and-forget, best effort**: TX-only means no downlink to ACK
with, so nodes emit blind and a burst that lands while the tree sits
elsewhere is lost. The §4 `lib::verify_failed` wiring point reports
over this channel; when a specific node's state must not be lost,
SWIO memory reads (halt + program buffer — sdi-debug notes) drain it
directly, GDB being the reliable channel of last resort. Debug output
is a development convenience, never required to be ring-timing-neutral.
CI board only: no connector, no pogo — the transport is intra-board
copper; the standalone node board keeps PD5 NC (§9's payload-terminal
question is untouched) and the programming jig is unchanged. The
supervisor pin map's 8-GPIO reservation is reclaimed — the transport
costs one GPIO (the tree root) and zero scan-chain bits. Rejected:
eight dedicated RX pins (spends 8 GPIO and PIO state machines on
simultaneity nothing needs); bit-banging PD1 into the flash tree (PD1
re-use is the documented brick recipe, and UART low phases mimic the
SDI wire protocol's pulse-width encoding —
[quirks](datasheets/CH32V003/notes/quirks.md) §Debug); a shared
open-drain bus (§2's positional addressing gives nodes no identity to
arbitrate with, and a faulted node wedges the very channel whose job
is reporting faults); scan-observe-only (the assert report needs a
real channel). The
segment connector is settled (§3) — and stays deliberately fragile:
it is the failure mode under test.

Instrumented boundary node: the ring node adjacent to the supervisor —
first/last, where the supervisor closes the ring — is **extra wired to
the RP2040**. Both of its ring segments (the node's RX
tap and its TX output) land on RP2040 GPIOs, so the supervisor's PIO
runs as a **logic analyzer / bus debugger on that node**: at the
125 MHz sysclock that's 8 ns resolution (~156 samples per 800 kbit/s
cell), DMA'd into the RP2040's 264 KB SRAM for deep captures. The
supervisor sees exactly what the node saw vs what it re-emitted —
per-hop latency, re-timing fidelity, decode errors under fault
injection — which is the measurement half of its golden-reference role
(§5). GPIO8 also provides glitch stimulus. GPIO10 observes comparator
output and GPIO11 observes ring B after Rbr. Keep GPIO11 input-only
with pulls disabled, including during power cuts. The working LED
stays local. Taps must be short stubs — probing must not
deform the segment under observation (a §7 layout-checker contract).
The §1 cost driver doesn't apply: this is test infrastructure.

The instrumented boundary node is also the **designated debug DUT**:
a live SWIO session parks the flash mux on it, and the two segment
taps are already on RP2040 PIO, so one node gets the full loop — GDB
halt/single-step *and* logic-analyzer capture of
what it received vs re-emitted, with the same pins able to inject
crafted stimulus at its RX while stepping. To make halting useful it
carries a **watchdog-defeat bit** in the shift-register chain: while
set, an override holds the §4 bypass switch in the node-active
position, so a halted or single-stepped node stays electrically in
the ring instead of being bypassed on watchdog timeout. Default is
watchdog-in-charge; the defeat bit is a debug-session tool.

Silkscreen documentation: the CI board is self-documenting at the
bench — **connector pinout voltages and test-point labels printed on
the board** (e.g. `3V3`, `5V`, `GND`, `TP12 ring-seg-3`), so probing
never requires the schematic open on a second screen. Layout-checkable
(§7): every connector and test point carries a silkscreen label.

## 7. Design-capture DSL

Decided: **home-rolled DSL** (not SKiDL). The DSL is the single source
of truth for:

- Schematic (→ KiCad netlist; layout done in KiCad)
- Constraint / property checks
- Firmware pin and register headers
- Analog simulation netlists (ngspice)

Rationale: owning the IR makes multi-target codegen and property
verification straightforward; a KiCad/SKiDL-format emitter is just one
backend. Package scaffold: see §8 tooling.

DSL shape (from the initial design interrogation):

- **Separable, pretty-printable IR.** The IR is a real data structure,
  dumpable and diffable; its printed form is for humans — it does not
  need to round-trip back into DSL source.
- **Checks run as a validation pass** over the finished IR
  (capture → check → emit), not at connection time. Structural
  invariants (unique references, a pin on at most one net) still raise
  at construction — they are not checks but what makes the IR
  well-formed.
- **Instrumentation is a transform pass, not a second capture.**
  Test-board instrumentation (series inserts, shunts, taps,
  substitutions) is declared as data and applied by
  `src/oparroy/dsl/transform.py` to the hierarchical capture — after
  instantiation, before check — flattening each matched tile instance
  in place and rewriting its nets. Every part and net the engine
  creates carries a `Provenance(transform, base)` tag that survives
  flattening and renaming — the input of the **reset-state equivalence
  proof** (`src/oparroy/dsl/equivalence.py`):
  `check_equivalent(base, instrumented, plan, …)` proves the
  instrumented board in reset state reduces to the plain board (series
  elements to wires, shunts absent, taps high-impedance, the anti-drift
  bijection over base parts and nets), per tile and composed upward,
  with every residual enumerated as data against a budget citation —
  electrical magnitudes from the parts DB (`PartRecord.residuals`),
  geometry residuals emitted as layout-checker obligations
  (`docs/instrumentation-equivalence.md` §2/§4, Q3/Q5 settled).
- **Plain function-call API, HDL-instantiation flavor.** Named
  connections, no operator overloading, no implicit global circuit.
  Sugar only if the call style proves tedious in use.
- **References are explicit instance names.** A part's refdes is given
  at capture (`circuit.part("Rs", ...)`), like an HDL instance name —
  no auto-assignment scrambling references when a part is inserted
  (SKiDL's pain), so pcbnew's ref-matched netlist import stays stable
  across source edits.
- **KiCad library integration is mandatory.** Symbol/footprint
  references validate against KiCad's actual libraries (provisioned via
  the flake) — without that, pcbnew ingest can't be trusted.
- **Lean on KiCad's own code where possible**. When both the DSL and
  KiCad can do a job, drive KiCad rather than re-implement it: every
  line we don't write is a line we don't maintain against KiCad
  releases. KiCad is the merge engine between generated and hand-edited
  artifacts — ref-matched netlist import for connectivity, Board
  Setup's Import Settings from Another Board for constraints; the DSL
  emits and audits. The Import Settings step is itself scripted:
  `src/oparroy/dsl/pcb_merge.py` drives the same merge through
  pcbnew's SWIG API, run in the project venv — the dev shell puts
  nixpkgs' pcbnew on `PYTHONPATH` and the project pins the same
  Python 3.14 it is built for
  (`python -m design.node_board --apply DIR`), keeping layout and
  GUI-authored project state intact while re-imposing the emitted
  constraints.
- **The pipeline is not one-way**. Between capture and pcbnew sit
  **footprint assignment** and **annotation** as explicit, repeatable
  stages — annotation re-runs during layout so numbering
  ends up reflecting physical placement (KiCad's geographic annotation
  is the norm). Capture names stay the stable identity (the explicit
  instance names above); annotation maps them to placed refdes, and the
  DSL accepts pcbnew's back-annotation rather than treating emission as
  a one-shot export.
- **Footprints default per part class, overridable per instance**.
  Declaring a footprint at every instantiation is too verbose: a part
  class carries its default footprint in the capture, and later stages
  (assignment, the parts DB) may override. ICs bind
  their package at capture — the package decides which pins physically
  exist, so it is never a late-stage decision. The checker's
  missing-footprint error applies to the **post-assignment** IR: class
  defaults resolve during capture, so a part reaching `check` without a
  footprint has neither default nor assignment — that is the error.
- **Typed jellybean parts, strings for the rest**. Common passives and
  transistors get real Python classes — `Resistor`, `Capacitor`,
  `Diode`, `Nfet`, `Pnp`, `Npn`, … — so the type checker and
  autocomplete do the work stringly-typed declarations can't.
  Classes accrete as captures need them (YAGNI — no speculative zoo).
  One-off parts stay string-declared, but **declared in one place and
  instantiated elsewhere**: declaration is data, instantiation is
  wiring. Instantiation is **keyword-only**: positional arguments are
  a pin-swap factory (the BAT54S x/sel swap, found in review, is the
  proof). Pin names are the keyword names —
  `Diode(*, cathode=sel_net, anode=x_net)` — so construction *is* the
  wiring: no separate `connect` call for typed parts, and the type
  checker and autocomplete cover declaration and connection alike. Sole
  exception: `Resistor` and `Capacitor` may take their value
  positionally — one unpolarized value carries no orientation risk;
  `CapPol` and anything else with direction-sensitive pins, never.
  Enforced with `*` in the class signatures.
- **Multi-unit packages mirror KiCad's unit model**. KiCad encodes
  multi-unit symbols as `<Name>_<unit>_<style>` subsymbols: unit 0 =
  pins/graphics common to all units, style 1 =
  normal body / 2 = De Morgan (graphics-only for us), and each unit's
  pins carry **physical package pin numbers** — the LM2902 is four
  op-amp units plus a separate power unit; the BAT54ADW is four diode
  units whose *shared anode pins appear in several units*. eeschema
  places units independently (U1A, U1B, …; unplaced units don't
  exist), and the netlist export flattens to refdes + physical pin
  numbers — pcbnew never sees units. The DSL mirrors this: `Symbol`
  preserves unit structure (see below), a placed part instantiates a
  **unit subset** (default: all — today's behavior), unplaced units
  materialize no pins so the unconnected-pin
  check stays clean, and a physical pin shared by several placed units
  sits on one net (KiCad ERC's own rule) — structural in the IR,
  where a physical pin number is one `Pin` that can sit on only one
  net. Package-as-one-part
  stays right for units used as a single element: the BAT54S series
  pair is a single unit in KiCad's own library, which is exactly the
  `Bat54s` typed-class choice.
- **Computed values carry slack**. A computed value (divider ratio,
  filter corner) is a spec — target plus tolerance — not a number:
  `Part.value` takes a `ValueRange` next to a plain string, the parts
  DB's records declare each bin's stocked E-series grid
  (`PartRecord.bin`, a `ValueBin`), and the solve pass (capture →
  solve → check → emit) resolves every spec to a stocked literal —
  the VDD/2 divider comes out of the 10k bin, never an unsourcable
  irrational value — reporting each pick's achieved error against the
  spec. A divider whose *ratio* is the spec, not any one resistor, is
  a `DividerSpec` placed as two sibling `DividerHalf` markers
  (`spec.top()`/`spec.bottom()`; one spec per divider, the halves
  siblings in one capture): the solve pass resolves the pair
  jointly, meeting the ratio, Thévenin output-impedance, and
  standing-current constraints with one bin pair and reporting all
  three achieved figures. A value that depends on the circuit — the
  LED's series resistor, sized from the rail it runs on — is a
  `Generator`: a capture-declared function `solve` evaluates over the
  finished IR with a `SolveContext` (the generating part, its owning
  capture, and `rail_voltage(net)`). Rail voltages are declared with
  `Circuit.power_domain(..., voltage=...)`; `rail_voltage` follows
  instance bindings outward first, so a block sizes from the supply its
  parent actually binds, and falls back to its own declared rail
  standalone. The returned literal or `ValueRange` replaces the
  generator in place and resolves like any authored spec, reporting its
  achieved error the same way. Construction stays plain Python —
  generators run as a pass over the finished IR, never interleaved with
  construction (PolymorphicBlocks' `IntLike` interleaving is the
  anti-pattern). `check` and the netlist emitters reject a surviving
  spec — generator included — so the pipeline order is enforced, not
  conventional.
- **Captures live in a new `design/` tree.** `circuits/` keeps benches
  and device models until the bench DUTs are ported and the DUT `.cir`
  files retire.
- **Human review.** Inspect the [bundle report](docs/dsl-reference.md#emitters)
  before flattening. Expand a bundle to trace each member through the
  parent net to its local port names and declared directions. Highlight
  renames for review. A name change alone cannot prove a wiring fault.
  Keep `to_dot` for flat connectivity. For small circuits, match the DSL
  topology to a [schematic layout template](docs/prior-art-schematic-gen.md#4-layout-templates).
  The DSL owns parts, values and connectivity. The template owns their
  placement and orientation.

Landed: the DSL core in `src/oparroy/dsl/` — `ir.py`
(parts/pins/nets/circuit + pretty-print), `check.py`
(validation pass: connectivity, footprint existence and symbol
footprint-filter match, power-driver rules with KiCad's own
power-symbol convention — a `power:`-library pin marks its net
driven), `kicad_emit.py` (the
s-expression `.net` pcbnew imports; byte-identical emission —
sorted iteration, content-derived UUID tstamps, no dates or paths;
power symbols excluded like eeschema's own export),
`dot.py` (Graphviz dump), `kicadlib.py` + `sexpr.py` (KiCad 10 library
access, `extends`-aware), `parts.py` (typed jellybean parts —
`Resistor`/`Capacitor`/`Inductor`/`Bat54s`, keyword-only pin wiring at
construction, class-default footprints per bin), `values.py` +
`solve.py` (house-style SI literals, `ValueRange` specs, E-series
`ValueBin`s, and the pass resolving specs to stocked literals). Proven by
`design/watchdog_chargepump.py`:
the §4 charge pump captured on typed parts against the
nix-provisioned KiCad
libraries, golden netlist in `tests/golden/` (byte-identical across
the typed-parts migration), 92 pytest cases green.
Not yet proven: a real pcbnew netlist *import* — the golden format is
pinned, the ingest is exercised when the first board enters layout.
The KiCad application joins the flake, pinned to the library version
the DSL validates against, so pcbnew ingest and layout cannot drift
from the validated libraries.

Subcircuit composition: hierarchy is capture-time structure,
**flattening is a pass** — `subcircuit.py`
(`Subcircuit` base), `Circuit.port` (a net marked as interface, exempt
from the dangling-net checks), `Circuit.instance` (captures the child
per instance and binds every port by keyword; unknown or unconnected
ports raise at capture), `Circuit.flatten` (instance names prefix part
references and internal nets — `WD1/Rs`, `WD1/x` — while port nets
merge into the net their instance bound; explicit names at every level
keep refdes stable across source edits). `/` is the hierarchy path
separator and is rejected in instance names, part references, and net
names alike; unbound (top-level) ports keep their interface flag
through flattening, so the dangling-net exemption survives the pass.
Hierarchy survives flattening
as metadata: `Part.path` feeds real `sheetpath`s in the KiCad netlist
with content-derived tstamps — the channelization hook. Check and the
emitters flatten implicitly and report hierarchical paths. The §4
watchdog is the first subcircuit (`design/watchdog_chargepump.py`); the
8-instance proving case runs in `tests/test_dsl_subcircuit.py`.

Port arrays and bundles: the interface scales past scalar ports.
`Circuit.port_array` declares a width-fixed vector
(`led[0]`…`led[7]`) bound element-wise at instantiation — a width
mismatch raises at capture (button matrices, LED arrays); elements may
also bind individually by name. `Circuit.bundle` groups *existing*
nets under member names — the §3 connector pinout as one connectable
unit. Members name wires, not node functions (`a` is the ring-A data
wire on pin 5 of both faces), so two faces join member-to-member; the
power nets alias into both faces' bundles, and a port reached through
two groups must resolve to one parent net — conflicting bindings
raise. `BundleConnector` (parts.py) is the connector block: the
member→pin-number mapping is class data, and `pin_map` values widen to
tuples for a member owning several pins (the §3 ground row and the
doubled 3V3). `design/segment.py` carries the §3 pinout
(`segment_ports`) and the connector block itself (part and footprint
settled in §3). Both group forms expand to scalar port bindings at
instantiation: flattening, checks, and emitters see plain nets only.
One checker fix rode along: footprint filters match against
the full `Lib:Name` as well as the bare name, so KiCad's lib-qualified
filters (`Connector*:*_1x??_*`) work.

Port directions and chains. Declare signal flow relative to the child
with `direction=PortDirection.INPUT`, `OUTPUT` or `INOUT` on a port or
port array. A bundle exposes each member's direction. Electrical ranges
remain independent. A port without a direction still supports ordinary
`instance()` bindings.

The [segment interface](design/segment.py) carries A forward and B back.
Both faces share the power rails. With the three bundles declared, wire
a pair in traversal order as in the [capture test](tests/test_dsl_bundles.py).

```python
board.chain(
    {"N0": Node(), "N1": Node()},
    (upstream, link, downstream),
    through=("upstream", "downstream"),
)
```

Each stage takes consecutive links. Scalar ports run from input to output.
Each bundle wire keeps a consistent direction through every stage,
including reversible taps. A shared port aliases both faces throughout.
Repeat the first link at the end to close a ring. Reusing an intermediate
signal net or crossing A onto B raises at capture. The call leaves no
instances behind on failure.

ngspice emitter: `spice_emit.py` (`emit_spice`) is the
simulation-netlist backend over the flat IR. It emits the DUT
as a `.subckt` with ports in declaration order; stimulus and `.meas`
assertions stay in the external bench decks (`circuits/**/tb_*.cir`) —
the DSL emits the circuit, benches drive it — so a capture whose ports
match a hand-written `circuits/` interface drops into the same benches
unmodified. Spice bindings are ad hoc until the parts DB
owns them: a symbol-keyed table (R/C/L two-pin primitives, the BAT54S
series-pair expansion) plus caller-passed `.model` definitions, a
part's value naming its model as in a hand-written deck. External
device-model subcircuits (the hand-written `circuits/lib/*.spi` —
`ch32v003_tx_pin`, `sn74lvc1g3157`, …) instantiate as sim-only `Sim:`
parts (`sim.py`'s `SimSymbols.subckt()`), emitted as X-elements with
nets in the registered port order and the instance's `params=` mapping
as the deck's `params:` tail; the caller's `includes=` carries the
`.include` lines and `params=` the DUT's own `.subckt` tunables, so
benches sweep them via `alterparam` exactly as against a hand-written
DUT. Emission is
byte-identical like the KiCad emitter's, hierarchy flattens implicitly
(ngspice
accepts `/` in element and node names verbatim), and element names
keep the ref, gaining a kind-letter prefix only when flattening hid it
(`WD1/Rs` → `RWD1/Rs`).

The DSL captures are the single source of truth for the simulation
DUTs: `design/phy_segment.py` and `design/watchdog_chargepump.py` are
regenerated at build time (`circuits/meson.build` custom_targets via
`scripts/spice-emit`), and `scripts/sim-run`'s mirror mode drops the
emission next to the unmodified bench decks — the hand-written
`phy-segment.cir`/`watchdog-chargepump.cir` are retired. Equivalence
is proven and pinned in pytest (`tests/test_phy_segment_benches.py`,
`tests/test_watchdog_supervisor_benches.py`):
the benches pass against the emission *and* reproduce the §2/§4
measured numbers (decode margins, noise error, watchdog timings)
within tolerance. The window-watchdog model (`wd_window`) is pure
behavioral modeling of a TPS3430-class IC — a device model, not a
circuit — so it lives in `circuits/lib/wd_window.spi` hand-written,
like the other lib models.

[Parts DB](design/parts_db.py) records carry physical pin ranges in
`PartRecord.pin_limits`. Bind the record with `PartsDb.bind` to check each
fitted pin against other pins and port declarations on the merged net.
A finding names the receiving pin (for example `CORE/U1.6`) or port.
The AMS1117 output assumes regulation. The WCH VDD ranges cover base
operation. Declare tighter peripheral requirements on the supply port
when needed. See [X035 supply limits](datasheets/CH32X035/notes/power-reset.md#supply-envelope).

Port limit ranges and waivers: typed ports carry electrical limit
**ranges** — `Circuit.port(..., source=…, sink=…)`
taking `Limits(voltage=Interval, current=…)` — and the validation pass
checks **interval containment** over every net's declared endpoints: a
sink's acceptable range must cover the connected source's output range
(a PolymorphicBlocks steal), so tolerance stackup becomes checkable
data. Voltage is checked when declared, current when both
sides carry it; an undeclared side is no data, not a finding. Grouping
per net — not per binding — covers sibling instances wired
port-to-port through a plain net, the common board-level case. The
check runs over the instance hierarchy before flattening, so findings
and waivers address hierarchical paths (`WD1/ka`). **Waivers are
capture data** — `Circuit.waive(check, path, reason=…)`, never
comment-style suppression: a waived error degrades to a `WAIVED`
finding (visible in the report, not erased, not blocking) and a waiver
matching nothing warns as stale. A waiver declared inside a
subcircuit is relative to it; instantiation prefixes the path.
`design/watchdog_chargepump.py` declares the first contracts (`ka`
accepts 0..3.6 V, `sel` drives 0..3.3 V).
`Circuit.port_array(..., source=…, sink=…)` applies the same limits
to each element independently. Bundle members alias their nets and
retain each member's limits. Declare separate scalar ports for a
bundle with different limits on each signal.

Parts DB: `parts_db.py` holds one record per part — LCSC number,
JLCPCB Basic/Extended tier, a stock snapshot with its as-of date and
source, the KiCad symbol/footprint pair, the spice model binding, and
the datasheet pointer into
[`datasheets/`](datasheets/README.md) — the §6
inventory-driven-selection view as data. Selection is **constraint
filtering over the table**, not lookup: a `PartFilter` is refinement
data (kind, tier, area bounds, an allowed-footprint set, exclusions, a
required part, an in-stock constraint) composing conjunctively, so
assembler-stock status is a column *and* a checkable constraint.
`PartsDb.bind` turns a record into a typed part class — the record
owns symbol/value/footprint — so captures draw their bins from the
table (`design/parts_db.py` binds `R0603`/`C0603`; capture-specific
parts bind at the capture site) instead of re-declaring footprint
pairs per capture, retiring the earlier ad-hoc bin classes. A generic
bin record carries its board-used values as `ValueSource` rows
(literal → concrete LCSC/tier/stock, audited by the stock check),
while values outside the bin's solver grid or tier (`0R`, the
Extended 27 Ω USB series pair, the 82 mΩ shunt) get dedicated
records; the bin stays the solver's grid, never a purchasable line.
`PartsDb.check_stock` is the freshness audit: stale snapshots,
never-queried parts, unverified tiers, and stock-outs surface as
warnings (`python -m design.parts_db`); the per-capture
unsourcable-part gate is open work. Given the local feed overlay cache
(`~/.cache/oparroy/stock-cache.sqlite` — the user cache home, so git
worktrees share the mirror), the audit is machine-sourced: a
committed snapshot older than the cache's feed snapshot is stale, a
tier disagreement is drift, an LCSC number the feed does not list is
flagged. The refresh tooling (`python -m oparroy.stock fetch` /
`diff`, `src/oparroy/stock.py`) mirrors the kicad-jlcpcb-tools SQLite
feed — no JLCPCB API, one bulk download
([konnect-lessons.md §4](docs/konnect-lessons.md#4-jlcpcb-catalog-without-the-api)) —
into that cache and emits *proposed edits* to `design/parts_db.py` as
a unified diff; the data-as-code file stays hand-authored and the
script never rewrites it, and the feed never replaces a newer
hand-verified snapshot. Stock numbers are as-of-dated
snapshots with provenance, never live data — re-query JLCPCB before
ordering. Value specs (`ValueRange`, `DividerSpec`, and
`Generator`) resolve against these bins in the solve pass between
capture and check (§7), with generators computing their spec from
circuit context first.

Firmware pin maps: `pinmap.py` — pins are requested by function
(`gpio.request("keepalive")`), pads bind late as
refinement data (`gpio.bind(keepalive="PD3")`), and the one
authoritative table feeds both consumers: `emit_pin_header` (the
freestanding-C++ header — `constexpr` pads plus peripheral-channel
constants, [code-std-cpp.md#6-constants-and-configuration](code-std-cpp.md#6-constants-and-configuration) style) and `check_pin_map` (the §5
GPIO-budget check: the bound pad carries every used signal, one
function per pad, reservations honored, requests + reservations inside
the chip's GPIO count). Chip data (`Chip`/`Pad`) is datasheet-derived —
the CH32V003F4P6 table covers the default alternates only (DS0 §2.1,
[gpio-pinout.md](datasheets/CH32V003/notes/gpio-pinout.md)); AFIO
remaps are refinement room, added when a binding needs one.
`design/node_pins.py` is the node table — 16 function requests plus the
SWIO reservation = **17 of
18 GPIO, PC7 spare**, verifying §3's "~16–17 of 18" at pin-map time as
§3 predicted — and `firmware/node/pins.hpp` is the generated
header, byte-pinned by `tests/golden/node-pins.hpp` and compile-proven
on both toolchains (`firmware/node/pins.cpp`: host clang + rv32ec
GCC). Regeneration stays a manual step
(`python -m design.node_pins > firmware/node/pins.hpp`); meson
`custom_target()` wiring lands with the first consumer (the node
firmware). The table's third consumer is the node capture itself:
`design/node.py` binds its MCU pads from `capture().assignments`
rather than hardcoding them — the drift that
motivated it (the capture had keepalive on PC4 and the LEDs on
PC7/PC5/PC6 against the table's PD3/PD0/PC0/PC1 — a fabbed board
would have kept the watchdog permanently strobed-out and dark) is
the proof that two pad tables cannot coexist.

Node board and the capture→layout stages: the ring node is captured
in `design/node.py` — CH32V003F4P6
(`design/ch32v003.py`: pins keyword-only by port name, power pins
required, the rest reported unconnected by name via the typed-part
optional-pins hook), the PHY front-end (`design/phy_frontend.py`:
SN74LVC1G3157 bypass with the RX tap on B1, VDD/2 threshold divider
from the 10k bin, ring-B protected RX/TX, 470 Ω + TVS footprint per
§7-checklist terminal, the §2 hysteresis fallback carried as DNP), the
§4 charge pump, the §4.1 status LEDs (power / working / per-connector),
an SWIO test pad, and the two §3 segment connectors. TIM1_BKIN (PC2)
is wired to the watchdog's `sel` — bypass engaging brakes both TX
channels (§2). `Node` is a subcircuit: the node board captures it
directly, and the §6 test board tiles it eight times. Between capture
and pcbnew sit the two stages this section promised: `assign.py`
(footprint overrides
as JSON data on top of the class-default bins, now shared in
`design/bins.py`) and `annotate.py` (capture names → board refdes;
prior annotations survive source edits; comp tstamps are keyed on the
new `Part.identity`, not the refdes, so pcbnew keeps matching by
timestamp across re-annotation; `annotation_from_pcb` folds KiCad's
geographic renumbering back out of `.kicad_pcb`). Typed parts grew
`Led` and `TvsDiode`. Golden: `tests/golden/oparroy-node.net`. Not yet
proven: real pcbnew ingest and the back-annotation join against a real
layout (the caveat above) — first layout is human work, and the §9
node-board stackup question settles at quote time.

Multipacking and component sockets: the multi-unit model above lands.
kicadlib preserves KiCad's unit
structure — `Symbol.common_pins` (unit 0, present in every placed
unit) and `Symbol.units`; `pins` stays the all-units view and
`Symbol.pins_for_units` resolves a subset. A `MultiUnitPart` subclass
declares the placed subset with typed per-unit pin names
(`unit_pins`); construction places but wires nothing — units wire
individually through typed handles (`connect(net, u1.unit(1).anode)`,
`Part.unit` returning a `UnitHandle`) or pack into component sockets.
The shared physical pin is one `Pin` in the IR, so the one-net rule is
structural: rewiring it to the same net (once per sharing unit) is a
no-op, a second net raises at capture, and a packing that would split
a shared pin across two nets raises at flatten. A component socket
(`Circuit.socket`, a `SocketSpec` subclass naming its protocol pins
and a standalone `default` typed part) lets a subcircuit declare it
needs a *part*, not just nets: the capture wires the protocol pin
handles like part pins, and the instantiating parent directs the
packing — `instance(..., D1=u1.unit(3))` packs the socket into one
unit of a parent-placed package (one unit satisfies one socket),
`D1=SomeDiode` directs the standalone part class, and an unbound
socket materializes as the protocol's default part under the instance
path (`CL0/D1`) at flattening. The subcircuit stays package-agnostic.
`Bat54adw`, `Diode`, and `DiodeSocket` are the first typed parts on
the model; proven in `tests/test_dsl_units.py` and
`tests/test_dsl_sockets.py` against a stub quad diode mirroring the
BAT54ADW shared-anode pinout, plus real-library unit-structure tests
(BAT54ADW, CD4066BE's switch+power units). **Caveat: packing across
the ring-A/B redundancy boundary reintroduces a single point of
failure** — two rings' diodes in one package share its pins and its
silicon. The DSL makes packing the
parent's directed, review-visible choice; it does not (yet) forbid a
cross-boundary pack — that is a checker-level rule for the capture
that needs it, not a socket-mechanism restriction.

Circuit organization: **functional circuits live in their own
subcircuit files** (e.g. the RC pulse watchdog is one file, one unit),
composed into boards — not drawn flat into a board schematic.
Each subcircuit carries **simulation unit tests**: standalone ngspice
testbenches asserting its contract (for the watchdog: bypass engages
within T of pulse loss, stays engaged through a single missed pulse,
does not false-trigger on line glitches). Subcircuits are the unit of
reuse, review, and test; boards are composition. Part selection note:
every part chosen must exist in the prototype assembler's inventory
(§6) — the DSL's parts DB should carry assembler-stock status per part
so constraint checks (§8) can flag unsourcable parts early.

Layout property checking: the constraint role extends to the
**physical layout**. Layout is drawn in KiCad, but the DSL *audits*
it: parse the `.kicad_pcb` (S-expressions, friendly to Python) and
assert layout-level properties the schematic can't express, e.g.:

- **Bypass-path independence**: the watchdog bypass route must not
  share copper/vias with node logic between RX and TX — the physical
  embodiment of "no firmware in the bypass path" (§4)
- **Placement contracts**: per-connector status LED adjacent to its
  connector (§4.1); supervisor/debug connectors at board edge
- **Mechanical contracts**: rounded board corners (non-painful
  handling — checkable as min corner radius on the edge-cuts layer),
  mounting holes for standoffs/"legs" with correct keepouts
- **Electrical geometry**: net-class width/clearance compliance, max
  segment trace length against the cable-reach budget (§9), keepout
  respect
- KiCad's own DRC stays authoritative for manufacturability; the DSL
  checker covers *project semantics* DRC can't know about. The DSL can
  also *push* constraints the other way — emitting the stackup and
  keepouts into the `.kicad_pcb` and the net classes and board
  minimums into the `.kicad_pro`, so the layout tool guides the human
  toward compliance before the audit runs.

Board-level checklist (grows as boards are designed; each item is
either a layout-checker assertion or a subcircuit):

- Power LED (§4.1) — every board, no exceptions
- **Power input protection: eFuse/crowbar subcircuit** — its own
  subcircuit file with sim unit tests (crowbar trip point, reverse
  polarity behavior, eFuse current limit) per the §7 organization
  above. Scope: **CI/test board only** — future single-node cards stay
  cheap and carry no such protection (central cost driver, §1).
- **I/O terminal protection: series R + optional TVS**: every terminal
  that leaves the board gets a series resistor near the µC pin, sized
  against the CH32V003 injection
  current (±4 mA/pin, Σ ±20 mA, DS0 §3.2 T3-1) — 470 Ω on ring
  TX/RX (470 Ω × 50 pF ≈ 24 ns edge softening, far inside the §2
  decode margins) and on user-facing outputs (7 mA into a shorted
  pin, inside the ±8 mA spec'd drive), 1 kΩ on buttons, ADC sources
  ≤ 10 kΩ total including the series R with a sample time to match
  (10 kΩ is the T3-25 accuracy-spec condition; 3-cycle sampling allows
  only 8.5 kΩ —
  [adc.md](datasheets/CH32V003/notes/adc.md), T3-24/T3-25). The R also
  caps phantom-power injection into a powered-down node (the §4/§6
  power-cut fault). Prefer FT pins (PC1/PC2/PC5/PC6) for any
  terminal that can see 5 V. Plus a **TVS footprint per external
  terminal**, wired connector → TVS → R → µC so the R limits what
  the internal clamp diodes absorb after the TVS clamps.
  Low-capacitance bidirectional ESD parts (tens of pF, VRWM
  ≥ 3.3 V) — not nF-class power-rail TVS. **Population rule: the CI
  board ships fully populated** — test the superset, since DNP
  strictly removes load and a passing CI with TVS covers the bare
  variant; leave one CI node DNP to cover populated↔unpopulated
  segments in the same run. Production nodes may ship DNP. The
  standalone node boards ship populated as well — they are the first
  bench articles for the §2/§4 claims. The power-rail TVS pairs with
  the eFuse/crowbar above and is *not* optional. Layout-checkable
  (§7): TVS adjacent to its connector, R between TVS and µC pin.
- Rounded corners, mounting holes for legs (layout checker, above)
- **Single-sided SMT; connectors on the back**: every PCBA-placed part
  sits on the front — single-side SMT keeps the JLCPCB Economic tier
  (§6) — and only the two §3 segment connectors sit on the back, SMD,
  hand-soldered post-PCBA. The front is the flat enclosure-wall mount
  face; the §4.1 status LEDs shine through routed PCB holes to the
  back (§4.1), visible from the connector side — the enclosure owes
  nothing. Layout-checkable: the
  B.Cu footprint set is exactly the segment connectors, and each
  status LED sits over its routed hole.
- **Programming strip: SWIO + GND + 3V3 pads** (§6): the pogo-jig
  target for post-SMT programming — three pads together at a board
  edge, 3V3 driven by the programmer, never the ring.
  Layout-checkable: presence, adjacency, edge placement. Geometry:
  **2.54 mm pitch, three 1.5×1.5 mm pads, on a short board edge** —
  the pogo jig consumes exactly this.
- **Board identification on silkscreen**: every PCB carries project
  name (`oparroy`), PCB name, author name, date, and version number —
  checkable as required text fields on the fab/
  silkscreen layers. Version number ties the physical board to a git
  tag so HIL results are attributable to an exact design revision.
- **Handwritten serial-number field**: every PCB carries a white
  silkscreen area (hatched/filled box, sized for a fine marker) to
  write a per-unit serial number by hand at bring-up — the git-tag
  version identifies the *design*, the handwritten serial identifies
  the *physical unit* when several boards of the same revision are on
  the bench. Layout-checkable: a silkscreen box of minimum area, kept
  clear of pads and other silkscreen text.

Landed: the layout checker in `src/oparroy/dsl/` —
`kicad_pcb.py` (a tolerant `.kicad_pcb` parser on top of `sexpr`:
stackup, net classes, footprints/pads (rotation modeled —
board-absolute pad and text anchors verified against pcbnew 10.0.6;
footprint `sheetname` — the layout-side half of the sheetpath
metadata),
copper (segments, arcs, vias), board
outline, silkscreen texts/rects, zones), `layout_check.py`
(`LayoutRules` as the contract, `check_layout` reporting batched
`Issue`s like the schematic pass: copper-layer count and thickness,
net-class width/via compliance, per-net trace-length budgets, min
corner radius with collinear-junction exemption, required silkscreen
board-ID fields, serial-box area and its clearance from same-side pads
(circle pads as discs, other shapes as rotated bounding rectangles)
and other silkscreen text anchors, mounting-hole count and keepout
coverage, footprint adjacency and presence, the §4 bypass-path
independence check — pad whitelisting plus copper-geometry
independence: no bypass segment, arc, or via may touch another net's
copper on a shared layer — and the §7 terminal-protection placement
contracts (TVS adjacent to its connector, series R straddling the
exposed net near the protected logic; `terminal_protection_rules`
derives them from the capture, which names the parts, so the contract
survives KiCad's geographic renumbering), plus the §7 board-placement
contracts: footprint-set equality (a copper layer's footprints are
exactly a refdes set — B.Cu carries only the segment connectors) and
part-over-hole (a matching footprint carries an unconnected
`np_thru_hole` pad within tolerance of its anchor — each reverse-mount
status LED over its routed hole, rotation-free since the pad offset is
footprint-local), and the channelization contracts: sheet-partition
equality (a hierarchical sheet's footprints are exactly the capture's
parts for that sheet — `sheet_parts_rules` derives the sets from the
capture plus the back-annotation) and per-instance layout congruence
(replicated instances of one subcircuit — grouped by `Subcircuit`
type, or by identity for a plain capture callable, the transform
pass's per-tile key — must place their footprints under one rigid
transform: a translation plus a right-angle rotation, each part's
rotation shifting with the tile's; a mirrored replica is not a
replication; `channelization_rules` derives the channels, singleton
groups yielding none)), and `pcb_emit.py` (a
byte-identical skeleton emitter pushing constraints into pcbnew
pre-audit; round-trips through the parser and through real pcbnew
ingest — `tests/test_dsl_pcb_ingest.py`). Proven against
`tests/fixtures/board_pass.kicad_pcb` and calibrated against
`boards/node/`, where the bypass chain clears all other copper by the
class clearance (0.3 mm), all four terminal chains meet the
placement contract, B.Cu carries exactly J1/J2, all four status
LEDs sit over their holes, the serial box keeps 1.5 mm clear of
the neighboring mounting holes (a 2 mm contract flags them), and the
four sheets partition the board's placed parts exactly as the capture
declares (the hand-placed mounting holes carry no sheetname and join
no sheet). The node board is a draft layout, not a
golden reference: `kicad-cli pcb drc` reports over a hundred
violations on it — clearance errors down to 0.15 mm against the 0.3 mm
Power class, and NPTH-in-courtyard errors where LED1's and LED3's
routed holes sit inside the J2/J1 courtyards — none of which the
checker can see, since courtyards and general inter-pad clearance are
not modeled. Calibration asserts design-intent invariants only; the board
is where the checks are meant to find bugs, so a check able to see a
known board violation is calibrated to flag it, never to pass it.
The congruence contract is vacuous on the node board — one instance
per subcircuit — and waits for the tiled CI board to bite; copper
carries no sheet metadata, so congruence covers placement, and routing
replication waits for the replication workflow.

Skeleton emitter, KiCad 10 shape (verified headless against KiCad
10.0.6 — `kicad-cli pcb upgrade`/`pcb drc`, exercised in
`tests/test_dsl_kicad10.py`; pcbnew load/save round trip, exercised in
`tests/test_dsl_pcb_ingest.py`): KiCad 10 rejects `net_class` in
`.kicad_pcb` `(setup)`, so the skeleton is a **pair** —
`pcb_emit.emit_pcb` writes the `.kicad_pcb` (stackup, keepouts, net
list; still format 20240108, pcbnew upgrades on open) and
`pcb_emit.emit_project` writes the `.kicad_pro` (net classes in
`net_settings.classes`, net→class membership in
`net_settings.netclass_assignments` — the key is
`netclass_assignments`, the `class_patterns` spelling is silently
ignored; board minimums in `board.design_settings.rules`).
DRC-enforcement facts the design relies on: per-class clearance and
the board minimums are DRC-enforced headless; net-class track width
is a routing default only, so per-net width/via contracts stay with
the layout checker, which now reads classes from the project
(`kicad_pro.parse_project`, `check_layout(..., project=...)`) with
board-file classes as fallback. Quirks, all documented where the
code hits them: stackup paste layers must not carry
thickness/material (the upgrader mangles them into dielectrics);
a class clearance ≤ 0.25 mm is enforced but the violation text
reports an empty constraint name (above 0.25 mm it cites the class);
and a pcbnew save drops the net-code table — unreferenced net
declarations vanish from the `.kicad_pcb`, so the net→class contract
lives in the `.kicad_pro` alone after a KiCad round trip.
The node board's spec is `design/node_board.py`; the emitted pair
lives in `boards/node/`.

## 8. Verification strategy

Layers: DSL property checks (schematic **and physical layout**, §7),
**subcircuit simulation unit tests**
(ngspice testbenches per subcircuit file, §7), analog simulation of
integrated circuits, on-target
hardware-in-the-loop testing with fault injection. **Local script first**
(a `test-hw` style target run manually against the bench board); CI
platform integration (self-hosted runner attached to the board) deferred
until the board exists.

Node firmware: **rigorous and statically checked from the start** — strict
compiler warnings, static analysis, and symbolic execution (KLEE-class
provers) wired in from the first firmware commit,
not retrofitted. Language: **freestanding C++, no standard library**
(`-ffreestanding -nostdlib`, no exceptions, no RTTI, no heap unless
explicitly carved out) — the zero-cost subset used deliberately: RAII
for resource/lock ownership, typed `volatile` structs over
memory-mapped I/O for type-safe register blocks, `constexpr` for
pin/config tables, and templates where they erase per-node cost.
**Exceptions policy** (retained:
`-fno-exceptions`): the unwinder + personality routine + unwind tables
cost ~10–40 KB flash — more than the entire
16 KB CH32V003; `throw` allocates (heap or emergency buffer) in a
system that otherwise never allocates; unwinding time is
data-dependent, breaking the bounded-latency story the PHY needs and
the WCET analysis aviation-grade rule sets demand (JSF AV bans
exceptions outright); and landing-pad control flow taxes KLEE and
coverage. Replacement idiom: `expected<T,E>`-style result types +
`[[nodiscard]]` — error paths stay visible in the type system and free
at runtime. Revisit only if the node MCU grows by an order of
magnitude.

Foundation library: our freestanding "unstandard" library is **modeled
on SerenityOS's AK** — the library that proved you can
have modern C++ ergonomics without exceptions:

- **`ErrorOr<T>`** as the universal fallible return type; our
  `expected<T,E>` idiom above *is* this
- **Fallible APIs everywhere allocation can fail** — AK's
  `try_append`/`try_emplace` returning `Error` instead of throwing or
  aborting; on oparroy nodes most storage is static, but the
  convention still rules: anything that *can* fail returns, it never
  traps silently
- **`TRY(...)` propagation macro** (AK's) as the exception-free error
  plumbing — reads like exceptions, compiles to branches
- **Ownership types** (AK's `OwnPtr`/`NonnullOwnPtr`/`FixedArray`)
  adapted to static arenas instead of a heap
- **`VERIFY`/assert macros** with a project-defined failure hook —
  on a node, assertion failure policy ties into the watchdog story
  (§4): deliberate bypass-engage, not a hung loop

Not copied from AK: anything POSIX-flavored, hidden allocation,
infinite growth. The node library's spine is fixed-capacity containers
with explicit `try_` growth. Landed in `firmware/lib/`: `Span`,
`irange`, `Array` (std::array's stand-in — the fixed-size owner, an
aggregate whose layout is exactly the array's, with the same implicit
`operator Span` as StaticVector), `StaticVector`, `VERIFY`; `Error`/`ErrorOr<T>`/
`ErrorOr<void>` + `TRY` (`GrowthResult` subsumed — `try_*` now returns
`ErrorOr<void>`), `StaticArena` + `ArenaPtr` ownership over static
slot pools, `UNREACHABLE`, VERIFY's target personality
(`-DOPARROY_TARGET` → `lib::verify_failed`, the §4 wiring point — the
node firmware's hook definition lands with the node firmware), `lib::move`
(`utility.hpp` — AK's spelling; `<utility>` stays outside the
freestanding header set, [code-std-cpp.md#1-language-and-toolchain](code-std-cpp.md#1-language-and-toolchain)), and the StaticVector → `Span`
implicit conversion (the `std::vector` → `std::span` analog, AK's
`Vector`/`operator Span` shape).
`Error` is a bare `enum class` code, not AK's string-carrying class —
widen to a payload-carrying class the day an error needs more than a
code. Rule set: **project-owned** — `code-std.md` at the repo root
(general rules linking the per-language standards), borrowing the
defect-preventing rules from JSF AV C++ / MISRA C++:2023 / AUTOSAR
C++14 / CERT and dropping checker-driven superstition (single-exit,
mandatory `default`, essential-type cast noise) that KLEE/fuzz/UBSan
already cover. C++23 baseline tracking C++26.
Practical consequences:

- Firmware must stay **clang-compilable to LLVM bitcode** (KLEE's input)
  even if the target toolchain is GCC — keep target-specific code
  behind thin shims so protocol and state-machine logic builds for the
  host analyzer. (The freestanding subset also keeps the bitcode clean:
  no libstdc++ exception machinery for KLEE to choke on.)
- **Toolchain consequence (feeds §5):** freestanding C++ needs a real
  C++ compiler — GCC/clang. SDCC is C-only, so this decision all but
  rules out 8051-class parts (EFM8/STC) and favors RISC-V/ARM
  (CH32V003, RP2040-class).
- Protocol logic is factored host-testable (parsers, state machines,
  fault-handling decisions) so KLEE harnesses and property tests can
  reach it without the MCU.
- KLEE harnesses target the protocol invariants first: frame
  encode/decode round-trips, ring state-machine progress, behavior
  under injected garbage (the babbling-idiot case, §3).

Test philosophy: **SQLite's doctrine, plus symbolic verification on
top.** The SQLite project is the reference for what
"rigorously tested" means for a small, everywhere-deployed C codebase;
the parts that transfer to oparroy firmware and the DSL:

- **Coverage measured on the release build, not a test build** —
  SQLite enforces 100% branch (MC/DC-style) coverage of the *deployed*
  configuration, so tests exercise what actually ships. For oparroy:
  coverage of the freestanding build, and on-target coverage
  measurements from HIL runs where feasible.
- **Fault injection at every boundary** — SQLite simulates OOM and I/O
  errors at every call site that can fail. oparroy's equivalents:
  bus/line errors, timer glitches, dropped/partial frames, watchdog
  timeouts, brown-outs — injected through the host shims so every
  failure path is reachable in test.
- **Structure-aware fuzzing as a first-class harness** — SQLite runs
  dbsqlfuzz continuously. oparroy: libFuzzer/AFL++ harnesses on the
  frame parser and ring state machine (alongside, not instead of, the
  KLEE harnesses — fuzzing finds what the prover's assumptions miss,
  the prover proves what fuzzing can't reach).
- **Multiple independent test harnesses** — SQLite keeps four; a bug
  found by one that another missed gets analyzed for why. oparroy:
  unit tests, KLEE, fuzzing, ngspice subcircuit sims, HIL — diversity
  is deliberate.
- Symbolic verification (KLEE) is the layer SQLite *doesn't* have; it
  complements the above by exhausting small state spaces (frame
  grammar, ring state machine) rather than sampling them.

Node and host build system: **Meson + ninja**. The build matrix spans
two toolchains (RISC-V GCC node, clang host) × build flavours (host
objects, LLVM bitcode for KLEE, fuzzers, coverage-instrumented release)
plus custom outputs (KLEE runs, DSL-generated headers per §7). Meson
covers that natively — one cross/native file per toolchain, per-target
flag overrides, `custom_target()` for bitcode/KLEE, and the built-in
test runner driving coverage-on-release (clang source-based
instrumentation + llvm-cov branch reporting, chosen over
`b_coverage`/gcov — gcov-format data degrades on C++ at -O2, and
llvm-cov reports exact branch coverage with tools already in the
flake's LLVM set). CMake was the
runner-up (toolchain-file ceremony, verbose custom commands); GNU make
loses on the multi-toolchain matrix; tup ruled out (FUSE dependency,
thin ecosystem). Provisioned through the flake like everything else.
The project's default `buildtype` is pinned to `plain`: the nix
cc-wrapper appends `-D_FORTIFY_SOURCE` *after* all user
flags whenever it sees an explicit `-O` (meson debug's `-O0` included),
and glibc `#error`s on that under `-Werror` at `-O0` — freestanding has
no libc for fortify to call into anyway. Optimized flavours are chosen
per build dir at setup time.

Build reproducibility: **bit-for-bit reproducible builds are a hard
constraint** — same source tree + same `flake.lock` ⇒ byte-identical
artifacts, on any machine. The flake's pinned toolchains
are the foundation; on top of it: no `__DATE__`/`__TIME__`/
`__TIMESTAMP__` ([code-std-cpp.md#1-language-and-toolchain](code-std-cpp.md#1-language-and-toolchain) — version identity comes from git,
matching §7's board-version rule), `-ffile-prefix-map`/
`-fdebug-prefix-map` on every compile so no build paths leak into
outputs, deterministic archive mode, content-derived linker build-id.
[Redball](docs/ci.md#executors-and-cache) compares declared build outputs
across executors asynchronously. A mismatch fails the run even if it
already reported success.

Tool provisioning: **nix flake + uv, each in its lane**. Exotic tools
will accumulate (provers, cross-compilers, ngspice, KiCad, SDCC), so:

- The **flake dev shell** provides every non-Python tool, pinned by
  `flake.lock` — including `uv` itself. Same flake drives CI, so local
  and CI toolchains are identical by construction.
- **uv** owns the Python side alone: `pyproject.toml`/`uv.lock`, the
  project venv, and its own standalone CPython builds (static, run fine
  under nix — no nixpkgs Python in the loop). Rule: Python packages
  come *only* from uv; everything else comes *only* from nix.

### RP2040 supervisor

The supervisor is a bench instrument. Use C++23 and our
[foundation library](firmware/lib) for application code. Allow the Pico SDK
runtime, hardware drivers and bundled TinyUSB. Disable exceptions and RTTI.
Use static buffers and a single polling context. Keep timing on the RP2040
with PIO and DMA where needed. Python chooses experiments and evaluates
observations. Report capture losses and distinguish commands from measurements.

Nix supplies the pinned SDK source with its dependencies, Arm GCC, CMake,
Ninja and picotool. Build only the selected SDK targets with the application
in a persistent CMake build directory. Keep portable tests in Meson. Apply
the node's formal methods selectively when a small proof protects a useful
invariant. Require host tests for protocol and state transitions, cross-build
the image in CI and check electrical behaviour on the rig and board.

Start disarmed. Release OE, hold the programming request low and float
both X035 debug wires. USB enumeration never authorizes tile power.
Use the [startup contract](docs/x035-operating.md#supervisor-startup)
before enabling any experiment. Give the scan chain one owner at a time.

#### Supervisor USB protocol

Use one vendor-specific interface with bulk OUT 0x01 and IN 0x81.
Each message starts with a one-byte type followed by type-specific data.
Use little-endian integers. Omit the length. A short packet ends the
message in either direction. Send a zero-length packet (ZLP) when the
total including the type is a multiple of 64 bytes. Read beyond the
maximum message size to consume that ZLP. Allow one outstanding request.

The smoke image accepts up to 1024 bytes including the type. GET_INFO
(0x01, no payload) returns 0x01 and 64 ASCII hex digits identifying the
build inputs. ECHO (0x02) returns the entire message unchanged. Empty,
unknown, malformed and oversized messages return 0xff alone. Drain through
the delimiter before replying. TinyUSB's application class callbacks own
the boundaries so queued bytes cannot suppress a ZLP.

SCAN (0x03) shifts a [disarmed diagnostic](docs/ci-bringup.md#disarmed-scan)
without a COMMIT pulse. Only the configured TPS22919 image accepts it.
Send `03 f4 01` followed by 13 bytes of scan data, earliest clock
first, bit zero first within each byte. Keep clocks 0–15 and 98 zero.
The 28-byte reply contains 0x03, two 13-byte SDI captures in the same
order and one comparison byte. It is 1 if the second capture equals
the transmitted word and 0 otherwise. A mismatch still returns both
captures. Reject bad length, nonzero reserved bits and failed pin
guards with 0xff. Require a fresh 500 mA declaration (`f4 01`) on
every request and live USB permission throughout the scan. The old
14-byte request fails closed. SCAN never grants permission to start tiles.

Only the [TPS22919 image](docs/x035-operating.md#usb-power-commands)
advertises tile power control. Its USB configuration requests 500 mA.
START (0x04) takes the two bytes `f4 01`, explicit host permission for
500 mA on a configured, active connection. STATUS (0x05) and STOP (0x06)
take no payload. Each reply repeats the request type followed by the
commanded state. Values 0 through 5 mean waiting, starting, running,
fault, stopping and stopped. Poll STATUS for completion. STOP while
waiting leaves the board waiting. Reject repeated START, malformed
requests, unavailable commands and SCAN outside waiting with 0xff.
A USB reset cannot clear a latched fault or restart the sequence.

Use EP0 for discovery and recovery even during a partial bulk transfer.
Both use vendor device IN (0xc0), index zero and a 64-byte read. Each
reply starts with ASCII `OPARROY`, protocol version 0x02 and a bitmap of
up to 32 bytes. Bulk request type `n` sets bit `n % 8` in bitmap byte
`n / 8`, counting from bit zero (LSB) of byte zero. Omit trailing zero
bytes. The transfer length delimits the bitmap and absent bits are clear.
The smoke image offers GET_INFO and ECHO (`0x06`). The TPS22919 image
adds SCAN, START, STATUS and STOP (`0x7e`). Reserve 0xff for error replies.

- DISCOVER (request 0, value 0) has no side effects. Check the magic and
  version before sending bulk commands or RESET.
- RESET (request 1) returns the same reply. After the status stage, value
  0 restarts the application through the watchdog and value 1 enters ROM
  BOOTSEL. Reopen the device after enumeration.
- Stall other vendor requests, including short reads and the old OUT reset.

See [build and bench checks](docs/ci-bringup.md#supervisor-recovery).

## 9. Open design questions

Decided-to-be-decided problems that aren't yet work cards (the card that
resolves each is in KANBAN.md):

- **Connector recovery** — can the [two-wire candidate](#3-ring-topology-and-bypass)
  meet the degraded update budget, including receiver acquisition,
  turnaround, timeouts and rejoining after intermittent contact?
- **Debug transport** (§6) — **resolved:** the node's PD5 hardware
  USART TX feeds a second 8:1 3157 tree ganged to the flash mux's
  selects; muxed one-at-a-time collection, TX-only, emit-and-forget
  (§6). No connector — the transport is intra-board copper, and the
  supervisor pin map's 8-GPIO reservation is reclaimed.
- **Node-board stackup and thickness** (§6) — **resolved: 2-layer,
  0.8 mm.** The §1 cost driver won: the board is tiny, single-sided,
  and its back is two connectors plus pass-through, so 4-layer's
  routing room buys nothing. 0.8 mm over 1.0 mm for feel,
  accepting more flex under the IDC mating shear the hand-soldered SMD
  headers take (§3). JLCPCB's exact 2-layer thickness offerings verify
  at quote time.
- **Payload terminal on the standalone node board** (§5, §6) —
  tracked as kristofferkoch/oparroy#35, "Add potentiometer to
  single-node design?". The node board as settled wires no payload
  pads at all: pot/buzzer/buttons/debug TX stay NC and only PC7 gets a
  test pad, because human-facing I/O was designed onto the CI board's
  tiles (§6 dual role) — the production-form node is a pure comms
  bead. The open question is whether the single-node board grows a
  payload terminal, and in what form. The hooks already exist: the
  pin map reserves the §5/§6 payload superset (pot on PD6/ADC, buzzer
  PWM on PC4/TIM1_CH4, buttons on FT PC5/PC6, spares PC1/PC7),
  actuator-class power is the UNREG rail's job (§2.1: per-payload
  regulation, never per-node), and any external terminal follows the
  §7 terminal rule (series R, FT pins, per-terminal TVS). User
  leaning: a row of unpopulated PTH holes, so a function can be
  hand-soldered to specialize individual nodes — issue #35's DNP 3-pin
  pot footprint is the minimal instance.
- **Cable validation** — confirm the
  [3 m segment target](#3-ring-topology-and-bypass) under load with
  active nodes and with a single bypass. Measure decode margin and
  far-end supply voltage separately.
- **Coverage threshold gate** (§8) — the coverage instrumentation
  measures branch coverage of the release build (llvm-cov,
  informational only: 82% of 122 branches at landing). Whether to gate
  the build on a threshold,
  and at what red line, is undecided; the infrastructure supports it
  (`llvm-cov export` JSON) once the suite matures. The shipped node
  image's optimization level is settled separately: `-Os` (the 16 KB
  flash budget, [size-estimate.md](docs/size-estimate.md)); the `-O2`
  release build stays the host-side coverage measurement
  configuration.
