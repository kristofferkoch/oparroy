# Self-hosted X035 buck for the drop-`3V3` `UNREG`-only cable

Extension of the
[Drop `3V3` from the cable idea](../IDEAS.md#hardware): remove the
`2×3V3` conductors and shrink the segment connector to the 6-contact
`UNREG, GND, A, GND, B, GND` pinout on 3M 3365/6 ribbon (G-S-G geometry
for `A` and `B`, `UNREG` quarantined at the cable edge next to GND),
powering every node locally from `UNREG`. Here the local regulator is
not an off-the-shelf buck IC but a **self-hosted discrete buck**: a
series resistor and zener bootstrap the CH32X035 G8R6 from `UNREG`, the
MCU's own PWM timer drives a high-side PMOS switch back to its 3.3 V VDD
rail, and an on-chip or external comparator coupled to the timer's
hardware brake provides fast overcurrent shutoff.

This is distinct from the V003 idea on the two-wire powerline bus in
[powerline-signalling.md](powerline-signalling.md#10-self-hosted-node-buck-from-unreg).
Here `UNREG` carries **DC power only** — there is no 100/160 kHz powerline
carrier to self-jam — but the noise budget sits next to the `A`/`B` ring
data links, and dropping the shared `3V3` rail makes every node ramp its
local VDD independently.

**Short answer: yes, feasible on a ~9–18 V `UNREG` feed (12 V nominal),
and CH32X035 has the on-chip PWM-to-brake hardware to couple PWM and a
comparator directly.** Three catches shape the design:

1. Plain series-R + zener bootstrap cannot start cleanly at the 5 V end
   of the 5–18 V `UNREG` span. Choosing this bootstrap restricts `UNREG`
   to roughly **9–18 V** unless a current-source bootstrap replaces R.
1. On G8R6 the cleanest on-chip CMP brake path (`CMP_BK`) needs `PC3` —
   the external RST pad — for its negative reference input. An external
   comparator into `TIM1_BKIN` avoids that reset sacrifice, and an OPA
   brake avoids it on-chip at the cost of slower, uncharacterized
   threshold behaviour. ADC feedback is the clean choice for closing
   the 3.3 V voltage loop.
1. **An integrated synchronous buck IC beats it on BOM cost,
   placements, efficiency and start-up robustness** — verified against
   live LCSC prices and vendor PDFs in
   [section 6](#6-integrated-synchronous-buck-comparison). A ~$0.15–0.18
   class synchronous IC plus ~6 passives comes to **fewer per-node
   component dollars than the self-hosted parts** while eliminating the
   bootstrap, the cut-out switch and the 1.8 V POR ramp crawl entirely.
   The self-hosted design below is kept only as a control-flexibility
   experiment, not as the preferred regulator.

Peripheral pin and register facts cited below are cross-checked and
recorded in the X035 sidecars:
[timers](../datasheets/CH32X035/notes/timers.md),
[GPIO/AFIO](../datasheets/CH32X035/notes/gpio-pinout.md) and
[OPA/CMP](../datasheets/CH32X035/notes/opa.md).

## 1. Bootstrap from UNREG (series R, zener, reservoir cap)

Use the already-vendored `BZT52C3V9S` zener (3.7–4.1 V at `Iz = 5 mA`,
`Zzt ≤ 90 Ω` at 5 mA and `≤ 600 Ω` at 1 mA, 200 mW rating —
[facts.md](../datasheets/BZT52C3V9S/notes/facts.md)). Its knee is soft
below a few mA, so the loaded zener node sits lower than 3.9 V — budget
~3.5–3.7 V at a few mA. Feed the zener node through a Schottky `D_boot`
(~0.3 V drop) into VDD, with `C_boot` = 22–47 µF plus 100 nF on VDD and
`R_boot = 1.2 kΩ` (1206, 0.25 W) from `UNREG` to the zener node.

X035 supply and reset numbers from
[power-reset.md](../datasheets/CH32X035/notes/power-reset.md) and
[startup.md](../datasheets/CH32X035/notes/startup.md#reset-and-debug-access):

- POR/PDR is 1.80 V rising / 1.78 V falling typ with only 20 mV
  hysteresis — **below the 2.0 V VDD operating floor**. VDD operating
  range is 2.0–5.5 V; ADC is rated at 3.0–5.3 V (reduced performance
  2.5–5.5 V — [adc.md](../datasheets/CH32X035/notes/adc.md#sources-and-limits)).
- Power-on reset lag `tRSTTEMPO` after POR is 4/17/24 ms (min/typ/max),
  giving `C_boot` extra charge time before code runs. Code starts at
  **8 MHz HCLK** (48 MHz HSI divided by six on reset).
- Run current at 48 MHz HSI is 3.0 mA typ with peripheral clocks off
  (4.2 mA with them on); current at the 8 MHz reset clock is not
  tabulated in the notes — measure it. Standby is ~51 µA, Sleep 1.8 mA.
- OPA and CMP supply is 2–5.5 V with **2.5 V recommended**
  ([opa.md](../datasheets/CH32X035/notes/opa.md#electrical-limits)).

Bootstrap budget with `R_boot = 1.2 kΩ` and `BZT52C3V9S`:

| `UNREG` DC | `I_R` into zener node | Zener / VDD estimate                                      | `R_boot` power | Outcome                                                     |
| ---------- | --------------------- | --------------------------------------------------------- | -------------- | ----------------------------------------------------------- |
| 5 V        | ~1.25 mA              | Cannot hold ~3.5 V under MCU load                         | ~4 mW          | **Fails to start cleanly** — MCU starves                    |
| 9 V        | ~4.6 mA               | Zener node ~3.5 V, VDD ~3.2 V after `D_boot`              | ~26 mW         | Viable lower feed bound                                     |
| 12 V       | ~6.9 mA               | Zener node ~3.65 V, VDD ~3.3 V after `D_boot`             | ~57 mW         | Nominal target point                                        |
| 18 V       | ~11.8 mA              | Zener takes ~9 mA even at 3 mA MCU load (~35 mW in zener) | **~168 mW**    | Works, but needs **1206 / 0.25 W** R (exceeds 0.125 W 0805) |

Two bootstrap design consequences:

- **This rules out a 5 V `UNREG` bus.** Covering 5 V with `R_boot`
  ~330 Ω would drive ~44 mA at 18 V (~0.64 W in R) and pull ~140 mW in
  the zener. Dropping 5 V is consistent with the Drop-`3V3` idea's own
  note that a 9–12 V feed is far more relaxed than 5 V — state the feed
  range explicitly as **9–18 V** (or replace R with a constant-current /
  depletion-FET bootstrap feed for full 5–18 V).
- **POR release at 1.8 V is not a safe execute threshold.** If VDD
  stalls near 1.8–2.5 V or later sags in a brownout, the MCU can run
  flash code below its 2.0 V floor and below the ADC's 2.5 V floor.
  First-instruction firmware must keep peripheral clocks and gate
  outputs off (reset defaults: GPIOs floating input, TIM1 `MOE = 0`) and
  arm **PVD** immediately. Use `PWR_CTLR` `PLS` directly (check the SDK
  helper caveat in
  [quirks.md](../datasheets/CH32X035/notes/quirks.md#platform-and-recovery)):
  - `PLS = 01` (2.32 V rise / 2.30 V fall) during bootstrap and
    handover — sits well below the ~3.2 V bootstrap VDD and well above
    the 1.78 V PDR.
  - Once on the 3.3 V buck rail, raise to `PLS = 10` (3.02 V rise /
    3.00 V fall) so brownout trips near 3.0 V instead of 1.78 V.
  - PVD hysteresis is only **20 mV typ** — latch a software fault state
    on the falling crossing (EXTI26 or polling `PVDO`) and clear it only
    after VDD has stayed high for a delay, never drive PWM directly from
    unlatched `PVDO`. Do not qualify startup on `VREFINT` (`ADC_IN15`)
    alone: ADC channels 3, 7, 11 and 15 are excluded on lots whose fifth
    digit from the end is 0 (DS0 lot note; see
    [adc.md](../datasheets/CH32X035/notes/adc.md#sources-and-limits) and
    [quirks.md](../datasheets/CH32X035/notes/quirks.md#gpio-and-analog-cross-checks)).
    PVD itself uses hardware `PLS` thresholds, independent of the ADC
    channel-15 mux.

Also mind **hot-plug ringing on `UNREG`** fed down cable inductance: R
and `C_boot` smooth the ramp, but a hot-plug LC overshoot on `UNREG` can
push the zener node above `BZT52C3V9S`'s clamp before `C_boot` charges.
Keep `UNREG` feed protection (input TVS / series R or soft-start — an
open item in the Drop-`3V3` idea itself) ahead of or shared with the
bootstrap branch and verify VDD stays under the 5.5 V recommended and
6.0 V abs-max VDD limits on plug-in.

## 2. Handover from bootstrap to buck without parking the buck at 0 %

If `D_boot` feeds VDD from a ~3.65 V zener node, bootstrap holds VDD at
~3.3–3.4 V — **at or above a 3.3 V buck setpoint**. With `D_boot` still
conducting, a voltage-regulated buck senses its output above target and
parks at 0 % duty forever. And never disconnect only the zener's ground
leg while `R_boot` stays tied from `UNREG`: with nothing shunting the
resistor current, `(UNREG − VDD)/R_boot` (~7 mA at 12 V, ~12 mA at 18 V)
is pushed straight into VDD, and an asynchronous buck with a Schottky
catch diode **sources current but cannot sink it** — VDD overvolts.

A clean handover with the `3.9 V` zener and `D_boot` uses a small
**default-ON high-side switch in series with `R_boot` on the `UNREG`
side**, leaving the zener clamp connected:

Pin-to-pin net list (unambiguous and easy to port into a DSL capture):

```text
Q1 PNP (VCEO >= 40 V class): E -> UNREG, C -> boot_sw, B -> qb1
R_be  (100 kΩ): qb1 -> UNREG                     (E-B pull-up for OFF)
R_pb  (10 kΩ):  qb1 -> q2_c                      (limits Q1 base current)
R_boot (1.2 kΩ, 1206 0.25 W): boot_sw -> boot_z
Zener BZT52C3V9S: cathode -> boot_z, anode -> GND
C_boot (22-47 µF) + 100 nF: boot_z -> GND
D_boot (Schottky): anode -> boot_z, cathode -> VDD
Buck 3.3 V output: -> VDD directly

Q2 NPN (VCEO >= 40 V class, e.g. BC847): C -> q2_c, E -> GND, B -> qb2_b
R_b   (33 kΩ):  UNREG -> qb2_b
R_q2be (10 kΩ): qb2_b -> GND                     (shunts off-state leakage)
Q3 `2N7002` NMOS: D -> qb2_b, S -> GND, G -> q3_g
R_q3g (47 kΩ):  q3_g -> GND
GPIO_cut: connects to q3_g (sees only VDD-level gate voltage)
```

- `Q2` collector sees `qb1` ≈ `UNREG` when `Q2` is off, so both `Q1` and
  `Q2` need **VCEO ≥ 40 V** (higher if hot-plug ringing on `UNREG` is not
  already clamped upstream). `Q1` VEB stays forward-biased near ~0.7 V
  when on because `R_pb` limits base current (`Ib_Q1 ≈ 1.1 mA` at 12 V,
  `~0.8 mA` at 9 V, `~1.7 mA` at 18 V); `R_be` pulls base back to emitter
  when `Q2` turns off.
- `Q3` is `2N7002` (C8545 Basic,
  [facts.md](../datasheets/2N7002/notes/facts.md)) switching ≤0.5 mA of
  `Q2` base-node current through `R_b` — drain sits below ~0.7 V, and
  its gate never sees more than VDD. Its 47 kΩ gate pull-down holds `Q3`
  off during MCU reset/high-Z.
- **Startup / MCU reset (`GPIO_cut` high-Z):** `Q3` off → `R_b` (33 kΩ)
  supplies `Ib_Q2 ≈ 0.18 mA` at 9 V and ~0.45 mA at 18 V after
  `R_q2be` leakage shunt → `Q2` saturates (forced β ≈ 4–5) → pulls
  `Q1` on via `R_pb` → `R_boot` connects to the bootstrap zener node.
  Bootstrap is ON by default with zero firmware action.
- **Cut over once buck is running:** firmware soft-starts the buck duty
  from 0 % with `OC3CVR` preload while `D_boot` still supplies VDD. Once
  ADC reads the buck output at its 3.3 V target and VDD is stable above
  PVD, firmware drives `GPIO_cut` high → `Q3` on → `Q2` base pulled to
  GND → `Q2` off → `R_be` turns `Q1` off → `R_boot` is cut off from
  `UNREG`. VDD moves only the small step from bootstrap (~3.3 V) to buck
  (3.3 V) while the buck is already regulating; the zener remains
  connected as a clamp and `D_boot` reverse-biases.
- **Fault / brownout auto-recovery:** if the MCU later resets or browns
  out, `GPIO_cut` goes high-Z, `Q3` turns off and `Q1` turns back on —
  bootstrap reconnects automatically. Pair with a firmware restart
  backoff based on `RCC->RSTSCKR` reset flags (bit 29 IWDG, clear via
  bit 24 — see
  [startup.md](../datasheets/CH32X035/notes/startup.md#watchdog-restart-evidence))
  so a persistent overload on 3.3 V hiccups slowly instead of pulsing
  `UNREG` at a high rate.

If you omit the cut-out switch entirely, `R_boot` keeps bleeding ~7 mA
(at 12 V) to ~12 mA (at 18 V) from `UNREG` into the bootstrap zener even
after handover — comparable to or exceeding the ~3–6.5 mA cable draw of
the 3.3 V load itself. On a power-drop-limited feed that bleed works
against the reason for dropping `3V3`, so budget the cut-out switch.

## 3. Buck power stage and gate drive

Async **high-side PMOS switch + Schottky catch diode** keeps the 3.3 V
output ground-referenced and needs only one switched gate drive:

- **PMOS rating:** `UNREG` 9–18 V with hot-plug ringing wants a **40–60 V
  VDS** P-FET (IDEAS's Drop-`3V3` bullet notes ≥24 V parts only as a
  floor). `AO3401A` (C15127 Basic, 30 V VDS, `VGS` max ±12 V,
  `RDS(on)` ≤ 60 mΩ at `VGS = −4.5 V`, `Ciss` ~645 pF — see
  [AO3401A facts](../datasheets/AO3401A/notes/facts.md)) is fine for a
  12 V bench prototype but tight on 30 V VDS for 18 V `UNREG`. `RDS(on)`
  is minor at these currents — Schottky `Vf`, gate drive and switching
  edges dominate loss.
- **`VGS` clamp is mandatory:** pulling the PMOS gate straight to GND at
  12–18 V exceeds ±12 V `VGS` abs max. Clamp gate-to-source with a ~10 V
  zener and size the gate pull-down resistor so clamp current flows
  without driving gate below `UNREG − 10 V` minus margin; keep VGS
  within roughly −4 to −10 V across `UNREG` = 9–18 V (at 9 V a ~10 V G–S
  zener does not conduct and VGS sits near −9 V, which is fine).
- **Level shift:** MCU PWM GPIO → `2N7002` (60 V VDS — its drain sits at
  PMOS gate potential `UNREG` when off) → PMOS gate network. Put a
  **47 kΩ pull-down from `2N7002` gate to GND** so reset / brownout /
  watchdog high-Z turns the power PMOS **off** unconditionally. `2N7002`
  `VGS(th)` up to 2.5 V is fine for the mA-level gate-pull current at
  3.3 V gate drive. Turn the PMOS off through a pull-up resistor to
  `UNREG` **with a speed-up capacitor across it**, or a small BJT
  totem-pole stage after the NMOS — a bare multi-kΩ pull-up into ~645 pF
  `Ciss` plus Miller charge turns the PMOS off over microseconds, most
  of a 10 µs switching period.
- **Catch diode, inductor and caps:** Schottky rated ≥40–60 V and sized
  for freewheel current (price and stock on LCSC; new BOM value); power
  inductor with `Isat` above the current-limit trip point and SRF well
  above `f_sw`; low-ESR output capacitor bank sized with `C_boot` so
  handover and pulse-skip transients stay inside the 3.3 V ±5–10 % band
  (local payload 3V3 loads also sit on this rail). Keep `C_in` (tapped
  from `UNREG`) local to the PMOS-catch loop to minimize hot switching
  current loops near the `A`/`B` front end.

## 4. PWM + comparator coupling on CH32X035G8R6

### PWM timer and pin choice

Use **TIM1**, not TIM3 (no brake, no `RPTCR`, no complementary outputs)
and not TIM2: TIM2 is needed for link training capture on `PA3`
(`TIM2_CH4`, see
[ports.md](../datasheets/CH32X035/notes/ports.md#training-one-end-per-cable))
and CMP `MODE=0` outputs also feed internal TIM2 channels. Unlike V003,
X035 **TIM2 also has `BDTR`/`MOE` brake and `RPTCR`**, so TIM2 *could*
run a buck, but leaving TIM2 free for link training and capture avoids
contending with link bring-up. `CMP_BK` is TIM1-only.

- **Buck PWM pin: `TIM1_CH3` on `PB11`** (QSOP28 pin 26, default
  `TIM1_RM = 0`). `PB11` is unallocated in
  [design/x035_pins.py](../design/x035_pins.py) and untouched by the CI
  watchdog trial leads (`PB6`/`PB7`). TIM1 at 48 MHz gives 20.8 ns duty
  steps (at 100 kHz `ATRLR = 479`, ~480 steps; at 50 kHz ~960 steps).
  Enable `OCxPE` preload for duty updates on update events; `RPTCR` can
  decimate update interrupts (e.g. one control ISR every N PWM periods)
  instead of running a 100 kHz ISR.
- **Buzzer collision on TIM1:** `PB9` (`buzzer` in `x035_pins.py`) is
  `TIM1_CH1` and shares `ATRLR` with the buck PWM. When the buck uses
  TIM1 at a fixed switching period, run the buzzer as a **GPIO software
  toggle from a timer tick** (or only when PWM is off) rather than
  independent TIM1 audio PWM on `PB9`.
- **Do not enable `C1N`/`C2N` on CI tiles:** at `TIM1_RM = 0`, `C1N` is
  `PB6` and `C2N` is `PB7` — CI tiles bind `PB6` to watchdog `ka` and
  `PB7` to `sel` (`design/x035_full.py`). Keep baseline buck asynchronous
  (only `CC3E` output enabled on `PB11`); `C3N` is `PB8` if a future
  synchronous variant is ever explored.
- **Braked and disabled pin levels:** configure `TIM1_BDTR` with
  `OSSI = 1` and `OIS3 = 0` so when `MOE = 0` (reset, brake or software
  disable) `PB11` actively drives **low** (level-shift NMOS off = PMOS
  off). Leave `LOCK = 0` during bring-up so `BKE`/`BKP`/`OIS3` stay
  editable, and remember `BKE`/`BKP` writes take one `HB` clock to take
  effect. Note `TIMx_CTLR1.OE_MODE` resets to 1, leaving the pin floating
  if `CEN = 0` — the external 47 kΩ pull-down on the NMOS gate covers
  that state too. For immediate firmware shutdown on a fault ISR, write
  the software brake bit `BG` in `TIM1_SWEVGR` (sets `MOE = 0`
  immediately) rather than only writing `CEN = 0`.

### Comparator-to-PWM coupling options

All options share the same buck PWM (`TIM1_CH3` on `PB11`) and ADC
voltage feedback. They differ in how the **fast overcurrent/overload
trip** reaches the timer brake.

**Option C1 — on-chip CMP1 to TIM1 `CMP_BK` (no external comparator IC; sacrifices external RST on `PC3`):**

- Wire CMP1 positive input (`PSEL1 = 1`) to **`PA0`** (pin 9, free on a
  standalone node) and negative reference input (`NSEL1 = 0`) to
  **`PC3`** (pin 8). Set CMP1 `MODE1 = 0` so CMP1 routes internally and
  does **not** drive its `PA1` pin (`pot` in `x035_pins.py`).
- Configure in `OPA_CTLR2` (unlock via `CMP_KEY` first): `EN1 = 1`,
  `MODE1 = 0`, `PSEL1 = 1`, `NSEL1 = 0`, `HYEN1 = 1` for noise immunity,
  and **`EN3 = 0`** — `CMP_BK` uses `EN3` as its selector, so `EN3 = 0`
  both selects CMP1 as brake source and keeps CMP3 disabled. Write
  `TIM1->CTLR1` bit 12 `CMP_BK` (`TIM_CMP_BK` = `0x1000` — note it
  shares its hex mask with `TIM_BKE` in `BDTR`, different register), set
  `BKE = 1`, `BKP = 1` (active high trip), `OSSI = 1`, `OIS3 = 0`, and
  choose `AOE`:
  - `AOE = 1`: MOE re-arms at the next update event — automatic
    **cycle-by-cycle current limiting** (braked for the rest of the
    pulse, resumes next period).
  - `AOE = 0`: `MOE` stays cleared until firmware sets it — **latch-off
    overcurrent fault** cleared deliberately after a backoff delay.
- **Costs and traps:**
  - **`PC3` must stop being reset:** set `RST_MODE` option bits 4:3 to
    `11` (reset disabled — the one code RM Table 20-4 and SDK agree on,
    see [startup.md](../datasheets/CH32X035/notes/startup.md#reset-and-debug-access)
    and [quirks.md](../datasheets/CH32X035/notes/quirks.md#platform-and-recovery)).
    POR/PDR still work, but external reset pin, reset button and the CI
    fixture's external reset sink on `PC3` are gone. **Not acceptable on
    CI tiles**; on product nodes whose 6-contact cable has no reset wire
    it may be acceptable.
  - `CMP_BK` vs `MODE1 = 0` behaviour is **not specified in RM** — the
    manual names CMP channel outputs for `CMP_BK` without saying whether
    `MODEx` gating affects the brake tap. Scope-confirm before trusting
    it; if brake needs `MODE1 = 1`, `PA1` is driven by CMP1 output and
    `pot` must move off `PA1`.
  - CMP electrical specs (offset ±5 mV typ / ±18 mV max, delay 15 ns typ
    / 50 ns max, hysteresis ±24 mV typ with no min/max row) are **5 V
    test-condition numbers** — characterize at ~3.3 V VDD on the bench.
  - CMP input bias current is not tabulated in DS0 Table 3-27 — size the
    `PC3` threshold divider low enough (or buffer it) and measure so
    input bias doesn't shift the trip point.

**Option C2 — on-chip OPA1 to timer brake via `OPA_CFGR1` (avoids `PC3` entirely; slower, for overvoltage/latch or coarse overcurrent):**

- `OPA_CFGR1` `BKIN_EN1` + `BKIN_SEL` can route **OPA1 output to TIM1
  brake** (`BKIN_SEL = 0`) or TIM2 brake (`BKIN_SEL = 1`), and OPA2 to
  either timer — independent of `CMP_BK`, requiring `TIM1_BDTR.BKP = 1`
  (active high) and `BKE = 1`.
- Free OPA1 pins without touching links/SDI/`PC3` on a standalone node:
  `PSEL` on **`PB8`** (`O1P1`, pin 23, free) and `NSEL` on **`PB6`**
  (`O1N1`, pin 21 — free on standalone node, **occupied by `ka` on CI
  tiles**; `PA6` `O1N0` is `button_a` in the current allocation).
  Open-loop comparator configuration: `FB_EN = 0`, sense divider on
  `PB8`, threshold divider on `PB6`. If the internal brake path turns
  out to require the OPA output pin AF enabled, OPA1 `MODE = 1` routes
  its output to **`PB5`** (free on shared lead `PB1/PB5` — then keep
  external `TIM1_BKIN` off `PB5`, or use `TIM1_RM = 1` which keeps CH3 on
  `PB11` and moves `BKIN` to `PA6` — verify pin table).
- Limits: OPA open-loop output slews at **5 V/µs typ** and saturates at
  ≥`VDD−300 mV` high (5 kΩ load, 5 V test) / ≤10 mV low — a ~0.6 µs
  slew for a 3 V swing before timer digital threshold crossing, plus
  undocumented internal brake threshold/hysteresis. Good for a
  **latching overvoltage or average-overcurrent shutdown** (`AOE = 0`),
  too slow and loosely specified for tight cycle-by-cycle peak-current
  limiting. Optionally OPA `RST_EN1` can trigger a system reset on an
  overvoltage condition in hardware — treat as an experimental backstop
  and bench-confirm before enabling.

**Option C3 — external comparator (`TLV3201` or similar) to `TIM1_BKIN` pin `PB5` (recommended for bring-up; no `PC3` or `PA2` sacrifice):**

- Use `TLV3201` (vendored notes, not yet in `design/parts_db.py` — check
  LCSC stock/JLCPCB tier): 2.7–5.5 V supply (valid once bootstrap VDD
  exceeds 2.7 V — during the ramp TIM1 `MOE = 0` anyway), 4 mV max input
  offset at 5 V mid-supply, 1.2 mV typ hysteresis, 55 ns max delay at 5 V
  / 15 pF, common mode 0.2 V beyond rails
  ([facts.md](../datasheets/TLV3201/notes/facts.md)). Both sense and
  threshold stay in **external analog components** — they cost no G8R6
  GPIO pins.
- Route comparator output to **`PB5`** (`TIM1_BKIN` default pin at
  `TIM1_RM = 0` — shared lead `PB1/PB5`, keep `PB1` as an unused input).
  Set `TIM1->CTLR1` `CMP_BK = 0` so `BDTR` brake comes from the external
  `BKIN` pin (RM `CMP_BK` mux default), `BKE = 1`, `BKP` matching trip
  polarity (with sense on `IN+` and threshold on `IN−`, output rises on
  trip → `BKP = 1`), `OSSI = 1`, `OIS3 = 0`. Check comparator output
  stage type on its datasheet before sizing a bias/pull resistor on
  `PB5`, and choose pull direction so a disconnected comparator parks
  in a safe state.

### Current-sense placement without ground bounce or high-side CM blowup

CMP/ADC/TLV3201 inputs have common-mode within (or slightly beyond) the
local 3.3 V rail — a shunt between `UNREG` and the PMOS source has
common-mode at `UNREG` (9–18 V) and needs a dedicated high-side current
sense amplifier (an extra IC that undercuts this whole idea). Putting a
shunt in **MCU GND** lifts logic ground relative to cable ground and
shifts UART link thresholds — avoid.

Practical ground-referenced compromise: put a small shunt
(e.g. ~0.22–0.47 Ω, power-rated) **in series with the catch-diode
freewheel return to GND** (diode anode → shunt → GND, sense at diode
anode). During off-time, freewheel current `I_L` develops
`I_L × R_shunt` above GND (e.g. 0.33 Ω at 0.4 A gives ~130 mV), which is
ground-referenced and well clear of the ±18 mV max CMP offset and 4 mV
TLV3201 offset after a small RC filter. Caveats to design around:

- It senses inductor current **only during freewheel (off-time)**, not
  during the on-pulse. A trip during off-time truncates/pauses subsequent
  drive via brake (`AOE = 1` pulse-skipping or `AOE = 0` latch), limiting
  runaway into a 3.3 V overload within roughly a switching cycle's
  current overshoot — but it cannot interrupt a turn-on transient
  mid-on-time. A shorted high-side PMOS or `UNREG` fault needs upstream
  `UNREG` current limiting/fusing regardless.
- For ADC visibility of current (foldback diagnostics), sample the
  freewheel sense pulse synchronously (injected ADC on `TIM1 CC3` with
  compare timing placed in the off-window) or filter/average it — do not
  treat a once-per-period filtered average as peak current protection.
  Use the comparator + hardware brake for peak protection and ADC for
  slow foldback/diagnostics.

### Voltage regulation loop: ADC + firmware duty/PFM control

Close steady-state 3.3 V regulation with **ADC + firmware PI / PFM**
rather than pure analog bang-bang voltage mode (which on G8R6 also needs
`PC3` as reference and fights hysteresis/offset spread):

- **Feedback pin: `PB0` (`ADC_IN8`, pin 14)** — free on a standalone node
  and compatible with all three protection options above (`PA0` is left
  free for CMP1 `PSEL` in option C1). `ADC_IN8` is **not** one of the
  lot-excluded ADC channels (3, 7, 11, 15). Divider e.g. 4.7 kΩ / 4.7 kΩ
  (Thévenin ~2.35 kΩ, draws ~0.35 mA from 3.3 V) plus a ~10 nF filter cap
  to GND at the ADC pin and the longest sample time (11 sample clocks):
  DS0 Table 3-24 allows up to ~6.14 kΩ external source R at 8 MHz
  `ADCCLK` at the longest sample setting
  ([adc.md](../datasheets/CH32X035/notes/adc.md#sources-and-limits)) —
  2.35 kΩ plus a local hold cap has generous margin. Run `ADCCLK` at
  6 MHz nominal (`/8` from 48 MHz HCLK, within the 3–8 MHz spec at
  VDD ≥ 3.2 V) once on buck VDD.
- **Phase-controlled sampling:** `PB11` is `TIM1_CH3`, and `TIM1 CC3` is
  an **injected-group ADC trigger** (`JEXTSEL` for `TIM1 CC3`,
  `ADC_ExternalTrigInjecConv_T1_CC3` = `0x0`, set `JEXTTRIG` —
  [adc.md](../datasheets/CH32X035/notes/adc.md#configuration-and-readout)).
  Place the compare event where the switching spike has settled (or
  trigger off `TIM1 TRGO` / `CC2` rule group with DMA1 channel 1 — free
  in [dma.md](../datasheets/CH32X035/notes/dma.md), which holds ADC and
  is unused by the four link UART DMA channels 7/6 and 2/3). Injected
  conversions have **no DMA**, so a JEOC ISR reading `IDATAR1` with a
  1/N decimation counter runs the fixed-point PI loop at a few kHz–tens
  of kHz even when PWM switching runs at 100–200 kHz (RV32IMAC has
  hardware multiply, 20 KB SRAM — cheap loop, bounded rate).
- **DCM and light load:** at `L = 100 µH`, `12 V → 3.3 V`, `f_sw = 100 kHz`,
  duty `D ≈ 0.275` and inductor ripple `ΔI ≈ 0.24 A` p-p — far above the
  ~10–20 mA node load, so the converter runs in **discontinuous
  conduction (DCM)** with load-dependent duty-to-output gain. A larger
  inductor (e.g. 220–470 µH, checking DCR and `Isat`) reduces ripple;
  either way tune the loop on the real load and use **PFM / pulse
  skipping** at light load (set next period's preloaded compare value to
  0 pulses for a full period rather than toggling `MOE` mid-pulse) to
  keep idle draw and output ripple low. Note `C_in` energy draw from
  `UNREG` comes in bursts under PFM — check that burst current spikes
  on the common `UNREG` rail do not pull neighbouring nodes' VDD down.
- **Switching frequency choice:** no powerline carrier constrains `f_sw`
  here. Pick `f_sw` above audio (e.g. 50–200 kHz — 100–200 kHz also gives
  fine TIM1 duty resolution at 48 MHz), away from any narrow receiver
  sensitivity band of the `A`/`B` PHY, and trade gate edge speed against
  ringing (`C_speedup` tuning): switching ripple on local VDD and ground
  bounce couple into UART/comparator receivers on the 3.3 V domain
  (`ports.md` gives VIL ≤ 0.7 V / VIH ≥ 1.8 V at 3.3 V and Schmitt
  hysteresis only at 5 V). Measure `A`/`B` error rates at cable reach
  with the buck at `f_sw` and load steps before locking the frequency.

### Worked G8R6 pin summary alongside `design/x035_pins.py`

| Function                             | Pin / lead                                | Package pin         | Status in `x035_pins.py` / notes                      |
| ------------------------------------ | ----------------------------------------- | ------------------- | ----------------------------------------------------- |
| Buck PWM                             | `PB11` (`TIM1_CH3` default)               | 26                  | Free                                                  |
| V_out ADC feedback                   | `PB0` (`ADC_IN8`)                         | 14                  | Free; channel 8 not in lot-excluded set               |
| Option C3 ext. comparator trip       | `PB5` (`TIM1_BKIN` default)               | 20 (`PB1/PB5` lead) | Free lead; hold `PB1` input                           |
| Option C1 CMP1 sense                 | `PA0` (`C1P1` PSEL = 1)                   | 9                   | Free (external shunt/threshold net into CMP)          |
| Option C1 CMP1 reference             | `PC3` (CMP1 `NSEL1 = 0`)                  | 8                   | **RST pad — requires `RST_MODE = 11`**                |
| Option C2 OPA1 sense / ref           | `PB8` / `PB6`                             | 23 / 21             | Free standalone; `PB6` is `ka` on CI                  |
| Bootstrap cut-out (`GPIO_cut` to Q3) | any free GPIO, e.g. `PB12`                | 27                  | Free (Q3 `2N7002` isolates pin from `UNREG` pull-ups) |
| Link, debug, BOOT unchanged          | `PA2/PA3`, `PB3/PB4`, `PC18/PC19`, `PC17` | —                   | Untouched by C3                                       |

## 5. Drop-`3V3` system interactions beyond the converter

Dropping the shared `3V3` wire changes failure timing even if the buck
works perfectly:

- **Neighbours are live while local VDD is still ramping.** With a
  shared `3V3` rail, nodes rise together; with per-node `UNREG` bucks,
  bootstrap `C_boot` tolerance, zener knee spread, soft-start ramps and
  brownout retries stagger local VDD ramps by tens of milliseconds.
  A neighbour's TX and bias feed drive cable lines while local VDD is
  0 V or ~1.9 V. MCU pins with VDD = 0 tolerate only −0.3…+0.3 V
  ([power-reset.md](../datasheets/CH32X035/notes/power-reset.md#supply-envelope)),
  and passive resistors cannot hold a dead MCU pin below 0.3 V against a
  3.3 V neighbour drive through 470 Ω resistors without killing logic
  high levels ([x035-bias.md](x035-bias.md#static-limits)).
  The `x035_ac.py` front end buffers TX and RX externally with
  `SN74LVC2G17` on local VDD — its `Ioff` is ±10 µA at `VCC = 0` and
  `VI`/`VO` = 5.5 V, **but** the sidecar notes explicitly warn those
  conditions give no Y-output voltage bound into a floating MCU input
  as supply ramps and do not specify disabled output level as VCC falls
  ([SN74LVC2G17 facts](../datasheets/SN74LVC2G17/notes/facts.md)).
  Bench-qualify independent local VDD ramps with live neighbours driving
  both `A` and `B` before committing to drop-`3V3`.
- **Buck self-power brownout and link state:** on `UNREG` sag at the far
  end of a long one-ended feed (loop R ~0.285 Ω/m for 1 `UNREG` + 3 GND in
  the Drop-`3V3` pinout), local buck VIN droops, local 3.3 V sags, PVD
  latches fault and the node stops forwarding — potentially before POR.
  That reintroduces link interruption under bus brownout that the shared
  3V3 rail distributed differently. Set PVD latch thresholds and
  firmware forwarding shutdown so a browning-out node stops driving
  `A`/`B` cleanly (and does not oscillate PWM into brownout); verify
  watchdog/bypass behaviour at power-on and brownout (an explicit open
  question in the Drop-`3V3` bullet). Remember X035's IWDG runs from
  **HSI/1024**, not an independent LSI, so IWDG does not prove recovery
  from HSI loss ([startup.md](../datasheets/CH32X035/notes/startup.md#watchdog-restart-evidence)).
- **Shared `UNREG` fault coupling:** a node whose buck input or PMOS
  shorts drags `UNREG` down for every node and for payload loads. Local
  soft-start limits turn-on duty ramp on VDD, not hot-plug inrush into
  `C_in` or short-circuit current into a failed PMOS. Per-node input
  current limiting / fuse / eFuse and local fault isolation are still
  needed for a multi-drop `UNREG`-only bus, and must be costed into any
  comparison against a shared 3V3 feed.

## 6. Integrated synchronous buck comparison

Two user follow-ups prompted a real price/spec check (LCSC live catalog
API and manufacturer PDFs, snapshot **2026-12-27**, USD prices):

1. **Does an integrated buck have both switches?** Synchronous buck ICs
   do: they integrate the high-side switch MOSFET and the low-side
   synchronous-rectifier MOSFET, plus gate drivers and dead-time control,
   bandgap reference, oscillator, internal loop compensation, UVLO,
   internal soft-start, cycle-by-cycle current limit, hiccup short-circuit
   protection and thermal shutdown. The tiny 100 nF bootstrap capacitor
   for the internal high-side gate driver is still external (`BS` to
   `LX`/`SW`). Not every integrated buck has both FETs — asynchronous
   parts still need an external catch Schottky; here they are also not
   cheaper (e.g. Silergy `SY8401ABC`, explicitly asynchronous 50 V /
   0.8 A, LCSC $0.36–0.46 — pricier than the synchronous `SY8301ABC`).
1. **Higher `f_sw` and efficiency** are real advantages of a dedicated
   IC here — see the loss breakdown below.

All candidate ICs below are synchronous with both switches and internal
compensation. LCSC `smtLabel` (`BASE` = Basic, `EXPAND` = Extended) was
cross-checked against known Basic parts (`C25744`, `C14663`) and a JLCPCB
page (`SM8102ABC` Extended) and matches JLCPCB's own Basic/Extended
labels (`SY8301ABC` confirmed `Extended` and `Synchronous Rectifier: Yes`
on its JLCPCB part page). Stock numbers are LCSC store stock at the
snapshot — re-check JLCPCB assembly stock and JLCPCB SMT cart prices when
quoting (JLCPCB SMT unit prices can run a few percent above LCSC store
ladders).

### Candidate synchronous ICs (all SOT-23-6, Extended at JLCPCB)

| Part (LCSC code)                                                            | VIN operating (abs max)         | `f_sw`                      | `Iq` typ and light-load mode                                                                                                                | LCSC unit price at ladder                                | Fit for `UNREG`                                                                                                                                                                                                                                                                                                                                                         |
| --------------------------------------------------------------------------- | ------------------------------- | --------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| [SY8301ABC](https://www.lcsc.com/product-detail/C2927130.html) (`C2927130`) | **4.5–40 V** (40 V)             | **2 MHz** typ (1.6–2.4 MHz) | **22 µA** (12–28 µA), **PFM / light-load efficient mode**                                                                                   | $0.2284 (min 5), $0.1761 @50, $0.1506 @150, $0.1278 @500 | **Best overall candidate.** Covers full 5–18 V `UNREG`, 40 V tolerance against hot-plug ringing, `EN` rated 40 V so tie straight to VIN (0 `EN` resistors). [Sidecar facts](../datasheets/SY8301/notes/facts.md): `RDS(on)` 380/180 mΩ, `Vref` 0.8 V ±1%, `tSS` **1 ms typ**, min on-time 80 ns. LCSC stock 26,755                                                      |
| [RY8310](https://www.lcsc.com/product-detail/C370876.html) (`C370876`)      | 4.5–30 V (`EN` abs max 32 V)    | 1.4 MHz                     | **600 µA**, **Force-PWM only** (no PFM)                                                                                                     | $0.1117 (min 5), $0.0938 @50, $0.0849 @150               | Cheaper 30 V sync option, but Force-PWM + 600 µA `Iq` costs ~7.2 mW of IC overhead at 12 V even with zero load — worse idle efficiency than `SY8301`. [Vendor PDF](https://datasheet.lcsc.com/datasheet/pdf/e6404f8fa095715a0c0ca8ebe3941e80.pdf): `RDS(on)` 200/150 mΩ, `Vref` 0.8 V                                                                                   |
| [MT2492](https://www.lcsc.com/product-detail/C89358.html) (`C89358`)        | **4.5–16 V** (**abs max 17 V**) | 0.6 MHz                     | PDF table **0.4 mA typ / 0.6 mA max** (LCSC param says 300 µA — [sidecar flags discrepancy](../datasheets/MT2492/notes/facts.md)), PFM mode | $0.0453 (min 5), $0.0373 @50, $0.0337 @150               | **12 V nominal feed only** — `VIN` abs max 17 V leaves almost no hot-plug margin even on 12 V without a local clamp, and never works on 18 V `UNREG`. `EN` abs max **6 V** → needs 2 extra resistors in a VIN divider (100 kΩ / 47 kΩ gives EN ≈ 3.8 V at 12 V, ~5.1 V at 16 V). Cheap IC is still **Extended** (`smtLabel = EXPAND`). `RDS(on)` 90/70 mΩ, `Vref` 0.6 V |
| [JW5026](https://www.lcsc.com/product-detail/C185109.html) (`C185109`)      | 4.7–40 V                        | ~1.1 MHz (0.75–1.25 MHz)    | 40 µA (LCSC param)                                                                                                                          | $0.4111 @1, $0.3239 @10, $0.2861 @30, $0.2384 @100       | Second 40 V sync option (`Synchronous Rectifier: Yes` on JLCPCB page snippet), Extended, pricier than `SY8301` at LCSC ladder prices                                                                                                                                                                                                                                    |

Sidecar PDFs and extracted pin/electrical tables are archived locally
for `SY8301` ([facts](../datasheets/SY8301/notes/facts.md)) and `MT2492`
([facts](../datasheets/MT2492/notes/facts.md)); `RY8310` and `JW5026`
figures above cite their vendor datasheet PDFs and LCSC catalog fields.

### Full external BOM and per-node component price

SOT-23-6 synchronous parts use pins `BS`, `GND`, `FB`, `EN`, `IN`, `LX`.
For `SY8301` with `EN` tied to `IN` (allowed up to 40 V abs max; datasheet
warns only not to leave `EN` floating), external parts are **7
placements** (datasheet Figure 1 and Applications Information):

| Role                                                   | Candidate part                                                                                                                                                | Tier                                                                  | LCSC unit price                     |
| ------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------- | ----------------------------------- |
| Buck IC                                                | `SY8301ABC` `C2927130`                                                                                                                                        | Extended                                                              | $0.1761 @50 / $0.1506 @150          |
| Inductor `L` = 4.7 µH                                  | `CR4018-4R7M` `C520304` (Isat 1.7 A, DCR 90 mΩ — large `Isat` margin; sized for IC class, fine for 15 mA load)                                                | Extended in this pick (pick a Basic inductor at capture if available) | $0.0460 @10 / $0.0366 @100          |
| Input cap `CIN` 4.7 µF 25 V 0805 (`CL21A475KAQNNNE`)   | `C1779` (datasheet recommends 4.7 µF low-ESR `CIN`)                                                                                                           | **Basic**                                                             | $0.0198 @20 / $0.0149 @200          |
| Output cap `COUT` 22 µF 6.3 V 0603 (`CL10A226MQ8NRNC`) | `C59461` (already in `design/parts_db.py`)                                                                                                                    | **Basic**                                                             | $0.0140 @20 / $0.0105 @200          |
| Bootstrap cap `CBS` 100 nF                             | `C14663` (already in `parts_db.py`)                                                                                                                           | **Basic**                                                             | $0.0043 @100                        |
| Feedback `R1`/`R2` (2 × 0603 R)                        | Basic R's; datasheet 3.3 V example uses `R1 = 100 kΩ`, `R2 = 32 kΩ` (`VOUT = 0.8 × (1 + R1/R2)`; pick nearest E96 such as 31.6–32 kΩ, verify tolerance stack) | **Basic**                                                             | ~$0.0014 each @100 (`C25804` class) |

Checks on those passives: X5R DC-bias derating reduces effective
capacitance (`4.7 µF` at 12–18 V on a 25 V part and `22 µF` at 3.3 V on a
6.3 V part) — verify against the capacitor DC-bias curves and add a
second `COUT` (+~$0.011 and +2 joints) if loop stability/ripple needs
it. Large `R1`/`R2` within the datasheet's 10 kΩ–1 MΩ guidance keeps
feedback bleed at ~25 µA on 3.3 V (~0.08 mW).

Summing real LCSC ladder unit prices per node (one `COUT`, EN tied to
VIN for `SY8301`/`RY8310`; four resistors for `MT2492` adding its `EN`
divider):

| Per-node external set                                                                                                              | Placements (solder joints) | Component cost @50-ladder                    | @100-ladder | @200-ladder                          |
| ---------------------------------------------------------------------------------------------------------------------------------- | -------------------------- | -------------------------------------------- | ----------- | ------------------------------------ |
| `SY8301ABC` set (40 V, PFM)                                                                                                        | **7** (18 joints)          | **~$0.263**                                  | **~$0.254** | **~$0.220** (~$0.230 with 2× `COUT`) |
| `RY8310` set (30 V, Force-PWM)                                                                                                     | **7** (18 joints)          | **~$0.181**                                  | **~$0.171** | **~$0.154**                          |
| `MT2492` set (16 V max, EN divider)                                                                                                | **9** (22 joints)          | **~$0.127**                                  | **~$0.118** | **~$0.106**                          |
| **Self-hosted discrete** (on-chip CMP C1 path, with `R_boot` cut-out switch; prices above with four estimated lines marked `est.`) | **~26** (~57 joints)       | **~$0.38** (of which ~$0.09 is `est.` lines) | **~$0.36**  | **~$0.34**                           |

Self-hosted component breakdown (same live LCSC ladders, 50–200 pcs
tiers; `est.` marks values estimated rather than fetched from a C-code):
`AO3401A` $0.054–0.063 (30 V floor — a 40–60 V P-FET for 18 V may cost
more) + `SS14` `C2480` catch $0.019 + 100 µH inductor `C2849543`
$0.053–0.067 + level-shift `2N7002` `C8545` $0.015 + 4 gate resistors
$0.006 + speed-up cap $0.004 + 10 V `G–S` zener (price proxied by
`BZT52C3V9S` $0.017) + shunt (`est.` $0.03) + filter R/C (`est.` $0.006) +
bootstrap `R_boot` (`est.` $0.005) + `BZT52C3V9S` $0.017 + `D_boot`
`SS14` $0.019 + 2× `C59461` reservoir/output $0.021–0.028 + `C1779` input
$0.015–0.020 + cut-out (2 BJTs `est.` $0.04 + `2N7002` $0.015 + 5 R
$0.007) ≈ **$0.34–0.38/node** before assembly — and choosing external
comparator option C3 adds `TLV3201` and passives on top.

### JLCPCB assembly fees on Economic PCBA

From JLCPCB's official fee table
([pcb-assembly-price](https://jlcpcb.com/help/article/pcb-assembly-price),
checked 2026-12-27):

- **Per solder joint on Economic:** pre-reflow soldering **$0.016/joint**
  plus SMT assembly **$0.0016/joint** = **$0.0176/joint**. (Shared
  per-order setup $8.18 and stencil $1.53 on Economic apply equally to
  both regulator options and are omitted from per-node deltas.)
- **Extended feeder loading on Economic:** **$3.07 per Extended line
  per order** (Basic lines $0 on Economic; Standard PCBA charges $1.53
  Basic/Extended feeder loading per line and $25.56 single-side setup).

Applying the joint fee per node and amortizing Extended feeder lines:

- **Integrated `SY8301` set:** 18 joints → **~$0.32/node** in joint
  fees. With the Extended `C520304` inductor there are **2 Extended
  lines** (`$6.14/order`; if a Basic inductor is picked, 1 line →
  `$3.07/order`). Amortized over a 40-node order (5 boards × 8 nodes),
  $6.14 adds ~$0.15/node; over 160 nodes it adds ~$0.04/node.
- **Integrated `MT2492` set:** 22 joints → **~$0.39/node** joint fees
  plus Extended line amortization (`MT2492` is Extended too).
- **Self-hosted:** ~57 joints → **~$1.00/node** joint fees, and its
  sampled `BZT52C3V9S` zener and 100 µH inductor were also Extended
  (plus any non-Basic shunt/resistor values), adding several Extended
  lines to the order as well.

Combining component cost + Economic joint fees (excluding shared setup
and Extended line amortization): **`SY8301` ≈ $0.58/node, `RY8310` ≈
$0.50, `MT2492` ≈ $0.51 — versus ~$1.38/node for the self-hosted
discrete version** even before adding external comparator parts. Even
on a small 40-node order with two Extended lines amortized, `SY8301`
lands around **~$0.73/node** versus **~$1.5+/node** self-hosted. The
earlier rough `$0.3–0.8` IC-only guess in the Drop-`3V3` bullet is
outdated for these parts: the IC itself is $0.03–0.18, and the complete
local regulator BOM with assembly is well under $0.6–0.7 per node on a
realistic batch.

### Why the integrated synchronous buck is more efficient here

Your higher-frequency instinct is right — and the mechanism matters at
a 10–20 mA node load (3.3 V × 10–20 mA = **33–66 mW** output):

- **Synchronous rectifier FET vs Schottky drop:** at ~15 mA load with
  ~28% high-side duty, freewheel current averages ~11 mA. A catch
  Schottky with `Vf ≈ 0.4 V` burns **~4.4 mW** just in diode drop (~7–13%
  of a 33–66 mW output). An integrated low-side FET at 180 mΩ `RDS(on)`
  drops `0.015 × 0.18 ≈ 2.7 mV` and burns **\<0.1 mW** (`I²R` at 15 mA).
- **Gate-drive energy scales linearly with `f_sw`:** our discrete PMOS
  (`AO3401A` `Qg` up to 14 nC) driven over a ~10 V gate swing spends
  `Qg × V × f_sw` — at 100 kHz that is **~14 mW** of gate-drive energy
  (plus resistor pull-up conduction and slow turn-off into ~645 pF
  `Ciss`). At 1–2 MHz the same gate drive would burn **~140–280 mW**,
  multiples of the entire node load, and a 48 MHz timer tick gives only
  **48 ticks per period at 1 MHz** (~2% duty LSB) or 24 ticks at 2 MHz.
  An integrated IC drives its small FET gates with low-impedance CMOS
  drivers, proper dead-time and a dedicated peak-current comparator
  (`SY8301` min on-time 80 ns), so 1.4–2 MHz switching is practical and
  uses a tiny 4.7 µH inductor instead of 100–220 µH.
- **Light-load quiescent current dominates idle efficiency:** `SY8301`
  burns **22 µA typ `Iq`** with a PFM light-load mode (`12 V × 22 µA ≈ 0.26 mW` of IC idle draw at 12 V input), whereas `RY8310` is
  Force-PWM with 600 µA `Iq` (~7.2 mW at 12 V). Use large feedback
  resistors (datasheet suggests 10 kΩ–1 MΩ) to keep divider bleed ~25 µA.
- **Efficiency ballpark:** at 12 V → 3.3 V, 10–20 mA output, expect
  roughly **~85–90% (estimate — bench-measure)** from `SY8301` in PFM
  mode (its printed efficiency curve is for `VOUT = 5 V`, not 3.3 V at
  10–20 mA) versus **~60–80% (estimate)** for the resistor-gate-driven
  async PMOS + Schottky self-hosted converter. At ~88% efficiency a
  50 mW (15 mA × 3.3 V) node load draws **~4.7 mA from a 12 V `UNREG`**
  — inside the Drop-`3V3` bullet's 3.2–6.5 mA estimate — versus ~7–9 mA
  for the discrete version plus any un-cut bootstrap resistor bleed.
- **Biggest system win — clean direct start-up, no bootstrap at all:**
  the integrated IC starts straight from `UNREG` on its own UVLO with
  **1 ms typ soft-start** to a ±1%-reference 3.3 V rail. There is no
  R+zener bootstrap, no crawl through the 1.8 V POR release point, no
  handover cut-out transistors, no bootstrap bleed, and it covers the
  full **5–18 V `UNREG`** range with the 40 V part (`SY8301`/`JW5026`) —
  including the 5 V bus case that kills R+zener bootstrap. It also uses
  **zero MCU pins, timers, comparators or ADC channels**, leaving all
  G8R6 resources and `PC3` external reset untouched for the links.

**Revised conclusion:** for dropping `3V3` from the cable, an integrated
synchronous buck IC (40 V PFM part like `SY8301ABC` for full 5–18 V
`UNREG`, or `MT2492` only on a well-clamped 12 V feed) is decisively
better on cost, placement count, efficiency and start-up robustness than
bootstrapping the MCU from R+zener to run its own converter. Keep the
MCU-bootstrapped buck only as an experimental exercise in analog/power
control, not as the production node power plan.

### Bench plan

Compare both on the same 12 V bench `UNREG` before committing to a
drop-`3V3` node design:

1. **Integrated candidate bench (recommended first):** build two or
   three `SY8301ABC` breakout boards (with `CIN`/`COUT` sized and
   DC-bias checked) plus one `MT2492` board on a 12 V feed with a local
   TVS clamp. Measure VDD start-up waveform into an unpowered G8R6 load
   (clean ramp in ~1 ms, no stall below 2 V, no overshoot above 3.6 V),
   efficiency and input current at 5 / 10 / 20 / 50 mA load from 9 / 12 /
   18 V input (for `SY8301`), switch-node ripple and hot-plug inrush /
   overshoot through 1–3 m of cable or its L/R equivalent.
1. **Link coexistence on `UNREG`:** power two X035 nodes from separate
   `SY8301` boards on a shared `UNREG` feed through the 1 `UNREG` + 3 GND
   cable loop model (or real 3 m ribbon at target span count), run both
   UART links at target baud rate and measure bit/frame error rates and
   local VDD ripple against `UNREG` ripple and neighbor switching load
   steps.
1. **Staggered power / brownout on shared `UNREG`:** hot-plug one node's
   `UNREG` while the other runs traffic, and pull `UNREG` down slowly to
   sweep buck UVLO/dropout behaviour (at low `UNREG` approaching 3.3 V +
   drops, duty-cycle and minimum on-time limits make 3.3 V sag; verify
   the actual dropout curve and confirm PVD link shutdown behaviour).
   Confirm `SN74LVC2G17` link buffer behaviour into a ramping local VDD.
1. **Optional self-hosted comparison (if curious about the controller
   concept):** build the self-hosted bootstrap + cut-out and TIM1 PWM
   buck only as a reference comparator for efficiency and noise against
   the `SY8301` board under identical load and cable conditions —
   measure its actual efficiency (vs the ~60–80% estimate above) and
   whether its programmable PFM/link-scheduled switching buys any
   measurable link-EMI benefit that justifies its extra cost and parts.

## Open questions before graduation

- Does `TIM1` `CMP_BK` brake cleanly from CMP1 with `MODE1 = 0` and
  `EN3 = 0` on silicon, and what is CMP offset/hysteresis/delay at 3.3 V
  VDD? (Decides whether Option C1 works without driving `PA1`.)
- Is OPA brake (`OPA_CFGR1` `BKIN_EN*`) functional without enabling the
  OPA GPIO output AF, and what digital threshold/hysteresis does it see?
- Can a 9 V far-end `UNREG` under payload drop + hot-plug ringing still
  hold bootstrap above PVD and inside 5.5 V VDD abs max on the longest
  target cable with the chosen `R_boot`? Simulate with cable L/R and
  inrush before bench plug-in.
- Does the external `SN74LVC2G17` link buffer front end keep neighbour
  signals and local VDD within limits during independent multi-ms VDD
  ramps from per-node buck start-up, or is a power-gated / Ioff-qualified
  front end required before dropping `3V3`?
- For the preferred integrated route: find a Basic-tier 4.7 µH power
  inductor in JLCPCB's assembly library to cut `SY8301` Extended lines
  from two to one, verify `CIN`/`COUT` DC-bias curves and loop stability,
  and run a live `design.ci_quote` cart check against JLCPCB SMT pricing
  (which differs slightly from LCSC store ladders).
