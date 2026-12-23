# X035 power, reset and watchdogs

## Reset sources

Snapshot the full RCC_RSTSCKR word at 0x40021024 on entry. Write
RMVF (24) only after recording it. The [SDK RCC driver](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_rcc.c)
sets RMVF in `RCC_ClearFlag` (RM §3.4.8). Keep the mask intact.

| Bit | Flag source        |
| --- | ------------------ |
| 31  | Low-power reset    |
| 30  | WWDG               |
| 29  | IWDG               |
| 28  | Software           |
| 27  | Power-up/down      |
| 26  | External reset pin |
| 25  | OPA                |

Flags can accumulate. RM §3.2.2 also lists core deadlock, USB PD
and ADC among reset sources. The mask alone cannot uniquely diagnose
each source. The [core header](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Core/core_riscv.h)
requests a software reset by writing KEY3 (0xBEEF) in bits 31:16
and bit 7 of PFIC_CFGR (RM §7.5.2.10). Check the
[PC3 option and supply timing](startup.md#reset-and-debug-access)
before testing external reset.

## Wake timing

Inspect [STOP_RST and STANDY_RST](flash-option-bytes.md#read-option-state-before-bring-up)
before expecting a return from Stop or Standby. IWDG can force
HSI on (RM §3.3.3.3).

The auto-wakeup unit compares its counter against a six-bit window.
AWU_CSR (0x40026400) bit 1 enables it. WR (+0x04) holds the window
and PSC (+0x08) selects the prescaler (RM §4.2–3). The
[standby example](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/PWR/Standby_Mode/User/main.c) routes a falling
edge through EXTI27. Its compare value 25 and divisor 10240 give
about 5.46 s at nominal HSI/1024. Check elapsed time independently.

## Watchdogs

- **IWDG** uses HSI/1024 even when HPRE changes. At 0x40003000
  write CTLR with 0x5555 to allow configuration, 0xAAAA to feed,
  0xCCCC to start. Once started it runs until reset. PSCR (+0x04)
  codes 0–6 divide by powers of two from 4 to 256. Code 7 also
  divides by 256. RLDR (+0x08) holds 12 bits. Before accessing
  PSCR or RLDR check that PVU (0) or RVU (1) respectively in STATR
  (+0x0C) has cleared. The update can take five HSI cycles. Unrelated
  instructions may proceed (RM §5.2–3, [SDK driver](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_iwdg.c)).
  The nominal interval is (RLDR + 1) prescaled ticks.
  Use the [restart test](startup.md#watchdog-restart-evidence)
  to check the first and subsequent intervals.
- **WWDG** needs the APB1 gate. One tick takes
  `4096 × 2^WDGTB` HCLK cycles. WDGTB occupies bits 8:7 of CFGR
  at 0x40002C04. Set CTLR (0x40002C00) bit 7 to start and use
  bits 6:0 for the downcounter T. Refresh inside
  `0x3F < T < W` where W is CFGR bits 6:0. Early refresh can
  reset the chip. CFGR bit 9 enables an interrupt at 0x40, one
  tick before reset at 0x3F. Clear EWIF by writing zero to
  STATR (+0x08) bit 0 (RM §6.2–3, [SDK driver](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_wwdg.c)).
  The [example](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/WWDG/WWDG/User/main.c) starts at 0x7F with
  W = 0x5F and divisor 8. Recalculate after any HCLK change.

Record [debug halt behavior](sdi-debug.md#routing-and-halt-behavior)
with both watchdog tests.
