# SN74HCS165DR observe option

[TI SCLS828A](https://www.ti.com/lit/ds/symlink/sn74hcs165.pdf),
Device Information and Table 5-1. The D package is 3.90 × 9.90 mm
SOIC-16. Pin 1 loads low, 2 clocks rising, 3–6 E–H, 7 inverted QH,
8 GND, 9 QH, 10 SER, 11–14 A–D, 15 clock inhibit, 16 VCC.
[LCSC C2864745](https://item.szlcsc.com/3069422.html) lists DR.
Confirm stock before substitution. No SDK applies.

Sections 6.3 and 8.3.2–3 specify 2–6 V operation and Schmitt inputs.
Keep input within GND to VCC. Slow edges increase current and positive
clamps can conduct into VCC during power loss.

Sections 6.6–7, −40 to 125 °C, at 2 and 4.5 V respectively, in ns.
SER setup 14/6 and hold 0/0. Parallel setup 17/6 and hold 6/5 about
load release. Load high before clock 21/7. Clock to QH maximum 45/18
and load to QH maximum 65/24 at 50 pF. No minimum propagation delay or
3.3 V row. Keep the serial RC and check the routed load separately.

Sections 6.5–6.6 list 5 pF maximum input capacitance, 2 µA maximum
quiescent ICC at 6 V with rail inputs and unloaded outputs. At 2/4.5 V,
rising thresholds span 0.7–1.5 / 1.7–3.15 V and falling thresholds
0.3–1.0 / 0.9–2.2 V. Allow minimum clock phases of 11/7 ns and
minimum load-low pulses of 7/7 ns. The falling threshold can lie
below the 30% point used in the original timing screen.
Section 6.5 gives VOH ≥ VCC − 0.1 V and VOL ≤ 0.1 V for 20 µA
magnitude over 2–6 V with valid input levels. The D package uses the
[TI narrow SOIC drawing](https://www.ti.com/lit/ml/mpds432a/mpds432a.pdf)
with 1.27 mm pitch.
Section 6.1 lists ±20 mA absolute input clamp current below −0.5 V
or above VCC + 0.5 V and ±70 mA continuous VCC or ground current.
These are stress limits. Use the recommended input range for operation.
