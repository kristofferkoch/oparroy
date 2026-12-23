# USART2 and USART3

Use the [G8R6 pad assignments](ports.md) and reserve the four
[DMA channels](dma.md). The [SDK example](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/USART/USART_DMA/User/main.c)
configures both ports as 115200 8N1, selects alternate push-pull TX
and floating RX, arms all four channels, enables both USARTs and then
enables the DMA requests. Its two ports share a clock.

## Gates and format

- RCC at 0x40021000 gates DMA1 in AHBPCENR (+0x14 bit 0), GPIOA/B
  in APB2PCENR (+0x18 bits 2/3) and USART2/3 in APB1PCENR (+0x1C
  bits 17/18). APB1PRSTR (+0x10 bits 17/18) resets them independently
  (RM §§3.4.4–3.4.7, [SDK masks](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/inc/ch32x035_rcc.h)).
- USART2 base 0x40004400, USART3 base 0x40004800. STATR, DATAR, BRR,
  CTLR1, CTLR2 and CTLR3 occupy successive four-byte offsets starting
  at zero (RM Tables 14-3 and 14-4). The [SDK map](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/inc/ch32x035.h)
  uses 16-bit fields with padding. Byte DMA targets DATAR at +4.
- For asynchronous 8N1 from reset, clear CTLR1.M and PCE, keep
  CTLR2.STOP = 00, set CTLR1.RE and TE (bits 2 and 3), then UE
  (bit 13). CTLR3.DMAR and DMAT (bits 6 and 7) select requests on
  RXNE and TXE (RM §§14.8, 14.10.4–14.10.6). The
  [SDK driver](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_usart.c)
  separates USART_Init, USART_Cmd and USART_DMACmd.
- BRR encodes the 12-bit mantissa above four fractional bits. The
  packed value is HCLK ticks per bit. RM §14.3 gives at least 3%
  total receive tolerance including clocks, quantization and line
  distortion (RM §14.10.3). The [SDK clock driver](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_rcc.c)
  reports PCLK1 = PCLK2 = HCLK. Use the
  [training calculation](ports.md#training-one-end-per-cable).

## Completion and faults

RM §14.10.1 and the SDK USART_ClearFlag comments distinguish these cases.

- TXE (bit 7) marks space in DATAR. DMA completion only delivers the
  last byte to DATAR. Wait for TC (bit 6) before releasing the line.
  TC resets high. Clear it by writing zero before starting a transfer,
  or by reading STATR then writing DATAR.
- RXNE (bit 5) clears on DATAR read. IDLE (bit 4) clears on STATR
  then DATAR read and needs a new RXNE before reasserting. An IDLE
  event alone cannot validate a train.
- Reject the receive window on ORE, NE, FE or PE (bits 3 through 0).
  ORE preserves the buffered byte and loses the unread shift-register
  data. Capture status before clearing it. Use the status-then-data
  sequence with DMA quiescent so software cannot steal a byte. PE
  requires RXNE before clearing. See the [SDK caveats](quirks.md#serial-interfaces-and-timers).

## Reset-clock crossed loopback

Keep the [reset clock](startup.md#clock-transition) for a short
stock-board test. RCC_CFGR0 (+4) bits 7:4 = 0101 divide HSI by six
(RM §3.4.2, [SDK RCC_SYSCLK_Div6](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/inc/ch32x035_rcc.h)).
BRR = 80 at nominal 8 MHz gives 100 kbit/s (RM §14.3). Both ports
share the same HCLK error. This cannot test clock mismatch.

Gate AFIO (APB2PCENR bit 0) to check that PCFR1 bits 11:7 still
select the [default routes](gpio-pinout.md). Pulse both USART reset
bits high then low as in [RCC_APB1PeriphResetCmd](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_rcc.c)
(RM §§3.4.4, 3.4.6, 8.3.2.1). The example's TX mode produces CFGLR
nibble 9, RX nibble 4. [GPIO_Init](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_gpio.c)
uses the low four mode bits and ORs in speed 1 for outputs
(RM §8.3.1.1, [SDK encodings](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/inc/ch32x035_gpio.h)).
Wire PA2 to PB4 and PB3 to PA3 for the two separate paths.
