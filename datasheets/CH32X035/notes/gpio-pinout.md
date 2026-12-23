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
