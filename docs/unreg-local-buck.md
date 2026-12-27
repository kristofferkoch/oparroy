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
1. This likely **costs more than a cheap integrated buck IC** in
   placements and parts — its appeal is full firmware control of
   soft-start, switching frequency, PFM idle behaviour and brake-linked
   fault response with zero extra controller IC quiescent current.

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

## 6. BOM honesty and cheapest path to bench evidence

Ballpark extra placements for the self-hosted version on top of the
`UNREG` input caps/connector and local 3.3 V decoupling (compare with
the integrated-buck estimate in the Drop-`3V3` bullet: ~5–6 placements,
ballpark $0.3–0.8 plus inductor/PCBA checks):

| Sub-block                                  | Added parts (approx.)                                                                                    | Placements                                |
| ------------------------------------------ | -------------------------------------------------------------------------------------------------------- | ----------------------------------------- |
| Bootstrap R + clamp + OR diode + reservoir | `R_boot` 1206, `BZT52C3V9S`, `D_boot` Schottky, `C_boot` electrolytic/ceramic + 100 nF                   | 4–5                                       |
| `R_boot` cut-out switch                    | `Q1` high-V PNP, `Q2` NPN, `Q3` `2N7002`, `R_b`/`R_be`/`R_pb`/`R_q2be`/gate pull-down ~5–6 R             | 8–9 (skip to omit auto-cutout, pay bleed) |
| Power stage                                | 40–60 V P-FET, power Schottky, power inductor, `C_in`/`C_out` additions                                  | 4–5                                       |
| PMOS gate drive                            | `2N7002` level-shift NMOS + 47 kΩ pull-down, gate pull-up R + speed-up C, ~10 V G–S zener, series R      | 5–6                                       |
| Current sense / trip                       | freewheel shunt + RC filter (2 R/C); plus CMP1-only divider on C1, or `TLV3201` + divider/bias R's on C3 | 3–6                                       |
| Total with auto-cutout                     | ~25–30 small passives/FETs/diodes on C3, or ~23–27 on C1                                                 | **~25–30 placements**                     |

Trimming optional filter components still lands around
**20–25 placements**, versus ~5–6 for an integrated buck. Per-node
part cost of ~5 extra transistors + extra zener/Schottky/shunt + divider
passives plausibly exceeds or matches a $0.3–0.8 buck IC before counting
PCBA placement cost. JLCPCB Extended line fees are charged per line per
build, amortized across the whole run — so consolidating onto Basic FETs
helps mainly on BOM variety and board area per line, not by cancelling
the per-board placement count.

**Where this idea earns bench time despite that cost:** it tests whether
node-local regulation can be made explicitly fault-aware — switch
frequency, soft-start and PFM synchronized to protocol/link state and
watchdog/PVD health, brake shutoff in hardware with automatic or
latched recovery, and automatic brownout retry backoff — in ways an
opaque buck IC cannot be. Treat it as a control/integration experiment
first, not a proven cost reduction.

Cheapest bench sequence (off-cable first, on 12 V bench `UNREG`):

1. **Bootstrap + PVD + handover switch standalone:** power `Q1`/`Q2`/`Q3`
   - `R_boot` + zener + `D_boot` on a bare G8R6 board with link buffers
     unpowered or isolated. Verify VDD ramp stays clear of brownout
     execution below 2.0 V (PVD `PLS = 01` trips and holds code before
     peripheral start), `C_boot` charge time, `GPIO_cut` default-ON
     behaviour across reset and `Q1` cutoff when GPIO goes high. Measure
     standby/Sleep bleed at 9 V and 18 V and R temperature at 18 V.
1. **Buck on `TIM1_CH3` (`PB11`) into an external load while bench rail
   supplies MCU VDD through `D_boot`:** verify reset/brake/`CEN=0`
   states leave power PMOS off, measure `Q1` PMOS gate VGS across 9–18 V
   (`VGS` clamp and `R_pb`/gate network margins), check turn-on/off edge
   times with the speed-up network, and tune DCM duty/PFM loop on 10–50 mA
   loads. Only then close VDD self-power and cut `R_boot` over live.
1. **Add hardware overcurrent trip and brownout latch:** test Option C3
   (`TLV3201` → `PB5` `BKIN`) first because it has documented CMP pin
   paths and needs no `PC3` option-byte change. Verify `BKP`/`BKE` 1-`HB`
   timing, `AOE = 1` vs `0` behaviour into a real 3.3 V short/load step,
   and PVD `PLS = 10` latch stopping switching before VDD falls below
   2.5 V. Test Option C1 (`CMP_BK` with `MODE1 = 0` and `EN3 = 0`) on a
   **sacrificial standalone board with `RST_MODE = 11`** to learn whether
   `CMP_BK` needs `MODE = 0` or `1` and how accurate CMP offset/hysteresis
   is at 3.3 V VDD.
1. **Two-node `UNREG`-only link test with staggered power:** power two
   nodes from a common `UNREG` feed through separate local self-hosted
   bucks and deliberately stagger/plug one node's `UNREG` or hold one in
   brownout hiccup while the other transmits on `A`/`B`. Measure link
   errors, local VDD droop on `UNREG` fault, hiccup frequency on the bus,
   and dead/ramping node pin voltages against VDD+0.3 V limits.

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
- Actual LCSC/JLCPCB pricing and Basic/Extended tier of the 40–60 V P-FET,
  power Schottky, inductor and `TLV3201` — confirm per-node cost delta vs
  a specific Basic/Extended buck IC part number rather than the $0.3–0.8
  ballpark before spending layout effort.
