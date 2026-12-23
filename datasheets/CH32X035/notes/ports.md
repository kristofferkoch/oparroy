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
