# G8R6 two-wire debug and recovery

Use the [debug pads](ports.md) and a common ground. PC19 is the
clock and PC18 carries data. Verify the board header against the
package before attaching a probe. Keep both pins available from
reset through the first firmware test (DS0 §1.4.22). A
[V003 PD1 session](../../CH32V003/notes/sdi-debug.md) exercises
a different wire protocol. The CI single-pole SWIO mux cannot
independently route both wires.

## Routing and halt behavior

- AFIO_PCFR1 at 0x40010004 resets SW_CFG (26:24) to 000.
  Values 0xx enable RVSWD and 100 releases the pins as GPIO
  (RM §8.3.2.1). The [GPIO header](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/inc/ch32x035_gpio.h)
  names the latter `GPIO_Remap_SWJ_Disable`. The
  [remap driver](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_gpio.c) handles
  this field separately. Keep PIOC and conflicting remaps off.
- PC18 and PC19 can also wake through EXTI24 and EXTI25 with
  debug enabled (RM §7.4.4 Table 7-2). Record probe state when
  testing sleep.
- DBGMCU_CR is CSR 0x7C0 (RM §23.2.1). Bits 8 and 9 stop IWDG
  and WWDG during a debug halt. Bits 12, 13 and 14 stop TIM1,
  TIM2 and TIM3. All five reset clear. Read the actual mask
  before interpreting a halted timer or watchdog.
  [DBGMCU_Config](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_dbgmcu.c)
  overwrites the mask on enable.

## Evidence for a recovery test

1. Verify power and BOOT selection. Record the [option state](flash-option-bytes.md#read-option-state-before-bring-up)
   and the [factory identity](flash-option-bytes.md#factory-identity).
   PC3 may be GPIO. Do not assume an external reset pulse resets the MCU.
1. Check the probe and tool version against WCH's
   [programmer resources](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/WCH-Link/README.md). Verify the target
   part and compare the written user bytes with the binary. Preserve
   the system loader and all option bytes.
1. Use the [smoke image](../../../firmware/x035/README.md) to distinguish
   a successful download from execution. Record the reset cause before
   clearing flags. Check for a fresh status write after each reset.
1. A recovery trial needs an independently observed failed boot and a
   restored, verified image on the same UID. A software request to
   enter BOOT cannot recover code that never reaches that request.
   The [flash driver](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_flash.c)
   changes STATR.BOOT_MODE (bit 14) via `SystemReset_StartMode`.
   RM §20.3.4 describes this selection for software reset. PC17 is
   the separate [power-up strap](quirks.md).

The SDK and RM do not validate a particular host tool, board jumper
setting, probe timing or recovery from a broken image on this board.

## Probe selection

[PM](facts.md) §7.2 assigns the WCH two-wire protocol v1.1 to
V4C. V4A uses v1.0. Check the probe's support for the exact target.
The [SDK tool list](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/WCH-Link/README.md)
lists WCH-Link and WCH-LinkE resources but gives no board-specific
turnaround guarantee. Keep PC18 and PC19 assigned to the probe.

## Probe trace and turnaround

The [community RVSWD trace guide](https://perigoso.github.io/rins/rvswd/index.html)
describes a long-packet variant. Use it as a decoder hypothesis.
It reports clock and data high between transactions, data falling
and rising while clock is high for start and stop, and MSB-first
data sampled on rising clocks. Check both edges and parity on a
known-good probe capture before relying on this interpretation.
PM §7.2 identifies the interface version but gives no packet timing.
Neither the SDK nor a V003 single-wire capture verifies the X035
turnaround interval.

Capture clock, data and each driver enable together. Check data
release before ownership changes. A high data trace alone cannot
distinguish a pull-up, an active driver or two drivers at the same
level. Keep the probe on one powered target through each transaction.

## Debug module

These are debug-module register numbers (PM §7.1 Table 7-1), distinct
from CPU addresses. The SDK exposes a target-side print mailbox.
It does not implement the probe controller.

| Number     | Register              | Probe observation                                    |
| ---------- | --------------------- | ---------------------------------------------------- |
| 0x04, 0x05 | data0, data1          | Two 32-bit scratch words                             |
| 0x10       | dmcontrol             | Module active, reset, halt and resume requests       |
| 0x11       | dmstatus              | Reset history, resume acknowledgement and hart state |
| 0x12       | hartinfo              | Hart resources                                       |
| 0x16       | abstractcs            | Command busy, error and resource counts              |
| 0x17, 0x18 | command, abstractauto | Command and automatic trigger configuration          |
| 0x20–0x27  | progbuf0–7            | Eight program words                                  |
| 0x40       | haltsum0              | Halt summary                                         |

- dmcontrol bit 0 keeps the module active. Bit 1 requests reset of
  the rest of the system. A halt request (31) and a resume request
  (30) need independent status checks. dmstatus bits 9:8 report
  all/any halted and 17:16 all/any resume acknowledgement. Record
  reset evidence before acknowledging it with dmcontrol bit 28
  (PM Tables 7-4 and 7-5).
- Poll abstractcs.busy (12) with a deadline. Record the error in
  bits 10:8 before clearing with ones. Code 1 indicates conflicting
  accesses during a command, 2 unsupported command, 3 exception,
  4 hart state, 5 bus error, 6 parity and 7 other error. Count a
  timeout or any error as an incomplete sample. PM §7.1 and
  Table 7-7 describe register and memory commands, excluding quick
  access. Check the actual response before accepting a probe dump.

## SDK print mailbox

The [SDK debug writer](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Debug/debug.c)
uses CPU addresses 0xE0000380 and 0xE0000384. SDI_Printf_Enable
clears the first word and initializes delays. The writer waits for
that word to clear before each chunk. For seven bytes, it writes
bytes 3–6 to the second word first, then publishes length 7 in the
low byte of the first word with bytes 0–2 above it. The
[demo](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SDI_Printf/SDI_Printf/User/main.c)
selects this path at compile time. Keep it out of the smoke image
and timed UART trials.
