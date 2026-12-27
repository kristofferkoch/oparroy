# Timers and capture

TIM1 (0x40012C00, APB2PCENR bit 11) and TIM2 (0x40000000,
APB1PCENR bit 0) each have four capture/compare channels **and**, unlike
TIM3 and unlike V003's TIM2, both carry `RPTCR` (0x30), `BDTR` (0x44),
dead time, three complementary outputs (`C1N`–`C3N`) and brake with
`MOE` (RM Tables 12-3 and 12-4, §§12.4.1–12.4.18). TIM3 (0x40000400,
APB1PCENR bit 1) has two channels and no repetition counter,
complementary outputs, dead time, brake or encoder mode. The
[DMA request table](dma.md) lists no TIM3 route (RM §§3.4.6–3.4.7,
9.2.3, 12.4, 13.2.2, 13.4). SDK cross-check:
[`TIM_TimeBaseInit`](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_tim.c)
writes `RPTCR` only for `TIM1` and `TIM2` and updates `CTLR1` by masking
only `DIR`/`CMS`/`CKD` (so bits 15:12 survive). See
[ch32x035_rcc.h](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/inc/ch32x035_rcc.h)
and the timer driver. Full remap pin lists live in
[gpio-pinout.md](gpio-pinout.md#timer-and-usart-remap-tables-on-g8r6).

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

## TIM1/TIM2 brake and comparator coupling

Bits below are cross-checked against `ch32x035.h` in the pinned SDK
(`TIM_MOE`, `TIM_AOE`, `TIM_BKP`, `TIM_BKE`, `TIM_OSSR`, `TIM_OSSI`,
`TIM_CMP_BK`, `TIM_BG`, `TIM_CMP_BK` note below).

- `TIMx_BDTR` (`0x44`, `x = 1/2`, RM §12.4.18): `MOE` bit 15
  (`0x8000`), `AOE` bit 14 (`0x4000`), `BKP` bit 13 (`0x2000`,
  1 = brake active high), `BKE` bit 12 (`0x1000`), `OSSR` bit 11,
  `OSSI` bit 10, `LOCK[1:0]` bits [9:8] (write-once per reset; level 1
  freezes `DTG`/`BKE`/`BKP`/`AOE`/`OISx`), `DTG[7:0]` bits [7:0].
  An active brake clears `MOE` asynchronously; with `AOE = 1` `MOE`
  re-sets at the next update event (cycle-by-cycle shutoff with
  automatic re-arm), with `AOE = 0` only software re-sets it. `BKE`
  and `BKP` writes need one `HB` clock before they take effect (RM
  note). Idle output levels when `OSSI = 1` come from `OISx` in
  `TIMx_CTLR2` (`OIS1` bit 8, `OIS2` bit 10, `OIS3` bit 12, `OIS4` bit
  14, plus `OISxN` one bit higher, RM §12.4.2). Software brake:
  `TIMx_SWEVGR` (`0x14`, `x = 1/2`) bit 7 `BG` (`TIM_BG = 0x80`) forces
  a brake event (`MOE = 0`, `BIF = 1`) (RM §12.4.6).
- `TIMx_CTLR1` is a 16-bit register with extra upper bits (RM §12.4.1):
  `CAPLVL` bit 15, `CAPOV` bit 14, `OE_MODE` bit 13 (reset 1 — `CTLR1`
  resets to `0x2000`; with the timer clock enabled and `CEN = 0`, a `1`
  leaves the output pin floating and `0` holds its last level) and
  **`CMP_BK` bit 12** (`0x1000`, `TIM_CMP_BK` in `ch32x035.h`).
  `CMP_BK` (supported by **TIM1 only**) overrides the external
  `TIM1_BKIN` pin with a comparator result: with `CMP_BK = 1` and
  `OPA_CTLR2.EN3` (bit 10, `OPA_CTLR2_EN3` = `0x00000400`) = `0`, brake
  comes from CMP1 (`CMPA1`); with `EN3 = 1`, from CMP3 (`CMPA3`);
  with `CMP_BK = 0` it comes from `TIM1_BKIN`. `EN3` also enables CMP3
  itself, so selecting CMP1 via `EN3 = 0` leaves CMP3 disabled.
  RM does not state whether the brake tap is independent of the CMP
  `MODEx` output selector (`MODE = 0` internal `TIM2_CHx` vs `MODE = 1`
  GPIO pin) — bench-confirm brake action with the chosen `MODE` (see
  [opa.md](opa.md#brake-and-reset-routing-from-opacmp) and
  [quirks.md](quirks.md#gpio-and-analog-cross-checks)).
- Keep register contexts straight: `TIM_CMP_BK` (`0x1000` in `CTLR1`)
  and `TIM_BKE` (`0x1000` in `BDTR`) share a hex mask on different
  registers. `ch32x035_tim.[ch]` provides no `CMP_BK` wrapper — write
  `TIM1->CTLR1` bit 12 directly.
- For a TIM2 brake (where `CMP_BK` does not apply and on G8R6 external
  `TIM2_BKIN` cannot be used without taking `PB4`), OPA1 or OPA2 can
  feed TIM1 or TIM2 brake on chip through `OPA_CFGR1` — see
  [opa.md](opa.md#brake-and-reset-routing-from-opacmp). CMP outputs
  otherwise route internally to `TIM2_CH1/2/3` when `MODEx = 0` or to
  their GPIO pin when `MODEx = 1` (RM §17.2.3 Figure, §17.3.4).
