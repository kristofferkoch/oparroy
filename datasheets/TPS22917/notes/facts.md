# TPS22917DBVR

TI [SLVSDW8B](../TPS22917-SLVSDW8B.pdf)
([vendor copy](https://www.ti.com/lit/ds/symlink/tps22917.pdf)).
[JLCPCB C2681320](https://jlcpcb.com/partdetail/TexasInstruments-TPS22917DBVR/C2681320).
The part has hardware controls only. No SDK applies. See
[quirks](quirks.md) before sizing CT.

## Connections

- DBV SOT-23-6 uses 1 VIN, 2 GND, 3 ON, 4 CT, 5 QOD, 6 VOUT
  (SLVSDW8B §6 Table 6-1). Connect the timing capacitor between CT
  and **VIN**. Its voltage rating must reach 7 V (SLVSDW8B §7.3).
- Use the active-high TPS22917. The L variant inverts the enable.
  VIN 1–5.5 V, ON low ≤0.35 V, high ≥1 V. Do not float ON. Its
  smart pull-down disconnects at a valid high (SLVSDW8B §5, §6,
  §7.3, §9.3.1). Use an external pull for disabled scan outputs.
- Place a local 1 µF input bypass and short, wide VIN, VOUT and
  ground connections. Slow sources may require extra bulk
  (SLVSDW8B §11–12). At 3.6 V, 200 mA and 25 °C the on-resistance
  is 90 mΩ typical, 110 mΩ maximum. The −40 to 125 °C maximum there
  is 160 mΩ. These rows do not characterize the exact 3.3 V rail
  (SLVSDW8B §7.5).

## Timing and isolation

- At 3.6 V with CT ≥100 pF, the typical turn-on and rise coefficients
  are 3.8 and 1.6 µs/pF. The fastest slew coefficient is
  1900 (mV/µs)·pF. Test conditions are 25 °C, 1 µF and 10 Ω.
  At 5 V use 4, 1.8 and 2300 respectively (SLVSDW8B §7.6).
  Capacitive current equals capacitance times slew. Add the live
  load separately. This switch provides no forward current clamp
  ([TI product features](https://www.ti.com/product/TPS22917)).
- Short QOD to VOUT for the internal discharge path. An external
  resistor adds in series. Floating QOD removes discharge. TI lists
  150 Ω typical disabled over −40 to 105 °C. At 10 µF with open load
  and QOD shorted, the typical fall time is 3.8 ms. Falling VIN
  weakens discharge (SLVSDW8B §7.5, §7.6, §9.3.3).
- With the pass device enabled, reverse flow can precede blocking.
  TI lists −0.5 and −1 A activation entries, 10 µs activation for
  VOUT > VIN + 200 mV and 25 mV release. Reverse leakage in the
  blocked state has a −1 µA limit at 0 V ≤ VIN + VRCB ≤ VOUT ≤ 5.5 V
  and −40 to 105 °C. The switch resumes with slew control after
  release (SLVSDW8B §7.5, §9.4). Do not infer isolation of powered
  signals or of a small reverse current before blocking.
