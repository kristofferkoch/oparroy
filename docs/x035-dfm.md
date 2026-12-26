# Protected CI assembly review

Review input `48676e8f74f279af5be7e8eb5d41d53dae50a52d596e869ee042806388da6525`.
Use millimetres from the KiCad origin, Y down. The CPL and Gerbers
negate Y. Recheck after changing the layout or assembly exclusions.

## Stencil

The staged front paste Gerber has 2977 flashes. All meet the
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
and solid front silk rectangles as well as footprint fields. Of 1073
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
