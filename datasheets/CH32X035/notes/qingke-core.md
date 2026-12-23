# QingKe V4C startup and time base

See [link and entry](startup.md#link-and-entry) for the ABI and
memory map. Keep interrupts masked until the stack, trap path and
handler data are ready. The [SDK startup](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Startup/startup_ch32x035.S)
writes 0x88 to mstatus before installing mtvec. The
[smoke image](../../../firmware/x035/README.md) leaves interrupts masked.

## Interrupt entry

- INTSYSCR (CSR 0x804) resets with hardware stacking (bit 0) and
  nesting (bit 1) off. WCH sets both. The hardware supports two
  nesting levels and two levels of hardware stack (RM §7.1.1 and
  §7.5.3.1). Account for the handler's software frame as well.
  The [SDK SysTick handler](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SYSTICK/SYSTICK_Interrupt/User/main.c)
  uses a vendor interrupt attribute. Inspect the actual prologue,
  saved registers and return instruction before enabling interrupts.
- mtvec (CSR 0x305) resets to zero. Bits 31:2 hold the base.
  Bit 0 selects a shared entry (0) or a four-byte slot per interrupt
  number (1). Bit 1 selects instructions (0) or absolute addresses
  (1). WCH uses both low bits set. With that mode an IRQ numbered
  n fetches its handler address at base + 4n (RM §7.5.3.2).
- RM Table 7-1 and the [SDK device header](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/inc/ch32x035.h)
  agree on NMI 2, HardFault 3, Ecall M/U 5/8, breakpoint 9, SysTick
  12 and software 14. Peripheral slots run from 16 to 54, with 19
  reserved. Keep gaps in the table. The [PFIC](exti-pfic.md) uses
  these same numbers.

## SysTick

The [SDK core header](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Core/core_riscv.h) maps CNT and CMP as
64-bit fields. On RV32 verify the two word accesses. Stop the timer
while changing the pair. For a running free counter, read high, low,
high and retry if high changed. This assumes no reload during the read.

| Address      | Register | Meaning (RM §7.5.5)                                                             |
| ------------ | -------- | ------------------------------------------------------------------------------- |
| 0xE000F000   | CTLR     | STE (0) count, STIE (1) interrupt, STCLK (2) HCLK when set or HCLK/8 when clear |
| +0x04        | SR       | CNTIF (0) write zero to clear                                                   |
| +0x08, +0x0C | CNT      | Low, high counter words                                                         |
| +0x10, +0x14 | CMP      | Low, high compare words                                                         |

CTLR.MODE (4) selects down when set. Writing INIT (5) loads zero
when counting up or CMP when counting down. STRE (3) restarts
an upcounter from zero on compare. SWIE (31) triggers the software
interrupt until software clears it (RM §7.5.5.1).
The SDK interrupt example writes CTLR = 0xF for periodic upcounting.
The [debug delays](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Debug/debug.c) change CMP, select down,
initialize and finally stop SysTick. Give one owner exclusive access.

## Synchronize interrupt masks

Issue `fence.i` immediately after masking global interrupts through a CSR
or masking an interrupt through PFIC (RM §7.5.2, note before §7.5.2.1).
The [SDK core header](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Core/core_riscv.h)
does this in both \_\_disable_irq and NVIC_DisableIRQ. The former
clears bits in CSR 0x800. The synchronization rule also applies to
a global mask via mstatus. Keep the barrier before stack and vector
changes. Request Zifencei explicitly from assemblers that split it
out of the base ISA.

## V4C execution and traps

- [PM](facts.md) Table 1-1 assigns V4C RV32IMAC, the XW extension,
  a three-stage pipeline, four VTF channels and four PMP regions.
  Use two hardware stack levels and two nesting levels on X035.
  The family maximum of three hardware frames in PM §3.4 includes V4F.
  Hardware stacking saves 16 integer caller-saved registers in private
  storage. The software stack still needs room for the handler body.
- PM §§8.1, 8.3 identify CSR 0x800 as gintenr. It mirrors MIE and
  MPIE in mstatus. The [SDK header](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Core/core_riscv.h)
  clears both with 0x88. Clearing only mstatus.MIE masks normal
  interrupts without changing the saved enable. Neither operation
  masks NMI or synchronous exceptions.
- Inspect mcause and mepc together. For an interrupt, mcause bit 31
  is set and mepc identifies the next instruction. A synchronous fault
  records the faulting PC. Returning blindly can repeat the fault.
  A compressed breakpoint occupies two bytes, a full ebreak four
  (PM §2.2). The [SDK fault example](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/PMP/PMP/User/ch32x035_it.c)
  prints both registers. The smoke trap parks without returning.
- PM §3.3 gives smaller priority numbers precedence. The
  [SDK priority helper](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Core/core_riscv.h) writes a byte
  to IPRIOR directly. Apply the [implemented priority bits](exti-pfic.md)
  before comparing priorities.

## Protection regions

PM §§4.1–4.3 pack four region controls into pmpcfg0. Each byte
selects read, write and execute in bits 0–2, addressing mode in
bits 4:3 and lock in bit 7. OFF, TOR, NA4 and NAPOT encode 0–3.
The [SDK PMP example](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/PMP/PMP/User/main.c)
sets the address CSRs before pmpcfg0. Its TOR case uses the
preceding address register for the lower boundary when the entry
index is nonzero. Check adjacent entries together.
