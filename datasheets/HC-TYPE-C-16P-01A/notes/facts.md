# HC-TYPE-C-16P-01A — facts

USB 2.0-only 16-pin Type-C receptacle, top-mount horizontal SMD — the
CI board's power inlet and supervisor host link (DESIGN.md §6 "Board
power and host link", `design/ci_power.py`). Vendor: HCTL (Shenzhen
Huacantianlu Electronics), LCSC **C2894897**. Documents on disk:

- `HC-TYPE-C-16P-01A-datasheet-revA.pdf` — vendor mechanical drawing,
  REV A, one sheet (AutoCAD plot, Chinese title block). Mechanical
  dims, materials, electrical ratings, and a pin-assignment table; no
  PCB-decal numbering beyond the recommended-layout pad labels.
  Sections below cite it as (DWG).

## Pin assignment (DWG, "USB TYPE-C PIN ASSIGNMENTS" table)

Standard 16P USB-C receptacle pinning — matches KiCad's
`Connector:USB_C_Receptacle_USB2.0_16P` symbol pin-for-pin:

| Pin | Signal | Pin | Signal |
| --- | ------ | --- | ------ |
| A1  | GND    | B12 | GND    |
| A4  | VBUS   | B9  | VBUS   |
| A5  | CC1    | B8  | SBU2   |
| A6  | DP1    | B7  | DN2    |
| A7  | DN1    | B6  | DP2    |
| A8  | SBU1   | B5  | CC2    |
| A9  | VBUS   | B4  | VBUS   |
| A12 | GND    | B1  | GND    |

The drawing's recommended PCB layout labels pads in the same A/B
scheme; the electrically common pairs (A1/B12, A4/B9, A9/B4, A12/B1)
sit at shared x positions, with the signal pins staggered between
them — matching the KiCad library footprint
`Connector_USB:USB_C_Receptacle_HCTL_HC-TYPE-C-16P-01A` pad for pad.

## Electrical ratings (DWG, Notes §3)

- Current: **5 A VBUS**, 1.25 A GND pins, 0.25 A other pins.
- Voltage: 20 V max; withstanding voltage 100 V AC rms.
- Contact resistance: 40 mΩ max; insulation resistance 100 MΩ min.
- Temperature range: −55…+85 °C.

## Mechanical (DWG)

- Mid-mount/top-mount horizontal receptacle, body length 7.35 mm,
  shell width 8.94 mm; 16 SMD signal pads + 4 shell anchors (SH).
- Shell: SUS304-H stainless, nickel-plated; contacts: copper alloy,
  gold-plated functional area; molding LCP UL94 V-0.
- Insertion force 5–20 N; extraction 8–20 N (post-test).
- Tolerances: ±0.30 mm (x.x), ±0.20 (x.xx), ±0.10 (x.xxx).

### Model dimensions

Dimensions in mm from the vendor mechanical drawing (DWG, sheet 1).

- The shell stands 3.26 above the PCB, with 4.26 total height including
  anchors. The opening measures 8.34 × 2.56. Shell stock is 0.30 thick
  (DWG, side and front elevations, Notes §1).
- Front and rear anchor widths are 0.80 and 1.10, on 8.64 transverse
  pitch. The front pair sits 2.60 behind the mouth and the rear pair
  another 4.18 back (DWG, front and side elevations).
- The locating posts measure Ø0.50 × 0.75 on 5.78 pitch and land in
  Ø0.65 holes. The 16 solder tails measure 0.20 wide with 0.45 exposed
  beyond the body (DWG, underside and front elevations, recommended PCB
  layout).
- The cavity extends 4.85 from the mouth. The tongue projects 4.45
  from the rear wall and measures 6.69 across, with a 0.70 blade,
  a 1.20 base and contacts on a 0.50 grid (DWG, sections A–A and B–B).
