# X035 ADC

Use [DS0](facts.md) and RM chapter 10. The [SDK driver](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_adc.c)
and [header](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/inc/ch32x035_adc.h)
provide the register cross-checks below.

## Sources and limits

- ADC1 at 0x40012400, 12 bits. Channels 0–7 select PA0–7,
  8/9 PB0/1 and 10–13 PC0–3. The G8R6 omits PC0–2 and reserves
  PC3 for reset. Channel 15 measures VREFINT, 1.16–1.24 V over
  −40 to 85 °C. Use 11 cycles for VREFINT. Check the
  [lot exclusions](quirks.md#gpio-and-analog-cross-checks) first
  (DS0 Tables 2-3, 3-5 and RM §§10.2.2, 10.3.12).
- DS0 Table 3-23 rates operation at 3.0–5.3 V with reduced
  performance possible over 2.5–5.5 V. Input range 0 to VDD.
  ADCCLK 3–8 MHz at VDD ≥ 3.2 V, 3–6 MHz below that. At 48 MHz
  HCLK, divide by 8 (CTLR3 field value 0x37) gives 6 MHz nominal.
  Include clock tolerance before using either ceiling.
- Conversion takes 13 clocks plus 4–11 sample clocks. At 6 MHz
  and 11 clocks allow 4 µs for conversion alone. At 8 MHz,
  DS0 Table 3-24 gives maximum external source resistance in kΩ
  of 1.85, 2.46, 3.07, 3.69, 4.30, 4.91, 5.53 and 6.14 in sample
  code order. Include the pot's Thévenin resistance and series
  resistor. The internal switch reaches 1.5 kΩ. The hold capacitor
  is 21 pF typical. DS0 Table 3-25 uses 5 V and 3 MHz for error
  data. Verify accuracy with the actual 3.3 V network.

## Configuration and readout

Offsets from ADC1. Follow RM §§10.2.2–10.2.4 and 10.3.1–10.3.15.

1. Enable GPIOA and ADC1 on APB2. Set PA1 analog. Set CTLR3
   (+0x50) bits 8:0 to an encoded divisor. Check the
   [divide-by-six discrepancy](quirks.md#gpio-and-analog-cross-checks).
   Set channel sample time in SAMPTR2 (+0x10) for channels 0–9 or
   SAMPTR1 (+0x0C) for higher channels. Each slot uses three bits.
   Channel 1 uses bits 5:3. Code 7 selects 11 clocks.
1. For one pot sample set RSQR1 (+0x2C) bits 23:20 to zero
   (length minus one). Put 1 in RSQR3 (+0x34) bits 4:0.
   Up to 16 ranks use five-bit slots across RSQR3, RSQR2 (+0x30)
   and RSQR1 in groups of 6, 6 and 4. Set SCAN in CTLR1 (+4)
   for multiple channels. Changing sequence registers during
   conversion aborts the sequence and starts another.
1. Leave CTLR2 (+8) CONT bit 1 and ALIGN bit 11 clear for
   single right-aligned conversion. Set ADON bit 0 and allow
   stabilization before starting. With EXTSEL bits 19:17 = 111,
   the SDK software start sets EXTTRIG bit 20 and SWSTART bit 22.
   Poll STATR bit 1 with a timeout. Read RDATAR (+0x4C) to clear
   EOC. Keep injections disabled in this simple polling path.
1. For a stream, CTLR2 bit 8 enables regular DMA. The
   [DMA example](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/ADC/ADC_DMA/User/main.c)
   uses continuous PA1 samples, 11 sample clocks, DMA1 channel 1,
   fixed halfword source and incrementing halfword destination in
   normal mode. It starts conversion after arming DMA. The pot
   does not need to reserve a DMA channel for a single read.

Injected groups use ISQR (+0x38) with length minus one in bits 21:20.
Right-justify ranks against JSQ4, so one injection uses bits 19:15.
IOFR1–4 at +0x14…20 supply offsets. IDATAR1–4 at +0x3C…48 hold
signed differences. JEOC is STATR bit 2. No injected DMA.

| Trigger field, codes 0 through 7 | Timer events, external line, software                          |
| -------------------------------- | -------------------------------------------------------------- |
| EXTSEL                           | TIM1 TRGO, CC1, CC2, TIM2 TRGO, CC1, TIM3 CC1, EXTI11, SWSTART |
| JEXTSEL bits 14:12               | TIM1 CC3, CC4, TIM2 CC3, CC4, CC2, TIM3 CC2, EXTI15, JSWSTART  |

JEXTTRIG is CTLR2 bit 15 and JSWSTART bit 21 (RM Tables 10-1,
10-2). CTLR1 selects analog watchdog groups and channel scope.
WDHTR/WDLTR at +0x24/+0x28 reset to 4095/0. WDTR1–3 at
+0x54…5C add three threshold pairs. CTLR3 bit 9 enables scanning,
bits 15:12 enable individual resets and bits 19:16 report results
(clear by writing zero). Keep resets disabled when characterizing
a new input (RM §§10.2.5, 10.3.15–10.3.18 and
[watchdog example](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/ADC/AnalogWatchdog/User/main.c)).
