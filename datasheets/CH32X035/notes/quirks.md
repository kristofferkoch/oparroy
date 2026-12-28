# CH32X035 quirks

## Platform and recovery

- RM §20.3.1 calls FLASH_ACTLR.LATENCY = 10b three waits above
  24 MHz. [SetSysClockTo48_HSI](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/USART/USART_DMA/User/system_ch32x035.c)
  calls it two waits but writes the same encoding. Use the encoding
  and measure fetch cost independently.
- RM §20.4.3 specifies a 1 KiB standard sector but its flowchart
  says eight pages. Eight 256-byte pages span 2 KiB. The
  [flash driver](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_flash.c)
  distinguishes 1 KiB and 256-byte erases. Verify a sacrificial
  region before relying on the standard erase footprint.
- [FLASH_ROM_WRITE](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_flash.c)
  polls BSY without a timeout and returns the initially successful
  status after a valid argument check. RM §20.4.5 requires checking
  the result. Compare actual flash contents.
- RM Table 20-4 describes only RST_MODE 00 and 11. The
  [SDK header](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/inc/ch32x035_flash.h)
  also names 01 and 10 as reset delay choices. Confirm PC3 behavior
  before depending on either intermediate value.
- [DBGMCU_Config](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_dbgmcu.c)
  enables by writing the supplied mask directly to CSR 0x7C0
  but disables by read-modify-write. Two consecutive enables can
  silently clear the first halt setting (RM §23.2.1).
- RM §3.2.1 gives 0x00000004 for the PC after power reset.
  The [linker script](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Ld/Link.ld) puts the
  [startup jump](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Startup/startup_ch32x035.S) at zero.
  The smoke image jumps from zero to +4. Its success cannot
  distinguish the two entry addresses.
- The same startup writes 0x1F to CSR 0xBC0 for pipelining and
  prediction. [PM](facts.md) §8.3 names corecfgr but gives no
  bit breakdown for that value. Keep it out of minimal startup.
- RM §3.4.2 requires prefetch for divisors greater than one.
  RM §20.3.1 describes only latency in FLASH_ACTLR and the
  [SDK clock setup](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/USART/USART_DMA/User/system_ch32x035.c)
  sets no explicit prefetch bit. Leave reserved bits alone.
- [RCC_AHBPeriphResetCmd](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_rcc.c)
  writes AHBPCENR, a clock gate. AHBRSTR at +0x28 controls
  reset (RM §3.4.9).
- The [PWR header](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/inc/ch32x035_pwr.h)
  gives PWR_FLAG_FLASH as 0x20, which
  [PWR_GetFlagStatus](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_pwr.c)
  tests directly. RM §2.4.2 places Flash_ack at bit 9.
- The [AWU driver](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_awu.c)
  names LSI in its prescaler comments. Use HSI/1024 as the input
  for wake timing (RM §4.1 and Fig. 3-2).
- RM §4.2 calls for rising EXTI27. The [standby example](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/PWR/Standby_Mode/User/main.c)
  uses falling. Measure wake from each mode with one edge at a time.
- RM Table 20-4 lists software enable and LSI for IWDGSW = 0.
  The [flash header](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/inc/ch32x035_flash.h)
  names zero hardware enable. RM §5.2.1 uses HSI/1024.
  Check actual start behavior without rewriting options.
- The [SysTick example](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SYSTICK/SYSTICK_Interrupt/User/main.c)
  passes 15 to [NVIC_SetPriority](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Core/core_riscv.h).
  The raw byte write leaves bits 7:5 zero, selecting the highest
  programmable priority (RM §7.5.2.37).
- [EXTI_DeInit](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_exti.c)
  clears INTFR with 0x000FFFFF. Pending lines 20–29 survive this
  mask (RM §7.5.1.6). Clear the actual lines in use.

