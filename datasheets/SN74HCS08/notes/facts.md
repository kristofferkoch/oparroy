# TI SN74HCS08PWR

[TI SCLS778D](https://www.ti.com/lit/ds/symlink/sn74hcs08.pdf).
Fixed logic with no SDK.

- §4 and package addendum. Four Schmitt two-input AND gates in
  PW TSSOP-14. Inputs → output are (1, 2) → 3, (4, 5) → 6,
  (9, 10) → 8 and (12, 13) → 11. Ground 7, supply 14. DR uses SOIC-14.
- §§5.3, 5.5. Supply 2–6 V. At 2 V, rising thresholds span
  1.13–1.37 V and falling thresholds span 0.55–0.71 V.
  At 4.5 V, the spans are 2.31–2.66 and 1.21–1.50 V.
- §§5.6 and 6. Maximum propagation delay from either input is
  36 ns at 2 V, 13 ns at 4.5 V and 12 ns at 6 V under the vendor
  test conditions. No guaranteed 3.3 V thresholds or minimum delay.

## COMMIT drive

[TI SCLS778D](https://www.ti.com/lit/ds/symlink/sn74hcs08.pdf) §5.1
gives absolute continuous limits of ±35 mA per output within the rails
and ±70 mA through VCC or GND. These do not specify repetitive pulse
capacity. Fixed logic has no SDK.
