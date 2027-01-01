# TI SN74HCS14PWR

[TI SCLS799F](https://www.ti.com/lit/ds/symlink/sn74hcs14.pdf).
Fixed logic with no SDK.

- §4 and package addendum. Six Schmitt inverters in PW TSSOP-14.
  Input → output pairs are 1 → 2, 3 → 4, 5 → 6, 9 → 8,
  11 → 10 and 13 → 12. Ground 7, supply 14. DR uses SOIC-14.
- §§5.3, 5.5. Supply 2–6 V. At 2 V, rising thresholds span
  1.13–1.37 V and falling thresholds span 0.55–0.71 V.
  At 4.5 V, the spans are 2.31–2.66 and 1.21–1.50 V.
- §§5.6 and 6. Maximum propagation delay is 40 ns at 2 V,
  17 ns at 4.5 V and 16 ns at 6 V under the vendor test conditions.
  No guaranteed 3.3 V thresholds or minimum propagation delay.
  Check the loaded clear tree separately.
- SCLS799F §5.1. Absolute continuous limits are ±35 mA per output
  within the rails and ±70 mA through VCC or GND. Input and output
  clamp limits are ±20 mA under the table conditions. No repetitive
  pulse allowance follows from the continuous rating.
