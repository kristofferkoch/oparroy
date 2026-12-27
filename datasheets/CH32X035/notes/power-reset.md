# X035 supply and pad limits

Use [DS0](facts.md) and the RM. See [startup](startup.md#reset-and-debug-access)
for external reset, reset delays and the PDR setting.

## Supply envelope

- VDD 2.0–5.5 V without ADC, USB or PD. ADC requires 2.5–5.5 V.
  USB or PD requires 3.0–5.3 V. Respect the intersection when
  combining peripherals. System clock ceiling 48 MHz. Minimum time
  per volt of supply change is 0.1 µs/V rising and 10 µs/V falling
  (DS0 Tables 3-2, 3-3). Figure 3-1 shows 4.7 µF and 100 nF across
  VDD and ground. See [the package](ports.md#g8r6-package-and-payload)
  for the single G8R6 VDD and return.
- Absolute ratings, DS0 Table 3-1. VDD −0.3 to 6 V. All supplies
  together 150 mA, all grounds together 200 mA. Any pin sinks
  at most 40 mA and sources at most 30 mA. Keep loads below the
  applicable per-pin and total limits. The [active-current figures](ports.md#power-and-disconnected-neighbours)
  omit the actual board loads.
- VDD = 0 leaves only −0.3 to +0.3 V permissible on I/O. Apply the
  upper limit VDD + 0.3 V throughout a ramp, in the local ground
  frame. Include both USART directions, two debug wires, any debug
  console, strap and external payload. Count neither an output
  rating nor a powered leakage limit as a permitted clamp current.
  The SDK cannot enforce this while the part lacks power.

## Voltage detection

PWR base 0x40007000. CTLR at +0 resets to 0x400. PLS bits 6:5
select the following typical rising/falling thresholds in volts.
CSR at +4 bit 2 reads one below threshold. EXTI26 can signal
either crossing (RM §§2.2.2, 2.4 and DS0 Table 3-4).

| PLS | Rising | Falling |
| --- | -----: | ------: |
| 00  |   2.12 |    2.10 |
| 01  |   2.32 |    2.30 |
| 10  |   3.02 |    3.00 |
| 11  |   4.02 |    4.00 |

The [PWR driver](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_pwr.c)
updates PLS. The [PVD example](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/PWR/PVD_VoltageJudger/User/main.c)
enables the APB1 power clock, configures EXTI26 and inverts the
status flag to indicate good voltage. This is a reporting path.
The typical 1.78 V PDR falling point is below even the 2 V operating
floor. Reset alone cannot guarantee execution through brownout.

DS0 Table 3-4 (marked normal-temperature test values, note 1) adds:
PVD hysteresis `VPVDhyst` is **20 mV typical** (narrow — debounce or
latch crossings in software rather than relying on threshold hysteresis)
and POR/PDR hysteresis `VPDRhyst` is 20 mV typical. The POR/PDR values are
1.80/1.78 V rising/falling under the table header note "For PDR, select
high threshold gear"; RM §2.2.1 (Figure 2-2) shows the 20 mV hysteresis
and reset lag `tRSTTEMPO` but documents no software PDR-threshold gear
register (delays in [startup.md](startup.md#reset-and-debug-access)).
ADC supply nuance: `power-reset` functional floor is 2.5 V, while DS0
Table 3-23 rates ADC performance at 3.0–5.3 V with reduced performance
possible over 2.5–5.5 V ([adc.md](adc.md)).

## Retention and wake

RM §§2.3.2–2.3.5, DS0 Tables 3-7, 3-8 and 3-10. The entries are
typical measurements. Sleep currents use 48 MHz HSI.

| State   | SLEEPDEEP / CTLR bit 1 PDDS | Current                                  | HSI wake |
| ------- | --------------------------- | ---------------------------------------- | -------- |
| Sleep   | 0 / 0                       | 1.8 or 3 mA, peripheral clocks off or on | 1 µs     |
| Stop    | 1 / 0                       | 75 µA without independent watchdog       | 10 µs    |
| Standby | 1 / 1                       | 51 µA with watchdog and AWU off          | 10 µs    |

Sleep leaves peripheral clocks running. Stop and Standby hold SRAM,
registers and pins, disable the HSI high-frequency domain and permit
the independent watchdog. Enter with WFI or WFE and configure the
wake interrupt or event first. The [Standby example](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/PWR/Standby_Mode/User/main.c)
uses falling EXTI27 and AWU with HSI/1024, prescaler 10240 and
window 25. It clears EXTI27 in the interrupt. Check the
[post-wake configuration](quirks.md#gpio-and-analog-cross-checks).
