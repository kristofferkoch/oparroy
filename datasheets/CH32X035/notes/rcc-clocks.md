# X035 clocks and peripheral gates

Use the [startup sequence](startup.md#clock-transition) for the order
of flash and clock writes. The [SDK RCC driver](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_rcc.c)
calculates nominal rates in `RCC_GetClocksFreq`. Measure a timed output
to check the result. See [sources](facts.md) for document revisions.

## Clock tree

- RCC_CTLR at 0x40021000 has HSION (0) and HSIRDY (1) set at
  reset. HSICAL (15:8) reads the factory calibration. HSITRIM
  (7:3) starts at 16 with a step of about 110 kHz. Keep the argument
  to `RCC_AdjustHSICalibrationValue` in 0–31. The driver shifts it
  left by three without masking the input (RM §3.3.2 and §3.4.1).
- SYSCLK comes from 48 MHz HSI. RCC_CFGR0 (+0x04) resets to 0x50.
  For HPRE (7:4) values 0–7 divide by the value plus one. For 8–15
  divide by 2, 4, 8, 16, 32, 64, 128 or 256 respectively. Thus reset
  HCLK is 8 MHz. Both PCLKs track HCLK. MCO (26:24) routes SYSCLK
  (100) or HSI (101) upstream of this divider (RM §3.3.3 and §3.4.2).
- FLASH_ACTLR at 0x40022000 uses LATENCY (1:0) encodings 00 up
  to 12 MHz, 01 above 12 through 24 MHz and 10 above 24 through
  48 MHz (RM §20.3.1). Use the [SDK transition](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/USART/USART_DMA/User/system_ch32x035.c)
  and account for [conflicting wait counts](quirks.md#platform-and-recovery).

## Gate and reset registers

Offsets from RCC_CTLR and bit numbers for the gates named in the
[SDK header](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/inc/ch32x035_rcc.h)
(RM Table 3-1 and §3.4.3–9). Enable the appropriate gates before
access. Remapping a port needs AFIO as well as the GPIO gate.

| Bus  | Enable offset | Reset offset | Gate bits                                                     |
| ---- | ------------- | ------------ | ------------------------------------------------------------- |
| AHB  | 0x14          | 0x28         | DMA1 0, SRAM 2, USBFS 12, USBPD 17                            |
| APB2 | 0x18          | 0x0C         | AFIO 0, GPIOA/B/C 2/3/4, ADC1 9, TIM1 11, SPI1 12, USART1 14  |
| APB1 | 0x1C          | 0x10         | TIM2 0, TIM3 1, WWDG 11, USART2/3/4 17/18/19, I2C1 21, PWR 28 |

AHBRSTR defines only USBFS (12), PIOC (13) and USBPD (17).
Do not copy a general AHB gate mask into the reset register.
Check [the driver mismatch](quirks.md#platform-and-recovery).
For chip reset evidence read [RSTSCKR](reset-watchdogs.md#reset-sources).
