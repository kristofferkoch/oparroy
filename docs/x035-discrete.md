# CI fixture with individual 0603 resistors

Use the [discrete capture](../design/x035_discrete.py) for routing.
Keep the [placement comparison](x035-ac-board.md) as a control.
Replace nine UART packs with 36 independent 10 kΩ pulls. Each interface
takes 31 placements instead of 28. Keep all twelve input filter resistors
discrete. The fixture has 905 sites including test points and mounts.
The 240 × 180 mm outline, mounting holes and connector positions stay fixed.

## Scan search

Compare [all 24 cases](x035-discrete-scan.csv) on the expanded BOM.
For each placement, evaluate the original order, shortest legal chain,
then four seeds of 8,000 steps. Exchange outputs within the 595s and
inputs within the 165s. Preserve the observation suffix and spare slots.
Score serial, parallel and broadcast length plus 2 mm per crossing.

Centre band seed 3 scores 9,415.38 with 595 crossings. The original
band scores 9,531.87 with 633. Offset seed 2 saves three more crossings
but scores 9,443.55 and blocks the ground escape at
`PLANE/R_POT_SEL5.2`. Inset and wide both cost more. Keep the band
order and change the pin assignment. The DSL records each physical row.
Read the emitted pads back to generate the supervisor frame.

## Route comparison

Route signals on the outer layers over In1 ground and In2 3V3. Compare
the original band and seed 3 with the same grid search, first with
free clock routing and then with centre-fed clock and latch trees.
These figures precede the external clamp corrections, cleanup and stitching.

| Pin map  | Trees  | Track mm | Vias | SRCLK spread mm | Latch spread mm |
| -------- | ------ | -------: | ---: | --------------: | --------------: |
| Original | Free   |    19408 | 1980 |           182.6 |           188.5 |
| Seed 3   | Free   |    19342 | 1937 |           205.1 |           172.5 |
| Original | Centre |    19776 | 2046 |           106.4 |           118.3 |
| Seed 3   | Centre |    19634 | 2009 |           106.4 |           118.3 |

Accept the extra copper for smaller source-to-load length differences
on both trees. These lengths do not establish timing margin.
Move D9 clear of RP4. Put T0 D1 at the connector and move R3 and
TPA2 behind the clamp. Recheck all four placements after the change.
The scan endpoints and legal pin choices stay identical.

## Reproduction

Run in the dev shell. The search is optional. The generator replays
[saved signal copper](../boards/ci/candidates/x035-discrete.txt) against
the fixed layout and checks both fingerprints.

```sh
uv run python -m boards.ci.x035_ac_search build/sweep --discrete --jobs 4
uv run python -m boards.ci.x035_discrete_route build/discrete
kicad-cli pcb drc --format json -o build/discrete/drc.json build/discrete/ac-discrete.kicad_pcb
```

The reviewed board has SHA-256
`89b6b471262394c8519a2d2eccd21c9efe9366b7168a88ad000d71df23d98237`.
KiCad UUIDs can change on regeneration. After cleanup and stitching,
track length is 19,528 mm with 2,351 vias. KiCad reports zero violations
and zero opens. The four external feeds reach their TVSs before branching.
Minimum jig clearance is 1.345 mm.

## Open checks

Keep this as a routing candidate. Before fabrication, resolve the following.

- Restore the In1 reference under `oe_n` at (58.8, 96.66) mm. Review
  143 of 298 transfers beyond the 5 mm return-path screen.
- Review oscillator coupling. Four nets enter the 0.5 mm screen around
  oscillator pads or traces, including `PLANE/chain_aux0`, `SUP/SHG_A`,
  `sup_swdio` and `SEG8_A`.
- Resolve bypass and probe loading, qualify the supply and scan timing,
  and add the [final markings](ci-layout.md#final-pcb-markings).
