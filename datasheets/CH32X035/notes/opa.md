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

## Electrical limits

DS0 Tables 3-26 and 3-27 characterize **5 V** operation. Both
blocks list 2–5.5 V supplies with at least 2.5 V recommended and
common-mode range 0 to VDD. At midrail OPA offset reaches ±10 mV.
CMP offset reaches ±18 mV. Typical static currents are 210 µA for
an unloaded OPA and 75 µA for a CMP. CMP hysteresis is ±24 mV
typical. Delay is 15 ns typical, 50 ns maximum for a positive
step from 100 mV below to 100 mV above the negative input.
Do not transfer those limits to a slow 3.3 V cable edge.
