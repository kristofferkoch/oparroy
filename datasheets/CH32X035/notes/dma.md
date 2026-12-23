# DMA1

WCH CH32X035 RM v2.0 §9.2.3 fixes the request wiring. Enable one
request source per channel. ORed requests do not carry source identity.
A lower channel number wins ties within one of four PL levels (RM §9.2.1).

| Channel | Requests                                 |
| ------- | ---------------------------------------- |
| 1       | ADC, USART4 TX, TIM2 CH3                 |
| 2       | USART3 TX, SPI RX, TIM1 CH1, TIM2 update |
| 3       | USART3 RX, SPI TX, TIM1 CH2              |
| 4       | USART1 TX, TIM1 CH4/trigger/COM          |
| 5       | USART1 RX, TIM1 update, TIM2 CH1         |
| 6       | USART2 RX, I2C TX, TIM1 CH3              |
| 7       | USART2 TX, I2C RX, TIM2 CH2/CH4          |
| 8       | USART4 RX, TIM2 trigger/COM              |

The [SDK USART example](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/USART/USART_DMA/User/main.c)
uses 7/6 and 2/3 for TX/RX. Reserve all four for simultaneous duplex.
Disable TIM2 CH4 DMA before handing channel 7 to USART2 TX after
[training](ports.md#training-one-end-per-cable). SPI and I2C need
polled or interrupt service while both links own their channels.

## Program one channel

The [SDK register map](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/inc/ch32x035.h)
matches RM Table 9-2. DMA1 starts at 0x40020000. Channel n starts at
offset `8 + 20 × (n − 1)` bytes. CFGR, CNTR, PADDR and MADDR occupy
four 32-bit words at offsets 0, 4, 8 and 12 from that channel base.

1. Disable the peripheral request and clear CFGR.EN (bit 0). Program
   addresses, count, direction and increments only while disabled.
   CNTR counts transfers (1–65535). CIRC (bit 5) reloads count and
   both pointers. Equal cursor values cannot distinguish no traffic
   from a complete lap (RM §§9.2.1–9.2.2).
1. For a byte stream set PADDR to DATAR, MADDR to the buffer, MINC
   (bit 7), fixed peripheral address, PSIZE and MSIZE both 00, and
   DIR (bit 4) clear for RX or set for TX. PL occupies bits 13:12.
   The [SDK driver](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_dma.c)
   sets CFGR, CNTR, PADDR and MADDR in DMA_Init. DMA_Cmd separately
   sets EN (RM §§9.3.3–9.3.6).
1. Read INTFR at +0. Channel n owns bits starting at `4 × (n − 1)`.
   In ascending order they report global, complete, half and error.
   An error clears EN. Check it before accepting completion. Write
   ones directly to INTFCR at +4 to clear flags. The global bit
   clears the whole channel group (RM §§9.3.1–9.3.3).
