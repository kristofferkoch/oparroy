# G8R6 reset, clocks and watchdog

Use [DS0](facts.md) for device limits. Compare the WCH SDK sequences
below with the [core](qingke-core.md), [clock tree](rcc-clocks.md)
and [reset flags](reset-watchdogs.md). Check the results on a stock board.

## Reset and debug access

- PC3 is RST on QSOP28 pin 8 (DS0 §2.1 p. 12 and Table 2-3 note 2).
  DS0 Table 3-16 gives 300 ns minimum input pulse width. Check the
  reset option before driving it. The [flash driver](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_flash.c)
  returns `FLASH->OBR >> 2` from `FLASH_GetUserOptionByte`. In that
  shifted result, the [header](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/inc/ch32x035_flash.h)
  labels bits 4:3 as 00, 01, 10 for reset enabled with ignore delays
  of 128 µs, 1 ms, 12 ms respectively, and 11 for reset disabled.
  Record the readback. Keep the stock options intact.
- For the high PDR threshold setting DS0 Table 3-4 lists **typical**
  rising/falling thresholds of 1.80/1.78 V. Reset delay ranges from
  4 to 24 ms on power-up and 6 to 20 µs for other resets. These
  intervals exclude application startup and link training.
- [PC17 high at power-up](quirks.md) selects BOOT. Keep both debug
  pads accessible. SDI defaults on after reset (DS0 §1.4.22).
  The [GPIO driver](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_gpio.c)
  supports disabling it with `GPIO_Remap_SWJ_Disable`. Leave SDI
  enabled while testing recovery. The [V003 single wire](../../CH32V003/notes/sdi-debug.md)
  cannot carry both [X035 debug signals](ports.md).

## Link and entry

The QingKe V4C supports RV32IMAC (DS0 p. 1 and §1.4.1).
The [WCH dual UART project](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/USART/USART_DMA/.cproject)
selects RV32I, integer ILP32, multiply and compressed instructions.
The [SDK interrupt numbers](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/inc/ch32x035.h)
end at TIM3 (54). The reset assembly below uses CSR instructions,
a jump at zero and a separate table of 55 words starting with the
entry address. It leaves slots 1, 4, 6, 7, 10, 11, 13, 15 and 19 zero.

DS0 Fig. 1-2 and §1.4.3 give the following half-open ranges. The
[SDK linker script](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Ld/Link.ld) uses the zero alias for code.
The [device header](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/inc/ch32x035.h) gives the
physical flash and SRAM bases.

| Region       | Start      | End excluded | Use                                       |
| ------------ | ---------- | ------------ | ----------------------------------------- |
| Code flash   | 0x08000000 | 0x0800F800   | 62 KiB                                    |
| System flash | 0x1FFF0000 | 0x1FFF0D00   | Preserve the 3328-byte boot loader region |
| SRAM         | 0x20000000 | 0x20005000   | 20 KiB with PIOC unused                   |

BOOT selects which flash appears at zero. Keep the entire user
image, including the load copy of initialized data, below 0xF800
when linking there. The SDK reserves the last 2048 bytes of SRAM
for the stack, starting at 0x20004800. Verify the actual stack bound
separately. Revisit the budget before assigning 4 KiB of SRAM to PIOC.

The [SDK reset handler](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Startup/startup_ch32x035.S) sets
`gp` and `sp`, copies data and clears BSS in words. It writes 0x1F
to CSR 0xBC0, 3 to CSR 0x804, 0x88 to `mstatus` and the vector base
OR 3 to `mtvec`. It calls `SystemInit`, sets `mepc` to `main` and
executes `mret`. Check the linked entry and vectors independently
before using this sequence in project firmware.

## Clock transition

The X035 and V003 start at nominal 8 MHz. The [V003](../../CH32V003/notes/rcc-clocks.md)
divides 24 MHz by three and uses a PLL for 48 MHz. The X035 divides
48 MHz HSI by six on reset (DS0 Fig. 1-3 and §1.4.11).

1. The [dual USART startup](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/USART/USART_DMA/User/system_ch32x035.c)
   sets CTLR bit 0, restores CFGR0 bits 7:4 to 5 and calls
   [GPIO_IPD_Unused](quirks.md) before increasing the bus clock.
1. Its 48 MHz path sets FLASH ACTLR latency code to 2 before clearing
   CFGR0 bits 7:4 for divide-by-one. The [RCC driver](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_rcc.c)
   derives HCLK from HSI and this divider and reports both peripheral
   clocks equal to HCLK. Derive UART and timer settings after the switch.
1. The [MCO example](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/RCC/MCO/User/main.c) selects SYSCLK on PB9.
   That competes with [buzzer PWM](../../../design/x035_pins.py)
   (DS0 Table 2-1). SYSCLK precedes
   the divider, so observing it alone cannot confirm HCLK. Check an
   independently timed peripheral output too.

## Watchdog restart evidence

The 12-bit IWDG takes HSI/1024 before its own prescaler (DS0 Fig. 1-3
and §1.4.13). This gives 46,875 Hz nominal even at reset HCLK.
The [V003 IWDG](../../CH32V003/notes/power-reset.md) uses LSI. On the
X035, a successful CPU stall test gives no evidence of recovery from
loss of HSI.

- Bit 0 of the shifted option readback selects software (1) or hardware
  (0) start. The [IWDG example](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/IWDG/IWDG/User/main.c),
  [header](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/inc/ch32x035_iwdg.h) and
  [driver](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_iwdg.c)
  give this software sequence. Write 0x5555 to CTLR, 3 to PSCR
  (divide by 32), 4000 to RLDR, then 0xAAAA and 0xCCCC to CTLR
  (reload, enable). The example expects about 2.7 s without a feed.
  Its PA0 input controls feeding. Measure timeout without a debugger
  halt because [debug configuration](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_dbgmcu.c)
  can freeze the counter.
- Record `RCC->RSTSCKR` before clearing flags. The
  [RCC driver](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_rcc.c) and
  [flag definitions](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/inc/ch32x035_rcc.h)
  test bit 29 for IWDG and set bit 24 to clear reset flags.
  First clear stale flags after logging them. Stop feeding, require a
  fresh boot marker and bit 29, and compare with a power-on control.
  Verify SDI access and restoration of a known image separately.

## Before applying power

Check the [supply ramp](power-reset.md#supply-envelope) and capture
[raw OBR](flash-option-bytes.md#read-option-state-before-bring-up)
before shifting away OBERR and RDPRT. With hardware IWDG, PSCR = 0
and RLDR = 0xFFF at reset (RM Table 5-1 and §§5.2.1, 5.3.2–3).
At nominal HSI the full interval is 4096 × 4 × 1024 / 48 MHz,
about 350 ms. The [driver](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_iwdg.c)
reloads through CTLR. The smoke loop does not feed it. Record reset
flags and probe freeze state before diagnosing a periodic restart.

## Reset bias

DS0 Table 3-16 and Figure 3-3 show RPU to VDD and a 100 nF
capacitor on the typical RST circuit. The figure gives no resistance
tolerance. The [option readback](#reset-and-debug-access) checks mode
in the WCH SDK. It cannot establish board capacitance or bias strength.
