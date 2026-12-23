# CH32X035G8R6 node

DS0 is [WCH CH32X035/X033 v2.3](../CH32X035DS0-v2.3.pdf)
([vendor listing](https://www.wch.cn/downloads/CH32X035DS0_PDF.html),
[English mirror](https://ch32-riscv-ug.github.io/CH32X035/datasheet_en/CH32X035DS0.PDF)).

RM is [WCH CH32X035 reference manual v2.0](../CH32X035RM-v2.0.pdf)
([vendor listing](https://www.wch.cn/downloads/CH32X035RM_PDF.html),
[English mirror](https://github.com/ch32-riscv-ug/CH32X035/blob/50ad7e624f66e0a13e167f018412fa389342ed20/datasheet_en/CH32X035RM.PDF)).
PM is [WCH QingKe V4 processor manual v1.00, Chinese](../QingKeV4-processor-manual-v1.00-zh.pdf)
([vendor PDF](https://www.wch.cn/uploads/file/20220411/1649641123177990.pdf)).
Use the V4C row of PM Table 1-1 for this device. The family overview
also covers cores with floating point and deeper interrupt nesting.

The [WCH SDK](https://github.com/openwch/ch32x035/tree/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM)
supplies the driver and startup cross-checks. A driver sequence alone
cannot establish a silicon limit.

The QSOP28 variant has 26 I/O, 62 KB flash, 20 KB SRAM, four USARTs
and three comparators (DS0 selection table, second sheet). The package body
measures 3.9 × 9.9 mm with 0.635 mm pitch (DS0 ch. 4, §4.4).

## Topic guide

- **Before power-up** — [supply limits](power-reset.md),
  [reset and boot checklist](startup.md), [two-wire recovery](sdi-debug.md),
  [flash, options and UID](flash-option-bytes.md).
- **Core** — [QingKe V4C](qingke-core.md), [clocks and gates](rcc-clocks.md),
  [resets and watchdogs](reset-watchdogs.md), [EXTI and PFIC](exti-pfic.md).
- **Node links** — [pin and DMA allocation](ports.md),
  [GPIO and remaps](gpio-pinout.md), [USART](usart.md),
  [DMA](dma.md), [timer capture](timers.md).
- **Payload and shared resources** — [ADC](adc.md),
  [amplifiers and comparators](opa.md), [I2C](i2c.md), [SPI](spi.md),
  [USB, PD, PIOC and touch keys](shared-pads.md).
- **Errata and field reports** — [quirks](quirks.md). Issue reports
  are leads for reproduction. The notes do not establish results
  on the project's hardware.

## Memory map

Little-endian. End addresses below are exclusive (RM Figure 1-2 and
§1.2.1). The [SDK linker script](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Ld/Link.ld)
places the application at zero and reserves 2 KiB of stack.
The [device header](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/inc/ch32x035.h)
uses the physical flash address for FLASH_BASE.

| Region       | Start        | End          | Use                                    |
| ------------ | ------------ | ------------ | -------------------------------------- |
| Boot alias   | `0x00000000` | varies       | Code or system flash, selected at boot |
| Code flash   | `0x08000000` | `0x0800F800` | 62 KiB                                 |
| System flash | `0x1FFF0000` | `0x1FFF0D00` | Preserve the factory loader            |
| Vendor bytes | `0x1FFFF700` | `0x1FFFF800` | Factory configuration                  |
| Option bytes | `0x1FFFF800` | `0x1FFFF900` | Configuration window                   |
| SRAM         | `0x20000000` | `0x20005000` | 20 KiB including stack                 |

Peripheral bases match the SDK header (RM Figure 1-2). Add these hex
offsets to `0x40000000`.

| Block                             | Offsets in order                  |
| --------------------------------- | --------------------------------- |
| TIM2, TIM3, WWDG, IWDG            | 00000, 00400, 02C00, 03000        |
| USART2, USART3, USART4, I2C1, PWR | 04400, 04800, 04C00, 05400, 07000 |
| AFIO, EXTI, GPIOA, GPIOB, GPIOC   | 10000, 10400, 10800, 10C00, 11000 |
| ADC1, TIM1, SPI1, USART1          | 12400, 12C00, 13000, 13800        |
| DMA1, RCC, flash controller       | 20000, 21000, 22000               |
| USBFS, OPA, AWU, PIOC, USBPD      | 23400, 26000, 26400, 26C00, 27000 |

## Operating envelope

Apply every enabled function's limits together (DS0 Table 3-2).
The [SDK voltage classifier](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_pwr.c)
only distinguishes two nominal supplies. It cannot qualify the rail.

| Condition              | Allowed range  |
| ---------------------- | -------------- |
| USB, PD and ADC off    | 2.0–5.5 V      |
| ADC on, USB and PD off | 2.5–5.5 V      |
| USB or PD on           | 3.0–5.3 V      |
| HCLK / system clock    | at most 48 MHz |

Record the lot marking before assigning I2C or ADC channels 3, 7, 11
or 15. See [lot and toolchain reports](quirks.md#lot-and-toolchain-reports).
