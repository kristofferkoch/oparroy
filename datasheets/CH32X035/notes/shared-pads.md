# X035 peripherals sharing node resources

## USB and Type-C

- USBFS handles host and device traffic, with 64-byte maximum packets
  (RM §18.1). PC16 is D− and PC17 D+ (DS0 Table 2-1). Keep PC10/11
  floating on the G8R6 and account for the BOOT strap before connecting
  a host. Respect the [USB supply limits](power-reset.md#supply-envelope).
- The [CDC example](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/USB/USBFS/DEVICE/SimulateCDC/User/ch32x035_usbfs_device.c)
  configures PC16 floating and PC17 pulled high. At nominal 3.3 V
  it sets USB_PHY_V33 and selects the 1.5 kΩ D+ pull. At 5 V it
  clears USB_PHY_V33 and selects 10 kΩ. It initializes endpoints and
  address zero before enabling the port and interrupt (RM §8.3.2.4
  and §18.2). Validate the supply mode before testing enumeration.
- USBPD uses CC1 on PC14 and CC2 on PC15, sharing package leads with
  PA12 and PA13 (DS0 Table 2-1 notes 5–6). The
  [sink example](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/USBPD/USBPD_SNK/User/PD_Process.c)
  clocks GPIOC, AFIO and USBPD, floats the pads, sets USBPD_IN_HVT
  and USBPD_PHY_V33, enables PD DMA and clears status before the PHY
  reset (RM §8.3.2.4 and ch. 21). Keep both aliases out of payload
  drive during negotiation.

### CC as a cable interface

The G8R6 exposes two CC analog front ends on leads 4 and 5
([package map](ports.md#g8r6-package-and-payload), DS0 Table 2-1).
There is one PD packet engine. CC_SEL selects CC1 or CC2 and PD_TX_EN
selects receive or transmit (RM §§21.2.2, 21.2.5). It handles BMC,
4b5b, CRC, DMA and edge shaping (RM §21.1). At 48 MHz and 300 kbit/s
the formulas give TX 80 and RX 120 clocks (RM §21.2.3). Check the
[SDK count encoding and pull-down discrepancy](quirks.md#shared-peripherals)
before writing registers. The [sink example](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/USBPD/USBPD_SNK/User/PD_Process.c)
checks both comparator results separately with a 2 µs delay after
each threshold change, selects a port and switches between TX and RX.
That delay gives no guaranteed comparator bandwidth.

Each port has its own comparator readback, low-voltage drive enable
and pull-up selector (RM §§21.2.15–21.2.16). Comparator codes 2–7
select 0.22, 0.43, 0.55, 0.66, 0.96 and 1.23 V. USBPD_IN_HVT
selects a separate GPIO input threshold of about 2.2 V. PC16/17 also
have battery-charging reference sources and comparator readback
(RM §8.3.2.4).

DS0 Table 3-17 gives 300–600 ns edges in PD operation and a low-voltage
swing of 1.04–1.20 V peak-to-peak at 50 pF. Below VDD − 1 V,
pull-up codes 3, 2 and 1 source 64–96, 144–216 and 264–396 µA
respectively. The table attributes 28 V tolerance and a switchable
5.1 kΩ pull-down to the external CH211. Keep those capabilities
out of the bare MCU model.

### CC comparator routing on G8R6

No documented path carries either USBPD comparator decision to timer
capture or USART RX. Distinguish three signals on the same package lead
(DS0 Tables 2-1 and 2-3, RM Table 8-11 and §§8.3.2.1, 8.3.2.4,
17.3.4, 21.2.14–21.2.16).

| Lead | USBPD status bit     | Digital timer input       | Separate analog path   |
| ---- | -------------------- | ------------------------- | ---------------------- |
| 4    | PC14, PORT_CC1 bit 0 | TIM2 CH2 via PC14 or PA12 | PA12 → CMP2 → TIM2 CH2 |
| 5    | PC15, PORT_CC2 bit 0 | TIM2 CH3 via PC15 or PA13 | PA13 → CMP3 → TIM2 CH3 |

- **USBPD.** Enabling USBPD connects the pads to its transceiver.
  The SDK polls `PA_CC_AI` in each port register. Neither the PD
  [wake event](exti-pfic.md) on EXTI29 nor a PD packet DMA request
  supplies a timer input. The GPIO high-threshold switch is separate
  from the six CC comparator levels. Do not assume simultaneous use of
  the PD transceiver and a digital alternate function.
- **Digital capture.** With PD disabled, [TIM2 remap](gpio-pinout.md#timer-and-usart-remap-tables-on-g8r6)
  5 selects PA12/13 and 6 selects PC14/15. TIM1 remap 4 also exposes
  PC14 as CH3 and PC15 as ETR. These select pad signals. Leave the
  unused alias floating. Direct and indirect capture select timer
  inputs. Going through TRC still needs a trigger from ITR, TI1 edge
  detection, filtered TI1/TI2 or ETR (RM §§12.2.2.2, 12.3.2, 12.4.3,
  13.2.3.2, 13.3.2, 13.4.2). Compare `TIM_SelectInputTrigger` and
  `TIM_ICInit` in the [timer driver](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_tim.c).
- **Analog capture.** The [OPA block](opa.md#comparators) has the
  explicit internal path. Select PSEL = 0, NSEL = 1 and MODE = 0 for
  CMP2 and CMP3 to share PC3 as an external reference. This costs
  reset. CMP3 alone can instead use PA2, occupied by USART2 TX.
  Neither comparator inherits the CC threshold ladder. WCH's example
  exercises CMP1 only. An edge timestamp still needs decoding.
- **USART.** Across all four USARTs, no RX or TX mapping selects
  PC14/15 or PA12/13. PA13 appears as USART1 CTS and USART4 RTS.
  Single-wire mode loops RX to the selected TX pad (RM §§8.3.2.1,
  14.5). The [remap constants](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/inc/ch32x035_gpio.h)
  select pin groups and [USART_HalfDuplexCmd](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_usart.c)
  toggles HDSEL. Neither provides a comparator input selector.

See the [protected CI wiring and bench checks](../../../docs/x035-delay.md#receiver-capture-on-the-protected-board).

## Programmable I/O

PIOC borrows 4 KiB of SRAM for its program (RM §22.1).
The [UART linker script](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/PIOC/PIOC_UART/Ld/Link.ld)
limits normal RAM to 16 KiB. Its [initializer](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/PIOC/PIOC_UART/User/main.c)
disables debug, sets PC19 to alternate push-pull and PC18 to input
pull-up, copies code to PIOC SRAM, resets PIOC, enables both signals
and starts its clock. This collides with both the smoke image's stack
region and the two-wire probe. Keep PIOC disabled on the fixture.

## Touch keys

TKEY shares the ADC. Use a single regular rank, power the ADC, enable
TKENABLE, configure the charge interval and start by writing the
discharge interval (RM §§11.1–11.3). The [SDK example](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/TOUCHKEY/TKey/User/main.c)
uses PA2, writes 0x80 via IDATAR1 and 8 via RDATAR, then waits for
EOC and reads RDATAR. Bound the wait. PA2 already drives USART2 TX
on this node. Check the [rank encoding](quirks.md#shared-peripherals)
before borrowing an ADC channel.

### G8R6 touch candidates

TKEY multiplexes the external ADC inputs ([DS0](facts.md) §1.4.12,
selection table and RM §11.1). The G8R6 exposes 11. Cross-check the
[ADC channels](adc.md#sources-and-limits) against the
[package leads](ports.md#g8r6-package-and-payload) and
[node allocation](../../../design/x035_pins.py). PA1–7 serve the pot,
link, LEDs and buttons. Keep PC3 for reset. This leaves three candidates
(DS0 Tables 2-1 and 2-3).

- Try PA0 (pin 9, channel 0) and PB0 (pin 14, channel 8) first.
- PB1 (pin 20, channel 9) shares its lead with PB5. Keep PB5 floating
  with pulls off and measure the baseline and touch response separately.

Scan one electrode at a time. Disable TKEY and restore the PA1 ADC
configuration for pot reads. Check settling after each mode change.
The SDK example above exercises a different pad and does not verify
sensitivity on these three leads.
