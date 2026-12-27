# X035 amplifiers and comparators

Two OPAs and three separate CMPs share the block at 0x40026000
(RM §§17.2–17.3 and [DS0](facts.md) Table 2-3). The
[SDK driver](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_opa.c)
and [enumerations](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/inc/ch32x035_opa.h)
use the following field order.

## Access

CFGR1 (+0) and CFGR2 (+2) are halfwords. CTLR1 (+4), CTLR2 (+8)
and keys are words. Write 0x45670123 then 0xCDEF89AB to the target
key register before configuring it. Relock by writing the lock
bit high. Do not discard sibling channels when updating the word
(RM Table 17-1 and §§17.3.1–17.3.7).

| Operation   | Register      | Reset      | Key offset | Lock bit    |
| ----------- | ------------- | ---------- | ---------- | ----------- |
| Amplifiers  | CTLR1         | 0x81D801D8 | 0x0C       | 31          |
| Comparators | CTLR2         | 0x80000000 | 0x10       | 31          |
| Polling     | CFGR1 / CFGR2 | 0x0080 / 0 | 0x14       | CFGR1 bit 7 |

## Amplifiers

CTLR1 uses bits 0–8 for OPA1 and the same fields shifted left
16 for OPA2. EN bit 0 enables, MODE bit 1 selects output, PSEL
bits 4:3 select the positive pin, FB_EN bit 5 enables feedback
and NSEL bits 8:6 select the negative pin or gain. Each column
lists increasing codes starting at zero (RM §17.3.3).

| Unit | PSEL 0/1/2    | NSEL 0/1 | MODE 0/1 |
| ---- | ------------- | -------- | -------- |
| OPA1 | PB0, PB8, PB4 | PA6, PB6 | PA3, PB5 |
| OPA2 | PA7, PB3, PB7 | PA5, PB1 | PA4, PA2 |

NSEL 2 selects PA1 for the external-reference PGA with nominal
16× internal gain. Codes 3–6 select approximately 4×, 8×, 16×,
32× with no external negative pin. Set FB_EN for these PGA modes.
Code 7 turns the negative input off. The [PGA example](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/OPA/OPA_PGA/User/main.c)
unlocks OPA, routes PA7 into OPA2, selects 4× with feedback and
reads PA4 via ADC. Those pins serve the button and working LED in
the [G8R6 allocation](../../../design/x035_pins.py). OPA1 output
PA3 conflicts with USART2 RX. PB5 shares a lead with PB1.

