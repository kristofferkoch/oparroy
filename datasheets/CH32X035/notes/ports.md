# Two independent ports

Sources are [DS0](facts.md) and WCH's [USART DMA example](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/USART/USART_DMA/User/main.c).

| Function    | G8R6 pin (DS0 §2.1, p. 12) | DMA1 channel (SDK DMA_INIT) |
| ----------- | -------------------------- | --------------------------- |
| USART2 TX   | 11 PA2                     | 7                           |
| USART2 RX   | 12 PA3                     | 6                           |
| USART3 TX   | 18 PB3                     | 2                           |
| USART3 RX   | 19 PB4                     | 3                           |
| Debug clock | 1 PC19                     | —                           |
| Debug data  | 28 PC18                    | —                           |

The SDK configures both USARTs for 115200 8N1, push-pull alternate TX,
floating RX and separate TX/RX DMA requests. On removable cables test
idle-high bias via the [GPIO driver](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_gpio.c)
input pull-up mode. At 3.3 V the standard I/O limits are VIL ≤ 0.7 V,
VIH ≥ 1.8 V and weak pull-up current 12–65 µA. DS0 gives Schmitt hysteresis
at 5 V only (DS0 §3.3.8 Table 3-13). Scope both receivers at 3.3 V.

The [example clock setup](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/USART/USART_DMA/User/system_ch32x035.c)
selects 48 MHz HSI. Calibrated accuracy is −1.7 to +1.6% over 0–70 °C
and −2.6 to +2.2% over −40–85 °C (DS0 Table 3-9). The SDK example
does not establish a cable or independent oscillator margin.

## Optional C8T6 evaluation board

Choose C8T6 over F8U6 for this loopback. The F8U6 QFN20 exposes PB3
(pin 12) but lacks PB4 ([DS0](facts.md) §2.2, p. 16). The SDK USART
DMA example configures PB4 as USART3 RX.

The [WCH schematic](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/PUB/CH32X035SCH.pdf) (sheet 4) and
[C8T-R0 PCB](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/PUB/SCHPCB/CH32X035C8T-R0/CH32X035C-R0.kicad_pcb)
agree on these 2.54 mm header pads. Check the revision and labels first.

- Connect WCH-LinkE data to P2.6 (PC18), clock to P2.8 (PC19) and
  ground to P2.4. Use one target supply.
- For the SDK USART DMA example above, jumper P1.22 (PA2) to P2.18
  (PB4) and P2.19 (PB3) to P1.26 (PA3). Use short wires.
- This checks programming and both UARTs on one clock. It cannot
  establish G8R6 package wiring, clock acquisition between nodes or
  cable behaviour. Exercise those on the eight-tile board.

## Power and disconnected neighbours

[DS0](facts.md) Table 3-1 limits VIN to −0.3 through VDD + 0.3 V.
The listed output sink and source maxima give no permission to inject
current through an input clamp. With VDD held at zero, a live neighbour
must still meet the 0.3 V upper limit. The SDK's push-pull idle-high
TX and pull-ups on a live RX both need review across a power cut. A
series resistor alone limits current and cannot guarantee that voltage.
Do not drive an unpowered prototype directly. Qualify isolation or a
guaranteed power sequence first, including SDI and startup.

All GPIOs support pull-up. Only PA0–15 and PC16–17 support pull-down
(DS0 §1.4.19). PB4 therefore needs another idle-low strategy for PWM.
The generic GPIO API's mode list does not establish support on a pad.

DS0 §3.3.4 Table 3-6 gives 3.0/4.2 mA typical at 48 MHz HSI with
peripheral clocks off/on (3.3 V, room temperature, flash execution,
inputs pulled up). The [sleep example](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/PWR/Sleep_Mode/User/main.c)
sets input pull-ups. Measure active TX, payload and indicators separately.
These typical numbers cannot bound rail droop.

## Smaller package

The F7P6 offers 18 GPIO and three serial ports. It exposes USART2 on
PA2/3 (8/9), lacks PB3/4 and spends PC18/19 (19/20) on debug. A
possible second port uses USART4 on PC16/17 (17/18), internally paired
with PC11/10. Check the [remap and boot caveats](quirks.md) and DMA
requests before relying on that combination (DS0 selection table,
§2.1–2.3). The SDK dual DMA example needs the G8R6 pin set.

## Training one end per cable

PA3 exposes TIM2 CH4 by default and PB4 can select TIM3 CH1 via
remap 1 (DS0 §2.1 G8R6, §2.2 Table 2-1 and §2.3 Table 2-3).
TIMx has 16-bit counts and a 20.8 ns tick at 48 MHz (DS0 Table 3-18).
The [timer driver](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_tim.c)
provides input capture and TIM_GetCapture4. Test PA3 in a dedicated
training window, then switch to USART2 receive. Concurrent input
routing on one pad remains unverified.

The [USART driver](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_usart.c)
uses PCLK1 for USART2/3 and writes each BRR separately. Its fractional
generator (DS0 §1.4.14) rounds USARTDIV to sixteenths. With a 48 MHz
peripheral clock, 1 Mbaud gives BRR 48 and 800 kbaud gives 60. The
SDK truncates an intermediate to hundredths before rounding. Verify
the actual register against a nearest-integer tick calculation when
calibrating. No automatic acquisition is assumed.

## G8R6 package and payload

[DS0](facts.md) §2.1 p. 12 gives this QSOP28 order. A slash separates
names for the same pin. Keep the unused GPIO of each pair as an input
(see [package constraints](quirks.md)).

| Pins  | GPIO or supply in order                                           |
| ----- | ----------------------------------------------------------------- |
| 1–7   | PC19, PC16/PC11, PC17/PC10 (BOOT), PA12/PC14, PA13/PC15, VDD, GND |
| 8–14  | PC3 (RST), PA0, PA1, PA2, PA3, PA6, PB0                           |
| 15–21 | PA4, PA5, PA7, PB3, PB4, PB1/PB5, PB6                             |
| 22–28 | PB7, PB8, PB9, PB10, PB11, PB12, PC18                             |

DS0 §1.2 Fig. 1-2 and the [SDK register map](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/inc/ch32x035.h)
agree on GPIOA/B/C bases 0x40010800, 0x40010C00 and 0x40011000.
Default functions (DS0 §2.1 p. 12) match the SDK examples:

- [ADC DMA](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/ADC/ADC_DMA/User/main.c)
  selects PA1, ADC input 1. The [driver](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_adc.c)
  writes rank 1 into RSQR3 and channel 1 sampling time into SAMPTR2.
- [PWM output](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/TIM/PWM_Output/User/main.c)
  sets PB9 to alternate output, initializes TIM1 CH1 and enables PWM outputs.
- [Debug printf](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Debug/debug.c)
  uses PB10 for USART1 TX.
