# TS-1187A extracted facts — CI board input-tile tactile button

Part: **TS-1187A-B-A-B** — XKB Connection 5.1×5.1 mm SMD tactile
switch. Two per input tile on the CI board (`button_a` = PC5,
`button_b` = PC6), each paralleled by a 2N7002 override FET
(docs/instrumented-ci.md §6).

Source (canonical PDF in `datasheets/TS-1187A/`):

- `TS-1187A-drawing-revA0.pdf` — cited as (XKB TS-1187A); XKB
  mechanical/electrical drawing TS-1187A-X-X-X, revision A0, the
  document LCSC links for C318884. The drawing is image-only — the
  facts below are read off it, not text-extracted.

JLCPCB/LCSC inventory (queried 2026-10-16, live): **XKB Connection
TS-1187A-B-A-B, C318884, SMD-4P 5.1×5.1 mm, Basic tier**,
$0.0207 @20, 40,860 stock.

## Facts (XKB TS-1187A, specification block and code tables)

- **Contact rating 50 mA, 12 V DC**; contact resistance 100 mΩ max;
  insulation resistance 100 MΩ min @ 500 V DC; dielectric strength
  250 V AC for 1 minute.
- Operating force: the `-B-` variant code is 160 gf (A = 100 gf,
  B = 160 gf, C = 260 gf). In B-A-B, the middle A selects 1.5 mm height
  and the last B selects a brass actuator. Travel is 0.25 mm in the
  specification and 0.2 ±0.1 mm in the section view.
- Operating life 100,000 cycles; operating temperature
  −30 … +85 °C.
- **Four SMD terminals as two commoned pairs** — the drawing's
  schematic shows A–B commoned and C–D commoned, with the contact
  closing between the pairs. The KiCad footprint
  `Button_Switch_SMD:SW_Push_1P1T_XKB_TS-1187A` assigns the same number to
  both pads in each pair, so the switch presents as pins 1/2 against the
  `Switch:SW_Push` symbol.
- PCB-layout land pattern on the drawing: 7.0 × 4.5 mm pad span —
  the KiCad footprint matches (the part-numbered footprint exists in
  the stock KiCad library, so no project footprint is needed).

## Mechanical envelope

The square case measures 5.1 ±0.05 mm per side. The button is Ø2 mm.
Four 0.5 mm wide leads span 6.5 ±0.25 mm with 3.7 ±0.05 mm row
spacing. The cover uses nickel-plated stainless steel and the leads
use silver-plated brass (XKB TS-1187A, A0, plan and section views,
parts table).
