# CI board PCBA quote

Run in the Nix shell with a new output directory.

```sh
uv run python -m design.ci_quote /tmp/ci-quote
```

Pass `--board path/to/candidate.kicad_pcb` to price a routed candidate.
Keep its same-stem `.kicad_pro` beside it. Use the same component population
and reference designators as the committed CI board. The exporter checks the
reference set against the placement map and resolves board values and
footprints against the parts DB. It works on a private copy and uploads
nothing.

**Quote only.** The exporter does not gate on connectivity, DRC, mechanical
fit or layout approval. For the [first CI build](../DESIGN.md#6-test-board), set PCB quantity
to **5** and Economic PCBA quantity to **5**. Use four layers, 1.6 mm FR4, ENIG
and top assembly. Compare with the [checkout quote](pcba-research.md#ci-prototype-quote).
Confirm the stackup with the fab.

- `quote-only.zip` contains [Gerber and drill files](https://jlcpcb.com/help/article/how-to-generate-gerber-and-drill-files-in-kicad-9).
  KiCad refills zones when plotting. Staging enables both paste layers and
  removes paste apertures from excluded pads. It checks that each fitted SMT
  land has paste on its assembly side, including the split apertures on U28.
- `bom.csv` groups the [assembly BOM](https://jlcpcb.com/help/article/how-to-generate-the-bom-and-centroid-file-from-eaglecad-manually)
  by value, package and LCSC code. The 3157 switches use the capture's UMW
  choice. Leave quantities per board when requesting multiple units.
- `cpl.csv` supplies [placement data](https://jlcpcb.com/help/article/pick-place-file-for-pcb-assembly)
  for those same references. KiCad reports absolute coordinates in mm
  with Y increasing upward. Check every rotation and footprint origin in
  the assembly preview, especially polarized parts and J2. Verify J2 faces
  the board edge and confirm who solders its through-hole shell slots.
- `review.txt` identifies the input board by SHA256, lists the DNP and
  test-point exclusions and hand-fit parts (J1, J3 and four pots), and
  compares five assemblies against committed stock snapshots before attrition.
  Check live availability, minimum order quantities and substitutions at
  quote time. The SMD headers follow the parts DB's hand-fit policy even
  though the CI board places them on top.

## Protected 1 MHz X035 quote

Use the [delay capture](x035-delay.md) and a new output directory.

```sh
uv run python -m design.ci_quote --delay --board build/delay/ac-efuse.kicad_pcb build/quote-delay
```

On the Schmitt board `d0fc718aa79a`, 1095 footprints give 977 top placements
in 75 BOM lines, six hand-fit parts and 112 exclusions. Check the
[assembly review](x035-dfm.md) before uploading. The 3009 front paste
openings pass the 100 and 120 µm foil screen. At 150 µm, 56 openings
on U39 and 12 on U128 miss. Request 100 µm foil.

The [protected order table](../design/x035_delay_parts.py) resolves
121 previously unmapped placements. It also assigns C77298 BAS70-04
to all 18 launch diodes while keeping the 18 AC receive BAT54S and
eight watchdog BAT54S on their respective orders. Fit C1636 C0G at
C212. R74–R76 require 0.1% tolerance. Verify these codes against live
assembly inventory including C2864745 at U20 and U21.

Use [Basic C25744](https://jlcpcb.com/partdetail/C25744) at R437–R452.
These 10 kΩ 1% 0402 parts fit around the observe registers. Keep the
91 existing 1% parts in 0603 for access during rework.

Keep R76 on a separate line from the 91 discrete 0603 10 kΩ parts.
[JLCPCB Economic](https://jlcpcb.com/help/article/pcb-assembly-price)
charges no loading fee for [Basic C25804](https://jlcpcb.com/partdetail/C25804).
Standard saves $1.53 by dropping that line. At five boards, replacing
455 resistors breaks even at a premium of $0.00336 each before
quantity discounts, order minimums and attrition. Compare cart totals.

## Integrated X035 quote

This 836-placement quote covers integrated comparison `382ed5c3b4a1`.

Use the [default-off layout](scan-dvi.md#default-off-layout) with its
paired KiCad project. Select the integrated population explicitly.

```sh
uv run python -m design.ci_quote --integrated --board build/integrated/ac-integrated.kicad_pcb build/quote
```

The exporter checks the pads, values, footprints and DNP flags against
the capture. Each AC network uses its [own orders](../design/x035_ac_parts.py).
The 36 AC BAT54S positions use C7420333. Keep the eight watchdog BAT54S
positions on C369929 even though the package and marking match.

On `382ed5c3b4a1`, the quote has 836 top placements in 50 BOM lines.
Eleven order codes need assembly tier confirmation. The 2683 front
openings pass the [stencil screen](#stencil-and-plated-slot-screen)
on 100 and 120 µm foil. At 150 µm all 56 U39 perimeter openings miss.
R267 has one BOM and one CPL entry at (81, −146) mm, 180°. Its four
0.80 × 0.35 mm flashes register on copper, mask and paste at X 80.175
and 81.825 mm, Y −145.725 and −146.275 mm. The nominal mask web is
0.20 mm. The [split termination checks](#r234-assembly) still apply.

The plated drill plot contains eight [potentiometer slots](#x035-potentiometer-slots)
and four J2 slots. The latter use a 0.60 mm tool with two 0.60 mm
and two 1.10 mm travels. Hand fit RV1–RV4. Their mounting slots
still need fab acceptance. Keep J2 (C2894897) in the assembly BOM
and placement file. Include any special handling charge in the quote.

[JLCPCB's SMT engineers](https://jlcpcb.com/help/article/pcb-assembly-price)
prepare the production stencil. The foil trials screen the paste
geometry. No separate takeaway stencil order is needed for PCBA.
Repeat the export after rerouting.

## R234 assembly

R234 uses one [Hottech RI0603LR082FT](https://www.lcsc.com/product-detail/C56322953.html)
on [four lands](../boards/lib/Oparroy.pretty/R_0603_1608Metric_Kelvin.kicad_mod).
Each 0603 termination joins a force land and a sense land on assembly.
The lands measure 0.80 × 0.35 mm with a 0.20 mm copper gap. KiCad models
the fitted bridges with duplicate jumper pad numbers. The
[bare-board check](ci-layout.md#routed-copper-checks) verifies isolation.

[JLCPCB's Kelvin layout guide](https://jlcpcb.com/blog/current-sense-resistor-pcb-layout)
illustrates this arrangement in Figure 3A. It does not qualify this part
or land pattern. Before ordering, confirm both end caps overlap both
lands across placement tolerances. Verify four separate copper, mask
and paste features, the mask web after expansion, stencil release and
one BOM and CPL entry. Check the assembler's edited apertures and
[placement preview](https://jlcpcb.com/help/article/how-to-check-and-confirm-parts-placement-before-assembly)
against the [assembly terms](https://jlcpcb.com/help/article/terms-and-conditions-of-jlcpcb-assembly-service).
On the first assembly check continuity to both pickups and measure gain
with a known current in both directions. The end-cap geometry and solder
joints can shift the effective resistance.

## Stencil and plated slot screen

The quote export compares the plotted flash count per component and
side with the staged paste pads after assembly exclusions. It reads
KiCad's metric rectangular and rounded rectangular aperture flashes.
A missing flash, unsupported plotting operation or unexpected component
stops the export. Check registration and the final stencil artwork
separately.

`review.txt` compares 100, 120 and 150 µm foil using the
[JLCPCB stencil guide](https://jlcpcb.com/blog/stencil-aperture-design-geometry-area-ratio-tips).
The area ratio divides the opening area by perimeter times thickness.
The aspect ratio divides the short dimension by thickness. Review
each opening with area ratio below 0.66 or aspect ratio at most 1.5.

On the submitted design, U28's 56 perimeter apertures measure
0.200 × 0.875 mm with 0.05 mm corner radii. At 120 µm foil, their
ratios are 0.698 and 1.667. At 150 µm both miss the targets. R234's
four apertures clear both targets on all three trial foils. Confirm
the actual foil, edited openings, paste volume and print quality with
the assembler. These trials do not establish assembly yield.

The report groups plated slots by nominal drill size on the staged PCB.
It flags widths below the [multilayer table](https://jlcpcb.com/capabilities/Capabilities)
entry of 0.35 mm or lengths below twice the width. The same table's
description mentions 0.50 mm, so confirm any narrower slots with the fab.
Verify the drill plots and mechanical fit separately.

## X035 potentiometer slots

Keep the [ALPS mounting pattern](../datasheets/RK09K/notes/facts.md#mechanical-envelope)
pending fab review. On the [local reset board](fdv-gates.md#models-and-replay)
(`adcbcfbf5581`), RV1–RV4 each have two plated MP pads, 4 × 3 mm
on 8.80 mm centres. KiCad 10.0.9 emits eight G85 slots in the PTH file.
Each 1.80 mm tool travels 0.30 mm along X, giving 2.10 mm overall
length. The nominal ring measures 0.95 mm at the ends and 0.60 mm
on the sides. Recheck the final export with separate plated and
non-plated drills.

```sh
kicad-cli pcb export drill --excellon-separate-th -o build/local/ build/local/ac-local.kicad_pcb
grep -E 'C1[.]800|G85' build/local/ac-local-PTH.drl
```

Exclude J2's four 0.60 mm tool slots from the count. The MP slots
reach only 1.17 times their width. JLCPCB explains how a
[short slot](https://jlcpcb.com/blog/key-notes-on-pcb-via-design)
can shift or come out short when the two end drills overlap.
Ask whether JLCPCB can hold the
[published plated slot tolerance](https://jlcpcb.com/capabilities/Capabilities)
of +0.13/−0.08 mm on all eight slots without rounding or resizing.
Check snap retention with the actual tabs at the accepted limits.

If the fab requires twice the width, a 3.60 mm slot leaves only
0.20 mm nominal end ring on the existing pad, exactly the multilayer
1 oz recommendation. It also adds 0.75 mm clearance at each end.
Check tab retention, copper clearance and ring width on a revised
footprint before accepting that change.

## Fabrication and assembly review

The staged copy asks KiCad to remove unconnected inner rings on
through vias and plated through-hole pads. KiCad keeps both outer lands
and connected plane pads. Inspect the refilled plots and compare drills
with the source before release. Leave tooling holes to the fab.

Review through-via pairs below 0.60 mm centre spacing in `review.txt`.
This local target catches same-net pairs that can pass hole clearance
DRC. On the protected board JLCPCB spread the two `T3/txb_drv` vias
near U81 from 0.492 to 0.592 mm. Check the drill web and nearby copper
before moving vias in the route. Staging leaves their positions alone.

- Run the [routing score](ci-layout.md#autorouted-baseline-and-score) and open the exported
  layers together in a local Gerber viewer. Check the outline, copper layer
  order, paste and mask polarity, and drill registration. Compare the
  supplier stackup and copper weights with the USB differential geometry.
  [JLCPCB Gerber and drill guide](https://jlcpcb.com/help/article/how-to-generate-gerber-and-drill-files-in-kicad-9).
- Review solder mask and legend against the selected copper weight and mask
  color. JLCPCB specifies 0.09 mm from a mask opening to a neighboring trace,
  and lists 1.0 mm text height, 0.15 mm stroke and 0.15 mm pad clearance for
  legend. Verify especially connector names, polarity marks and test-point
  labels in the plotted layers. The [placement generator](ci-layout.md) packs
  visible front fields at 1.0 mm height and 0.15 mm stroke. The quote
  review checks both silk layers for undersized visible footprint fields
  before plotting. Inspect clipped strokes, pad clearance and graphics
  in the Gerbers separately.
  [JLCPCB fabrication capabilities](https://jlcpcb.com/capabilities/Capabilities).
- Check plated shell slots and locator holes at J2 in the drill view and
  confirm the shell soldering process. Close the
  [potentiometer slot review](#x035-potentiometer-slots) before ordering.
- Inspect the stencil for paste volume and spacing on the 0.40 mm-pitch U28
  and for its four exposed-pad apertures. Review the via treatment near
  solderable lands and check the selected assembly tier with the assembler.
  [JLCPCB stencil guide](https://jlcpcb.com/blog/stencil-aperture-design-geometry-area-ratio-tips),
  [via treatment](https://jlcpcb.com/help/article/pcb-via-covering),
  [assembly capabilities](https://jlcpcb.com/capabilities/pcb-assembly-capabilities).
- Check J2 mating and enclosure clearance, mounting hardware, header keying
  and access for hand fitting and test probes. Confirm the assembly fixture
  clears J2 at the board edge. Review rails, tooling holes and fiducials if
  using Standard PCBA, and keep breakaway tabs clear of the connectors.
  [JLCPCB rail and fiducial guide](https://jlcpcb.com/help/article/how-to-add-edge-rails-fiducials-for-pcb-assembly-order).
- Confirm the final placement file for each fitted designator, including
  the actual part number, side, centroid, pin 1 and polarity. Review both
  the fitted and unassembled lists after any component or rotation change.
  [JLCPCB placement confirmation](https://jlcpcb.com/help/article/how-to-check-and-confirm-parts-placement-before-assembly).

## Economic PCBA

The [X035 placement test](../tests/test_x035_full.py) checks the single
board against [JLCPCB's Economic limits](https://jlcpcb.com/capabilities/pcb-assembly-capabilities).
It reads the outline, four copper layers, 1.6 mm thickness, front
placement, visible references and paste lands from the generated board.
It checks the chip package families in this design against the 0402
minimum and measures lead pitch from pad centres. The RP2040 sits at
the 0.4 mm limit. Review any new package family before use.

The [X035 source](https://jlcpcb.com/partdetail/WCH_Jiangsu_Qin_Heng-CH32X035G8R6/C49118551)
is Extended. The board has 556 assembler placements, including eight
X035s. Hand fit J1, J3 and RV1 through RV4. Leave DNPs, test pads
and mounting holes out of the assembly files.

Select five single boards, standard stackup, green mask and ENIG in
checkout. Confirm stock, component eligibility and orientation in the
assembly preview. Keep the legacy quote exporter tied to its own map
until an X035 export passes the fabrication review.
