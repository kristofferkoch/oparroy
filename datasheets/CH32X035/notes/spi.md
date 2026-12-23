# SPI1

Gate SPI1 at RCC_APB2PCENR bit 12. The peripheral starts at 0x40013000.
CTLR1, CTLR2, STATR and DATAR are 16-bit registers at byte offsets
0, 4, 8 and 12 (RM §3.4.6, Table 16-2). Compare the
[SDK map](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/inc/ch32x035.h)
and [driver](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_spi.c).

- With SPE clear, set CTLR1.DFF for 8 or 16 bits, CPOL for idle level,
  CPHA for first or second sampling edge and BR for HCLK divided by
  2, 4, …, 256 in normal mode. LSBFIRST works only as master. For a
  software-managed master set MSTR, SSM and SSI, then enable SPE
  (RM §§16.2.2, 16.3.1). The [SDK masks](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/inc/ch32x035_spi.h)
  combine MSTR and SSI in SPI_Mode_Master. SPI_NSS_Soft supplies SSM.
- Slave transmit needs CPOL high (modes 2 or 3). Slave receive alone
  can match either polarity (RM §16.2.3). The
  [DMA example](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SPI/SPI_DMA/User/main.c)
  selects 16-bit MSB-first mode 3. Channels 2 RX and 3 TX conflict
  with [USART3](dma.md). CTLR2 bits 0 and 1 enable RX and TX DMA
  respectively (RM §§16.2.6, 16.3.2).
- TXE means space in DATAR. Drain RXNE and check BSY clears before
  ending the transaction. On OVR read DATAR then STATR and restart
  the transfer. On MODF read STATR then write CTLR1. The SDK's
  SPI_I2S_ClearFlag comments agree (RM §§16.2.7, 16.3.3).
