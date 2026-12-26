# TPS259470LRPWR

[TI SLVSFC9C](https://www.ti.com/lit/ds/symlink/tps25947.pdf).
Analogue device with no SDK. [JLCPCB C3662793](https://jlcpcb.com/partdetail/TPS259470LRPWR/C3662793)
lists RPW as Extended, Economic and Standard SMT. Check stock at order.

- §4 and Table 5-1. L selects latch-off. Wire 1 EN/UVLO, 2 OVLO,
  3 AUXOFF (unused), 4 active-low open-drain FLT, 5 IN, 6 OUT,
  7 dVdt, 8 GND, 9 ILM and 10 ITIMER (open for shortest delay).
- §§6.3–6.5. IN 2.7–23 V, FLT recommended up to 5 V.
  Use at least 350 kΩ in the input pull-ups per the reverse polarity
  notes. Budget 610 µA IQ and 45 mΩ on resistance at the table conditions.
  Both rising thresholds span 1.183–1.223 V, falling 1.076–1.116 V,
  leakage ±0.1 µA. EN below 0.45 V requests shutdown. FLT leakage ±1 µA.
- §6.5, §7.3.5.3. 6.65 kΩ selects 425/500/575 mA. Excess current
  after blanking enters current limiting. A short can cause a fast
  interruption followed by limiting. Thermal shutdown is typically
  154 °C with 10 °C hysteresis. FLT pull-down is typically 12.3 Ω.
  §7.3.5.1 Eq. 4 gives slew in V/ms as 2000 divided by
  capacitance in pF. Above 10 nF TI recommends 100 Ω in series.
- §7.3.9. FLT reports persistent limiting, thermal shutdown, reverse
  blocking and ILM faults. UVLO and OVLO leave it released. Clear
  latched shutdown with EN low or power removal. Allow cooling.
- RPW0010A drawing 4225183/A. Check the two interior power strips,
  pin 1 and corner pads against the land and stencil examples. TI
  uses 0.100 mm foil, 93% paste on corners and 82% on 5 and 6.
