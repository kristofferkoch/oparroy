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
