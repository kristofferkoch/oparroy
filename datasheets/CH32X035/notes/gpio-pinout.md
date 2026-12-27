# G8R6 GPIO and AFIO

See [the package table](ports.md#g8r6-package-and-payload) for
all 28 leads and [the aliases](quirks.md) before assigning a pin.
Use [DS0](facts.md) and the RM.

## Register map

Use 32-bit accesses at A/B/C bases 0x40010800, 0x40010C00 and
0x40011000 (RM Table 8-12 and §§8.3.1.1–8.3.1.9).

| Offset           | Register            | Action                                                                                                        |
| ---------------- | ------------------- | ------------------------------------------------------------------------------------------------------------- |
| 0x00, 0x04, 0x1C | CFGLR, CFGHR, CFGXR | Configure bits 0–7, 8–15, 16–23 respectively. All reset to 0x44444444.                                        |
| 0x08, 0x0C       | INDR, OUTDR         | Read inputs or access the output latch. OUTDR resets to zero.                                                 |
| 0x10, 0x20       | BSHR, BSXR          | Write one to set, or shift the mask up 16 to clear. Use BSXR bit 0 for GPIO16. Set wins a collision.          |
| 0x14             | BCR                 | Write ones to clear selected outputs.                                                                         |
| 0x18             | LCKR                | Pin mask bits 23:0. Hold mask constant, write key bit 24 high, low, high and read twice. Lock lasts to reset. |

Set the nibble at 4 × (pin index modulo 8). Low pair MODE = 00
selects input. Upper pair CNF = 00 analog, 01 floating, 10 pulled.
Preload the output latch high for pull-up or low for pull-down.
Only PA0–15 and PC16–17 support pull-down (DS0 §1.4.19). For
nonzero MODE use CNF = 00 ordinary push-pull or 10 alternate
push-pull. I²C handles open drain internally (RM §8.3.1.1).
The [GPIO header](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/inc/ch32x035_gpio.h)
defines MODE = 01 for outputs. The [driver](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_gpio.c)
preloads pulls, then updates the configuration nibble. Check its
[CFGHR shadow](quirks.md) before mixing direct and library writes.

## Port limits

DS0 Tables 3-13 to 3-15 give ±2 µA input leakage and 5 pF typical
for a single, unpaired input. At 3.3 V use [these input levels](ports.md)
and 30–180 µA for PA0–15 pull-down. Output table entries below use
3.3 V for DC and 2.9–4 V with 50 pF for AC. The source current
column corresponds to VOH ≥ VDD − 0.4 V. The sink column gives
the table's test point for VOL ≤ 0.4 V.

| Bank           | Source mA | Sink test mA | Rise max ns | Fall max ns | Output MHz |
| -------------- | --------: | -----------: | ----------: | ----------: | ---------: |
| PA             |        30 |           50 |         8.4 |           6 |         40 |
| PB             |         6 |           50 |          18 |           6 |         16 |
| PC0–7, PC14–19 |         8 |           18 |        13.2 |         8.4 |         28 |

The PA and PB sink tests **exceed the absolute rating**. Observe the
[per-pin and aggregate limits](power-reset.md#supply-envelope).
PA2 and PB3 do not have interchangeable drive budgets. The 50 pF
rise times do not bound a loaded cable.

## Alternate functions

AFIO_PCFR1 at 0x40010004 resets to zero. Use the default routes
below (RM §8.3.2.1 and DS0 Table 2-3). The [dual DMA example](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/USART/USART_DMA/User/main.c)
uses PA2/3 and PB3/4. Keep their flow controls and synchronous clocks
off. USART2 RTS would claim PA1, the pot input.

| PCFR1 bits   | Default          | G8R6 collision to avoid          |
| ------------ | ---------------- | -------------------------------- |
| 6:5 USART1   | TX PB10, RX PB11 | CK PB9 shares the timer output   |
| 9:7 USART2   | TX PA2, RX PA3   | TIM2 CH3/4 use the same pair     |
| 11:10 USART3 | TX PB3, RX PB4   | Remap 1 takes PC18/19 from debug |
| 14:12 USART4 | TX PB0, RX PB1   | PB1 also names the PB5 lead      |
| 17:15 TIM1   | CH1 PB9          | CK1 also uses PB9                |
| 20:18 TIM2   | CH1–4 PA0–3      | Remap 2 takes PB3/4 for CH3/4    |
| 22:21 TIM3   | CH1/2 PA6/7      | Remap 1 takes PB4/5              |
| 23 PIOC      | PC18/19          | Both debug leads                 |
| 26:24 SW_CFG | Debug enabled    | 100 disables debug               |

The [peripheral pin table](ports.md) covers TIM2 capture before USART2
reception. Check the [ADC](adc.md) and [analog routes](opa.md)
before enabling a second function on the same pad.

## Timer and USART remap tables on G8R6

Sources: RM §8.3.2.1 (`AFIO_PCFR1`, 0x40010004) and DS0 Table 2-3
(v2.3). Pin presence and slash-pair lead sharing come from
[ports.md#g8r6-package-and-payload](ports.md#g8r6-package-and-payload);
on each slash lead (`PB1/PB5`, `PC16/PC11`, `PA12/PC14`, `PA13/PC15`,
`PC17/PC10`) keep the unused partner GPIO as an input. SDK cross-check:
the `GPIO_PartialRemap*_TIMx` / `GPIO_FullRemap_*` macros in
`ch32x035_gpio.h` write field values 1..N for `GPIO_PartialRemapN_*`,
with `FullRemap` mapping to TIM1 = 4, TIM2 = 6, TIM3 = 3, USART2 = 4,
USART3 = 3 in `GPIO_PinRemapConfig` (`ch32x035_gpio.c`).

Only G8R6-bonded pins are listed per remap code; channels that land on
unbonded pins (e.g. PB13–23, PC0–2, PA15–23) are omitted, so a missing
channel in a row is unavailable at that code. `PA12`/`PA13`/`PC14`/
`PC15`/`PC16`/`PB1`/`PC17` below sit on shared slash leads.

`TIM1_RM` (`PCFR1` bits [17:15]):

| Code        | Channels, BKIN and CxN on G8R6                                                                            |
| ----------- | --------------------------------------------------------------------------------------------------------- |
| 0 (`000`)   | CH1 PB9, CH2 PB10, CH3 PB11, CH4 PC16; ETR PC17; BKIN PB5; C1N PB6, C2N PB7, C3N PB8                      |
| 1 (`001`)   | CH1 PB9, CH2 PB10, CH3 PB11, CH4 PC16; ETR PC17; BKIN PA6; C1N PA7, C2N PB0, C3N PB1                      |
| 2 (`010`)   | CH1 PB9, CH2 PB10, CH3 PB11, CH4 PB12; ETR PC18; BKIN PB5; C1N PB6, C2N PB7, C3N PB8                      |
| 3 (`011`)   | No PWM channel or BKIN on G8R6 (all land on unbonded PC0–PC2/PC4–PC7 or RST PC3); only ETR PC18 is bonded |
| 4–7 (`1xx`) | CH1/CH2/CH4/BKIN/CxN disabled per RM; only CH3 PC14 and ETR PC15 (both shared leads) available            |

Consequences for `TIM1` PWM/brake on G8R6 with the present link pins
(`PA2`/`PA3`/`PB3`/`PB4`) and SDI (`PC18`/`PC19`): `TIM1_RM = 0` gives
PWM on `PB9`/`PB10`/`PB11`/`PC16` and external `TIM1_BKIN` on `PB5`
(or `PB8` `C3N` free). `TIM1_RM = 1` gives external `BKIN` on `PA6`
(and moves `C2N`/`C3N` to `PB0`/`PB1`). Codes 4–7 give only one PWM
channel (`CH3` on shared-lead `PC14`) and **no `BKIN` pin**.

`TIM2_RM` (`PCFR1` bits [20:18]):

| Code        | Channels on G8R6                                                   | Other timer pins on G8R6 (if bonded)                      |
| ----------- | ------------------------------------------------------------------ | --------------------------------------------------------- |
| 0 (`000`)   | CH1 PA0, CH2 PA1, CH3 PA2, CH4 PA3                                 | ETR/CxN/BKIN all unbonded on G8R6                         |
| 1 (`001`)   | CH3 PA2, CH4 PA3                                                   | C1N PA12 (lead 4), C2N PA13 (lead 5)                      |
| 2 (`010`)   | CH1 PA0, CH2 PA1, CH3 PB3, CH4 PB4                                 | C1N PC3 (RST pad); other ETR/BKIN/CxN unbonded            |
| 3 (`011`)   | CH3 PB3, CH4 PB4                                                   | C1N PA12 (lead 4), C2N PA13 (lead 5)                      |
| 4 (`100`)   | None (CH1–4 land on unbonded PB16–PB19)                            | None bonded                                               |
| 5 (`101`)   | CH1 PC19 (SDI clock), CH2 PA12 (lead 4), CH3 PA13 (lead 5)         | ETR PA2, BKIN PB4, C1N PC18 (SDI data), C2N PB12, C3N PB3 |
| 6–7 (`11x`) | CH1 PC19 (SDI clock), CH2 PC14 (lead 4 alt), CH3 PC15 (lead 5 alt) | ETR PA2, BKIN PB4, C1N PB11, C2N PB12, C3N PB3            |

Note `TIM2` external `BKIN` is unbonded at codes 0–4 and sits on `PB4`
(`rx_b` in the link allocation) at codes 5–7 — no clean external TIM2
brake pin exists on G8R6 alongside both UARTs. `CMP_BK` is TIM1-only.

`TIM3_RM` (`PCFR1` bits [22:21]):

| Code                      | Mapping on G8R6                                     |
| ------------------------- | --------------------------------------------------- |
| 0 (`00`)                  | CH1 PA6, CH2 PA7                                    |
| 1 (`01`)                  | CH1 PB4 (`rx_b`), CH2 PB5 (shared lead 20 with PB1) |
| 2 (`10`)                  | CH1 PC19, CH2 PC18 (takes both SDI debug pads)      |
| 3 (`11`, SDK `FullRemap`) | CH1 PA3 (`rx_a`), CH2 PA4                           |

USART2/3 TX/RX route availability on G8R6 (RM §8.3.2.1):

- **USART2 (`USART2_RM` bits [9:7]):** TX/RX only exist on **PA2/PA3**
  (code `000` default, which also maps CK/PA4, CTS/PA0, RTS/PA1). Codes
  `001`/`010`/`011`/`1xx` map TX to PA20/PA15/PC0/PA15 and RX to
  PA19/PA16/PC1/PA16 — all unbonded on G8R6 (code `001` still maps CTS
  to PA1 and RTS to PA2). `PA2` therefore cannot be freed for analog
  use by remapping USART2 TX.
- **USART3 (`USART3_RM` bits [11:10]):** code `00` maps TX PB3 / RX PB4
  (CK PB5, CTS PB6, RTS PB7); code `01` maps TX PC18 / RX PC19 (the two
  SDI debug pads — UART use steals debug); codes `10` and `11`
  (SDK `FullRemap` = 3) map TX PA18 / RX PB14 and TX PB16 / RX PB17,
  none of which are bonded on G8R6.
