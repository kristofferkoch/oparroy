# Toshiba TLP2361

[Datasheet rev 7.0.A](../TLP2361-v7.0.A.pdf) from
Toshiba, archived from
`https://toshiba.semicon-storage.com/info/TLP2361_datasheet_en_20260309.pdf?did=14229&prodName=TLP2361`.
This inverting SO6 photocoupler has a totem-pole output and no SDK
or registers (DS §3). See [limitations](quirks.md).

- DS §§5, 8. Operate at 2.7–5.5 V, −40 to 125 °C. Place 100 nF
  ceramic between pins 6 and 4 within 1 cm of each. Recommend
  2–6 mA on, 0–0.8 V off, input current rise and fall below 500 ns.
- DS §§7, 9. Continuous IF absolute maximum 10 mA at 25 °C,
  derate by 0.13 mA/°C from 110 °C. At 25 °C, VF 1.35–1.65 V at
  2 mA and Ct 20 pF typical at 0 V, 1 MHz. At 3.2 mA output sink
  and VO < 0.4 V, IFHL ≤1.3 mA up to 105 °C, ≤1.6 mA up to 125 °C.
- DS §9. At 20 µA load VOL ≤0.1 V at IF = 2 mA, VOH ≥3.2 V
  at VCC = 3.3 V and VF = 0.8 V. ICC ≤1 mA at IF = 0 or 2 mA.
- DS §11. Both propagation delays ≤80 ns, pulse width distortion
  ≤25 ns with 0–2 mA input, RT = 1.68 kΩ and 15 pF nominal test
  load. Note 1 specifies 5 MHz, 50% duty, ≤5 ns input current
  edges and less than 15 pF including strays and probe.
