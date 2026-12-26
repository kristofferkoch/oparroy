# Protected CI assembly review

Review input `d0fc718aa79ac27df3ef5cc1e81d02845bb910c2ce70454bba72743128db500a`.
Use millimetres from the KiCad origin, Y down. The CPL and Gerbers
negate Y. Recheck after changing the layout or assembly exclusions.

## Stencil

The staged front paste Gerber has 3009 flashes. All meet the
[stencil thresholds](ci-quote.md#stencil-and-plated-slot-screen)
at 100 and 120 µm. At 150 µm the screen flags 68 flashes including
12 on U128. It scores overlapping flashes separately.

Use 100 µm foil as the reference for [TI RPW0010A](../datasheets/TPS259470/notes/facts.md).
At U128 (14, 96.5), 0°, pin 1 sits at upper left. IN and OUT run
vertically at x 13.75 and 14.25. The [footprint](../boards/lib/Oparroy.pretty/TI_RPW0010A.kicad_mod)
uses 0.05 mm corner radii. Each of four L-shaped corners uses two
overlapping flashes. Count the union once for solder volume.

| U128 feature         | Land area mm² | Paste area mm² | Coverage |
| -------------------- | ------------: | -------------: | -------: |
| Each corner          |       0.26482 |        0.24669 |   93.16% |
| Each of pins 5 and 6 |       0.71785 |        0.58931 |   82.09% |

For a corner add the 0.60 × 0.275 horizontal opening and the
0.225 × (0.65 − 0.275) extension, then subtract five rounded outer
corner losses of (1 − π/4) × 0.05². Use 0.30 and 0.25 for the two
land widths. Each 0.30 × 2.40 strip has two 0.28 × 1.06 windows with
a 0.20 web. Both coverages reproduce TI's nominal percentages. The
narrower corner flash alone gives area ratio 0.866 and aspect 2.25
at 100 µm. Confirm that the assembler merges the corners and retains
the two windows per strip. Review the edited stencil before release.

R277 at (81, 146), 180°, has one BOM and one placement entry for
C56322953. Four 0.80 × 0.35 lands with 0.0875 corner radii sit at
x 80.175 and 81.825, y 145.725 and 146.275. Copper, mask and paste flashes register
at all four centres. The nominal mask web is 0.20. At 100 µm foil
the area ratio is 1.272 and the aspect ratio is 3.50. The end cap must span the gap plus placement error and
overlap both lands. Obtain the part and assembly tolerances before
accepting the [split termination](ci-quote.md#r234-assembly).

## Mechanical access

- SW9 centres at (83, 76). The nearest other front courtyard or pad
  bounding box starts 6.73 mm from the centre, at TP96/97. Keep the
  actuator over the switch body. Check actual switch height, travel
  and plunger alignment on the fixture drawing.
- TP96 (81.5, 84) and TP97 (84.5, 84) expose 1.5 mm square lands
  on 3 mm centres. A 1 mm round contact allows at most ±0.25 mm
  combined centring error on either axis for full contact. Limit
  each probe body radius plus placement error to less than 1.5 mm
  at the board. The nearest unrelated front courtyard at TP96 is
  R91 at 2.10 mm. Check the complete probe stack and board support.
- The plated drill export has eight ALPS slots of 1.80 × 2.10 on a
  3.00 × 4.00 land, leaving nominal side and end rings of 0.60
  and 0.95. Obtain [short-slot acceptance](ci-quote.md#x035-potentiometer-slots)
  before ordering. J2 has two 0.60 × 1.20 and two 0.60 × 1.70 slots.
  Both sizes leave 0.20 nominal side and end rings. Verify plug fit
  and shell soldering with the assembler.

## Front legend

The [fabrication review](../design/ci_dfm.py) checks standalone labels
and solid front silk rectangles as well as footprint fields. Of 1089
visible silk fields, only LED1 (FAULT) and LED2 (POWER) fall below
the [legend targets](ci-quote.md#fabrication-and-assembly-review).
The plot retains their 0.8 mm references in 0.11 mm strokes and
the separate 0.95 mm function labels in 0.16 mm strokes. The LED1
reference starts 0.269 mm below the cathode bar. For the prototype,
request acceptance of these smaller references to preserve polarity
marks in the narrow gap. Require readable function labels on the
production proof. Enlarge or move the text if the fab cannot hold it.

The name's copper text bounding box clears the mask opening by
at least 0.42 mm internally. The name window and both white patches
clear component pads and footprint graphics. Three 0.60 mm GND vias
with 0.30 mm drills interrupt the [white patches](ci-layout.md#final-pcb-markings).
Serial has vias at (188, 98.2) and (201, 97). Write below y 98.7.
The scratch patch has one at (193.8, 106.6). Accept these cosmetic
interruptions only for a prototype if the printed field remains usable.
To clear the vias without moving copper, trim the serial field to
y 98.7–102.5 and end the scratch patch at x 193.2. Replot after edits.

## Five-board prototype handoff

Use one unpanelized 240 × 180 mm board design, five copies, four layers,
1.6 mm FR4, green mask, ENIG, top assembly. Confirm the proposed standard
stackup against the design. The [Economic table](https://jlcpcb.com/capabilities/pcb-assembly-capabilities)
allows this outline, 0402 and 0.40 mm pitch. The RP2040 is at that pitch
limit. Rails and fiducials are optional on that tier. Revisit both if the
order moves to Standard. Keep any breakaway tabs clear of the USB mouth.

The reviewed set has 977 placements on 75 BOM lines, six hand-fit parts
and 112 exclusions. The front and rear plots contain 3009 and zero paste
flashes respectively. Gerber layer bounds put copper at least 0.50 mm
inside the four straight edges. The plated drill file contains 2673
operations including 12 slots. The separate NPTH file has eight holes.
Check the file attributes and drill registration in the fab preview.

### Assembly preview

View from above, USB left. Use physical pad positions as the reference
when a supplier's library rotation differs from KiCad's. Coordinates below
are millimetres from the top left, positive Y down. The CPL negates Y.

| Site | CPL angle | Pad |       X |       Y |
| ---- | --------: | --- | ------: | ------: |
| J2   |      270° | A1  |   7.285 | 104.800 |
| U20  |      270° | 1   | 136.445 |  67.525 |
| U21  |       90° | 1   | 127.555 | 112.475 |
| U30  |        0° | 1   |  18.850 | 100.700 |
| U39  |      270° | 1   |  64.600 |  89.063 |
| U40  |      315° | 1   |  72.260 |  83.356 |
| U128 |        0° | 1   |  13.100 |  95.800 |

J2's drawing datum at local Y = 3.50 lands on X = 0. Its shell front
at 3.675 projects 0.175 mm beyond the nominal edge. The regular
[routing tolerance](https://jlcpcb.com/capabilities/pcb-capabilities)
of ±0.20 mm can leave that lip recessed 0.025 mm before placement error.
Verify seating with the intended plug. Confirm shell soldering separately.
U20 and U21 face opposite ways. All 34 LED cathodes face down. Check U40's
diagonal placement and the pin 1 marks on all eight tile MCUs.

### Release conditions

- Obtain written acceptance of the eight short plated slots at the
  [ALPS limits](ci-quote.md#x035-potentiometer-slots). Reject automatic
  rounding or elongation without a new fit review.
- Confirm the R277 split termination and U128 stencil details above.
  Request 100 µm foil and inspect the actual paste proof. Verify LED
  polarity marks and legibility after clipping. The white field vias
  are acceptable for an attended build with the writing limits above.
- Check all stock, attrition and fees in the cart. The local comparison
  lacks stock for 26 codes. Five boards need 55 C91727, ten C2864745,
  five C2866133, five C2868022 and five C3662793 before attrition.
  Preserve the Schmitt parts, 0.1% divider parts and timing dielectrics.
  Hand-fit ten C22385222 headers and twenty C209770 pots across the lot.
- Archive the supplier preview and approved substitutions with this
  exact plot, BOM and placement set. A change of copper or population
  requires repeating the affected checks.

### Additional fabrication checks

On a copy of the filled board and project with its footprint libraries,
set solder mask to copper clearance to 0.09 mm. Put the following
[capability checks](https://jlcpcb.com/capabilities/pcb-capabilities)
in the same-stem KiCad custom rules file and run the
[board DRC](x035-delay.md#reproduction) again.

```text
(version 1)
(rule "SMD gap"
 (condition "A.Type == 'Pad' && B.Type == 'Pad' && A.Pad_Type == 'SMD' && B.Pad_Type == 'SMD'")
 (constraint clearance (min 0.15mm)))
(rule "PTH hole"
 (condition "A.Type == 'Pad' && A.Pad_Type == 'Through-hole'")
 (constraint hole_clearance (min 0.30mm)))
```

KiCad 10.0.9 reported zero violations and zero opens. As a negative
control, changing the SMD, hole and mask checks to 0.23, 0.65 and
0.25 mm produced 95, 29 and 199 violations respectively. The slot
length review remains separate.