## Package constraints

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
  does not establish a per-node identifier. Use the [factory UID](flash-option-bytes.md#factory-identity)
  for inventory.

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
  update flags. RM §5.3.4 allows execution to continue. Wait for the
  relevant flag to clear before accessing PSCR or RLDR again.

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
  shadowed and direct updates across comparators. (`CTLR2_tmp` starts
  at 0 rather than the reset value `0x80000000`; that is benign only
  because bit 31 `CMP_LOCK` ignores 0 writes.)
- The SDK header `OPA_CTLR2_CMP_LOCK` macro in `ch32x035.h` is defined
  as `0x00002000` (bit 13), the same value as `OPA_CTLR2_PSEL3`, while
  RM §17.3.4 and the `0x80000000` reset value place `CMP_LOCK` at bit
  31\. `OPA_CMP_Lock` in `ch32x035_opa.c` avoids the macro and writes
  `(1<<31)` via `CTLR2_tmp`, so the SDK's own lock works; user code
  that ORs `OPA_CTLR2_CMP_LOCK` into `CTLR2` would instead set `PSEL3`
  and switch CMP3's positive input from PA13 to PA14. The header also
  defines no `OPA_CTLR2_HYEN1/2/3` macros — `OPA_CMP_Init` shifts `HYEN`
  by 4, 9 and 14 directly.
- `TIM_CMP_BK` (`0x1000`, `TIM1->CTLR1` bit 12) appears in `ch32x035.h`,
  but `ch32x035_tim.c` and `ch32x035_tim.h` contain no reference or
  helper for it. RM §12.4.1 uses `OPA_CTLR2.EN3` (CMP3 enable bit 10) as
  the CMP1-vs-CMP3 brake source selector and does not state whether
  the brake tap is affected by CMP `MODEx` routing — scope-confirm
  brake action with your chosen `MODE` before relying on it. Do not
  confuse `0x1000` in `CTLR1` (`CMP_BK`) with `0x1000` in `BDTR`
  (`TIM_BKE`).
- RM §17.3.3 prohibits PSEL = 11. The [SDK polling example](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/OPA/OPA_Poll/User/main.c)
  selects CHP_OFF (3) with three-way positive-input polling.
  The manual does not state that polling overrides this prohibition.
- The [PWR driver](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_pwr.c)
  clears SCTLR bit 2 after Stop. Its Standby helper returns from
  WFI without clearing either SLEEPDEEP or PDDS. Restore the desired
  mode before the next sleep (RM §§2.3.2–2.3.5).

## Shared peripherals

- RM §§21.2.15–21.2.16 reserve bit 1 of both CC control registers.
  The [SDK header](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/inc/ch32x035_usbpd.h)
  defines it as `CC_PD`. The [sink example](shared-pads.md#cc-as-a-cable-interface)
  sets it in `PD_SINK_Init`. Verify sink termination on hardware before
  relying on it. The same header labels codes 3 and 6 as 0.45 and 0.95 V
  where the RM gives 0.43 and 0.96 V. It programs TX 79 and RX 119
  at 48 MHz, one less than the RM §21.2.3 clock counts.
- RM §11.2 asks for L = 1 for a single touch conversion. RM §10.3.9
  encodes one conversion as **zero**. The [touch example](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/TOUCHKEY/TKey/User/main.c)
  requests one channel and [ADC_Init](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_adc.c)
  subtracts one before writing RSQR1. Check the conversion count.
- DS0 Table 2-1 note 9 calls for an external PC16 pull-up. The
  [I2C example](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/I2C/I2C_7bit_Mode/User/main.c) uses PA10/11.
  Its pin setup cannot validate the [G8R6 remap](i2c.md#g8r6-board-constraints).
- [ch32fun #977](https://github.com/cnlohr/ch32fun/issues/977) reports
  CDC failing with automatic voltage detection on one 3.3 V board.
  Compare AFIO_CTLR against the [CDC example](shared-pads.md#usb-and-type-c)
  before blaming the cable. The report does not establish a silicon bug.
- [Arduino #148](https://github.com/openwch/arduino_core_ch32/issues/148#issuecomment-2829854568)
  acknowledges a timing helper problem. Compare raw counter deltas
  across rollover before using a library clock for link timing.
- [Arduino #142](https://github.com/openwch/arduino_core_ch32/issues/142)
  reports a negative receive count. The [driver change](https://github.com/openwch/arduino_core_ch32/pull/284)
  uses interrupt buffering. Inspect USART status and receive progress
  directly when reproducing dropped bytes on the DMA path.

## SDK examples and board ports

- [WCH #8](https://github.com/openwch/ch32x035/issues/8#issuecomment-1855076621)
  discusses PC18/19 on G8U6. Disabling SDI does not make an
  alternate output follow the GPIO latch. The [GPIO header](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/inc/ch32x035_gpio.h)
  distinguishes Out_PP from AF_PP. Leave both debug pins alone on G8R6.
- [WCH #27](https://github.com/openwch/ch32x035/issues/27) flags
  I2C_Send7bitAddress. The [EEPROM example](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/I2C/I2C_EEPROM/User/main.c)
  passes 0xA0 for a write. The [driver](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_i2c.c)
  edits bit 0 without shifting. Check the byte on the wire against
  the [address convention](i2c.md) when updating SDK versions.
- [WCH #16](https://github.com/openwch/ch32x035/issues/16) reports
  V203 files in an X035 C++ example tree. Check the actual device
  header and linker ranges against the [memory map](facts.md#memory-map)
  before reusing project files. This is a historical report.
- The [PMP example](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/PMP/PMP/User/main.c) shifts one control byte
  into pmp_mode and writes the entire pmpcfg0 CSR. It does not
  preserve the other unlocked entries. Review the full register
  image when composing regions (PM §4.2).
- The [SDI writer](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Debug/debug.c)
  has no timeout while the first mailbox word is nonzero. Switching
  the probe away can stall the next print indefinitely. Use
  [RAM observations](sdi-debug.md#sdk-print-mailbox) independent
  of a console reader when diagnosing watchdog resets.
- The [RVSWD field notes](https://perigoso.github.io/rins/rvswd/index.html)
  distinguish short and long packets. A decoder mismatch alone does
  not establish a bad joint or clock skew. Save raw edges alongside
  the [turnaround trace](sdi-debug.md#probe-trace-and-turnaround).
