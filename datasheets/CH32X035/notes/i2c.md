# I2C1

RCC_APB1PCENR bit 21 gates I2C1. The 16-bit registers start at
0x40005400. CTLR1, CTLR2, OADDR1, OADDR2, DATAR, STAR1, STAR2 and
CKCFGR use four-byte spacing (RM §3.4.7, Table 15-1,
[SDK register map](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/inc/ch32x035.h)).

1. Program CTLR2.FREQ and CKCFGR before enabling CTLR1.PE
   (RM §§15.3, 15.9.2, 15.9.8). The [SDK driver](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_i2c.c)
   sets FREQ to PCLK1 in MHz, clears PE and computes CCR from PCLK1
   divided by the requested SCL rate and then by 2 in standard mode
   (minimum CCR 4), 3 in fast 2:1 mode or 25 in fast 16:9 mode
   (minimum CCR 1). It sets PE after writing CKCFGR.
1. Request START, observe SB in STAR1, then write the address byte
   to DATAR. Pass the address already shifted left one bit to
   I2C_Send7bitAddress. It only sets or clears bit 0 for read or write.
   Reading STAR1 then STAR2 clears ADDR, so I2C_CheckEvent consumes
   this event (RM §15.3, Figs. 15-3 and 15-4).
1. On transmit wait for TXE and BTF before requesting STOP. On receive
   arrange a NACK for the final byte. CTLR2.DMAEN (bit 11) permits
   DMA and LAST (bit 12) enables final RX NACK on DMA completion
   (RM §§15.3, 15.9.2). I2C_DMACmd and I2C_DMALastTransferCmd control
   these separately. [DMA1 channels 6 and 7](dma.md) also serve USART2.
1. Bound waits and check BERR, AF, ARLO and OVR. An unread byte can
   stretch SCL while BTF remains set. Read STAR1 then DATAR to clear
   receive BTF (RM §§15.3, 15.5–15.6).
