# SN74LVC2G17 dual Schmitt buffer

[TI SCES381O](../SN74LVC2G17-SCES381O.pdf) from the
[vendor](https://www.ti.com/lit/ds/symlink/sn74lvc2g17.pdf).
Fixed-function logic has no register interface or SDK.
See the [pin table discrepancy](quirks.md).

- DBV pins 1 → 6 and 3 → 4 are the two noninverting channels.
  Pin 2 is GND and pin 5 VCC (SCES381O Fig. 4-1).
- Absolute input range −0.5 to 6.5 V. Recommended input range
  0 to 5.5 V, operating VCC 1.65 to 5.5 V and output range
  0 to VCC (SCES381O §§5.1, 5.3).
- At **3 V** VCC, rising threshold 1.3–2 V, falling threshold
  0.8–1.3 V and hysteresis 0.4–1.1 V. No 3.3 V threshold row.
  At 100 µA load, VOH ≥ VCC − 0.1 V and VOL ≤ 0.1 V over the
  operating supply range (SCES381O §5.5).
- II is ±5 µA for VI at ground or 5.5 V with VCC from 0 to 5.5 V.
  Ioff is ±10 µA at VCC = 0 and VI or VO = 5.5 V. These test
  conditions give no Y voltage bound into a floating MCU input
  as the supply ramps. Input capacitance is 4 pF typical at
  3.3 V with VI at VCC or ground (SCES381O §5.5).
- At VCC = 3.3 ± 0.3 V and −40 to 85 °C, A to Y propagation
  delay is 2.2–5.4 ns under the test load and stimulus
  (SCES381O §5.6 and Fig. 6-1).
- At VCC = 3 V, the ±16 mA rows give VOH ≥ 2.4 V and VOL ≤ 0.4 V
  (SCES381O §5.5). Check the actual load line separately. These rows
  do not specify the disabled output as VCC falls.
