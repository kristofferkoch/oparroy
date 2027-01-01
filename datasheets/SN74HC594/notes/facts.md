# TI SN74HC594DR

[TI SCLS040G](https://www.ti.com/lit/ds/symlink/sn74hc594.pdf).
Fixed logic with no SDK. See the [pin-table discrepancies](quirks.md).

- §5 and §8.4 Table 1. Pins 1–7 drive QB–QH, 8 GND, 9 serial
  output, 10 active-low shift clear, 11 SRCLK, 12 RCLK,
  13 active-low storage clear, 14 SER, 15 QA and 16 VCC.
  SRCLK shifts on the rising edge. RCLK copies the shift register to
  storage on the rising edge. Storage clear drives QA–QH low and
  leaves the shift register clockable. Pin 10 tied high leaves the
  shift register uncleared through reset.
- §6.5. Input capacitance has a 10 pF maximum. Eleven storage-clear
  inputs can total 110 pF before traces and the guard input.
- §§6.6–6.8. For SN74HC594 over −40 to 85 °C at 2 V and 4.5 V
  respectively, SRCLK to serial output takes at most 185 and 37 ns
  at 50 pF. Minimum clock half-pulse and minimum clear-low times
  are 125 and 25 ns. SER setup and SRCLK-to-RCLK separation are
  110 and 22 ns. SER hold is 5 ns at both voltages. The table calls
  for RCLR high 5 ns before SRCLK rises. No minimum cascade delay
  or 3.3 V timing row. Recheck the same-edge hold budget.
- Package option addendum and [D0016A drawing](https://www.ti.com/lit/ml/mpds432a/mpds432a.pdf).
  Use narrow SOIC-16 D, body 3.8–4.0 × 9.8–10.0 mm, pitch 1.27 mm.
  DW is wider.
- SCLS040G §7. Load includes probe and fixture capacitance. Timing
  tests switch one input and measure one output at a time with 6 ns
  input edges. Clock frequency tests use 50% duty.
- SCLS040G §§6.1, 6.3. Continuous in-rail output limit ±35 mA,
  ±70 mA through VCC or GND, input and output clamp limits ±20 mA.
  Recommended input and output range 0 to VCC. Maximum input rise and fall times are 1000, 500
  and 400 ns at 2, 4.5 and 6 V respectively. No 3.3 V row.
