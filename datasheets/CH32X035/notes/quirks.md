# Package constraints

- G8R6 internally joins PB1/PB5, PA12/PC14 and PA13/PC15. Never drive
  both members of a pair. Reserve each physical pin once in the allocator
  ([DS0](facts.md) pin table notes 5–6, pp. 18–19). The
  [SDK GPIO driver](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_gpio.c)
  programs each GPIO bank separately.

## Lot and toolchain reports

- DS0 §1.4.12 and §1.4.16 exclude ADC channels 3, 7, 11 and 15
  and I2C when the fifth digit from the right in the lot number is
  zero. [Arduino #95](https://github.com/openwch/arduino_core_ch32/issues/95)
  reports missing analog inputs on a G8U variant alongside a PC3
  board-definition problem. Separate the board alias from the lot
  restriction. Neither [ADC_Init](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_adc.c)
  nor [I2C_Init](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_i2c.c) checks the marking.
- [Development-Boards #7](https://github.com/wagiminator/Development-Boards/issues/7)
  reports a GCC 14 build ID ahead of the first instruction. The
  [SDK linker script](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Ld/Link.ld) starts with .init at zero.
  [Disable build IDs](../../../firmware/x035/meson.build) and
  [check the binary reset jump](../../../firmware/x035/check_image.py)
  even when the ELF entry looks right (RM Figure 1-2).
- [WCH #21](https://github.com/openwch/ch32x035/issues/21) flags a delay
  dependency in [PWR_VDD_SupplyVoltage](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_pwr.c).
  The helper initializes delays, enables PWR, selects PVD level 3,
  waits 10 µs, samples PVDO and leaves level 0 selected. It does
  not restore the previous threshold (RM §2.2.2). Keep it out of
  brownout monitoring and timing-critical startup.
- [Arduino #49](https://github.com/openwch/arduino_core_ch32/issues/49)
  reports changed blink patterns despite an upload error. Capture
  the tool result, readback and running image identity separately.
  A blinking LED alone cannot prove a complete write.

## Pin selection and SDK behavior

- PC17 high at power-up selects BOOT (DS0 Table 2-1 note 8). Avoid a
  live idle-high RX there. DS0 Table 2-3 remap 5 puts USART4 TX on
  PC17 and RX on PC16. The [SDK driver](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_gpio.c)
  names partial remap 5 but the [header](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/inc/ch32x035_gpio.h)
  lists partial 1–4 and full 7. Full does not select 5.
- G8R6 also joins PC10/PC17 and PC11/PC16. In USB mode leave PC10
  and PC11 floating ([DS0](facts.md) Table 2-1 note 4). PC10 shares
  the BOOT pin even when firmware addresses GPIO bit 10.
- The [GPIO driver](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_gpio.c)
  uses a per-port shadow initialized to 0x44444444 for CFGHR (bits 8–15)
  when the word at 0x1FFFF704 masked by 0xF0 is zero. Otherwise it reads
  CFGHR directly. DS0 gives no reason. Check the part before relying on
  read-modify-write to retain PB9 PWM while configuring PB10 debug TX.
- Despite its name, [GPIO_IPD_Unused](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_gpio.c)
  enables **pull-ups**. Its G8R branch matches the word at 0x1FFFF704
  after clearing mask 0xF1 against 0x035B0600. It selects PA8–11,
  PA14–23, PB2, PB13–23, PC0–2, PC4–9, PC12–13 and PC20. These
  exclude both members of the five joined pairs.
- [DBGMCU_GetCHIPID](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_dbgmcu.c)
  reads 0x1FFFF704 and lists 0x035B06x1 for G8R. This identifies a
  device type. DS0 p. 1 advertises a unique ID but this SDK call
  does not establish a per-node identifier. Verify the UID source
  before using it for inventory.

## Serial interfaces and timers

- The [DMA driver](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_dma.c)
  uses `INTFCR |= mask` in DMA_DeInit despite the write-only fields
  (RM §9.3.2). DMA_ClearFlag uses a direct assignment. Use the latter
  form to avoid relying on a read of the flag-clear register.
- RM §14.10.1 describes the overrun loss but omits ORE's clear sequence.
  The [USART driver](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_usart.c)
  includes ORE with IDLE, NE, FE and PE in the status-then-data read
  sequence. The USART_ClearFlag function itself only writes STATR.
  Verify recovery with an injected overrun.
- RM §16.2.3 suggests matching LSBFIRST in slave mode, but RM §16.3.1
  restricts it to master. The [SPI header](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/inc/ch32x035_spi.h)
  also excludes slave LSB-first. Keep slave transfers MSB-first.
- RM §16.3.1 gives HCLK/(BR+2) with HSRXEN, but RM §16.3.8 restricts
  this write-only mode to BR = 000 and CLK ≥ 36 MHz. The [SPI driver](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_spi.c)
  leaves HSCR untouched. Do not assume other high-speed divisors.
- The [I2C driver](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_i2c.c)
  truncates CCR. For a 48 MHz PCLK1 and 400 kHz request in 16:9
  mode it selects 4, giving a nominal 480 kHz by its own divisor
  formula. Round up when SCL has an upper bound (RM §15.9.8).
- RM §§12.3.2 and 13.3.2 give CC1S = 10 for TI1. The PWM input
  examples immediately below use 01 and RM §12.4.7 maps both 01
  and 10 to TI2 for CC2S. Use the [SDK header](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/inc/ch32x035_tim.h)
  values 01 direct and 10 indirect pending a capture test.

## Flash and watchdog

- [FLASH_UserOptionByteConfig](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_flash.c)
  calls the void helper `FLASH_OptionBytePR`, which erases and
  reprograms the option area. The caller can return `FLASH_COMPLETE`
  without comparing the result to the request. Never treat that return
  value as evidence of the reset or watchdog setting.
- The [watchdog example](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/IWDG/IWDG/User/main.c)
  reloads and enables immediately after programming. The
  [driver](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_iwdg.c) exposes PVU and RVU
  update flags. The example does not poll either. Check the first
  timeout separately from subsequent intervals.

## GPIO and analog cross-checks

- DS0 Table 3-14 quotes 50 mA sink on PA/PB at 3.3 V, while
  Table 3-1 limits each pin to 40 mA. Keep the lower absolute
  ceiling. See [port limits](gpio-pinout.md#port-limits).
- RM §8.3.1.7 labels LCKK read-only but prescribes a write sequence.
  [GPIO_PinLockConfig](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_gpio.c)
  writes bit 24 three times and reads twice. Keep PA3 unlocked
  across the capture-to-UART handoff.
- RM §8.3.2.1 groups USART4 remaps 5 and 7 as 1x1 with TX PC17,
  RX PC16. The [SDK constant](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/inc/ch32x035_gpio.h)
  selects 7. The numeric difference from DS0 Table 2-3's 5 does
  not by itself establish a different route. Keep PC17 for BOOT.
- DS0 Table 2-1 note 3 excludes ADC channels 3, 7, 11 and 15
  when the fifth digit from the end of the lot number is zero.
  Record the lot before using any of them.
- RM §10.3.15 lists CLK_DIV = 000110101 (0x35) for divide by six.
  The [ADC header](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/inc/ch32x035_adc.h)
  defines ADC_CLK_Div6 as 0x25. ADC_CLKConfig copies it into bits
  8:0. Measure conversion cadence before trusting that divisor.
  Both sources give 0x37 for divide by eight.
- DS0 Table 3-23 prints 3.5 clocks for sampling. Table 3-24, RM
  §§10.3.4–10.3.5 and the [sample-time constants](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/inc/ch32x035_adc.h)
  give the programmable range as 4–11 clocks.
- [OPA_CMP_Init and OPA_CMP_Cmd](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_opa.c)
  construct whole CTLR2 writes from a zero-initialized CTLR2_tmp
  shadow. RM §17.3.4 marks the fields readable. Avoid mixing
  shadowed and direct updates across comparators.
- RM §17.3.3 prohibits PSEL = 11. The [SDK polling example](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/OPA/OPA_Poll/User/main.c)
  selects CHP_OFF (3) with three-way positive-input polling.
  The manual does not state that polling overrides this prohibition.
- The [PWR driver](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_pwr.c)
  clears SCTLR bit 2 after Stop. Its Standby helper returns from
  WFI without clearing either SLEEPDEEP or PDDS. Restore the desired
  mode before the next sleep (RM §§2.3.2–2.3.5).
