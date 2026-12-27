# Low-power operation and bias networks

Notes for connecting multiple oparroy nodes to a remote solar- or
battery-powered system, and for running nodes from a battery-backed
supply where idle draw and sleep behavior dominate energy use.

Scope and status:

- The settled node MCU for new work is the CH32X035G8R6 with two USART
  links ([DESIGN.md#5-mcu-platform](../DESIGN.md#5-mcu-platform)). The
  CH32V003 ring and `firmware/node/` image are kept as the comparison and
  regression baseline.
- Neither shipped node firmware sleeps or takes interrupts today. The
  V003 image runs a polled loop with global interrupts masked and routes
  every non-reset vector to a trap (`firmware/node/main.cpp`,
  `firmware/node/startup.cpp`). X035 firmware covers startup, smoke and
  loopback trials with masked interrupts (`firmware/x035/README.md`).
  Nothing in `firmware/` enters `WFI`/`WFE` or a PWR low-power mode yet.
- Currents below are separated into datasheet typical/max limits, DC
  values computed from captured resistor values, ngspice operating-point
  results with the project models, and derived estimates. Derived
  estimates are labeled as such and are not bench guarantees.

## Standing power consumption today

A low-power MCU mode only helps if the board around it stops burning
current. Several passive loads exceed the MCU's deepest sleep current by
more than an order of magnitude.

### MCU sleep and run currents (datasheet typical values)

| MCU and mode     | Condition                                         |             Current | Wake time (typ) |
| ---------------- | ------------------------------------------------- | ------------------: | --------------: |
| CH32X035 run     | 3.3 V, 48 MHz HSI, peripheral clocks off / on     |     3.0 mA / 4.2 mA |               — |
| CH32X035 Sleep   | 48 MHz HSI, peripheral clocks off / on            |       1.8 mA / 3 mA |     ~1 µs (HSI) |
| CH32X035 Stop    | 3.3 V, without independent watchdog               |           **75 µA** |    ~10 µs (HSI) |
| CH32X035 Standby | Watchdog and auto-wakeup off                      |               51 µA |    ~10 µs (HSI) |
| CH32V003 run     | 3.3 V, 48 MHz HSI, peripheral clocks off / all on |     4.0 mA / 6.4 mA |               — |
| CH32V003 Sleep   | 3.3 V, 48 MHz HSI, peripherals off                |             ~1.7 mA |          ~30 µs |
| CH32V003 Standby | 3.3 V, LSI off / on                               | **7.6 µA / 9.1 µA** |         ~200 µs |

Sources:
[power-reset.md#retention-and-wake](../datasheets/CH32X035/notes/power-reset.md#retention-and-wake),
[ports.md#power-and-disconnected-neighbours](../datasheets/CH32X035/notes/ports.md#power-and-disconnected-neighbours),
[power-reset.md](../datasheets/CH32V003/notes/power-reset.md) and
[facts.md](../datasheets/CH32V003/notes/facts.md) for the V003. X035
figures at 48 MHz are typical measurements, not temperature-corner maxima.

### Per-node passive and PHY standing draws

| Load                                                    | Values and connection                                                                                                              |                                                                                                                                                                               DC draw at 3.3 V | Survives MCU sleep on an unmodified board?                  |
| ------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------: | ----------------------------------------------------------- |
| V003 RX threshold divider (`Rth1`, `Rth2`)              | 10 kΩ + 10 kΩ from 3V3 to `mcu_vdd2` to GND (`design/phy_frontend.py`)                                                             |                                                                                                                                                                        **165 µA** continuously | Yes                                                         |
| V003 series line resistors (`Rar`, `Rat`, `Rbr`, `Rbt`) | Four 470 Ω in series with lines, no shunt termination to a rail                                                                    |                                                                                                                                                                   **~0 mA** when line idle-low | Yes (no standing draw)                                      |
| V003 internal RX pull-downs on PA2/PD7                  | 35–55 kΩ (45 kΩ typ) internal weak pull-downs                                                                                      |                                                                                                                         0 mA when low; **~60–94 µA per line** when line sits high (~73 µA typ) | Yes, while pull-down stays enabled                          |
| V003 watchdog `Rb`                                      | 47 kΩ from `sel` to GND (`design/watchdog_chargepump.py`)                                                                          |                                                                                                                   ~70 µA while `sel` is near 3.3 V; 0 mA when `sel` is at 0 V (bypass engaged) | Depends on latched `sel` and charge-pump state              |
| Power LED `Dp`                                          | 3V3 → 1 kΩ → red LED (`Vf` ~1.9–2.2 V)                                                                                             |                                                                                                                                                       **~1.3 mA** (1.1–1.4 mA over `Vf` range) | Yes, passive across sleep                                   |
| Working LED `Dw`                                        | GPIO → 1 kΩ → yellow LED                                                                                                           |                                                                                                                                                      ~1.3 mA when GPIO high; ~0 mA off or Hi-Z | Only if GPIO holds high (I/O state is held in Stop/Standby) |
| Link LEDs `Du`/`Dd` (antiparallel pair)                 | One side GPIO → 470 Ω → LED, other 3V3 → LED → 470 Ω → GPIO                                                                        |                                                                                               ~2.55 mA when one side driven on at DC (`Vf` 2.1 V); ~0 mA Hi-Z; ~1.28 mA average if toggled 50% | Yes, whichever state the pin holds                          |
| X035 AC guard/bias block                                | `R11` = 3.3 kΩ (`guard` → `bias`), `R12` = 820 Ω (`bias` → GND), `C3`/`C4` = 100 nF, diodes `D10`/`D11`/`D9` (`design/x035_ac.py`) |                                                                                        **~0.73–0.75 mA per AC block** from its VDD rail in settled silence (ngspice `.op` with project models) | Yes, as long as the block's VDD stays on                    |
| X035 AC `RN1` pulls                                     | Four isolated 10 kΩ: two TX buffer input pull-ups, two RX output pull-downs                                                        |                                                                                           0 mA at idle (TX input high, RX output `Y` low); **~0.33 mA per line** when TX input low or `Y` high | Depends on pin levels held during sleep                     |
| X035 AC buffers `U1`/`U2`                               | Two `74LVC2G17` packages                                                                                                           | `ICC` ≤4 µA per package max at 5.5 V with rail inputs and zero load ([facts.md](../datasheets/74LVC2G17/notes/facts.md)); plus `ΔICC` up to 500 µA during slow input transitions near mid-rail | Yes, small when inputs at rails                             |
| X035 split-bias trial (off board)                       | Per direction: `Rsh` 1.5 kΩ TX shunt, `Rfeed` 8.2 kΩ, `Rup`/`Rdn` 27 kΩ/6.8 kΩ, `Rout` 10 kΩ, `74LVC2G17` (`design/x035_cable.py`) |                                                  **~2.86 mA per direction at idle UART high → ~5.7 mA per two-port node** from its local 3.3 V rail (computed with the split-bias nodal model) | Yes — reject this bias topology for battery nodes           |

Useful combined floors (derived sums, nominal values at 3.3 V):

- **V003 node with MCU in 7.6 µA Standby, LEDs and divider untouched:**
  `7.6 µA + 165 µA + ~1.3 mA` power LED ≈ **1.47 mA per node** before any
  working/link LED, watchdog `sel` bleed or payload. Eight nodes burn
  ~11.7 mA in just the threshold dividers and power LEDs.
- **V003 typical active node without payload** (MCU 4.0 mA periphs off,
  OPA static 0.273 mA typ from [opa.md](../datasheets/CH32V003/notes/opa.md),
  `Rth` 165 µA, power LED 1.3 mA, working LED 1.3 mA, one link LED
  2.55 mA, watchdog bleed ~0.07 mA): **~9.7 mA typ** (~12 mA with all MCU
  peripheral clocks on). Status LEDs alone can reach ~5.15 mA DC with
  power, working and one link LED lit.
- **X035 AC node in 75 µA Stop with power LED and AC guard/bias left on:**
  `75 µA + ~0.74 mA + ~1.3 mA` ≈ **2.1 mA per node** (derived estimate
  before weak-pull and leakage currents). Eight nodes ≈ **17 mA** while
  their MCUs nominally draw only 0.6 mA combined.
- **Cable dynamic current (derived estimate):** charging 3M 3365 ribbon
  capacitance (47.5 pF/m per line, [cable-reach.md](cable-reach.md)) from a
  push-pull driver at 800 kbit/s draws `I ≈ C·V·f` ≈ **0.125 mA per metre
  of span** per active line during continuous transitions. A 3 m span is
  roughly ~0.4 mA of signal switching current; this drops to zero when
  the line stops transitioning.

### Regulator, inlet and supervisor overhead

Field nodes should not inherit the laboratory fixture's regulators or
instrumentation budget:

- **AMS1117-3.3 (V003 CI regulator):** ground current **5 mA typ, 11 mA
  max** flows to GND on top of load current
  ([facts.md](../datasheets/AMS1117/notes/facts.md)). Feeding it from a
  12 V battery bus also dissipates `(12 − 3.3) × I_load` in the package
  and converts only `3.3/12` = 27.5% of input power to load power before
  quiescent loss. Unsuitable for battery nodes.
- **TLV1117LV33 (X035 CI LDO):** zero-load `IQ` is **100 µA max at 25 °C**,
  with **no guaranteed loaded `IQ` maximum** in the budgeted range
  ([facts.md](../datasheets/TLV1117LV/notes/facts.md)); the CI budgets use
  an 11 mA ground-current comparison allowance. It is an LDO, not a
  12 V buck.
- **CI eFuse and inlet (not needed per field node):** `TPS259470` has
  `IQ` = 610 µA ([facts.md](../datasheets/TPS259470/notes/facts.md)) and
  its EN (`390 kΩ` + `180 kΩ`) and OVLO (`34.8 kΩ` + `10 kΩ`) dividers draw
  a combined **~120 µA at 5 V** (`docs/x035-efuse.md`, circuit in
  `design/x035_efuse.py`).
- **CI supervisor (fixture only):** RP2040 plus QSPI flash, INA/ADC
  measurement chain, shift registers, 3157 selectors and LDO allowance
  puts supervisor-only idle recovery around **50 mA at 3V3**
  ([x035-usb.md#dc-estimate](x035-usb.md#dc-estimate)). A field master
  needs a stripped-down supervisor without CI fault-injection and
  measurement chains, not a repurposed CI board.
- **Payload load switches already vendored:** `TPS22919` shutdown current
  is **≤0.8 µA max** and enabled quiescent current **≤20 µA max**
  ([facts.md](../datasheets/TPS22919/notes/facts.md)). Its trade-off for
  wake timing is a controlled slow ramp: typical turn-on time 1.75 ms and
  rise time 1.1 ms at 3.6 V, 100 nF, 100 Ω. That slew is useful for
  inrush limiting but too slow for sub-100 µs bias recovery unless
  accounted for.

Payloads dominate all of these: the presence-sensor ideas in
[IDEAS.md#node-peripherals](../IDEAS.md#node-peripherals) quote ~3 mA for
an RCWL-0516-class Doppler module and ~80 mA-class draw for an
LD2410-class mmWave sensor. Keeping a payload powered while the node MCU
sleeps can erase the entire node-level sleep saving.

## Bias networks and threshold references

### Where the bias current goes

The DC current drawn **from** a reference node by its load can be tiny
while the network generating that reference draws a much larger current
from the rail.

**V003 `mcu_vdd2` (VDD/2 threshold, 1.65 V nominal):**

- The load is the OPA negative input — a high-impedance input. The OPA
  note lists input offset ±3 mV typ / ±13 mV max and static current
  273 µA typ, but does not separately tabulate OPA input bias current
  ([opa.md](../datasheets/CH32V003/notes/opa.md)). Almost all of the
  165 µA divider draw is `3.3 V / (10 kΩ + 10 kΩ)` flowing from 3V3 to
  ground through the resistors themselves.
- The divider is not specified by current alone. Its `DividerSpec` sets
  `r_out` to **5 kΩ ±20%** (10 kΩ ∥ 10 kΩ Thevenin resistance) and bounds
  current at 330 µA (`design/phy_frontend.py:200-211`, resolved to
  10k/10k by the solver).
- Source impedance buys noise immunity and threshold stability. For an
  illustrative sensitivity (`ΔV = I_leak × R_th`): 1 µA of leakage or
  coupled bias current shifts a 5 kΩ source threshold by 5 mV (small next
  to the 13 mV max OPA offset), whereas the same 1 µA into an unbuffered
  1 MΩ/1 MΩ divider (`R_th` = 500 kΩ) shifts it by **500 mV**. Higher-R
  dividers also need an explicit bypass capacitor and therefore have a
  longer power-up settling time (`τ = R_th·C`). That is why simply
  scaling `Rth1`/`Rth2` up 100× is a PHY re-qualification, not a drop-in
  edit.

**X035 AC `bias` (~0.57 V nominal, derived from `guard`, not VDD/2):**

The AC coupling capacitors `C5`/`C6` (2.2 nF) block cable DC, and the
buffer gates draw only gate leakage. Settled DC flows through the local
guard/bias resistor network (`design/x035_ac.py`):

- Each gate (`gate_a`, `gate_b`) has an `R5`/`R6` = 33 kΩ pull-down to
  ground. At the ngspice settled gate voltage of ~0.404 V, each draws
  `0.404 V / 33 kΩ` ≈ **12.2 µA**, so both gate branches together draw
  **~24.5 µA** from `bias` through the BAT54A `D9` restore pair.
- `R12` (820 Ω from `bias` to ground) draws `0.570 V / 820 Ω` ≈ **695 µA**.
- `R11` (3.3 kΩ from `guard` to `bias`) therefore carries `695 + 24.5` ≈
  **720 µA**, matching the ~0.719 mA from ngspice `.op` at `guard` =
  2.944 V, `bias` = 0.570 V. About **97% of the AC bias standing current
  flows down `R12` itself**, and only ~3% goes to the gate branches.

`R11/R12` also does a second job that prevents a simple resistor swap:
**it is the DC bleed load on the `guard` reservoir `C3`.**

- `D10` (RB751V-40) has its anode on VDD and cathode on `guard`: it
  precharges `guard` toward `VDD − Vf` and pulls `guard` up when it sags,
  but **cannot conduct current out of `guard` back into VDD** when `guard`
  gets pumped higher.
- Steering diodes D5–D8 pump charge from switching drive/gate pads into
  `guard` on positive excursions. In ngspice with TX low, `D10` supplies
  ~0.720 mA into `guard` and `R11` carries ~0.719 mA out. With TX high,
  `guard` rises to 3.022 V, `D10` current drops to ~0.066 mA, and **~0.673
  mA arrives from the U2 driver's high output through steering into
  `guard`** while `R11` carries ~0.738 mA out. (The local 3.3 V rail still
  pays the total because U2's output stage is powered from that same
  rail.)
- Removing `R11`/`R12` or scaling them up ~10× cuts `guard`'s bleed
  capability from ~0.72 mA to ~0.07 mA. `guard` and `bias` will settle at
  higher voltages under pumped charge, shifting the post-capacitor gate
  DC level away from its ~0.40 V operating point and the buffer's
  verified `VIL`/`VIH` margins.
- Scaling `R11`/`R12` by 10× also raises the Thevenin resistance at
  `bias` from `3.3k ∥ 0.82k ≈ 657 Ω` to ~6.57 kΩ. With `C4` = 100 nF the
  `bias` recharge time constant grows from **~66 µs to ~657 µs**, and
  the ~24.5 µA gate bleed adds ~145 mV more drop across the divider
  resistance, sagging `bias` below its open-circuit value of
  `2.944 × 0.820/4.120 ≈ 0.586 V`. Either change requires re-running the
  AC screen (`design/x035_ac_screen.py`) and its transient and
  cold-precharge tests.

### Candidate reference and LDO providers

Specialized VDD/2 providers and low-Iq LDOs do exist. The comparison
below explains what each class costs and whether it fits either circuit.

**Vendoring note:** the parts in this table other than TPS22919 are
external reference points whose datasheets are **not yet vendored** in
`datasheets/` and not in the project BOM. Figures come from the linked
vendor datasheets. Extract facts into `datasheets/<PART>/notes/` per
[datasheets/README.md](../datasheets/README.md) and verify LCSC/JLCPCB
stock before specifying any of them on a board.

| Provider class                             | Example and datasheet                                                        | Relevant headline specs                                                                                                                     | Fit for oparroy bias                                                                                                                                                                                                                                                                                                                                                                                                                                                |
| ------------------------------------------ | ---------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Precision rail splitter (virtual ground)   | [TI TLE2426](https://www.ti.com/lit/ds/symlink/tle2426.pdf)                  | Output = `Vin/2`; ±20 mA source/sink; `IQ` \<280 µA max over full input range; **input supply range 4–40 V**                                | **Does not run from a 3.3 V rail** (below 4 V minimum input). Its Iq limit alone also exceeds the V003 165 µA divider. Built to supply an analog ground for many loads, which oparroy's single OPA input does not need.                                                                                                                                                                                                                                             |
| DDR termination LDO (VTT, sink/source)     | [TI TPS51200](https://www.ti.com/lit/ds/symlink/tps51200.pdf)                | `VO` tracks `REFIN` (0.5–1.8 V); `VIN` 2.375–3.5 V, `VLDOIN` 1.1–3.5 V; `Iq` ~0.5 mA typ; needs an external `REFIN` divider                 | Sized for multi-amp DDR termination. Higher standing `Iq` than the V003 165 µA divider, plus `REFIN` divider current. Wrong operating class for a µA reference.                                                                                                                                                                                                                                                                                                     |
| Fixed nanopower LDO                        | [TI TPS7A02](https://www.ti.com/lit/ds/symlink/tps7a02.pdf)                  | `IQ` 25 nA typ (3 nA shutdown typ); `VIN` 1.5–6 V; sources 200 mA; fixed outputs **0.8–5.0 V in 50 mV steps**; stable with ≥1 µF output cap | **Neither 1.65 V nor ~0.57 V is a standard 50 mV-step output** (0.57 V is below the 0.8 V floor). Sources current only — cannot sink charge pumped back into a node. Fixed voltage does not track VDD/2 as VDD varies.                                                                                                                                                                                                                                              |
| Adjustable shunt reference                 | [TI TLV431](https://www.ti.com/lit/ds/symlink/tlv431.pdf) (or TL431)         | `VREF` ≈ 1.24 V; minimum cathode current for regulation **80 µA** (TL431 class ~1 mA); needs a series feed resistor and divider             | Minimum cathode current plus divider current leaves no power advantage over a switched resistor divider. Sets a fixed voltage, not a VDD ratio.                                                                                                                                                                                                                                                                                                                     |
| High-R divider + nanopower op-amp follower | [TI LPV821](https://www.ti.com/lit/ds/symlink/lpv821.pdf) (1.7–3.7 V supply) | `IQ` **650 nA typ**; input bias ~7 pA; rail-to-rail input; GBW ~8 kHz                                                                       | **Best fit if a continuous low-impedance VDD/2 reference is genuinely needed.** A 100k/100k divider draws 16.5 µA (1 MΩ/1 MΩ draws 1.65 µA) plus 0.65 µA op-amp Iq and tracks VDD/2. Output offset error from input bias across `R_th` is tiny (7 pA × 50 kΩ ≈ 0.35 µV). Must check unity-gain stability with the chosen bypass cap and ensure the local cap supplies fast transients (8 kHz GBW loop will not). Supply limit 3.7 V restricts it to the 3.3 V rail. |

Ratio tracking matters for V003. VDD signaling swings between 0 and VDD
push-pull, so a `VDD/2` threshold tracks supply droop; V003 allows VDD
from 2.7 V to 5.5 V ([power-reset.md](../datasheets/CH32V003/notes/power-reset.md)).
A fixed 1.65 V LDO threshold would sit at **61% of VDD at 2.7 V** and
**33% of VDD at 5 V**, outside the intended half-swing point. On a tightly
regulated 3.3 V ±3% rail a fixed threshold can be margin-checked, but a
buffered divider or rail splitter preserves ratio tracking by
construction.

**Sourcing-only LDO caveat on X035 `bias`:** an LDO that can only source
current into `bias`/`C4` cannot sink current pushed back into `bias`, and
replacing `R11/R12` still leaves `guard` without its bleed path. Any
active replacement for X035 `bias` must provide (or preserve) both a
`guard` discharge path and `C3`/`C4` decay with VDD floating — explicitly
requested in [x035-ac.md#one-node](x035-ac.md#one-node).

### Preferred bias-saving approach: switch bias with the receiver

Because neither reference is needed while its receiver is off, gating
the existing bias during sleep saves more power than adding a low-Iq
regulator that keeps running whenever the board is awake:

- **V003 `mcu_vdd2`:** feed the top of `Rth1` from a spare GPIO or small
  fast load switch instead of hardwired `3V3`. Drive the pin high during
  RX-active and low during sleep: with `Rth1`/`Rth2` at 10k/10k the
  reference node parks at ~0 V and the standing current from 3V3 drops to
  ~0 µA. Keeping 10k/10k preserves the bench-settled 5 kΩ source
  impedance and fast recovery. Verify GPIO sink/source loading (165 µA
  is well inside the pad budget) and confirm the OPA/comparator is not
  relied upon while its threshold is parked low.
- **X035 AC guard/bias:** keep `R11`/`R12` and the bias point unchanged
  and switch the block's VDD feed (or a dedicated PHY-bias sub-rail)
  during Stop. Two switch-speed constraints decide wake latency:
  - A `TPS22919` has a controlled slow ramp (~1.1 ms typical rise time at
    3.6 V test conditions), so putting one in series with `C3`/`C4`
    without bypassing its slew can push bias recovery to **millisecond**
    scale rather than tens of microseconds.
  - A fast low-resistance switch (or P-FET load switch without slow
    soft-start, sized for hot-plug/inrush limits of `C3`+`C4` = 200 nF)
    charges the two 100 nF reservoirs much faster: with 100 Ω total
    resistance, `τ = RC` = 20 µs, giving ~60 µs to 95% — comparable to
    the ~80–90 µs training/sync window at 1 Mbaud. Confirm cold-precharge
    inrush and gate/bias recovery in the AC screen rather than assuming
    overlap is sufficient.

## Sleep modes and wake constraints

### Chip entry conditions and silicon caveats

- **X035 option-byte reset trap:** `FLASH_OBR` bits 3 (`STOP_RST`) and 4
  (`STANDY_RST`) request a chip **reset on entering** Stop or Standby
  when **zero**. They must read 1 for resume-from-sleep to work at all
  ([flash-option-bytes.md#read-option-state-before-bring-up](../datasheets/CH32X035/notes/flash-option-bytes.md#read-option-state-before-bring-up)).
- **Watchdog cost in sleep:** the X035 Stop 75 µA figure is specified
  **without IWDG** and Standby 51 µA with **IWDG and AWU off**
  ([power-reset.md#retention-and-wake](../datasheets/CH32X035/notes/power-reset.md#retention-and-wake)).
  IWDG has a prescaled internal clock domain (clock-source note in the
  reset-watchdog notes), can force HSI on, and once started **runs until
  reset**
  ([reset-watchdogs.md#watchdogs](../datasheets/CH32X035/notes/reset-watchdogs.md#watchdogs)).
  A design that starts IWDG for run-time safety cannot turn it off to
  reach 75 µA; it must budget and measure Stop current with IWDG running,
  or wake and service it inside its timeout period.
- **SDK state cleanup after wake:** the SDK PWR driver's Stop helper
  clears SCTLR bit 2, but its Standby helper returns from `WFI` without
  clearing `SLEEPDEEP` or `PDDS` — restore mode bits before the next
  sleep or the next `WFI` re-enters Standby
  ([quirks.md#gpio-and-analog-cross-checks](../datasheets/CH32X035/notes/quirks.md#gpio-and-analog-cross-checks)).
- **V003 DMA stalls in WFI Sleep:** WCH support confirmed DMA is
  suspended during WFI on CH32V003 specifically; the rule is never enter
  `WFI` with a transfer in flight
  ([quirks.md#power--reset](../datasheets/CH32V003/notes/quirks.md#power--reset)).
  V003 Standby resumes on HSI rather than resetting, so firmware must
  re-lock the 48 MHz PLL before resuming timer/DMA PHY operation.
- **Weak pull currents during sleep:** X035 weak pull-ups draw **12–65 µA**
  at 3.3 V ([ports.md#power-and-disconnected-neighbours](../datasheets/CH32X035/notes/ports.md#power-and-disconnected-neighbours))
  and PA0–15 pull-downs draw **30–180 µA**
  ([gpio-pinout.md#port-limits](../datasheets/CH32X035/notes/gpio-pinout.md#port-limits))
  whenever the external pin voltage opposes the pull. Pins hold their
  I/O state in Stop/Standby, so disable pulls on lines held at the
  opposite level by a neighbour before sleeping.
- **Keep VDD on when sleeping rather than cutting the node rail.** At
  `VDD = 0`, X035 I/O pads allow only −0.3 V to +0.3 V, and live
  neighbours or pull-ups can inject current into an unpowered pad
  ([power-reset.md#supply-envelope](../datasheets/CH32X035/notes/power-reset.md#supply-envelope)).
  Sleeping in Stop with VDD held at 3.3 V avoids backfeed into a
  sleeping node and avoids cold boot. Note the mirror-image risk: a
  sleeping node's pins hold their driven levels (e.g. idle-high TX), so
  a sleeping node's TX can drive a neighbour whose rail was cut unless
  the link interface (AC coupling caps on X035, or power sequencing)
  blocks that path. Full power cuts also need discharge time — the
  split-bias screen bounds cut-rail backfeed at 271 µA plus margin and
  requires a switched discharge path ([x035-bias.md#floating-rail-and-discharge](x035-bias.md#floating-rail-and-discharge)).
- **Cold restart via buck shutdown is far slower than Stop wake.** On
  X035 the reset delay before code runs is 4/17/24 ms min/typ/max after
  power-on reset, on top of regulator startup (`SY8301` soft-start is
  1 ms typ) and link training
  ([unreg-local-buck.md](unreg-local-buck.md) bootstrap section).
  Power-cycling a node with its buck's `EN` pin trades tens-of-ms wake
  latency and boot inrush for only tens of µA of saved Stop current.
  Keeping the node's local buck enabled in PFM/light-load mode during
  MCU Stop is the better default.

### Master-to-node wake on the link

- **X035 link pins support direct EXTI wake:** `rx_a` is PA3 (EXTI3,
  USART2 RX) and `rx_b` is PB4 (EXTI4, USART3 RX)
  ([ports.md#two-independent-ports](../datasheets/CH32X035/notes/ports.md#two-independent-ports),
  `design/x035_pins.py`). GPIO EXTI lines 0–23 each select one port at
  the same pin index, with independent rising/falling masks, and map to
  IRQs 20/40/41 ([exti-pfic.md#route-an-input](../datasheets/CH32X035/notes/exti-pfic.md#route-an-input)).
  Both link RX lines can be armed for wake simultaneously — a node
  sleeping in Stop can be woken from either side. UART/AC idle is high,
  so a falling edge on a line serves as the wake trigger; firmware then
  restores USART/DMA operation before payload bytes arrive.
- **Link re-acquisition dominates MCU wake time on X035 AC links.** After
  silence, `C5`/`C6` recharge through 470 Ω and D9 and the gate can
  settle near ~0.40 V (read as break). Recovery requires **8 × `0x55`
  training characters plus 8 additional high bit times** before the
  `0xE8` sync character — **88 bit times (~88 µs at 1 Mbaud) before sync,
  ~98 µs to first payload bit**, with the first character allowed to be
  lost to baseline recovery
  ([x035-ac.md#acquire-from-silence](x035-ac.md#acquire-from-silence),
  [x035-ac-screen.md#recovery-and-timing](x035-ac-screen.md#recovery-and-timing)).
  Adding ~10 µs HSI wake plus software/USART/DMA setup gives a derived
  floor of roughly **~120 µs or more before clean payload** at the first
  node — more if PHY bias was power-switched and needs reservoir
  precharge, and more again per intermediate relay hop. Independent HSI
  clock drift and retraining windows still have to fit the per-link
  timing budget ([two-ports.md#independent-link-clocks](two-ports.md#independent-link-clocks)).
- **A sleeping intermediate node stops forwarding.** In Stop its timers,
  DMA and firmware relay are stopped. If only one supervisor port sends
  a wake burst, nodes must wake and then forward/relay traffic toward
  nodes still asleep further down that branch. Two architectures avoid
  dead zones:
  1. **Synchronized wake from the supervisor's chain ends:** in the
     two-port chain `supervisor L ⇄ 1 … 8 ⇄ supervisor R` (one supervisor
     owning both ends of the chain), a sleeping middle node splits
     reachability into a left segment reachable from port L and a right
     segment reachable from port R
     ([x035-node.md#treat-a-failed-node-as-two-cable-ends](x035-node.md#treat-a-failed-node-as-two-cable-ends)).
     Driving the wake/training preamble from both chain ends wakes
     branches from both sides. Verify node-side relay wake timing on
     hardware.
  1. **Leaf-only or endpoint sleep:** only sleep nodes that have no
     active children routing through them, waking leaves ahead of their
     branch's scheduled poll window.
- **V003 wake is awkward for three reasons.** Its wire idles **low** and
  the frame break is a sustained low interval, so a break produces no
  wake edge — a master wake pattern needs a rising pulse (EXTI minimum
  pulse 10 ns per DS0 Table 3-18, practically µs-scale for margin) on
  PA2 (EXTI2) and/or PD7 (EXTI7). The OPA selector only listens to one
  input direction at a time (`OPA_PSEL`), though GPIO EXTI can arm both
  PA2 and PD7. Above all, the external charge-pump watchdog bypasses the
  node after **~0.5 ms without PD3 keep-alive edges**
  ([DESIGN.md#4-node-watchdog--bypass](../DESIGN.md#4-node-watchdog--bypass)).
  Sleeping longer than a fraction of a millisecond closes the hardware
  bypass around the node and forces a slow `sel` switch transition on
  reinsertion (with `ΔICC` up to 500 µA during the mid-level dwell). V003
  node sleep is therefore a poor fit for transparent ring forwarding
  without reworking the watchdog/bypass scheme.

## Node-to-master interrupts

**There is no node-to-master interrupt mechanism today** — no interrupt
frame type, no out-of-band IRQ wire, and no node-originated bus traffic:

- **V003 ring:** the supervisor is the sole frame originator and drainer
  ([DESIGN.md#3-ring-topology-and-bypass](../DESIGN.md#3-ring-topology-and-bypass)).
  Nodes cut-through regenerate incoming cells and substitute bits only
  inside their own discovered slot (`firmware/protocol/node.hpp`).
  Inputs latch and commands apply on the line-low frame break
  (`break_min_ticks` = 2400 at 48 MHz = 50 µs,
  `firmware/protocol/cell.hpp`). Circulation is ~0.6 ms at 8 nodes
  (~1.6 kHz full-ring update, `DESIGN.md` section 2). A local event is
  therefore reported in the next slot after latch — **order ~1–2 frame
  periods (~1 ms class) while awake**, not an interrupt. Fault muting
  (`frame_max_bits` = 2048 or illegal cell period) stops forwarding and
  forces TX idle; the charge-pump watchdog bypasses around a silent node.
  Both protect downstream links but send no event to the supervisor.
- **X035 two-port link:** the supervisor probes outward; a relay forwards
  a request toward its child and returns the reply toward the requester;
  only the addressed node turns a request around
  ([two-ports.md#one-forwarding-rule](two-ports.md#one-forwarding-rule)).
  Steady degraded operation sends one slotted command train per branch
  where the assigned endpoint starts the return and relays insert
  previously sampled telemetry into their slots
  ([x035-node.md#treat-a-failed-node-as-two-cable-ends](x035-node.md#treat-a-failed-node-as-two-cable-ends)).
  Unsolicited node bytes violate fixed receive-window lengths and are
  rejected ([two-ports.md#receive-windows](two-ports.md#receive-windows)).
  The trial 4-byte header has a `kind` field, but the experiment defines
  write commands and a separate ACK kind only, with a 1,250 µs partial
  transfer expiry bound
  ([two-ports.md#write-safety-during-handover](two-ports.md#write-safety-during-handover)).
- **No cable IRQ conductor or armed GPIO IRQ:** the segment connector
  carries `UNREG`, `3V3`, `GND` and data `A`/`B` only
  ([DESIGN.md#3-ring-topology-and-bypass](../DESIGN.md#3-ring-topology-and-bypass)).
  Both MCUs have on-chip EXTI hardware capable of edge interrupts, but
  current firmware masks interrupts globally and traps every vector.
  Internal watchdogs and TIM1 brake (`BKIN`) act locally on the node or
  TX driver; they do not signal the master.

Options to add event reporting, ordered from least protocol disruption:

1. **Urgent flag in the existing telemetry slot (awake case):** reserve
   one status bit in the node's slot payload for "local event pending".
   Requires no new frame kind or relay rule and preserves window
   validation. Event-to-master latency while awake stays in the existing
   circulation/branch-period envelope. On X035 AC, if PHY bias was
   gated, the node must still finish link recovery before sending its
   slot.
1. **Reserved AC control bytes between trains (X035 AC candidate):**
   6b/8b wire framing already reserves `0x33` and `0xCC` for future
   controls ([x035-ac.md#acquire-from-silence](x035-ac.md#acquire-from-silence)).
   Today `firmware/x035/ac_framing.cpp` and `ac_framing.hpp` do not assign
   them a meaning and the receiver faults on them; framing also rejects
   in-payload control bytes. Implementing `0x33` as an event/control
   character **between** command trains — sent by the supervisor to
   poll/grant an immediate event slot, or after supervisor-granted
   access — fits the reserved framing space without changing 8N1 UART
   framing. It is still post-wake and post-training, not a line-level
   interrupt during silence.
1. **Local GPIO wake plus deferred report (sleeping node):** a local
   sensor or button edge wakes the node through GPIO EXTI (buttons
   `button_a` = PA6 / EXTI6 and `button_b` = PA7 / EXTI7 in the current
   X035 pin map, or a payload wake-output pin). Stop wake is ~10 µs typ
   for HSI, then link re-acquisition (~100 µs+ on AC) and the next slot
   or poll complete the report. That is well suited to human-scale and
   presence-class events (ms response acceptable), and unsuitable for
   µs-class hard-real-time trips. True µs-class trips belong on a
   local hardware path (e.g. timer brake), not on the ring protocol.
1. **Dedicated IRQ wire:** not recommended for battery operation. It
   costs a conductor and return integrity on a ribbon already using
   grounds for signal integrity and power return, and only saves the
   tens-to-hundreds of µs of wake/training time for leaf events.

## Power delivery for solar and battery systems

### Distribute `UNREG` at higher voltage and buck locally with PFM

Distributing 3.3 V directly over long cables spends most of the power on
conductor drop and leaves a narrow margin above the MCU's 2.7 V (V003)
or 2.0–3.0 V brownout/operating limits. The existing 10-way pinout
already carries an unregulated `UNREG` rail (5–18 V, node logic never
touches it, [DESIGN.md#21-ring-power-rail](../DESIGN.md#21-ring-power-rail)).

Power-drop scaling from the drop-`3V3` idea
([IDEAS.md#hardware](../IDEAS.md#hardware)): for a ~10–20 mA node load at
3.3 V (33–66 mW), a 12 V `UNREG` feed with an ~85% efficient buck draws
~3.2–6.5 mA from the cable (plus buck `Iq`) instead of 10–20 mA on `3V3`.
With 1×`UNREG` + 3 GND on 28 AWG ribbon (loop resistance ~0.285 Ω/m,
effective ~30.8 Ω for one-ended 8 × 3 m feed), far-end cable drop is only
~0.12–0.25 V at ~4–8 mA/node — and the binding limit becomes the buck's
minimum input voltage (`4.5 V` for `SY8301`) rather than the MCU's 2.7 V
floor. A 5 V `UNREG` bus is much tighter; a **9–18 V / 12 V nominal**
bus is the relaxed choice. The 6-contact drop-`3V3` cable idea is
`UNREG, GND, A, GND, B, GND` on 3M 3365/6 ribbon (true G-S-G for both
data wires; unproven on 6P6C silver-satin cord).

**Choose a buck for light-load/PFM quiescent current, not peak efficiency
or unit price alone.** The vendored comparison in
[unreg-local-buck.md#candidate-synchronous-ics-all-sot-23-6-extended-at-jlcpcb](unreg-local-buck.md#candidate-synchronous-ics-all-sot-23-6-extended-at-jlcpcb)
quantifies this:

- **`SY8301ABC` (preferred candidate):** 4.5–40 V input (40 V rating
  tolerates hot-plug ringing on a 12 V bus), synchronous rectification,
  PFM / light-load efficient mode, `IQ` = **12/22/28 µA min/typ/max**
  at `IOUT` = 0 ([facts.md](../datasheets/SY8301/notes/facts.md)).
  At 12 V input, 22 µA typ `IQ` is only ~0.26 mW of regulator idle power.
  Datasheet guidance puts `R1` in 10 kΩ–1 MΩ to bound feedback-divider
  bleed; the 3.3 V example `R1` = 100 kΩ, `R2` = 32 kΩ draws
  `3.3 V / 132 kΩ` = **25 µA** on the 3.3 V output side. `EN` is rated to
  40 V (can tie to `IN`, or be driven open-drain for a controlled
  power-cycle), and soft-start is 1 ms typ.
- **Force-PWM or higher-Iq cheap bucks waste sleep savings:** `RY8310`
  has `IQ` ≈ **600 µA** with Force-PWM only (~7.2 mW at 12 V even with
  zero load), and `MT2492` has 0.4 mA typ `IQ` plus a 17 V abs-max input
  ceiling that rules out an 18 V bus without heavy clamping. High-value
  feedback resistors and a PFM light-load mode matter more than `RDS(on)`
  when nodes spend most of their time asleep.
- **Light-load efficiency at µW–mW loads is unmeasured:** do not apply an
  85% peak efficiency figure to a 0.5 mW sleeping-node load. PFM burst
  losses and `Iq` dominate there. Measure input power from a 12 V source
  at the actual sleeping-node current on the bench.
- **Hot-plug and inrush on a battery/solar trunk:** per-node input LC
  ringing, TVS clamping and staged wake-up matter. Staggering branch
  wake-up or relying on the buck's ~1 ms soft-start avoids every node
  switching on at the same instant and pulling the battery bus below
  brownout thresholds (compare the CI tile restart screens in
  [x035-operating.md#startup-transients](x035-operating.md#startup-transients)).
  Shared `UNREG` coupling risk still applies: a shorted node buck input
  can drag `UNREG` down for other nodes, so per-node input protection or
  branch fusing belongs in the system design (open in the drop-`3V3`
  idea).

### Gate peripherals and payloads, not the sleeping MCU's own rail

- Keep the local 3.3 V buck **enabled in PFM** during MCU Stop. It costs
  only ~22 µA typ input `Iq` (~0.26 mW at 12 V) and avoids the ~20+ ms
  cold-boot and link re-enumeration cycle of buck `EN` shutdown.
- Put **payload sensors, buzzers and bright indicators** behind small
  load switches (`TPS22919`-class, ≤0.8 µA shutdown current, ~1 ms slew
  acceptable for sensors) and switch their local decoupling/bias with
  them. Drive working and link LEDs off or Hi-Z before sleep. Make the
  always-on power indicator LED DNP on battery nodes or wire it behind a
  switch/jumper so it cannot draw 1.3 mA per node continuously.
- If a node is put into a genuinely **unpowered** state for weeks of
  storage (not duty-cycle operation), isolate all external signal and
  debug lines against the unpowered I/O limit (`VDD = 0` → −0.3 to
  +0.3 V) and provide a controlled rail discharge so backfeed cannot
  partially power the MCU.

## Reach limits for remote links

"Remote" has two separate meanings that should not be conflated:

- **Remote master relative to the sensor chain:** the V003 single-ended
  470 Ω PHY achieves **10 m protected reach with crosstalk margin, 12 m
  best case** unamplified ([cable-reach.md](cable-reach.md) section 4),
  with a design target of ≤3 m segments. A dumb analog re-driver
  *reduces* 470 Ω total reach (5 m per span, 10 m total) because of RC
  and threshold effects, whereas a node's full timer re-timing resets
  the budget per hop ([cable-reach.md](cable-reach.md) section 3).
  X035 AC links are currently screened at 10 cm–3 m spans
  ([x035-ac-screen.md#two-active-channels](x035-ac-screen.md#two-active-channels)).
  For a master tens or hundreds of metres away, keep oparroy links as
  short local segments with re-timing relay nodes, or use a differential
  trunk interface (e.g. RS-485/CAN-class with its own sleep/wake bias
  analysis) for the long backhaul to the master. Differential trunk
  receivers have their own fail-safe bias networks — apply the same
  bias-current audit above before choosing one.
- **Remote solar/battery power source relative to loads:** distributing
  power at 12 V `UNREG` instead of 3.3 V reduces copper loss and voltage
  drop as described above, and allows a buck near the solar/battery
  storage to charge a local battery or supercapacitor buffer so node
  wake bursts draw from local storage rather than pulsing long trunk
  conductors.

## Candidate power-saving modes and verification plan

These are **candidates for evaluation, not settled design**. Short
idea summaries live in [IDEAS.md#low-power](../IDEAS.md#low-power).

### Candidate 1: synchronized Stop duty cycle on X035 with local PFM buck

Each node runs a local 12 V → 3.3 V PFM buck (`SY8301ABC` class, `EN`
tied high or supervised) that stays enabled while the MCU is in Stop.

1. Supervisor (at chain port L and/or R) begins a wake window with an
   extended wake/training pattern: falling edges on PA3/PB4 trigger
   EXTI, followed by enough mark/low transitions and the `0x55`
   training sequence to cover both node wake and link baseline recovery.
1. On wake each node clears/sets PWR bits deliberately (restoring
   `SLEEPDEEP`/`PDDS` state per the SDK quirk), restores clock/DMA and
   re-arms USART receive. If PHY bias was load-switched off during Stop,
   firmware enables the bias switch before or at the start of the wake
   preamble so `C3`/`C4` recharge overlaps training; verify switch ramp
   and precharge in ngspice and on hardware first.
1. Nodes execute the slotted exchange / return train with LEDs off (or
   briefly pulsed only for diagnostics) and apply requested commands.
   Any pending local GPIO event is reported in the node's telemetry slot
   with an urgent flag.
1. Before re-entering Stop, firmware sets TX outputs to a safe non-driven
   or bias-compatible state (avoid driving into a link whose peer has
   gone to sleep or lost power — AC coupling blocks DC on X035), disables
   weak pulls that would fight external line levels, clears stale EXTI
   pending bits, verifies `STOP_RST` is 1, and issues `WFI`.

Illustrative energy scaling (derived estimate, not a measurement):
suppose a node draws ~6–10 mA on 3.3 V during an active window of ~2 ms
(repeating `0x55` recovery plus exchange) and sleeps for 200 ms. Duty
cycle `D = 0.01`. MCU average current is roughly
`0.01 × 6 mA + 0.99 × 75 µA ≈ 135 µA` on 3.3 V, versus 6 mA running
continuously. Board-level gains depend on eliminating the ~1.3 mA power
LED and switching off the ~0.74 mA AC guard/bias draw during the 99% off
portion — otherwise those two alone keep the sleeping average above
~2 mA per node. Add local buck `Iq` (~22 µA typ from 12 V) and feedback
divider bleed (~25 µA from 3.3 V for the 100 kΩ/32 kΩ divider) and
measure total 12 V input current at temperature.

### Candidate 2: branch or leaf Stop with on-demand poll wake

Keep relay nodes that are actively needed awake (or in short Stop slices
synchronized to branch polls) and let leaf nodes sleep for longer
intervals (AWU periodic wake or supervisor wake on their port). On the
two-port chain the supervisor reaches left branches from port L and
right branches from port R, so a sleeping leaf never blocks its siblings.
This trades poll latency against duty-cycle simplicity and suits sparse
sensor nodes (e.g. presence or environmental sensing with battery-backed
payloads).

### Verification checklist before relying on low-power operation

- **Silicon / firmware:** read and verify `STOP_RST`/`STANDY_RST` in
  `FLASH_OBR`; restore `SLEEPDEEP`/`PDDS` after Standby; clear EXTI
  `INTFR` and PFIC pending bits without read-modify-write races
  ([exti-pfic.md#route-an-input](../datasheets/CH32X035/notes/exti-pfic.md#route-an-input));
  measure Stop current with and without IWDG started (IWDG forces HSI
  on / runs until reset); measure HSI wake and PLL/clock settling at
  temperature corners; test AWU edge polarity and clock-source
  discrepancies before using AWU for periodic wake (RM vs SDK mismatch
  recorded in [quirks.md](../datasheets/CH32X035/notes/quirks.md)).
- **Analog / PHY:** ngspice transient runs for bias power-switch wake
  overlapping `0x55` training at 10 cm and 3 m corners, tolerance corners
  and hot/cold; `guard` and `bias` decay with VDD switched off while
  neighbours remain driven; cold precharge inrush through the chosen
  switch; V003 `mcu_vdd2` GPIO-switch recovery and threshold noise with
  10k/10k preserved.
- **Power / brownout:** battery and solar-input voltage transients and
  PVD settings. X035 PDR falling is ~1.78 V typ, **below the 2.0 V
  operating floor**, so PDR alone does not guarantee clean brownout
  behavior — arm PVD (`PLS` thresholds from 2.10 V up to 4.00 V typical
  falling) early in startup and handle its EXTI26 signal as a reporting
  path ([power-reset.md#voltage-detection](../datasheets/CH32X035/notes/power-reset.md#voltage-detection)).
  Measure light-load PFM efficiency of the local buck at sleeping-node
  load and full wake-burst load.
- **End-to-end:** test a sleeping middle node, sleeping leaf, node
  returning to synchronized wake from both chain ports, and local
  button/payload GPIO wake reported via slot flag. Confirm event latency
  and missed-wake recovery (missed wake should be recovered by the next
  scheduled supervisor cycle without desynchronizing generation or
  slot assignment).
