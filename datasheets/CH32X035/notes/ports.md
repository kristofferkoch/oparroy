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
