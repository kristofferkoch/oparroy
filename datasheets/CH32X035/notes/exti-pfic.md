# X035 external events and interrupt dispatch

## Route an input

1. Enable the [GPIO and AFIO gates](rcc-clocks.md#gate-and-reset-registers)
   and configure the input. For line n from 0 to 23 choose exactly one
   of PA, PB or PC (00, 01, 10) at pin n. Use EXTICR1 (0x40010008)
   for 0–15 and EXTICR2 (0x4001000C) for 16–23. The field starts at
   bit `2 × (n mod 16)` (RM §8.3.2.2–3,
   [GPIO_EXTILineConfig](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_gpio.c)).
   Check [joined pins](quirks.md#package-constraints) before driving.
1. EXTI at 0x40010400 takes a bit per line. Select rising RTENR
   (+0x08), falling FTENR (+0x0C) or both. Clear stale flags by
   writing the intended mask directly to INTFR (+0x14). A
   read-modify-write can acknowledge another line. Enable INTENR
   (+0) for interrupts or EVENR (+0x04) for events (RM §7.5.1,
   [EXTI driver](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_exti.c)).
1. For interrupts, enable the corresponding vector in PFIC and
   dispatch each enabled pending line in the group. Use SWIEVR
   (+0x10) to test dispatch. Exercise the physical input separately
   (RM §7.4.3, [EXTI example](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/EXTI/EXTI0/User/main.c)).

| Lines            | Source                            | IRQ (RM Tables 7-1 and 7-2) |
| ---------------- | --------------------------------- | --------------------------- |
| 0–7, 8–15, 16–23 | GPIO                              | 20, 40, 41 respectively     |
| 24, 25           | PC18, PC19 in two-wire debug mode | 41                          |
| 26, 27           | PVD, AWU                          | 17, 21 respectively         |
| 28, 29           | USB, USB PD wake                  | 46, 50 respectively         |

For WFE, an event channel avoids clearing interrupt pending bits.
Using an EXTI interrupt with PFIC delivery disabled and
PFIC_SCTLR.SEVONPEND (+0xD10 bit 4) set instead requires clearing
both EXTI and PFIC pending bits on wake (RM §7.4.2 and §7.5.2.38).

## PFIC

The [core header](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Core/core_riscv.h) aliases NVIC to PFIC at
0xE000E000. For [IRQ number](qingke-core.md#interrupt-entry) n use
word index `n >> 5` and bit `n & 31` within each group below.
Write a one to the selected bit to issue a set or clear command
(RM Table 7-4 and §7.5.2).

| State   | Read         | Set         | Clear       |
| ------- | ------------ | ----------- | ----------- |
| Enabled | ISR +0x00    | IENR +0x100 | IRER +0x180 |
| Pending | IPR +0x20    | IPSR +0x200 | IPRR +0x280 |
| Active  | IACTR +0x300 | —           | —           |

Priority byte n at +0x400 uses bits 7:5. Smaller values win.
With two-level nesting, bit 7 controls preemption (RM §7.5.2.37).
[Pass the encoded byte](quirks.md#platform-and-recovery)
to the raw setter.

Four VTF slots provide direct interrupt entry. For slot i,
`SetVTFIRQ` writes n to the byte at +0x50+i and the even handler
address with enable in bit 0 to the word at +0x60+4i
(RM §7.5.2.12–16). The [VTF example](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/INT/Interrupt_VTF/User/main.c)
routes SysTick to slot 0. Check for an enabled slot before relying
on a changed vector table entry.
