# Scan control/observe plane — design

The 595 timing and reset studies below describe the legacy control. Use the
[protected 1 MHz delay candidate](x035-delay.md) for current scan release
evidence. Its HC594 storage-clear behavior is in
[the guarded scan review](x035-clear.md).

## X035 centre band

For the [discrete route](x035-discrete.md#reproduction), use the adjacent
`ac-discrete.scan.json` and `x035_scan.hpp` from the same build.
The [discrete pin assignment](../design/x035_discrete.py) supersedes the
placement study. See the [bring-up sequence](ci-bringup.md#scan-without-faults).

The [X035 CI generator](ci-layout.md#x035-ci-placement-study) emits
`x035-ci-placement.scan.json` and `x035_scan.hpp` beside the board.
Use this [assignment](../design/x035_band.py) for that study only. The per-tile
byte tables below describe the V003 reference. On X035 a register
can serve several tiles.

Physical order from SDO to SDI is
`AUX2 → T7 → AUX0 → T0 → T1 → T2 → AUX1 → T3 → T4 → T5 → T6 → OBS1 → OBS0`.
The JSON lists the physical pads and zero-based wire positions.

- Drive the first 16 TX clocks low, then shift T6 through AUX2 in
  reverse physical order, QH first in each byte. Drive all nine
  spare outputs low. JSON `null` marks padding and spare slots.
- Sample SDI before each rising edge. The first 16 samples give
  OBS0 then OBS1, H through A. Latch after all 104 clocks.
- Keep OE inactive until the all-zero state has latched. The
  [capture latency](#1-architecture-one-daisy-chain) still applies.

## V003 reference

Settles the shift-register control/observe plane that DESIGN.md §6 left
as prose: one daisy-chained shift register carries all slow control and
observe on the CI board. This doc fixes the chain topology and
partitioning, the full bit inventory and maps, the power-on-reset
discipline (the reset-state equivalence proof's inputs,
[src/oparroy/dsl/equivalence.py](../src/oparroy/dsl/equivalence.py)),
and the SWIO flash-mux pick that
[docs/instrumented-ci.md](instrumented-ci.md) §8 delegated here. The
fault-injection switches, per-node power cut, human-I/O overrides, and
boundary tap set themselves are settled in instrumented-ci.md; this doc
drives their control bits.

Consumers: the CI board capture (chain as DSL subcircuits), the
supervisor firmware (bit maps and transaction semantics), the
equivalence proof (§4's reset levels).

## 1. Architecture: one daisy chain

**11 × 74HC595 (control) + 2 × 74HC165 (observe) in a single daisy
chain** from the RP2040 and back:

```
RP2040 ──SER──▶ AUX0 ─▶ AUX1 ─▶ AUX2 ─▶ T0 ─▶ … ─▶ T7 ──▶ OBS0 ─▶ OBS1 ──QH──▶ RP2040
   (595 stages = control; 165 stages = observe)
   SRCLK to all 13 stages; COMMIT to all 13 (RCLK on 595, SH//LD on 165);
   /OE on the 595 stages only.
```

- **One chain, both directions.** The 165 observe stages sit at the far
  end of the same shift path: every 104-clock transaction shifts 88 new
  control bits in through the 595s while 16 observe bits stream out.
  Control and observe share SRCLK; there is no second clock domain, no
  addressing, no bus contention — every actuator is one bit at a fixed
  position (§6's rationale, now concrete).
- **COMMIT is one net with two meanings.** RCLK on the 595s is
  edge-sensitive (rising edge copies shift → storage,
  [SCLS041J](../datasheets/SN74HC595/notes/facts.md) Table 8-1);
  SH//LD on the 165s is level-sensitive (asynchronous capture while
  low, [SCLS116H](../datasheets/SN74HC165/notes/facts.md) Table 1).
  COMMIT idles high. Its low pulse opens the observe load window.
  The rising edge closes that window and latches the new controls.
- **Shifting leaves the outputs unchanged.** The 595 storage registers
  hold their values even if the supervisor stops mid-byte.
- **Read the effect of transaction N in N+2 at the earliest.** N
  captures the state *before* its new controls propagate. Allow the
  board to settle, then repeat the control word in N+1 to capture the
  response. N+2 shifts that response out, OBS1 first, H through A,
  then OBS0 in the same order. Sample SDI before each rising shift
  edge. A slow rail or watchdog may need a longer wait before capture.
  This sequence assumes the new outputs reach the observe inputs
  after the 165 hold interval. Verify that margin on hardware.

Chain scaling is a firmware constant: a future control bit adds a stage
to the middle of the chain and one byte to the transaction. The 79/16
split below fills the observe stages exactly and leaves **two spare
control bits** in AUX2, plus seven spare outputs in the measurement
tile's slice (§3).

## 2. Partitioning: per-tile slices + supervisor aux stages

Control is partitioned **per tile, one 595 per tile**, not by function:

- The per-tile fault/override complement is exactly 8 bits
  (instrumented-ci.md §7, transforms F1–F8), so **each tile carries one
  595 as its control slice** — 8 identical stages, co-located with the
  tile they drive, declared once in the capture (the same
  sheetpath-keyed one-declaration pattern as the transform list). Tile 6
  is the exception in use, not in hardware: the measurement tile
  (instrumented-ci.md §12) drops F1–F7, so its slice drives only `PWR`
  and the seven other outputs land on internal spare nets
  (`t6_spare1..7`, no pull-downs — the AUX2 spare precedent, §3).
- The per-role extras — the supervisor originator port's injector (6),
  the SWIO tree selects (3), the boundary node's watchdog defeat (1),
  the four input tiles' overrides (12) — total 22 bits and fill **three
  aux stages (AUX0/AUX1/AUX2) at the supervisor end** (two spare).
  Per-role extras are
  per-instance capture additions anyway; giving the boundary and input
  tiles a second stage each would cost a package per tile and break
  tile uniformity for the thirteen slow static lines (1 defeat + 12
  override) routed there.

Observe is **2 × 74HC165 grouped at the supervisor end**, 16 bits:
per-tile `sel` (bypass state — the truthful node-health bit) and
per-tile `3V3N` (coarse power bit; a back-fed cut rail can float above
VIH and read "on" — `sel` is the authority, instrumented-ci.md §8).
Interleaving one 165 per tile is rejected (§9): the sense wires run
supervisor-ward regardless, so per-tile stages would spend 8 packages
on 2 bits each.

All twelve stages run from the **always-on `3V3` rail** — never `3V3N`:
the chain must survive per-tile power cuts, and a mid-chain stage on a
cut domain would sever the daisy for every downstream tile. This
matches the injector switches' always-on placement (instrumented-ci.md
§3).

## 3. Bit maps

Bit numbers are per-stage, bit 0 = `QA` … bit 7 = `QH`. Wire order:
firmware shifts 13 bytes per transaction; the first two bytes are
don't-care pad (they land in the 165 stages), then `T7` … `T0`,
`AUX2`, `AUX1`, `AUX0`, QH first. The first two bytes received are `OBS1` then
`OBS0`.
**Every control bit reads 0 = plain-board state** (§4).

Per-tile control byte `T0`–`T7` (the F1–F8 transform set,
instrumented-ci.md §7):

| Bit | Name     | 0 = plain board      | 1 =                           |
| --- | -------- | -------------------- | ----------------------------- |
| 0   | `BRK_A`  | `TX_A` pass-through  | `TX_A` open                   |
| 1   | `SHG_A`  | shunt absent         | `TX_A` short to GND via 470 Ω |
| 2   | `SHV_A`  | shunt absent         | `TX_A` short to 3V3 via 470 Ω |
| 3   | `BRK_B`  | `RX_B` pass-through  | `RX_B` open                   |
| 4   | `SHG_B`  | shunt absent         | `RX_B` short to GND via 470 Ω |
| 5   | `SHV_B`  | shunt absent         | `RX_B` short to 3V3 via 470 Ω |
| 6   | `KA_CUT` | keep-alive connected | keep-alive cut (hang sim)     |
| 7   | `PWR`    | tile powered         | tile power cut                |

Tile 6 (the measurement tile, instrumented-ci.md §12) is the
exception: its byte carries only bit 0 (`PWR`); bits 1–7 are spare
outputs on internal nets (`t6_spare1..7`, no pull-downs).

`AUX0` — supervisor originator-port injector + SWIO tree low bits:

| Bit | Name            | 0 = plain board                                        |
| --- | --------------- | ------------------------------------------------------ |
| 0–5 | `BRK_A`…`SHV_B` | supervisor→tile-0 segment, same order as the tile byte |
| 6   | `SWIO_A0`       | SWIO tree select, level 0 (§5)                         |
| 7   | `SWIO_A1`       | SWIO tree select, level 1                              |

`AUX1` — SWIO tree high bit, boundary defeat, input tiles 1/3 overrides:

| Bit | Name        | 0 = plain board                    |
| --- | ----------- | ---------------------------------- |
| 0   | `SWIO_A2`   | SWIO tree select, level 2          |
| 1   | `WD_DEFEAT` | watchdog in charge (boundary node) |
| 2   | `POT_SEL1`  | tile 1 pot: human control          |
| 3   | `BTN_A1`    | tile 1 button A: released          |
| 4   | `BTN_B1`    | tile 1 button B: released          |
| 5   | `POT_SEL3`  | tile 3 pot: human control          |
| 6   | `BTN_A3`    | tile 3 button A: released          |
| 7   | `BTN_B3`    | tile 3 button B: released          |

`AUX2` — input tiles 5/7 overrides, two spare:

| Bit | Name       | 0 = plain board           |
| --- | ---------- | ------------------------- |
| 0   | `POT_SEL5` | tile 5 pot: human control |
| 1   | `BTN_A5`   | tile 5 button A: released |
| 2   | `BTN_B5`   | tile 5 button B: released |
| 3   | `POT_SEL7` | tile 7 pot: human control |
| 4   | `BTN_A7`   | tile 7 button A: released |
| 5   | `BTN_B7`   | tile 7 button B: released |
| 6–7 | —          | spare                     |

Totals: 57 tile (7 × 8 + the measurement tile's lone `PWR`) + 6
supervisor-port + 3 SWIO + 1 defeat + 12 override =
**79 control bits in 11 × 74HC595** (two spare in AUX2, seven spare in
T6's slice;
instrumented-ci.md §8's 76 + the 3-bit SWIO select).

Observe bytes (165 inputs `A`–`H` map to bits 0–7; `H` shifts out
first):

| Byte   | Bits 0/1            | Bits 2/3 | Bits 4/5 | Bits 6/7 |
| ------ | ------------------- | -------- | -------- | -------- |
| `OBS0` | `sel`/`3V3N` tile 0 | tile 1   | tile 2   | tile 3   |
| `OBS1` | `sel`/`3V3N` tile 4 | tile 5   | tile 6   | tile 7   |

## 4. Power-on reset: the constructed zero state (proof input)

**The silicon gives no POR state.** SCLS041J specifies no power-on
content for the 595 storage register — outputs are indeterminate from
VCC ramp until the first RCLK
([datasheets/SN74HC595/notes/facts.md](../datasheets/SN74HC595/notes/facts.md)).
The instrumentation memo's Q2 assumption ("output registers power up
low/high per datasheet") does not exist on this silicon; the reset
state is **constructed by discipline**, and *that discipline* is the
equivalence proof's reset-level input:

1. **`/OE` pulled up.** All eleven 595s share a 1 kΩ pull-up to
   `3V3`. A high level [disables their outputs](../datasheets/74HC595/notes/facts.md#input-limits).
   The [release check](ci-reset.md#release-corners) covers the
   settled rail and a passive release from low. Verify the supply
   ramp and supervisor-only reset separately before relying on Hi-Z.
1. **Every control line carries a 47 kΩ pull-down to GND.** With the
   outputs Hi-Z, the pull-downs define the board: bit-0 = low = the
   plain-board state on all 79 used lines. The FET-gate pull-downs
   already
   on the transform list (instrumented-ci.md §3/§6: `PWR`, `BTN_*`)
   double as their lines' pull-downs; the 63 switch-select lines
   (49 tile injector/keep-alive selects on the seven injector tiles + 6
   supervisor port + 3 SWIO + 1 watchdog defeat + 4 pot muxes) gain
   one each — same 47 kΩ / 0603 bin. A floated LVC select is not just
   indeterminate, it burns shoot-through current and can double-clock
   logic ([facts.md](../datasheets/SN74LVC1G3157/notes/facts.md) —
   SCBA004), so the pull-downs are mandatory, not belt-and-braces.
1. **Boot sequence.** The RP2040 powers up with its GPIOs as inputs —
   `/OE` stays pulled high. Firmware shifts the all-zeros control word,
   pulses COMMIT (latching zeros into the storage registers), then
   drives `/OE` low. Check that the outputs take over at the same
   level as the pull-downs without a transient fault.
1. **`/SRCLR` tied high.** The zero word shifted in step 3 makes the
   shift-register clear redundant; it is not an RP2040 pin.

Reset assumptions and limits

- **Supervisor held in reset.** Once the rail settles, the pull-downs
  select the plain-board state while the 595 outputs remain disabled.
  The supervisor shares 3V3 with the scan plane.
- **Static proof inputs.** The [equivalence proof](instrumentation-equivalence.md)
  consumes `reset_levels = all-zeros` over the 79 used controls.
  Verify the hardware sequence separately.
- **Keep outputs disabled until the zero load completes.** The 470 Ω
  shunt resistors limit their own branch currents. An arbitrary latch
  pattern can connect a driven SWIO channel to a power-cut tile.

The 165s capture raw watchdog and supply voltages. A capture during a
threshold crossing can return an indeterminate bit.

The selects reset to 000. Tile 0 powers up selected and GPIO12 resets
as an input with a [pull-down](../datasheets/RP2040/notes/pinout.md).
The root pull-up stays connected even when the RP2040 releases the pin.

## 5. The SWIO flash mux: a 3157 binary tree

instrumented-ci.md §8's delegated pick. **A binary tree of 7 ×
SN74LVC1G3157, three levels ganged to three select bits** (`SWIO_A2` /
`A1` / `A0`, one per tree level, bit weight = node address), root
toward the RP2040's PIO SWIO channel, leaves to the eight nodes:

```
              A2            A1              A0
SWIO(RP2040) ─┬─ SW ──────┬─ SW ──────────┬─ SW ── node 0
 4k7 pull-up  │           │               └─ SW ── node 1
              │           └─ SW ──────────┬─ SW ── node 2
              │                           └─ SW ── node 3
              └─ SW ──────┬─ SW ──────────┬─ SW ── node 4
                          │               └─ SW ── node 5
                          └─ SW ──────────┬─ SW ── node 6
                                          └─ SW ── node 7
```

- **Single stocked BOM line.** The 3157 is already the board's
  workhorse switch (instrumented-ci.md §2: 60 positions); the tree adds
  7 to the same line instead of a new 4051-class line.
- **Stacked Ron is fine here.** Three switches in series ≈ 21 Ω typ
  (≤ 75 Ω over the full range) on a line whose pull-ups are 10 kΩ —
  unlike the segment injectors, SWIO is a digital debug line that never
  leaves the board, so the §2 swept-baseline argument doesn't apply.
- **Rejected: 4051-class 8:1 mux.** One part and 3 selects, but Ron at
  3.3 V supply is 50–200 Ω against the tree's ~21 Ω, and it is a new
  BOM line. Also rejected: per-switch control (7 bits) — an 11th 595
  for a multi-select capability nothing uses.
- **Selected-leaf backfeed.** Each 10 kΩ leaf pull-up returns to its
  tile's switched `3V3N`. With address 000, the always-on 3V3 rail
  feeds R88 (4.7 kΩ), U30, U31, U33 and R80 (10 kΩ) into tile 0.
  Holding its rail at zero gives about 224 µA through the resistors
  alone at 3.3 V, ignoring switch resistance, GPIO bias and PD1 clamps.
  Every address selects a leaf. Cutting all eight tiles leaves one
  connected to the root.
- **Flash pairing.** Release GPIO12 before changing address or power.
  Drive only after the selected tile powers up and the switches settle.
  GPIO12 has no series limiting resistor to the selected PD1. Check
  clamp current and rail decay with the root released before relying
  on a power cycle for brick recovery.
- **Turnaround.** The [TI switch estimate](../datasheets/SN74LVC1G3157/notes/facts.md#facts-that-shape-the-bypass-design)
  adds 3 × 17.3 pF typical. With the external pull-ups in parallel
  on a powered tile, that capacitance alone gives a 166 ns time
  constant. Check the fitted UMW switches, routed capacitance and
  receiver thresholds against the [SWIO pulse windows](../datasheets/CH32V003/notes/sdi-debug.md#wire-protocol-qdm-ch2)
  in both directions.
- **Debug return tree (DESIGN.md §6).** A second 8:1 tree of the same
  stocked 3157 line gangs to `SWIO_A2`/`A1`/`A0` — the debug
  collection point is always the flash-selected node, which is exactly
  the "watch this tile" discipline, and the sharing costs zero chain
  bits. Leaves land on each tile's PD5 (the node pin map's
  `debug_tx`); the root is a dedicated RP2040 GPIO outside this plane
  (the supervisor pin map's `dbg_rx`, a PIO UART RX). No pull-ups on
  this tree: leaves are actively driven push-pull, and a power-cut
  node's leaf is isolated unless selected — a selected dead node
  reads as garbage, which the emit-and-forget contract already
  tolerates.

### SWIO power sweep

Run `uv run pytest -q tests/test_ci_swio.py`. The
[path check](../tests/test_ci_swio.py) follows the captured 3157
throws from GPIO12 to PD1. It checks both pull-up rails, all eight
addresses and all 256 powered-tile masks. With ideal switches,
a deselected cut leaf has no path to the root. In 1,024 of the
2,048 cases the selected tile is off. All eight addresses still feed
a cut tile with every tile off.

Hold the cut rail at zero and omit clamps and GPIO bias. A released
root supplies 224 µA through both pull-ups. An ideal driver stuck
at 3.3 V bypasses R88 and supplies 330 µA through the leaf pull-up.
Neither value bounds PD1 current. The driven path to the pad passes
through switches alone. Resolve clamp behavior, off leakage and rail
decay with the fitted parts before relying on isolation.

Power only the old and new targets. Let each changed select bit move
once in arbitrary order. Of 120 orders across 56 directed address
changes, 96 visit a cut tile. For example, 011 → 100 can pass through
111 and 101. Even a released root retains its pull-up. This exercise
gives possible paths only. It omits switch overlap, charge injection
and dwell times.

With a powered leaf, the [TI capacitance estimate](../datasheets/SN74LVC1G3157/notes/facts.md#facts-that-shape-the-bypass-design)
gives 166 ns for the passive time constant. Adding a hypothetical
50 pF brings it to 326 ns. Verify both directions with the fitted
UMW parts, routed loads and receiver thresholds before setting a
turnaround interval.

## 6. RP2040 interface

Five pins (feeds the supervisor pin budget):

| Pin      | RP2040 role            | Notes                                            |
| -------- | ---------------------- | ------------------------------------------------ |
| `SRCLK`  | SPI SCK or PIO         | shared shift clock, all 13 stages                |
| `SDO`    | SPI MOSI or PIO        | chain data in (SER of AUX0)                      |
| `SDI`    | SPI MISO or PIO        | chain data out (QH of OBS1)                      |
| `COMMIT` | GPIO                   | RCLK on 595s, SH//LD on 165s; idle high          |
| `/OE`    | GPIO, open-drain drive | 1 kΩ pull-up, drive low only after the zero load |

An SPI peripheral covers the shift; COMMIT and `/OE` are plain GPIO.
The whole plane is also trivially PIO-able — the firmware picks. Clock
and COMMIT each drive 13 stages. Check the
[routed edge screen](#routed-edge-screen) before choosing the output
drive, slew and sample phase.

For X035 CI, call
[`supervisor::select_slow_scan_edges()`](../firmware/supervisor/scan_pads.hpp)
after the RP2040 pads leave reset and before enabling SRCLK or COMMIT.
Keep the outputs disabled while configuring them. The helper restores
[slow slew](../datasheets/RP2040/notes/pinout.md#scan-output-slew)
on GPIO18 and GPIO21 without changing drive strength. The supervisor
startup image still needs to call it.

With no added series resistance on board `6d48b19615d7`, sweep 20/50 Ω
supervisor sources and independent 4/8 pF loads on each register family.
At 2, 3 and 4 ns ramps, SRCLK recrosses in 4, 1 and 0 of eight cases.
COMMIT recrosses in 3, 0 and 0. Check both edges at U37 and the
[receivers](ci-layout.md#x035-clock-and-latch-distribution). Measure
the actual slew and check setup and hold before selecting drive current.
The pad setting alone cannot establish the simulated ramp.

Outside this plane, three more supervisor pins serve the measurement
tile (instrumented-ci.md §12): `adc_sdata`/`adc_cs`/`adc_sclk` on
GPIO0/1/2 — all SPI0-capable pads — reached through taps P1–P3. Burst
capture spends no chain bits.

## 7. Electrical notes

- **Logic class: 74HC at 3.3 V.** VIH ≈ 0.7×VCC ≈ 2.31 V, VIL ≈
  0.3×VCC ≈ 0.99 V (interpolated from the 2/4.5/6 V table points,
  SCLS041J/SCLS116H §6.3) — RP2040 and HC outputs drive HC inputs with
  margin, and the `sel` observe high of 2.9–3.3 V clears VIH
  (instrumented-ci.md §8). 74HCT is unnecessary (nothing here is
  5 V-driven); 74LVC595/165 would work but split the BOM across rarer
  listings for no gain.
- **Drive the clock and latch lines push-pull.** The fitted
  [Nexperia 595](../datasheets/74HC595/notes/facts.md#input-limits)
  specifies 139 ns/V at 4.5 V. The
  [TI 595](../datasheets/SN74HC595/notes/facts.md#facts-that-shape-the-scan-plane)
  gives a 500 ns transition time at that supply. Check the passive
  [enable release](ci-reset.md#release-corners) separately.
- **Decoupling:** one 100 nF per stage from the board's C0603 bin;
  quiescent draw of the full plane ≈ 1 mA worst case (13 × 80 µA) —
  noise in the §2.1 rail budget.
- **Slow observe inputs.** Both watchdog stuffing choices leave the
  shift register on raw `sel`. See the [observe input screen](#observe-input-screen)
  before scheduling a capture.
- **Part picks (inventory-driven, §6):** SOIC-16, HC. Queried
  2026-10-15 against JLCPCB's live parts search:
  **74HC595 = Nexperia 74HC595D,118 (C5947) — Basic tier, $0.1132 @1,
  ~285k in stock** (the sole Basic 595 listing in any package);
  **74HC165 = Nexperia 74HC165D,653 (C5613) — Extended (JLCPCB
  "preferred" flag), $0.1103 @1, ~250k in stock** — no Basic-tier
  74HC165 exists in any package, so the board pays one Extended-line
  fee (~$3.07, §6) for its two observe stages. Parts-DB bindings land
  at the CI board capture.

### Observe input screen

Run `python -m boards.ci.observe PATH/TO/oparroy-ci.kicad_pcb`
with its sibling `placement-map.json` in the dev shell. The
[checker](../boards/ci/observe.py) compares the solved capture with
the pads, values and population on the observed nets. It uses KiCad
connectivity to check every pad on each net, including both lands
of each measurement shunt pin. Exit 1 flags incomplete copper.
A zero exit covers the wiring screen only.

Review PCB `02a2af37d6ff` connects all 25 checked nets. The committed
placement `e593780c891d` leaves all 25 incomplete. Each tile contributes
three nets. The fourth net on tile 6 runs from Q13 to R234. Its
observe input reads the tile side of the shunt.

| Receiver | Tiles in pin order | Raw sel pins | Switched rail pins |
| -------- | ------------------ | ------------ | ------------------ |
| U11      | 0, 1, 2, 3         | 11, 13, 3, 5 | 12, 14, 4, 6       |
| U12      | 4, 5, 6, 7         | 11, 13, 3, 5 | 12, 14, 4, 6       |

The [frontend](../design/phy_frontend.py) routes raw `sel` to the
switch through a fitted bridge or a replacement Schmitt buffer.
For example, R101 links U11.11 to U46.6. Removing R101 and fitting
U45 instead puts U11.11 on U45.2 and the selector on U45.4. Only
the selector sees the buffered edge. The JSON lists both paths
per tile. It checks the default population and traces the alternate
pads without assuming buffer dynamics.

Use 0.3–0.7 of 3.3 V as an illustrative band. All eight unloaded
watchdog decays spend 47 kΩ × 10 nF × ln(7/3) = 398.23 µs in
that band after the pump stops. Ignore leakage and loading in this
trial, including differences between the stuffing options. For
each switched rail, C1 and C2 total 10.1 µF nominal. A constant
1 mA net discharge crosses 1.32 V in 13.332 ms. At equal load and
backfeed, a rail inside the band can stay there indefinitely.
`band_s_balanced` is null because there is no low crossing.

Withhold the observe result while the input is in the band. A fixed
delay cannot resolve a stall. Scope the register pad and COMMIT
together through pump loss, recovery and a power cut with active
neighbours. Verify both edge directions, threshold dwell and stable
levels across load release before setting a capture delay. The
[TI alternate](../datasheets/SN74HC165/notes/facts.md) cannot qualify
the fitted Nexperia part. Fitted input limits, conditioning and valid
capture times remain open.

### Scan simulation

Run `ninja -C build/host sim-scan-plane-tb_scan` in the configured
host build. The [transaction bench](../circuits/scan-plane/tb_scan.cir)
drives the [flattened scan plane](../design/scan_sim.py) through the five
supervisor pins. Each 104-clock frame sends 16 padding bits, then T7
through T0 and AUX2 through AUX0, most significant bit first.

At 1 MHz the bench checks all 79 controls through startup with the
storage registers initially high. It cuts power to tile 6, suppresses
tile 0 keep-alive, injects current into the cut rail and restores power.
The backfeed case reads `0xEFFF` on SDI. Tile 6 reports a high rail
while its low `sel` still indicates bypass.

Run `uv run --frozen pytest tests/test_scan_walk.py` to walk one bit
through all 104 shifts and each observe input at 1 and 4 MHz. The test
checks every active output at each control position, including the nine
positions that must leave all outputs low.

Run `uv run --frozen pytest tests/test_scan*.py` to include negative
controls. These tests swap pins, break the serial link, bypass output
enable, change latch timing and suppress each modeled fault in turn.
They require the corresponding measurement to flag the change.

The [register models](../circuits/lib/scan_hc.spi) use fixed delays and
a nominal 3.3 V supply. The bench substitutes scripted GPIO, 10 µs RC
responses and a 300 µA current source for node behavior. The remaining
six tiles report healthy. Check actual watchdog timing, rail decay,
backfeed current, clock skew and setup/hold margins on hardware.

### Routed edge screen

Run `python -m boards.ci.scan_si PATH/TO/oparroy-ci.kicad_pcb > edges.json`
in the dev shell. Keep `placement-map.json` beside the routed PCB.
The report identifies the PCB by SHA-256. A successful exit means the
sweep completed. Device margins stay **unchecked** until the fitted parts,
stackup and supervisor timing are characterized.

[The path extractor](../boards/ci/scan_paths.py) checks the capture and
retains every branch, open stub, pin and layer change. The
[ngspice sweep](../boards/ci/scan_si.py) drives each of 16 nets separately.
The open-drain enable needs its own reset and release model.
See the [pad-curve study](scan-drive.md) for the fitted register models
and the limits of the ramp assumptions.

- Use a uniform lossless 65 Ω, 6 ps/mm line on both faces. For each
  section of at most 10 mm, set series L = Z × delay and split shunt
  C = delay / Z between the ends. Model each via as 1.6 mm plus 0.5 pF.
  These are screening values for the nominal four-layer layout. Replace
  them with the fab geometry and losses before selecting termination.
- Sweep 20/50 Ω sources, 1/5 ns linear 3.3 V ramps and 4/8 pF per input.
  Choose source resistance and ramp separately for the RP2040
  (SRCLK, COMMIT, SDO) and the registers (interstage links, SDI).
  Vary input load independently for the 595, 165 and RP2040.
  The JSON `case` holds two driver objects (`supervisor`, `register`)
  and three input loads (`hc595_pf`, `hc165_pf`, `rp2040_pf`).
  Each family shares a load across pins. Both register types still
  share one output model and both edge polarities use the same ramp.
  Try 0/33/68 Ω extra at the SRCLK and COMMIT sources. Serial links keep
  their original connections. Drive one pulse with 125 ns between edges
  and a 25 ps maximum time step. Reuse those isolated edge windows for
  both shift rates. No package, clamp, coupling, return discontinuity or
  simultaneous-switching model is included.
- Normalize falling edges as 3.3 V minus the receiver voltage, including
  the reported peak and trough. Bracket arrival from the first 30% crossing
  to the final 70% crossing. Flag reverse crossings at 30%, 50% or 70% in
  `threshold_returns`. These samples can miss a reversal at another input
  threshold. Check each flagged receiver before relying on its timing.

For each serial link let A, B and D denote the arrival windows of the
launch clock, capture clock and data. D spans both data polarities.
For period P the allowable device delay plus setup is at most
`P + B.first − A.last − D.last`. The required minimum device delay
minus hold is at least `B.last − A.first − D.first`. For linear sources, device
delay runs from the input transition to the **start of the internal source ramp**.
Translate any pin-to-pin timing specification to that reference before
using it. Adding loaded clock-to-Q directly would count part of the
output transition twice.

Each shift budget includes `hold_terms`. Add the five signed times
to recover the original bound. Use the polarity with the earliest
data crossing for both data terms. Interpolate the first 50% crossing
of each normalized waveform for diagnostics only.

| Field                      | Contribution to required delay minus hold                                |
| -------------------------- | ------------------------------------------------------------------------ |
| `clock_skew_ns`            | Capture midpoint minus launch midpoint. Positive skew costs hold margin. |
| `launch_early_ns`          | Launch midpoint minus first launch bound                                 |
| `capture_late_ns`          | Final capture bound minus capture midpoint                               |
| `data_midpoint_advance_ns` | Reference time minus receiver data midpoint                              |
| `data_early_ns`            | Data midpoint minus first data bound, including sample rounding          |

For SDO and SDI one clock endpoint is a fixed supervisor phase, so
the skew term includes that phase. `data_reference` identifies the
source ramp start or the [Q7 fixture midpoint](scan-drive.md#hold-breakdown).
The windows include ringing and sample bracketing. They do not measure
part-to-part threshold variation. If `has_recrossing` is true, inspect
the two active clocks and both data polarities before interpreting the
budget. The full sweep also checks other edges in `threshold_returns`.

The example supervisor launches SDO at half period and samples SDI
at 80% of the period following each shift. Check the first preloaded bit
separately. COMMIT rises one idle period after the final shift and one
period before the next shift. At each 165 the required control delay
minus parallel hold uses the earliest possible 595 latch edge across
all controls and the latest local load release. Compare that bound with
the shortest physical control-to-sense path. Slowing SRCLK cannot buy
same-edge hold margin.

On review PCB `02a2af37d6ff`, restrict the sweep to the original 24
uniform cases (equal drivers and equal loads). All twelve 1 ns cases
flag both clock
and latch recrossings. Seven of twelve 5 ns cases have no sampled
recrossing on any net. None of the three source resistor choices clears
every scenario. Halving both the maximum section length and time step
leaves the same seven cases clear, while six flagged cases change which
pin edges recross. In the eight cases with no added series resistance,
the tightest 4 MHz interstage setup budget is 235.4 ns at U10 → U13.
The largest required delay minus hold is 9.2 ns at U13 → U14 and the
control-to-sense bound reaches 8.6 ns at U12.1. These scenario extrema
identify probe points. Measure SRCLK at U13.11 and U14.11 alongside
U14.14, COMMIT at U13.12 and U12.1, and SDI at U28.31. Resolve the
fitted Nexperia timing, driver and receiver limits before release.

Crossing the four supervisor and four register source choices with
the eight receiver combinations gives 128 cases per series resistance
on the same PCB. Of those, 42 at 0 Ω, 30 at 33 Ω and 18 at 68 Ω have
no sampled reverse crossing anywhere. These counts depend on the
chosen grid. They provide no failure probabilities or resistor choice.

Without extra resistance the tightest 4 MHz interstage setup budget
falls to 233.8 ns at U10 → U13. Required delay minus hold rises to
9.44 ns at U13 → U14. Both extrema occur with a 50 Ω, 5 ns supervisor,
20 Ω, 1 ns register drivers and 8 pF on both register families.
That combination flags recrossings. The timing bounds alone cannot
establish correct shifting.

### Open-drain output enable

TP70 below refers to the earlier layout. Use **TP106** on the
[discrete board](ci-layout.md#tile-probe-and-monitor-contacts).

Run `python -m boards.ci.oe_release "$pcb" > oe-release.json` on a
routed X035 board with TP70 and its placement map. Keep the probe
isolated until the actual scan outputs and the selected rail settle.
TP70 alone cannot prove that every 595 sees the same state.

Use the [routed edge screen](#routed-edge-screen) ladder and the
fitted 1 kΩ pull at its own branch. Start with OE low. Release the
GPIO sink at 5 ns, then pull down at 505 ns. Sweep 20 and 50 Ω sink
resistance, 1 and 5 ns linear conductance ramps, 4 and 8 pF per
receiver and 1 and 20 pF at the jig. Model 4 pF at the GPIO. Sample
at most 50 ps apart and count returns across 30%, 50% and 70% of 3.3 V.
Compare lossless traces with a uniform 3.3 mΩ/mm sensitivity case.
Leave vias lossless. Only the zero series resistance represents
the fitted topology. Put trial series resistance at the GPIO.

On board `0db197e56f95`, each row covers 16 corners. Rise and fall
count cases with at least one threshold return at TP70 or any of the
eleven receivers. The voltage is the lowest sample. High and low
are the latest receiver crossings of 70% and 30% respectively,
measured from the start of the corresponding transition.

| mΩ/mm | Series Ω | Rise | Fall |  Min V | High ns | Low ns |
| ----: | -------: | ---: | ---: | -----: | ------: | -----: |
|     0 |        0 |   10 |    9 | −1.398 |  199.27 |  14.78 |
|     0 |       33 |    8 |   13 | −0.141 |  194.21 |  21.32 |
|     0 |       68 |    3 |   15 |  0.135 |  189.18 |  30.56 |
|   3.3 |        0 |    9 |    9 | −1.358 |  197.97 |  14.71 |
|   3.3 |       33 |    3 |   11 | −0.113 |  193.53 |  21.25 |
|   3.3 |       68 |    1 |   15 |  0.158 |  188.63 |  30.26 |

Do not select a series part from the minimum voltage alone.
Adding 68 Ω improves the negative excursion but 15 of 16 corners
still recross a threshold during assertion with either trace model.
Without a series part the jig can reach its final high threshold
4.72 ns before the last control stage and its low threshold 4.45 ns
early, rounding up. Keep both probe wires disconnected throughout
OE transitions. Qualify a stable address, rail and enable after
settling. Require a new request after any fault.

The sink uses a linear conductance ramp without pad clamps or an
IBIS model. Trace impedance, capacitances, losses and thresholds are
assumptions. Negative samples indicate ringing risk. They cannot
predict clamp currents or prove the device voltage. Check release,
assertion and runt pulses at TP70 and the far outputs with actual
jig loading before allowing live cuts.

## 8. Bench-verify additions

On top of instrumented-ci.md §10's list:

- **X035 supervisor recovery.** Follow the
  [RP2040 pad map](ci-layout.md#supervisor-recovery). Verify RUN isolation
  from 3V3 before connecting a probe. With the tiles powered, pull RUN
  low and check that controls clear and `/OE` rises. Release RUN and
  check that `/OE` stays high through the zero load. Repeat with a valid
  flash image and BOOTSEL asserted. Verify USB boot, then release the
  strap and check normal flash boot after a second reset.
  **Never ground RUN on the legacy V003 fixture.** U28.26 ties to 3V3.
- **Observe round-trip:** commit a known fault pattern, read back the
  expected `sel`/`3V3N` word two transactions later, per tile, with a
  settling interval before the second capture.
- **SWIO tree:** the §6 flash-fan-out checks (deselected-port noise
  margin, SDI false-trigger recovery) run against the tree; stacked-Ron
  and on-path-capacitance effects show up there if anywhere.

## 9. Rejected alternatives

- **Two chains (control + observe separate):** +1 RP2040 pin and a
  second shift routine for no capability — the combined chain already
  reads observe bits on every control transaction.
- **Functional grouping of control bits** (all power bits on one stage,
  all injector bits on others): breaks the one-declaration-per-tile
  capture pattern, turns layout into a cross-board routing fan, and
  mixes unrelated actuators under shared stage failure.
- **Per-tile observe stages (8 × 165):** 8 packages for 2 bits each;
  the `sel`/`3V3N` sense wires run supervisor-ward either way.
- **A second aux stage per special tile** (0/2/5): breaks tile-slice
  uniformity; the extras are seven slow static lines.
- **Storage-clear shift registers (74HC594-class /RCLR):** true
  deterministic POR without the /OE discipline, but Extended-tier only
  at ~10× lower stock than the 595 (queried 2026-10-15), and the
  pull-downs are still required for the Hi-Z window — the discipline
  buys the invariant with the cheapest logic on the market.
- **Separate latch and capture pins** (capture-after-commit in one
  transaction) would spend another RP2040 pin to save one shift
  transaction per readback.
- **I2C/SPI port expanders:** addressing, pull-ups, bus contention,
  and per-transaction latency against one-bit-per-actuator determinism
  — §6's shift-register call, confirmed.
