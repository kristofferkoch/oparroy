# Toshiba TLP2362

[Datasheet rev 10.0](../TLP2362-v10.0.pdf) from
Toshiba, archived from
`https://toshiba.semicon-storage.com/info/TLP2362_datasheet_en_20260402.pdf?did=7706&prodName=TLP2362`.
This inverting SO6 photocoupler has an open-collector output and no
SDK or registers (DS §3). See [limitations](quirks.md).

- DS §§5, 8. Operate at 2.7–5.5 V, −40 to 125 °C. Place 100 nF
  ceramic between pins 6 and 4 within 1 cm of each. Recommend
  7.5–14 mA on, 0–0.8 V off, input current rise and fall below 500 ns.
- DS §§7, 9. Continuous IF absolute maximum 25 mA at 25 °C,
  derate by 0.67 mA/°C from 110 °C. At 25 °C, VF 1.45–1.7 V
  at 10 mA and Ct 60 pF typical at 0 V, 1 MHz. At 13 mA output
  sink and VO < 0.6 V, IFHL ≤5 mA. At IF = 10 mA and 13 mA
  sink VOL ≤0.6 V. ICC ≤4 mA at IF = 0 or 10 mA.
- DS §11. Both propagation delays ≤100 ns, pulse width distortion
  ≤35 ns with 0–7.5 mA input, RL = 350 Ω and 15 pF nominal test
  load. Note 1 specifies 5 MHz, 50% duty, ≤5 ns input current
  edges and less than 15 pF including strays and probe.
