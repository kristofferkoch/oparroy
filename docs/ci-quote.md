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
fit or layout approval. Request five 4-layer, 1.6 mm FR4 boards with ENIG and
top assembly for comparison with the [planning estimate](pcba-research.md#ci-board-size-and-cost-snapshot).
Confirm the stackup with the fab.

- `quote-only.zip` contains [Gerber and drill files](https://jlcpcb.com/help/article/how-to-generate-gerber-and-drill-files-in-kicad-9).
  KiCad refills zones when plotting. Staging enables both paste layers and
  removes paste apertures from excluded pads.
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
  compares five boards against committed stock snapshots before attrition.
  Check live availability, minimum order quantities and substitutions at
  quote time. The SMD headers follow the parts DB's hand-fit policy even
  though the CI board places them on top.