CFGR1 bits 0/1 enable polling of the respective positive inputs.
CFGR2 bits 10:9 and 12:11 select counts for OPA1 and OPA2.
Interval = (CFGR2[8:0] + 1) µs. CFGR1 bits 12–14 flag OPA1 high,
OPA2 high and interval end. Clear by writing zero. Bits 8–10
enable the corresponding interrupts. Bits 2/3 enable timer brakes,
4/5 system reset, 6 swaps timer assignments and 11 enables NMI
(RM §§17.2.2, 17.3.1–17.3.2). Check the [polling discrepancy](quirks.md#gpio-and-analog-cross-checks)
before using the three-input example.

## Comparators

CTLR2 uses five bits per comparator starting at 0, 5 and 10.
In ascending order set EN, MODE, NSEL, PSEL, HYEN. MODE zero
selects the internal timer input. HYEN one enables hysteresis
(RM §§17.2.3, 17.3.4). Parentheses mark pins absent from QSOP28.

| Channel | PSEL 0/1     | NSEL 0/1    | MODE 0/1        |
| ------- | ------------ | ----------- | --------------- |
| CMP1    | PC19, PA0    | PC3, (PA23) | TIM2 CH1, PA1   |
| CMP2    | PA12, (PA11) | (PA22), PC3 | TIM2 CH2, (PB2) |
| CMP3    | PA13, (PA14) | PA2, PC3    | TIM2 CH3, PB3   |

The [CMP_TIM2 example](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/OPA/CMP_TIM2/User/main.c)
sets PC3 and PA0 analog. Its CMP_CHP2 encodes PSEL = 1.
It unlocks CMP, enables CMP1 with hysteresis and feeds TIM2
CH1 into PWM input mode with TI1FP1 resetting the timer. This
spends the reset pad on G8R6. All three comparators require
either PC3 or USART2 TX PA2 as the negative input on this package.
Keep the digital UART receiver path independent of this example.
CMP3 is the only comparator offering PA2 as negative input (`NSEL3`
bit 12 = 0 selects PA2, 1 selects PC3, RM §17.3.4), and on G8R6 USART2
TX cannot remap off PA2
([gpio-pinout.md](gpio-pinout.md#timer-and-usart-remap-tables-on-g8r6)).
CMP1 (`NSEL1` 0 = PC3, 1 = PA23 unbonded) and CMP2 (`NSEL2` 0 = PA22
unbonded, 1 = PC3) have **only `PC3` (the RST pad)** for their negative
input on G8R6. CMP positive inputs free of links/debug on a standalone
node are `PA0` (CMP1, PSEL = 1), `PA12` (CMP2, PSEL = 0) and `PA13`
(CMP3, PSEL = 0).

`OPA_CTLR2` exact field positions (RM §17.3.4, offset `0x08`, 32-bit,
reset `0x80000000`): CMP1 `EN`/`MODE`/`NSEL`/`PSEL`/`HYEN` at bits
0/1/2/3/4; CMP2 at bits 5/6/7/8/9; CMP3 at bits 10/11/12/13/14;
`CMP_LOCK` at **bit 31** (`0x80000000`, write-1-to-lock, resets to 1 —
locked out of reset). `MODEx` selects output destination: `0` = internal
`TIM2_CH1`/`TIM2_CH2`/`TIM2_CH3` for CMP1/CMP2/CMP3; `1` = GPIO pin
`PA1`/`PB2`/`PB3`. On G8R6 `PB2` is unbonded (CMP2 has no pin output),
while `MODE=1` on CMP1 or CMP3 drives `PA1` (`pot` in
`design/x035_pins.py`) or `PB3` (`tx_a`). Prefer `MODE=0` to avoid
driving those pads; `MODE=0` also feeds the selected internal TIM2
channel. See [quirks.md](quirks.md#gpio-and-analog-cross-checks) for SDK
header bit bugs in `OPA_CTLR2`.

## Brake and reset routing from OPA/CMP

Two on-chip routes connect analog blocks to timer brakes without an
external wire (RM §12.4.1 and §17.3.1):

- **CMP1 or CMP3 → TIM1 brake** via `TIM1_CTLR1.CMP_BK` (bit 12,
  `0x1000`). Field encoding and the `EN3` selector caveat are in
  [timers.md](timers.md#tim1tim2-brake-and-comparator-coupling).
  Pair with `TIM1_BDTR` `BKE = 1` and `BKP = 1` for active-high trip
  (for an over-sense trip, feed sense to `PSEL` and reference to `NSEL`
  so the comparator output goes high on trip).
- **OPA1 or OPA2 → TIM1 or TIM2 brake, or system reset**, via
  `OPA_CFGR1` (16-bit register at `0x40026000`, reset `0x0080`; locked
  by `POLL_LOCK` bit 7 resetting to 1 — unlock with `POLL_KEY` at `0x14`
  per the Access section):
  - `BKIN_EN1` bit 2 (`OPA_CFGR1_BKIN_EN1` = `0x0004`), `BKIN_EN2`
    bit 3 (`0x0008`), `BKIN_SEL` bit 6 (`0x0040`,
    `OPA_CFGR1_BKIN_SEL`). `BKIN_SEL = 0` connects OPA1 to TIM1 brake
    and OPA2 to TIM2 brake; `BKIN_SEL = 1` connects OPA1 to TIM2 brake
    and OPA2 to TIM1 brake (RM §17.3.1; matches SDK
    `OPA_BKIN_SEL_TypeDef` `BKIN_OPA1_TIM1_OPA2_TIM2 = 0` and
    `BKIN_OPA1_TIM2_OPA2_TIM1 = 1` and `ch32x035.h` masks).
    **Brake is active high and requires `TIMx_BDTR.BKP = 1`** (explicit
    RM §17.3.1 note). Unlike CMP `CMP_BK`, OPA brake works on **both**
    TIM1 and TIM2.
  - `RST_EN1` bit 4 and `RST_EN2` bit 5 enable system reset from OPA1
    and OPA2 respectively (SDK `OPA_RST_EN_TypeDef` enums). An OPA
    watching an overvoltage divider could therefore reset the chip in
    hardware, subject to the same unverified threshold caveats below.

Caveats for using an OPA analog output as a brake/reset signal: RM does
not specify the internal brake/reset voltage threshold, hysteresis or
propagation delay, and does not state whether enabling the OPA GPIO
output (`MODE` pin AF) is required for the internal brake path. Unlike
CMP's 15–50 ns comparator delay, an OPA driven open-loop slews at
5 V/µs typ (DS0 Table 3-26): swinging from near 0 V to ~3 V takes
~0.6 µs before the timer's digital brake input even sees a high level.
Bench-confirm threshold, timing and pin-AF dependence at the actual VDD
before using OPA brake as protection. Input common-mode is 0–VDD and
supply is 2–5.5 V with ≥2.5 V recommended (DS0 Tables 3-26/3-27), so a
~3 V bootstrap VDD works but sits outside DS0's 5 V test condition.

## Electrical limits

DS0 Tables 3-26 and 3-27 characterize **5 V** operation (table header
`Condition: VDD = 5V`). Both blocks list 2–5.5 V supplies with at least
2.5 V recommended and common-mode range 0 to VDD. Rows marked note 1 are
"design parameters guaranteed"; note 2 says load current limits
saturated output voltage. Do not transfer these limits to a 3.3 V VDD or
a slow 3.3 V cable edge without bench characterization.

OPA (DS0 Table 3-26, `CLOAD = 5 pF` where listed):

- Input offset (`VIOFFSET`, typ / max): ±5 / ±13 mV at `VCM = 0.5 V`,
  **±3 / ±10 mV at `VCM = VDD/2`**, ±5 / ±17 mV at `VCM = VDD − 0.5 V`.
- Static current 210 µA typ (no load). Drive current `ILOAD` max 1 mA
  (`RLOAD = 5 kΩ`); PGA mode drive current `ILOAD_PGA` **max 400 µA**.
- Open-loop gain 110 dB typ, GBW 13 MHz typ, phase margin 88° typ,
  slew rate 5 V/µs typ (note 1), CMRR 110 dB typ and PSRR 71 dB typ at
  1 kHz, input noise 100 nV/√Hz typ at 5 kΩ and 60 nV/√Hz typ at 20 kΩ
  at 1 kHz.
- Wake-up from shutdown to 0.1%: **max 1 µs** (input `VDD/2`,
  `CLOAD = 50 pF`, `RLOAD = 5 kΩ`, note 1). `RLOAD` min 5 kΩ,
  `CLOAD` max 50 pF.
- High saturation output `VOHSAT` **min** `VDD − 300 mV` at 5 kΩ load /
  `VDD − 50 mV` at 20 kΩ load; low saturation `VOLSAT` **max** 10 mV at
  5 kΩ / 7 mV at 20 kΩ (note 2).
- Internal in-phase PGA gain error (note 1) and its input ceiling:
  Gain 4: ±1% for `VINP < VDD/7`; Gain 8: ±1% for `VINP < VDD/15`;
  Gain 16: ±1% for `VINP < VDD/31`; Gain 32: ±1% for `VINP < VDD/63`
  (at 3.3 V those ceilings are roughly 0.47 / 0.22 / 0.106 / 0.052 V).
  For `NSEL = 010b` (code 2, external-reference 16× mode): gain 16 with
  `PA1 = GND`, error −3 to +3%. `Delta R` absolute change in resistance:
  −15 to +15%.

CMP (DS0 Table 3-27):

- Input offset ±5 mV typ / **±18 mV max** (note 1). Static current
  75 µA typ. Hysteresis `Vhys` is **±24 mV typical with no min/max row** —
  size bang-bang thresholds for offset + hysteresis spread, not just
  nominal ±24 mV.
- Delay `tD` 15 ns typ / 50 ns max (note 1) for a positive step from
  `VINN − 100 mV` to `VINN + 100 mV` over `0 ≤ VINN ≤ VDD`.
