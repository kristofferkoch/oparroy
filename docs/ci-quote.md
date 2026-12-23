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

## Fabrication and assembly review

- Run the [routing score](ci-layout.md#autorouted-baseline-and-score) and open the exported
  layers together in a local Gerber viewer. Check the outline, copper layer
  order, paste and mask polarity, and drill registration. Compare the
  supplier stackup and copper weights with the USB differential geometry.
  [JLCPCB Gerber and drill guide](https://jlcpcb.com/help/article/how-to-generate-gerber-and-drill-files-in-kicad-9).
- Review solder mask and legend against the selected copper weight and mask
  color. JLCPCB specifies 0.09 mm from a mask opening to a neighboring trace,
  and lists 1.0 mm text height, 0.15 mm stroke and 0.15 mm pad clearance for
  legend. Verify especially connector names, polarity marks and test-point
  labels in the plotted layers. Review the 0.90 mm × 0.14 mm reference text
  produced by the placement generator.
  [JLCPCB fabrication capabilities](https://jlcpcb.com/capabilities/Capabilities).
- Check plated shell slots and locator holes at J2 in the drill view and
  confirm the shell soldering process. Inspect the two plated mounting slots
  on each hand-fit RV1–RV4. Their 1.80 mm × 2.10 mm geometry falls short of
  JLCPCB's recommendation that plated slots be at least twice as long as
  they are wide. Confirm the existing slots with the fab or check revised
  slots against the pot tabs, annular rings and surrounding copper.
  [JLCPCB fabrication capabilities](https://jlcpcb.com/capabilities/Capabilities).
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
