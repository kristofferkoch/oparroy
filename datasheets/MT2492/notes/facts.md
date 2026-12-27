# MT2492 — candidate 16 V-input (17 V abs max) synchronous buck

Part: **XI'AN Aerosemi MT2492**, SOT-23-6. Ultra-cheap candidate local
buck for a **12 V nominal `UNREG` feed only** — unsuitable for an 18 V
`UNREG` bus because VIN abs max is **17 V**. Not yet in
`design/parts_db.py`. Pure analog power IC (no register interface / MCU
SDK); cross-checked against LCSC `C89358` catalog JSON.

Source:

- [MT2492 datasheet PDF](../MT2492-datasheet.pdf) — Aerosemi Technology
  datasheet, no revision code in page footers (footer page numbering
  1–3+), fetched from LCSC `C89358` PDF URL on 2026-12-27
  ([LCSC product](https://www.lcsc.com/product-detail/C89358.html)).

## Pinout (SOT-23-6 — DS p. 2 Pin Description / Pin Configuration)

| Pin | Name | Role                                                                                                                                            |
| --- | ---- | ----------------------------------------------------------------------------------------------------------------------------------------------- |
| 1   | BS   | Bootstrap cap between `BS` (1) and `SW` (6); `BS` voltage range `Vsw − 0.3` to `Vsw + 5 V`                                                      |
| 2   | GND  | Ground                                                                                                                                          |
| 3   | FB   | Feedback input from external R1/R2 divider                                                                                                      |
| 4   | EN   | Enable: logic high on, logic low = micro-power shutdown (~1 µA shutdown current). **Abs-max −0.3 to 6 V** — cannot tie straight to 12 V `UNREG` |
| 5   | VIN  | Supply input; operating 4.5–16 V, **abs max −0.3 to 17 V**                                                                                      |
| 6   | SW   | Switching node (`−0.3 V` to `Vin + 0.5 V`)                                                                                                      |

## Electricals (DS p. 3 Electrical Characteristics, VIN = 12 V unless noted)

- VIN operating 4.5–16 V; UVLO threshold max 4.4 V. Operating input
  4.5–16 V but abs max 17 V leaves almost no transient margin on a 12 V
  bus with cable hot-plug ringing — requires a local TVS/clamp below
  16 V if fed from long cables, and excludes 18 V `UNREG` outright.
- Synchronous rectified topology ("fully integrated, high-efficiency 2A
  synchronous rectified step-down converter", p. 1): high-side FET
  `RDS(on)` typ **90 mΩ**, low-side FET typ **70 mΩ** (p. 3 EC table).
  High-side leakage max 10 µA.
- Oscillation frequency typ **0.6 MHz** (600 kHz); maximum duty cycle typ
  92%; minimum on-time typ 60 ns; thermal shutdown typ 160 °C.
- Feedback reference `VFB` = **0.6 V** (0.588 / 0.6 / 0.612 V at 25 °C):
  `VOUT = 0.6 × (1 + R1/R2)`. For 3.3 V, `R1/R2 = 4.5` (e.g. 45 kΩ / 10 kΩ
  or 45.3 kΩ / 10 kΩ E96).
- Supply current in operation (`VEN = 2.0 V`, `VFB = 1.1 V`, i.e. above
  regulation so switching is off): **0.4 mA typ / 0.6 mA max** in PDF
  table — **discrepancy with LCSC parametric `Quiescent Current`
  300 µA**. Shutdown current `VEN = 0` typ 1 µA. LCSC features include
  `Light load efficient mode` and datasheet p. 1 mentions PFM Mode
  switching for wide-load efficiency — measure actual light-load input
  current on the bench rather than trusting 300 µA.
- Application circuit on p. 1 / EC conditions uses `L = 10 µH` at
  `VIN = 12 V, VOUT = 5 V` (p. 3 conditions); LCSC price/stock snapshot
  (2026-12-27, LCSC store ladder): JLCPCB **Extended** (`smtLabel = EXPAND` — cheap IC is not Basic), LCSC stock 199,930, prices 5+
  $0.0453, 50+ $0.0373, 150+ $0.0337, 500+ $0.0311 (min buy 5).
