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
