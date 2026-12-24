# AO3400A candidate for CI open-drain sinks

[Alpha & Omega AO3400A Rev 3.1](../AO3400A-Rev3.1.pdf)
([vendor source](https://www.aosmd.com/res/datasheets/AO3400A.pdf)).
The SOT-23 drawing shows gate, source and drain in the same positions
as the [button NFET](../../2N7002/notes/facts.md#pinout-jscj-ds-front-page)
(DS p. 1). No software interface or SDK applies.

The electrical characteristics give 48 mΩ maximum at VGS = 2.5 V,
ID = 3 A and TJ = 25 °C. Typical Ciss is 630 pF and Coss is 75 pF
at VGS = 0 V, VDS = 15 V and 1 MHz (DS p. 2). The on-state test
covers low gate drive. The relatively large gate load warrants a
scan-output and OE-release check before substitution. These typical
capacitances do not bound the 3.3 V switching waveform.

## Gate screen

- VGS absolute maximum is ±12 V (DS p. 1, Absolute Maximum Ratings).
  Threshold spans 0.65–1.45 V at 250 µA with VDS = VGS (DS p. 2).
- Maximum IDSS at VGS = 0 V and VDS = 30 V is 1 µA at 25 °C
  and 5 µA at 55 °C. IGSS is at most 100 nA at VGS = ±12 V and
  VDS = 0 V (DS p. 2, Static Parameters).
- Typical Crss is 50 pF under the Ciss conditions. Gate resistance
  is 1.5–4.5 Ω, typically 3 Ω at zero bias and 1 MHz. Gate charge
  is typically 6 nC and at most 7 nC at 4.5 V gate, 15 V drain
  and 5.7 A (DS p. 2, Dynamic and Switching Parameters).
  The ratio 7 nC / 4.5 V is a sensitivity load, not a maximum
  capacitance at the CI operating point.

[JLCPCB C20917](https://jlcpcb.com/partdetail/AO3400A/C20917)
lists Alpha & Omega AO3400A as Basic, USD 0.078 at 1–49 and
USD 0.0618 at 50–149 on 2026-12-24. Use the exact ordering code.
