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

## G8R6 board constraints

Check the [lot marking](quirks.md#lot-and-toolchain-reports) first.
DS0 Table 2-1 note 9 calls for an external pull-up on PC16 for I2C.
RM §8.3.2.1 maps I2C1_RM = 010 to PC16 SCL and PC17 SDA, and
100 or 110 to PC17 SCL and PC16 SDA. PC17 is BOOT. Pulling it high
at startup changes the boot source. The other exposed pair PC18/19
belongs to the debugger. The [SDK remap constants](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/inc/ch32x035_gpio.h)
encode 010 and 100. The [seven-bit example](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/I2C/I2C_7bit_Mode/User/main.c)
configures PA10 and PA11 as AF_PP. Neither default pin reaches a
[G8R6 lead](ports.md#g8r6-package-and-payload).
