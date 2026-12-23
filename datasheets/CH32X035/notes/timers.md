# Timers and capture

TIM1 (0x40012C00, APB2PCENR bit 11) and TIM2 (0x40000000,
APB1PCENR bit 0) each have four capture/compare channels. TIM3
(0x40000400, APB1PCENR bit 1) has two, with no repetition counter,
complementary outputs, dead time, brake or encoder mode. The
[DMA request table](dma.md) lists no TIM3 route (RM §§3.4.6–3.4.7,
9.2.3, 12.4, 13.2.2, 13.4). Compare the
[SDK clocks](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/inc/ch32x035_rcc.h)
and [timer driver](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_tim.c).

## TIM2 CH4 for [link training](ports.md#training-one-end-per-cable)

1. From reset use up-counting, ATRLR = 65535 and PSC = 0. The
   16-bit CNT advances at the input clock divided by PSC + 1.
   TIM_TimeBaseInit writes ATRLR, PSC and RPTCR, then generates an
   update via SWEVGR. Clear stale flags before sampling. Leave
   CTLR1.CAPOV clear to capture the actual count across wrap.
   Subtract timestamps modulo 65536 only for intervals shorter
   than one wrap (RM §§12.4.1, 12.4.5–12.4.6, 12.4.10–12.4.13).
1. Disable CCER.CC4E (bit 12) before programming CHCTLR2.
   TI4_Config shifts the direct input selector 01 into bits 9:8.
   Use IC4PSC = 00 for every event and IC4F = 0000 without filtering.
   Select rising edges with CC4P = 0 and enable CC4E. Start with
   CTLR1.CEN (RM §§12.3.2, 12.4.1, 12.4.8–12.4.9). Confirm the
   [input selection](quirks.md#serial-interfaces-and-timers) on silicon.
1. CC4IF (INTFR bit 4) signals a capture. Reading CH4CVR (+0x40)
   acknowledges it. TIM_GetCapture4 reads the low halfword. Reject
   the measurement on CC4OF (bit 12), which means a new edge arrived
   with the previous flag still set. Write zero to clear overcapture.
   DMAINTENR.CC4DE (bit 12) requests channel 7, shared with USART2
   TX (RM §§12.4.4–12.4.5, 12.4.17).
