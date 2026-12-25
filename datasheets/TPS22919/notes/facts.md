# TPS22919DCKR

TI [SLVSEN5B](../TPS22919-SLVSEN5B.pdf)
([vendor PDF](https://www.ti.com/lit/ds/symlink/tps22919.pdf)).
Hardware only, no SDK. [JLCPCB C2149796](https://jlcpcb.com/partdetail/TexasInstruments-TPS22919DCKR/C2149796)
lists Extended, 16,612 stock and USD 0.1262 at 1–49 on 2026-12-24.

- DCK SC-70-6 has 1 IN, 2 GND, 3 active-high ON (do not float),
  4 NC (leave open), 5 QOD, 6 VOUT. Tie 5 to 6 for internal discharge
  (SLVSEN5B §5). VIN 1.6–5.5 V, VIL ≤0.35 V, VIH ≥1 V (§6.3).
  All four voltage ratings span −0.3 to 6 V absolute (§6.1).
- At 3.6 V and 200 mA RON is typically 90 mΩ at 25 °C, maximum
  225 mΩ through 105 °C. Typical QOD is 24 Ω. The smart ON pull
  is typically 530 kΩ at valid low and disconnects at high. High
  input leakage reaches 100 nA. The short response is typically
  2 µs for a 10 mΩ short. Do not rely on a 50 mA current limit
  (§6.5, §8.3.1–2).
- At 3.6 V, 25 °C, 100 nF and 100 Ω the typical turn-on time is
  1750 µs, rise time 1100 µs and slew 2.7 mV/µs. At 5 V slew is
  typically 3.2 mV/µs (§6.6). Neither slew nor discharge resistance
  has a guaranteed maximum. Falling VIN can weaken QOD (§8.3.3.1).
- Budget 1 µF local input capacitance and place both bypasses close
  to the switch. Slow sources may need more bulk (§10, §11.1).
- SLVSEN5B §6.5 lists shutdown current up to 800 nA with ON low
  and VOUT grounded and enabled quiescent current up to 20 µA
  with ON high and output open across −40 to 125 °C.
