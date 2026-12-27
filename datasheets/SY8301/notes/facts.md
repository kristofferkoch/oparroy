# SY8301 (SY8301ABC) — candidate 40 V synchronous node buck

Part: **Silergy SY8301ABC**, SOT-23-6. Candidate local 3.3 V regulator
for the Drop-`3V3` `UNREG`-only cable — not yet in `design/parts_db.py`.
Pure analog power IC: no register map and no vendor MCU SDK to
cross-check; cross-check below is against the LCSC parametric catalog
fields (`C2927130` live API snapshot 2026-12-27).

Source:

- [SY8301 datasheet PDF](../SY8301-datasheet-rev0.9A.pdf) — footer
  document ID `AN_SY8301 Rev. 0.9A` (© 2020 Silergy), fetched from LCSC
  `C2927130` datasheet URL on 2026-12-27
  ([LCSC product](https://www.lcsc.com/product-detail/C2927130.html)).
  Note the footer marks the copy "Confidential- Prepared for Customer
  Use Only" on a publicly distributed LCSC datasheet — flag for any
  redistribution review, normal for LCSC-vendored Silergy PDFs.

## Pinout (SOT-23-6, top view — DS p. 2 Pinout / Pin Description)

| Pin | Name | Role                                                                                                                        |
| --- | ---- | --------------------------------------------------------------------------------------------------------------------------- |
| 1   | BS   | High-side bootstrap: 0.1 µF ceramic cap between `BS` (pin 1) and `LX` (pin 6)                                               |
| 2   | GND  | Ground                                                                                                                      |
| 3   | FB   | Feedback input: `VOUT = 0.8 V × (1 + R1/R2)` (R1 top, R2 bottom)                                                            |
| 4   | EN   | Enable: pull high to turn on; **do not leave floating**. `EN` max voltage −0.3 to 40 V (DS §Absolute Maximum Ratings, p. 3) |
| 5   | IN   | Supply input; decouple `IN` to `GND` with ≥1 µF ceramic (application text recommends 4.7 µF low-ESR `CIN`)                  |
| 6   | LX   | Switch node to power inductor                                                                                               |

External parts for fixed 3.3 V with EN always on (EN tied to `IN` or via
VIN-compatible pull-up): **7 placements** — IC, `L` (4.7 µH class),
`CIN`, `COUT` (≥22 µF ceramic per DS p. 8), `CBS` (100 nF), `R1`, `R2`.
Optional `CFF` feedback feedforward cap is marked `(Opt.)` in Figure 1.

## Electricals and application values

- VIN range 4.5–40 V operating; 1 A rated output current; internal
  compensation (only CIN, COUT, L, R1, R2 required — DS p. 8).
- Synchronous: internal top and bottom MOSFETs, `RDS(ON)` typ
  **380 mΩ / 180 mΩ** (features p. 1 and EC table `RDS(ON),TOP/BOT`).
- Switching frequency `fSW` **1.6 / 2.0 / 2.4 MHz** min/typ/max; minimum
  on-time `tON` typ 80 ns; peak current control; min `CIN` 1 µF at pin
  (4.7 µF application recommendation).
- Reference `VREF` **0.8 V ±1%** (0.792 / 0.8 / 0.808 V); `IFB` ±50 nA.
- Quiescent current `IQ` (`IOUT = 0`, `VFB = VREF × 105%`): 12 / **22** /
  28 µA min/typ/max. Feature list calls out light-load efficiency mode
  ("Light load efficient mode" on LCSC/JLCPCB attributes; features
  describe high efficiency under light load).
- Soft-start time `tSS` **1 ms typ** (EC table) — limits inrush and ramps
  output directly without an external bootstrap supply.
- EN thresholds: rising `VENH` typ 1.4 V, falling `VENL` typ 1 V (EC
  table — `VENH`/`VENL` typ only). Thermal shutdown typ 150 °C with
  ~15 °C auto-recovery hysteresis (DS p. 8–9); output UVP typ 50% of
  `VREF` with 60 µs wait.
- Feedback divider guidance (DS p. 8): choose R1 in **10 kΩ–1 MΩ** to
  limit light-load divider bleed; datasheet 3.3 V example uses **R1 =
  100 kΩ, R2 = 32 kΩ** (R2 = 0.8/(3.3−0.8) × R1). LCSC/JLCPCB stock and
  pricing snapshot (2026-12-27, USD LCSC store ladder): JLCPCB **Extended**
  (`smtLabel = EXPAND`; JLCPCB part page also shows `Extended` and
  `Synchronous Rectifier: Yes`), LCSC stock 26,755 at snapshot, prices
  5+ $0.2284, 50+ $0.1761, 150+ $0.1506, 500+ $0.1278 (min buy 5).

Cross-check against LCSC parametric catalog (`C2927130`, 2026-12-27):
`Operating Voltage` 4.5V~40V, `Frequency - Switching` 1.6MHz~2.4MHz,
`Output Current` 1A, `Quiescent Current` 22uA, `Features` `Light load efficient mode;Hiccup current limiting` — all consistent with the PDF
numbers above. LCSC `paramVOList` did not expose a Synchronous Rectifier
key in the detail JSON we read; synchronous FETs are confirmed by the PDF
(`RDS(ON)` top/bottom internal MOSFETs) and JLCPCB part page
(`Synchronous Rectifier: Yes`).
