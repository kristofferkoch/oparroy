# TMUX1574

[TI SCDS391C](../TMUX1574-SCDS391C.pdf) from [TI](https://www.ti.com/lit/ds/symlink/tmux1574.pdf).
Analog multiplexer, no firmware or SDK.

- VDD 1.5–5.5 V, signal range 0 to min(5.5 V, 2 VDD) when
  powered, 0–3.6 V below 1.5 V supply (SCDS391C §6.3).
- At 8 mA up to 4.5 Ω on resistance (SCDS391C §6.5).
- At 200 Ω, 15 pF, signal at VDD, EN turn-off takes up to 95 ns.
  With 3.6 V applied and a 1 µs supply fall, VDD turn-off takes
  up to 2.7 µs (SCDS391C §6.7). Check the output timing markers
  before interpreting those times as isolation.
- TSSOP pin 1 SEL, 2/3 S1A/B, 4 D1, 5/6 S2A/B, 7 D2, 8 ground,
  9–14 channels 3 and 4, 15 EN, 16 VDD. Bypass with 0.1–10 µF
  (SCDS391C §5). EN high disconnects. Low EN and SEL connect the A
  throws. Ground unused signal pins. Both logic pins have internal
  6 MΩ pull-downs, so floating EN **enables** (SCDS391C §8.4–8.5).
- Logic high ≥1.2 V, low ≤0.45 V. Powered off-path leakage ±100 nA
  at opposite 20% and 80% supply endpoints. With VDD and drain at
  zero, source 0–3.6 V, IPOFF ±2 µA (SCDS391C §6.5).
- EN turn-on ≤35 µs at 200 Ω, 15 pF with VS = VDD (SCDS391C §6.7).
  Figure 32 uses 90% output for **both** edges with logic edges
  under 5 ns. The §7.6 turn-off prose says falling EN but the
  truth table and figure show rising EN disconnects. The 95 ns
  marker cannot establish high impedance (SCDS391C §7.6, §8.5).
