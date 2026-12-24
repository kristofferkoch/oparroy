# BAT54S — facts

Dual series Schottky diode pair in SOT-23, used by the watchdog charge
pump (DESIGN.md §4, `circuits/watchdog-chargepump/`,
`design/watchdog_chargepump.py`). Documents on disk:

- `BAT54SER-datasheet-v5.pdf` — Nexperia BAT54 series product data
  sheet, Rev. 5 (2012-10-05); covers BAT54 / BAT54A / BAT54C / BAT54S.
  Canonical pinning reference.
- `TWGMC-BAT54S-datasheet-C727126.pdf` — TWGMC BAT54S, LCSC **C727126**
  (the inventory-relevant vendor, §6 inventory-driven selection). Thin
  doc: ratings + marking (KL4) + package outline, pinning is graphic
  only — use the Nexperia pinning table.

## Pinning (BAT54SER Rev.5 §2, Table 2)

BAT54S is the **series pair**: pin 3 is the shared midpoint.

| Pin | Function                                              | KiCad `Diode:BAT54S` pin name |
| --- | ----------------------------------------------------- | ----------------------------- |
| 1   | anode (diode 1)                                       | A                             |
| 2   | cathode (diode 2)                                     | K                             |
| 3   | cathode (diode 1) + anode (diode 2) — series midpoint | COM                           |

Charge-pump mapping: **pin 1 = GND** (pump-input diode anode), **pin 3 = net `x`**
(series midpoint), **pin 2 = net `sel`** (pump output cathode). Sibling
variants for reference: BAT54 = single (1 A, 2 n.c., 3 K); BAT54A =
common-anode pair (3 = common anode); BAT54C = common-cathode pair
(3 = common cathode).

## Ratings quick table

Vendors differ on some ratings; values below name their source.

- VRRM / VRWM / VR: **30 V** max (Nexperia §1.4/§5; TWGMC agrees)
- IF continuous: **200 mA** (both); PD: **250 mW** Nexperia (Ptot,
  §5 Table 5) / **200 mW** TWGMC
- VF (Nexperia §7, pulse test tp ≤ 300 µs, δ ≤ 0.02): 0.24 V **max** @
  0.1 mA … 0.8 V max @ 100 mA (no typ column given). TWGMC VF max @
  100 mA is 1 V.
- IR: 2 µA max @ VR = 25 V (both)
- TSTG: **−65…+150 °C** Nexperia; **−55…+150 °C** TWGMC
- Marking: KL4 (TWGMC BAT54S); Nexperia marks BAT54S as `*V4`
  (`*` = assembly-site code, §4 Table 4)

## Hongjiacheng C7420333

[Vendor sheet](../BAT54S-C7420333-v2.pdf) via [LCSC C7420333](https://datasheet.lcsc.com/datasheet/pdf/34ea9f8d4a2e2e40eea56b51198e5fd8.pdf).

The trial uses this series pair alone. Pin 1 → 3 → 2, KL4, 30 V,
200 mA average, 600 mA single 8.3 ms half-sine, 200 mW (p. 1,
Function Diagram and Maximum Ratings). At 25 °C VF maxima at
0.1/1/10/30/100 mA are 0.24/0.32/0.40/0.50/1 V. IR ≤2 µA at 25 V,
CT ≤10 pF at 1 V, 1 MHz (p. 2, Electrical Characteristics).
