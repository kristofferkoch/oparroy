# Powerline signalling on a 2-wire GND + UNREG bus

A v2 derailing: drop the separate ring data wires (`A`, `B`) and the
distributed `3V3` pair, and run **both power and multi-drop communication
over two conductors only — `GND` and `UNREG`**. `UNREG` is the raw
5–18 V payload rail ([DESIGN.md#21-ring-power-rail](../DESIGN.md#21-ring-power-rail)),
fed from the PSU through a **series choke inductor at the supply side**.
Nodes hang capacitively across that pair to talk with a 2FSK (or simpler)
carrier using the MCU's own timer PWM and comparator — no PLC modem IC, no
RS-485 transceiver, no transformer.

**Short answer: yes.** A CH32V003-class MCU (~$0.10–0.15, see
[mcu-research.md](mcu-research.md)) plus **9 passives per node**
(8 small R/C plus a tap inductor) on the modem/tap interface (plus a
local regulator so the node gets 3.3 V)
and **one choke inductor + one RC damping branch at the supply feed**
can modulate and demodulate 2FSK on this pair. A lumped ngspice transient
model of the bus decodes a 12-symbol test frame bit-perfectly across
N = 1, 2, 8 and 16 simulated node loads with ~24–25 mA modelled GPIO peak
current — but only after adding an RC damping branch that turns out to be
essential, not optional. Bench confirmation on real silicon, real PSUs
and real cables is still ahead.

## 1. What it trades against the v1 PHY

Compared with the settled [point-to-point PHY](../DESIGN.md#2-physical-layer)
and [ring topology / bypass](../DESIGN.md#3-ring-topology-and-bypass):

- **Wiring and connectors get much cheaper.** Two conductors (`GND` +
  `UNREG`) instead of the 10-way IDC pinout
  `UNREG, GND, 3V3, GND, A, GND, B, GND, 3V3, GND` with five grounds.
  A 2-core twisted pair or a plain 2-pin connector works; on the existing
  10-way ribbon `UNREG` and `GND` are already adjacent pins 1 and 2.
- **Data no longer depends on neighbour forwarding.** Nodes share one
  broadcast medium, so a crashed or hung neighbour CPU does not cut off
  downstream nodes the way a store-and-forward hop can without working
  bypass. What replaces bypass risk is **bus-wide jam and rail-short
  risk**: one node stuck transmitting carrier blocks everyone, and one
  hard short between `UNREG` and `GND` kills power and data together.
  There are no `A`/`B` redundant directions and no per-node bypass
  switches on this bus.
- **Node power rule is explicitly reopened.** [DESIGN.md#21-ring-power-rail](../DESIGN.md#21-ring-power-rail)
  settles "node power and ring logic never touch `UNREG`". With only two
  conductors there is no `3V3` wire, so every node regulates locally from
  `UNREG` (small buck, or LDO on a ~5–6 V bus at light load). Every node
  also lands on the same 3.3 V logic domain as a payload rail that
  payloads switch current on.
- **Positional auto-enumeration is lost.** A shared 2-wire bus has no ring
  position from which to derive an address. Nodes need a strapped ID, a
  flashed unique ID with a discovery pass, or a commissioning step
  (open question below).
- **Bandwidth drops by more than an order of magnitude.** The reference
  point below runs ~30 kbit/s class average raw symbols (~31 kbit/s at a
  50/50 symbol mix) versus the 800 kbit/s ring PHY. With supervisor
  polling or TDMA slots that puts a full 16-node telemetry round in the
  tens-of-milliseconds class (ballpark estimate, frame overhead
  dependent) — fine for sensors, buttons, presence and status LEDs, not
  for high-rate traffic.

## 2. Coupling topology

```text
 PSU (+) ---[ L_c 100 uH ]---+----------- UNREG bus (5-18 V DC + carrier) --------+
                             |                                                 |
                  [ C_damp >=1uF eff ]                              node k power tap:
                             |                                  UNREG --[ L_tap 100uH ]--+--[ C_in 10uF ]--+
                        [ R_damp 47R ]                                             |             |
                             |                                                      |-- local buck/LDO -> 3V3
                            GND                                                     |             |
 PSU (-) --------------------+------------------------------------------------------+-------------+-- GND
```

Per node, the modem connects onto the raw bus side (ahead of `L_tap`),
in parallel with the node's power tap:

**TX path** (TIM1 square-wave PWM on `PD2` = `TIM1_CH1` default pin):

```text
 PD2 (TIM1_CH1) --[ R_TX 100R ]--[ C_c,TX 100nF, >=50 V X7R ]-- UNREG bus
```

**RX path** (OPA as comparator: positive input `OPP0 = PA2`, negative
input `OPN0 = PA1`, output `OPO = PD4`):

```text
 Vref node:  3V3 --[ R_btop 10k ]--+--[ R_bbot 10k ]-- GND
                                   +--[ C_vref 100nF ]-- GND   (AC-stiff Vref)
                                   +-- OPN0 (PA1)              (OPA_NSEL = 0)

 UNREG bus --[ C_c,RX 22nF, >=50 V X7R ]-- rx_in (PA2, floating input)
 rx_in (PA2):  +--[ R_bias 10k ]-- Vref
               +--[ R_fb 470k ]-- OPO (PD4, AF output)   (external hysteresis)
               +-- optional BAT54S clamp: pin 1 (A) to GND, pin 2 (K) to 3V3,
                   pin 3 (COM) to rx_in  (pinout: ../datasheets/BAT54S/notes/facts.md)

 OPO (PD4) also drives TIM2_CH1: PD4 is both OPO and TIM2_CH1's default pin
 (TIM2_RM=00) -> period measurement on timer capture with no cross-wire needed.
```

Notes on the pin choices and peripheral facts:

- **Why `PA1`/`PA2` and not `PD7`:** `PD7` is `OPA_P1`, but it is also
  `NRST` by default and conflicts with reset-enable
  ([quirks.md](../datasheets/CH32V003/notes/quirks.md),
  [gpio-pinout.md](../datasheets/CH32V003/notes/gpio-pinout.md)). Using
  `OPP0 = PA2` and `OPN0 = PA1` avoids `NRST`, and keeping `PA1PA2_RM=0`
  with internal HSI avoids the crystal conflict on `PA1`/`PA2`.
- **Threshold must be external.** `OPN` selects only `PA1` or `PD0` — no
  internal VREFINT mux into the comparator negative input
  ([opa.md](../datasheets/CH32V003/notes/opa.md)). A 10 kΩ / 10 kΩ divider
  with `C_vref = 100 nF` to GND gives a quiet `Vref ≈ 1.65 V` at half of a
  3.3 V rail: 3.3 V rail ripple sees ~56 dB attenuation into `Vref` at
  100 kHz and ~60 dB at 160 kHz (10 kΩ source resistance + 100 nF bypass
  low-pass, computed from component values). Without `C_vref` the bare
  divider has 5 kΩ source impedance and lets `3V3` noise straight into
  the comparator reference.
- **Hysteresis must be external on V003.** The V003 OPA has no documented
  hysteresis control and ±3 mV typ / ±13 mV max input offset
  ([opa.md](../datasheets/CH32V003/notes/opa.md)). `R_fb = 470 kΩ` from
  `OPO` back to the `R_bias = 10 kΩ` node shifts the switching threshold
  by roughly ±34 mV (≈68 mV total hysteresis window, computed from the
  resistor divider ratio) — comfortably above the offset spec and far
  below the simulated signal excursions. It also means `OPO` on `PD4`
  must be enabled as an output for feedback to flow. That same `PD4` is
  `TIM2_CH1` default pin, which gives a plain pin-path fallback alongside
  the internal OPA→`TIM2_CH1` route that is still flagged **unverified**
  in [quirks.md](../datasheets/CH32V003/notes/quirks.md) — bench-confirm
  either route before relying on it.
- **V003 OPA supply and common-mode:** OPA common-mode input is 0–VDD,
  supply spec 2.8–5.5 V, GBW 12 MHz typ, slew rate 7.7 V/µs typ
  ([opa.md](../datasheets/CH32V003/notes/opa.md)); biasing the inputs at
  1.65 V on a 3.3 V rail sits mid-range. For a supervisor or a node that
  wants hardware hysteresis and gain on chip, CH32X035 has 3 comparators
  (`HYEN` hysteresis, ±24 mV typ, 15 ns typ delay) plus 2 OPAs with
  4/8/16/32× PGA gain modes, RV32IMAC hardware multiply, but a slower ADC
  clock (3–8 MHz at VDD ≥ 3.2 V)
  ([X035 opa.md](../datasheets/CH32X035/notes/opa.md),
  [X035 adc.md](../datasheets/CH32X035/notes/adc.md),
  [X035 qingke-core.md](../datasheets/CH32X035/notes/qingke-core.md)).
  On X035 all three comparators share `PC3` or `PA2` for their negative
  input on this package — pin budget check applies there too.

## 3. Why each coupling part is there (and the traps they prevent)

At 100–160 kHz a 10–50 m cable is electrically short: wavelength is of
order 1 km (taking propagation speed ≈ 0.6–0.7c), so the bus behaves as a
lumped R-L-C network, not a 100 Ω transmission line needing matched
terminators. Even around a closed 50 m loop the differential path delay
is ~250 ns — a few percent of a 6.25 µs carrier period — so multipath
ring-around does not cause symbol-scale echoes. The coupling design is
therefore dominated by **component reactances and capacitor isolation**,
not transmission-line termination:

1. **Supply choke `L_c` keeps PSU bulk capacitance off the carrier.**
   A PSU's output bulk capacitor (say 100 µF → 0.016 Ω reactance at
   100 kHz) and its low closed-loop output impedance are an AC short on
   `UNREG`. `L_c = 100 µH` gives reactance ~63 Ω at 100 kHz (~101 Ω at
   160 kHz) while passing DC load current. Put the bulk capacitors on the
   **PSU side** of `L_c` and do **not** hang a big bulk electrolytic
   directly on the bus side of `L_c` — that recreates the AC short.
   `L_c` must have `Isat` well above maximum DC bus current (≥2× margin)
   and low DCR: **if payload inrush or a current surge saturates `L_c`,
   its inductance collapses and the PSU caps shunt the carrier** — exact
   failure mode to check in inductor datasheets. Check SRF too (want SRF
   well above a few MHz). If power is ever injected at a second tap on
   `UNREG`, every injection point needs its own choke isolation or it
   shorts the carrier back into the second PSU.
1. **Per-node tap inductor `L_tap` keeps node input bulk caps off the
   carrier.** Each local buck/LDO wants `C_in` (10–47 µF) from `UNREG` to
   `GND`. Eight nodes × 10 µF directly on the bus = 80 µF → 0.02 Ω
   reactance at 100 kHz, which swallows any realistic MCU transmitter.
   Putting `L_tap = 100 µH` between raw bus `UNREG` and the node's local
   `C_in` gives each tap ~63 Ω inductive reactance at 100 kHz (8 in
   parallel ≈ 7.9 Ω before adding `L_c`), with near-zero DC voltage drop
   (only DCR × node current — millivolts) and it also blocks local buck
   input-current switching spikes from dumping straight onto the bus.
   **Cheaper alternative not yet simulated:** a series power resistor
   `R_tap` instead of `L_tap` (no inductor cost, but DC drop `I × R_tap`
   plus a resistive AC shunt `R_tap/N` that divides down carrier swing).
   Do **not** assume a ferrite bead alone does `L_tap`'s job at
   100–160 kHz — most beads peak in impedance tens of MHz up and present
   much lower impedance down at 100 kHz (verify impedance curve if tried).
1. **Coupling caps block DC and must survive DC bias and hot-plug.**
   `C_c,TX` and `C_c,RX` hold the full `UNREG` DC voltage (up to 18 V)
   across them. Specify ≥50 V X7R (or higher) so capacitance does not
   collapse under DC bias; in SPICE the values below are *effective*
   capacitances, so choose physical part values after checking the
   vendor's DC-bias curve (e.g. a slightly larger nominal part if 18 V
   bias drops it). Same for `C_damp` on the bus (≥1 µF effective under
   DC bias — a 2.2 µF / 50 V X7R physical part is the safe starting point
   for a 1 µF effective target). Hot-plug LC ringing on a 5–18 V bus can
   overshoot well above the rail ([DESIGN.md#21-ring-power-rail](../DESIGN.md#21-ring-power-rail)
   caps `UNREG` at 18 V partly for cheap-buck ≤20–24 V input ceilings):
   series `R_TX` limits transient current into clamps and a `UNREG` TVS
   at the feed point is worth budgeting for (its capacitance adds to bus
   shunt capacitance).
1. **The RC damping branch (`C_damp` + `R_damp` across the bus after `L_c`)
   is what makes period detection clean.** The power-tap inductors
   (`L_tap/N` in parallel with `L_c`, giving `L_eq ≈ 11 µH` for 8 ×
   100 µH taps and a 100 µH choke) resonate in parallel with cable
   capacitance (~1.5 nF modelled) near **1.2 MHz**. An undamped square-wave
   transmitter's sharp edges excite that tank: without the RC damping
   branch, the simulated receiver rang at ~1.2 MHz with ~250 rising edges
   in a window that held 64 carrier cycles, and RX pin excursions reached
   −0.49 V / +3.74 V. Adding `C_damp = 1 µF` + `R_damp = 47 Ω` (blocks DC
   so `R_damp` draws no static current on 12 V — without `C_damp`, a plain
   47 Ω resistor across a 12 V bus would draw 255 mA and burn 3 W!) damps
   the tank to flat transfer and collapses each carrier edge to one clean
   excursion. With `R_damp` sweeping 22–100 Ω in sim, tank damping holds
   (larger `R_damp` = higher signal swing, less damping). **Never omit
   `C_damp` from the `R_damp` branch** — a bare resistor without `C_damp`
   (or `R_damp = 0` shorting `C_damp` straight across the bus) shorts the
   carrier instead of damping the tank.

## 4. Reference 2FSK parameters and model results

The reference model uses `UNREG` = 12 V nominal DC (AC behaviour in a
linear passive network is independent of that DC value), `L_c = 100 µH`
(0.2 Ω DCR, 100 µF PSU cap on PSU side), `L_tap = 100 µH` (0.3 Ω DCR) +
`C_in = 10 µF` (50 mΩ ESR) per node power tap, 1.5 nF cable capacitance,
`R_damp = 47 Ω` + `C_damp = 1 µF` across the bus, TX from a 0–3.3 V
square wave through `R_out = 25 Ω` (assumed GPIO output resistance for
modelling — verify against DS0 I/O specs on the bench) + `R_TX = 100 Ω` +
`C_c,TX = 100 nF`, and RX through `C_c,RX = 22 nF` + `R_bias = 10 kΩ` to
`Vref = 1.65 V`, with `R_fb = 470 kΩ` hysteresis feedback from a
behavioural OPA output switching 0/3.3 V at `V(rx1) = 1.65 V` (zero
propagation delay, infinite slew in this ideal comparator model).
Square-wave TX uses finite `tr = tf = 50 ns` edges (GPIO slew setting
matters: V003 GPIO output speed modes include 2, 10 and 30 MHz max per
[gpio-pinout.md](../datasheets/CH32V003/notes/gpio-pinout.md); avoid
unnecessarily sharp edges that pump the MHz tank).

**FSK pair and symbol format:**

- `f0 = 100 kHz` (period 10.00 µs = **480 timer ticks at 48 MHz**),
  `f1 = 160 kHz` (period 6.25 µs = **300 ticks at 48 MHz**).
  Midpoint threshold `T_mid ≈ 8.125 µs` (390 ticks): anything around
  430–530 ticks is a candidate 0, around 270–330 ticks a candidate 1,
  with everything between rejected or voted on.
- Ratio 100:160 = 5:8 avoids exact 2:3 and 1:2 ratios where a
  non-50%-duty square wave's 2nd/3rd harmonic lands on the other
  channel (for example 100 kHz and 150 kHz share 300 kHz when `f1`'s
  duty cycle deviates from 50%). Square-wave odd harmonics still fall
  inside the wide front-end passband; period-based demodulation
  tolerates them because a clean overdamped waveform crosses its bias
  level once per polarity.
- Reference symbol size: 4 carrier cycles per symbol → 0 takes 40 µs,
  1 takes 25 µs (~31 ksymbol/s average raw rate). Integer cycles per
  symbol fit TIM1's 8-bit repetition counter `RPTCR` (update event after
  counted `ATRLR` reloads, [timers.md](../datasheets/CH32V003/notes/timers.md))
  or a timer interrupt counting periods, with `ATRLR` preload latched on
  update events so frequency switches never truncate a half-cycle. Gate
  the carrier off between frames (TIM1 output enable / `MOE` or channel
  enable) so the bus sits quiet at DC when idle and receivers only
  listen for frames after a preamble — continuous carrier would waste
  power and turn noise into false bits.

**Simulated results (ngspice 45, `.tran` on the model above):**

| Case                                                        |    OPO rising edges in pattern | Pattern bits decoded |        RX pin `rx1` voltage range | Max OPO rising-edge period spread inside symbols | Peak current from modelled GPIO |
| ----------------------------------------------------------- | -----------------------------: | -------------------: | --------------------------------: | -----------------------------------------------: | ------------------------------: |
| No RC damper (N=8, `R_TX` = 68 Ω)                           |                            251 |     fails (chatters) | −0.49..3.74 V (before rail clamp) |                                                — |                  — (not target) |
| With `R_damp` = 47 Ω + `C_damp` = 1 µF, `R_TX` = 100 Ω, N=1 | 65 (one extra near transition) |           12 / 12 OK |                      0.75..2.48 V |   single interval 3.5% off (transition/boundary) |                         23.8 mA |
| Same, N=2                                                   |                             65 |           12 / 12 OK |                      0.78..2.46 V | boundary intervals spread; majority vote absorbs |                         23.8 mA |
| Same, N=8                                                   |                             64 |           12 / 12 OK |                      0.90..2.33 V |                     ≤0.06% within steady symbols |                         24.5 mA |
| Same, N=16                                                  |                             64 |           12 / 12 OK |                      0.98..2.26 V |                     ≤0.06% within steady symbols |                         25.3 mA |

What the table actually shows, without overclaiming:

- **The physical mechanism is spike/burst-per-cycle, not a sine wave.**
  The inductive bus shunt (`L_eq ≈ 11 µH`) and source resistance form an
  L/R time constant of ~0.1 µs, so the bus voltage returns to DC between
  edges and the comparator emits a clean ~0.5–1.1 µs-wide pulse once per
  carrier cycle (width varies with N — ~0.5 µs at N=16 up to several µs
  at N=1 where the waveform is closer to a square). OPO therefore looks
  like a pulse-per-cycle train whose **period between pulses is 10 µs or
  6.25 µs**. Measure **period between rising edges**, not high-time
  duty cycle: pulse width shifts strongly with bus loading, period does
  not. A constant comparator propagation delay shifts both edges of a
  cycle equally and cancels out of period measurement — only delay
  *variation* and noise cause timing jitter.
- **Symbol-boundary intervals are the messy ones.** N=1 and N=2 produce
  one extra rising edge in the whole window and a few intervals in the
  7–9 µs band between clean 0 and 1 windows, concentrated at frequency
  switches / ringing transients. Majority vote over each 4-cycle
  symbol's intervals (or discard the first interval after a symbol
  boundary and classify by cycle count per fixed time gate) absorbed
  them in all 12 modelled node-load cases. Guard-band rejection — flag
  ambiguous periods as frame errors rather than guessing — fits the
  project's error-reporting philosophy.
- **Not yet modelled:** real OPA propagation delay and delay-vs-amplitude
  skew, MCU clock tolerance (48 MHz HSI accuracy), comparator input
  capacitance, X7R tolerance/temperature spread, cable series resistance
  and inductance along the line (model lumps cable C and ignores cable L
  and tap-position effects on a long line — tap position changes local
  impedance divider slightly in a real distributed line), PSU switching
  ripple and harmonics, payload switching noise and inrush, ESD/hot-plug
  surges. A real comparator with ~µs-scale propagation delay would add
  delay on top of narrow pulses; period-between-rising-edges still
  cancels fixed delay, but pulses narrower than the OPA response time
  would attenuate. Check `OPO` pulse widths at N extremes on the bench.

**Frequency-planning rule before choosing `f0`/`f1`:** cheap flyback wall
adapters often switch around tens to ~150 kHz and cheap node buck
converters around ~300 kHz–2 MHz — so 100 kHz can collide with a PSU's
switching fundamental and harmonics. Measure the actual PSU's ripple
spectrum on `UNREG` (both bare and behind `L_c`) and the spectrum of node
payload current before locking `f0`/`f1`; move both frequencies together
into a quiet gap and re-run the coupling sim with that spectrum injected.
`L_c` itself attenuates PSU ripple reaching the bus: with `L_c` reactance
~63 Ω at 100 kHz driving a bus load of order ~10 Ω, PSU ripple voltage
behind `L_c` divides down roughly an order of magnitude (ballpark divider
estimate — resonant peaks near 1.2 MHz are exactly what `R_damp` tames).

## 5. MCU peripheral mapping and firmware cost

Concrete split on CH32V003F4P6 (48 MHz, 16 KB flash, 2 KB SRAM,
RV32EC core, 10-bit ADC up to 12 MHz ADCCLK at 3.3 V → ~857 kSa/s max
theoretical rate, [facts.md](../datasheets/CH32V003/notes/facts.md),
[adc.md](../datasheets/CH32V003/notes/adc.md)):

- **TX: TIM1 PWM on `PD2` (`TIM1_CH1` default, `TIM1_RM=00`).**
  TIM1 runs at 48 MHz (20.8 ns tick) and has preload, 3 complementary
  channels with dead-time (if a push-pull MOSFET driver is ever needed)
  and `RPTCR` repetition counting
  ([timers.md](../datasheets/CH32V003/notes/timers.md)). For `f0` =
  100 kHz program period 480 ticks (`ATRLR = 479`, compare value 240 for
  ~50% duty); for `f1` = 160 kHz period 300 ticks (`ATRLR = 299`,
  compare value 150). Switch `ATRLR` with preload enabled at update
  events (or between carrier bursts). Alternative TX pins with default
  TIM1 channels exist (`PC3` = `TIM1_CH3`) if `PD2` is spoken for; `PD2`
  is clean and away from `PA1`/`PA2`/`PD4`.
- **RX: OPA (`PA2`/`PA1`/`PD4`) + TIM2 input capture.**
  Configure OPA inputs floating (RM §7.2.10 rule in `opa.md`), `OPN0`
  (`OPA_NSEL=0`), `OPP0` (`OPA_PSEL=0`), enable `OPO` output on `PD4`.
  Capture `OPO` on `TIM2_CH1` (default `PD4`) at 48 MHz with 16-bit
  timer resolution ~1.4 kHz period resolution per carrier cycle at
  100 kHz — far finer than needed against a 180-tick 0/1 period gap.
  Two firmware patterns, both cheap on CPU and RAM:
  1. **Period capture per cycle** (TIM2 PWM-input mode: `CH1CVR` = period,
     `CH2CVR` = pulse width, `CNT` reset on rising trigger; recipe in
     [timers.md](../datasheets/CH32V003/notes/timers.md)) with DMA into a
     small circular buffer (DMA supports `CIRC`, channel 5 for
     `TIM2_CH1`, channel 7 for `TIM2_CH2` — [dma.md](../datasheets/CH32V003/notes/dma.md)).
     Caveat from `timers.md`: PWM-input mode occupies `CH1+CH2` and resets
     `CNT`, so TIM2 cannot simultaneously run independent PWM — which is
     fine because TX is on TIM1.
  1. **Plain input-capture timestamps via DMA** (one `CC1` capture per
     rising edge into a small ring buffer, CPU classifies intervals per
     symbol boundary and votes). Simpler framing logic than PWM-input
     mode and uses only `CH1` (channel 5 DMA), leaving `TIM2` channels
     free for other capture/timing. `TIM2` input digital filter `ICxF`
     (options up to `fDTS/32, N=8` per [timers.md](../datasheets/CH32V003/notes/timers.md))
     rejects narrow noise spikes, but size it to pass ~0.5 µs pulses at
     the N extremes rather than the longest setting blindly.
- **ADC DSP (Goertzel / quadrature I&Q) is possible but second choice on
  V003.** Timer-triggered ADC + circular DMA works, but 2 KB SRAM makes
  multi-kilosample buffers tight (a 512-sample `uint16` buffer alone is
  1 KB), RV32EC has no general hardware multiply in its base ISA string,
  and comparator+timer already demodulates FSK periods in hardware with
  ~0% CPU during reception. Keep ADC for **diagnostics**: measuring DC
  `UNREG` voltage, carrier envelope level, or link/fault characterization
  (the same line-survey spirit as the capacitance and impedance-probing
  ideas in [IDEAS.md#fault-tolerance](../IDEAS.md#fault-tolerance)).

## 6. Multi-drop medium access and addressing

A shared 2-wire bus is a **half-duplex broadcast medium** — every node
hears every other node, with propagation delay (~120 ns over 24 m) tiny
compared with 25–40 µs bit cells. No store-and-forward ring loop is
needed (and closing `UNREG` into a ring loop is electrically fine as
long as propagation phase spread stays small relative to bit time — it
also adds a second power path, but with a choke at a single PSU feed
it is just a looped bus).

- **Baseline MAC: supervisor-scheduled TDMA or polling.** The supervisor
  (which can afford a beefier MCU, comparator or transceiver — [DESIGN.md#21-ring-power-rail](../DESIGN.md#21-ring-power-rail)
  already allows supervisor cost freely) broadcasts a beacon/sync
  preamble plus slot map or poll address; addressed node replies in its
  window. Deterministic, zero collision-detection hardware, fits the
  supervisor-centric oparroy architecture. Add guard intervals (~a few
  carrier periods + propagation + local delay, e.g. 50–100 µs slot
  guards) and a bus-quiet timeout so a non-replying node skips cleanly.
- **Collision handling for CSMA or accidental overlap.** Every
  transmitter also receives its own signal (local echo). While
  transmitting, capture `OPO` intervals and compare against the TX
  schedule — a mismatch beyond tolerance flags a collision or bus jam
  and triggers random backoff. Pair with listen-before-talk (require
  carrier-quiet on `OPO` for e.g. ≥1–2 ms before starting a frame) and a
  **hardware TX jam timeout** (a timer channel or watchdog cutting TIM1
  output enable if firmware wedges while transmitting — mirrors [DESIGN.md#4-node-watchdog--bypass](../DESIGN.md#4-node-watchdog--bypass)'s
  principle that a hung MCU must not hold a bus). A permanently
  shorted/capacitively coupled node still needs power removal to recover;
  CSMA cannot fix a hardware short.
- **Framing.** Preamble of alternating or known 0/1 symbols (gives
  receivers immediate timing lock and carrier-present detect), sync
  word, destination/source IDs, length or fixed frame type, payload,
  CRC-8/CRC-16, end-of-frame gap. Guard-band symbol rejection plus CRC
  discards corrupted collisions cleanly rather than acting on garbage.
- **Addressing options (open):** flashed unique ID + binary-tree or
  slotted-ALOHA enumeration at power-up (cheap on compute, costs
  discovery time and firmware state); 2–4-pin resistor/DIP address
  strap (costs spare pins on V003, zero runtime discovery for a small
  fixed strap, or analog strap read via ADC channel — one ADC pin reads
  16 addresses with a resistor ladder); physical button-commissioning
  mode (hold button at power-up → next poll binds ID; needs a button
  pin or power-cycle timing pattern). Resistor-ladder analog strap on
  one ADC pad is attractive on V003 since `PA2`/`PA1`/`PD4`/`PD2` are
  already claimed by the modem.

## 7. Per-node and feed BOM summary

Ballpark counts for the reference point (verify prices, package ratings
and JLCPCB Basic/Extended status on LCSC before committing — only the
parts already in `design/parts_db.py` are flagged here):

| Location       | Part and value                                           | Role                                                      | Count / notes                                                                                                 |
| -------------- | -------------------------------------------------------- | --------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------- |
| Per node       | `C_c,TX` 100 nF ≥50 V X7R                                | DC-block TX coupling                                      | 1 (C14663-class 100 nF X7R 0603 already Basic in parts DB; check DC-bias curve)                               |
| Per node       | `R_TX` 100 Ω                                             | Limits GPIO current and damps TX                          | 1 (0603/0805; dissipation is mW-class at ~15–25 mA peaks)                                                     |
| Per node       | `C_c,RX` 22 nF ≥50 V X7R                                 | DC-block RX coupling                                      | 1 (22 nF X7R C21122-class exists in parts DB; use ≥50 V voltage code)                                         |
| Per node       | `R_btop`, `R_bbot`, `R_bias` 10 kΩ (3 pcs)               | `Vref` divider + RX bias to `Vref`                        | 3 (0603 Basic resistors)                                                                                      |
| Per node       | `C_vref` 100 nF                                          | Makes `Vref` AC-stiff, blocks `3V3` noise                 | 1 (C14663-class)                                                                                              |
| Per node       | `R_fb` 470 kΩ                                            | External hysteresis from `OPO`                            | 1 (required for feedback; omit only if relying on clean narrow spikes + timer filter — not simulated without) |
| Per node       | `L_tap` 100 µH power inductor                            | Isolates local `C_in` from carrier, low DCR               | 1 (`Isat` ≥ 2× local input current, SRF well above a few MHz)                                                 |
| Per node       | `BAT54S` clamp (optional footprint)                      | Clamps `rx_in` to GND/3V3 ± VF                            | 0–1 SOT-23 (pinout in BAT54S notes; model kept inside 0.75–2.48 V with clamp omitted)                         |
| Per node       | Local buck (or LDO on ~5–6 V bus) + `C_in` 10 µF         | Generates node 3.3 V from `UNREG`                         | Required for 2-wire power (not part of modem passives count)                                                  |
| Per feed point | `L_c` 100 µH power choke                                 | Keeps PSU bulk caps off carrier                           | 1 (`Isat` ≥ 2× max total bus DC current, low DCR, high SRF)                                                   |
| Per feed point | `R_damp` 47 Ω + `C_damp` ≥1 µF eff (use 2.2 µF/50 V X7R) | Damps ~1.2 MHz bus tank; `C_damp` blocks DC from `R_damp` | 2 — mandatory together                                                                                        |

That is **9 passives per node** on the modem + tap interface: 8 small R/C
(`C_c,TX`, `R_TX`, `C_c,RX`, three bias resistors, `C_vref`, `R_fb` = 5
resistors + 3 capacitors) plus `L_tap` = 9, plus the node regulator (and
its `C_in`) that 2-wire power requires anyway, plus 3 feed components
(`L_c`, `R_damp`, `C_damp`) shared by the whole bus. Compare with the
per-two-port-node transceiver estimates in
[IDEAS.md#differential-pairs-on-the-10-way-ribbon](../IDEAS.md#differential-pairs-on-the-10-way-ribbon)
(~$0.34–0.69/node and 10–18 placements before assembly): the modem +
tap-isolation interface here is 9–10 placements including the optional
clamp and excluding the local regulator, at a parts cost ballpark of well
under $0.30/node excluding the local voltage regulator and excluding
assembly (estimate — price the exact LCSC BOM before relying on the figure). `L_tap` and the local regulator are the
main per-node cost items; the optional NMOS open-drain current-sink TX
stage (`2N7002`, C8545 Basic in parts DB, 60 V / 115 mA, $0.0176 @50
per parts DB note) is an upgrade path if GPIO drive current or swing
proves too small against real cable and payload loading.

## 8. Simpler modulations also worth a bench slot

2FSK is a good fit for the on-chip comparator + timer, but if we want
even simpler firmware, two cheaper cousins share most of the hardware:

- **OOK / carrier-burst keying (UART-like or pulse-interval coded).**
  Gate TIM1 PWM on for mark and off for space (MCU toggles TIM1 enable
  in a timer ISR at 5–20 kbaud, 50–200 µs bits). Demodulate either by
  counting whether `OPO` edges arrive inside each bit window (uses the
  exact same OPA + TIM2 capture hardware — zero extra parts!) or with an
  envelope detector (Schottky diode such as BAT54-class + R + C, RC time
  constant ~1/3 to 1/2 of a bit cell) into a Schmitt GPIO — trades ~2
  extra passives for no capture-timer dependence. OOK's weakness on
  power lines is noise bursts looking like carrier; 2FSK's frequency
  discrimination gives more immunity for the same comparator front-end.
- **Open-drain current-pulse sink with `2N7002` (or stronger NMOS).**
  GPIO drives a gate pulldown resistor + NMOS pulling a switched load
  resistor (e.g. a few hundred Ω, sized for `V_UNREG` and pulse power)
  from `UNREG` to GND. Super robust TX into heavy loads and isolated from
  GPIO voltage limits, but produces voltage dips whose amplitude
  depends on bus DC and load — better suited to slow pulse-interval or
  edge-coded signalling than narrow-margin multi-level thresholds, and
  inductive bus shunts turn current steps into spikes (same `L/R`
  physics as above). Uses ~4–5 passives + 1 FET per node.

## 9. Open questions and cheapest path to bench evidence

1. **Noise floor of a real PSU + payload set on 2-wire `UNREG`.** Measure
   `UNREG` spectrum (behind `L_c` and at bus) with the intended wall
   adapter/bench supply, local node regulators and representative
   payloads switching. Pick `f0`/`f1` where PSU ripple and payload
   transients are quiet. Payloads with large pulsed current draw (the
   UNREG rail exists for payloads that outgrow tens of mA) are the
   natural enemy of a powerline modem sharing their rail.
1. **Bench-confirm OPA→TIM2 capture path and real pulse widths.** Verify
   whether `OPO` driven out on `PD4` captures cleanly on `TIM2_CH1`
   (and whether the undocumented internal OPA→`TIM2_CH1` route from
   [quirks.md](../datasheets/CH32V003/notes/quirks.md) also works).
   Measure OPA propagation delay and minimum reliably-captured pulse
   width across N = 1, 2, 8, 16 bus loads (especially N=1 light load).
1. **Cable and line topology sweep.** Simulate and then measure with
   real twisted-pair length (1 m, 10 m, 24 m), daisy-chain vs closed
   loop, distributed cable L and R (lumped model here only used C), and
   `UNREG` at 5 V and 18 V DC including X7R capacitance loss and TVS
   capacitance. Check worst-case `rx_in` pin voltage on hot-plug.
1. **Fault and jam behaviour.** Node crash mid-frame, stuck TX pin,
   power brown-out on one node, `UNREG` hard short, hot-plug while
   others communicate, and loss/restoration of PSU. Verify jam timeout
   and supervisor TDMA resync recover without unplugging.
1. **Addressing and enumeration protocol** (strapped analog resistor
   ladder vs discovery over unique IDs) and whether a v2 node keeps
   `SWIO` debug separate from modem pins (`PD1` is `SWIO` and `PD4` is
   modem `OPO`, so two-wire debug is unaffected on `PD1` — confirm pin
   map before committing node layout, see `PD1` in
   [gpio-pinout.md](../datasheets/CH32V003/notes/gpio-pinout.md)).
1. **Model promotion if it graduates.** Turn the validated coupling
   network into a small `circuits/` ngspice testbench via the project's
   spice emitter (with non-ideal comparator delay/skew models and
   measured PSU noise source) and unit/KLEE-test the symbol classifier
   against recorded timer-capture traces.
