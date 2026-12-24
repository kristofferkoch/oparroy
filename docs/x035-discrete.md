# CI fixture with individual 0603 resistors

Follow the [release review and bring-up plan](ci-bringup.md) before applying power.

Keep this [capture](../design/x035_discrete.py) as the routing control.
Use the [programmable successor](ci-program.md) for new work.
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

## Reference transfers

Repeat the 24-case comparison with the same placements and scan choices.
All rows reproduce. Retain seed 3 and the centre-fed trees. The original
route crosses an In1 ground gap on `oe_n` and puts 143 of 298 screened
transitions beyond 5 mm. Constrain each screened layer change to the
intersection of the two 5 mm discs around a fitted 100 nF capacitor's
3V3 and GND pads. Keep the existing capacitors and protected connector
feeds. A local retry leaves opens, so release the competing signal routes.

| Stitched route | Track mm | Vias | Transfers | Beyond 5 mm | Plane gaps |
| -------------- | -------: | ---: | --------: | ----------: | ---------: |
| Original       |    19528 | 2351 |       298 |         143 |          1 |
| Constrained    |    20139 | 2442 |       225 |           0 |          0 |
| Selected       |    20031 | 2411 |       226 |           0 |          0 |

The two constrained trials vary the order of retrying blocked nets.
Keep the shorter result. Split tracks at mid-segment via centres so the
[return check](ci-layout.md#single-ended-return-paths) sees both layer
endpoints. No stitched-bridge allowance is needed. The farthest
transition measures 4.998 mm to the farther pad. This is a geometric
screen with essentially no placement margin at that point. The
[parallel-run screen](../boards/ci/coupling.py) finds no long close runs
on its watched nets.

## Oscillator and supply review

The [shielding check](ci-layout.md#oscillator-proximity) separates
`sup_swdio` and `PLANE/chain_aux0` behind In1 ground. No unshielded
signal or foreign pad enters the local 0.5 mm pad-group and trace margin.
The broad rectangle still catches `dbg_rx` including its via, `sup_swclk`,
`SEG8_A`, `SUP/SHG_B` and two POT_PWM routes. The bypass command keeps
this review flag and exits nonzero. Inspect these escapes when checking
oscillator startup and noise.

Check each of the 18 interface buffers from pin 5 to its own 100 nF
capacitor. The supply path stays on the front and measures 2.08 mm for
U1 and 3.46 mm for U2. Capacitor ground reaches a via within 0.90 mm.
Only the supervisor connects directly to the 3V3 plane. Check the eight
switched supplies independently. These lengths do not bound rail bounce.

## Scan edge screen

Compare the [reverse clock trial](scan-reverse.md) for the full scan chain.

The 5 ns ramp is an assumed unloaded source. The [pad-curve study](scan-drive.md)
finds recrossings even at 5 ns with a different source model.

Run the [routed sweep](scan-plane.md#routed-edge-screen) on the selected
board. Out of 128 scenarios per source resistor, 56 at 0 Ω, 72 at
33 Ω and 64 at 68 Ω show a reverse threshold crossing on SRCLK or
COMMIT. No serial data link triggers that check. The counts describe
the scenario grid and give no failure probabilities.

At 0 Ω all 56 flagged cases use a 1 ns supervisor ramp. All 64 cases
with a 5 ns supervisor ramp clear this screen. Halving the maximum
section length and time step also gives zero recrossings on the 16
distinct SRCLK and COMMIT cases at 5 ns and 0 Ω. Check slower drive on
the bench before adding resistors. At 4 MHz with the 5 ns ramp, the
tightest interstage clock-to-output plus setup budget is 238.75 ns
(U27 to U28). Minimum clock-to-output minus hold must reach 6.30 ns
(U19 to U29). Probe both adjacent clocks and the data input together.
Lowering frequency does not add same-edge hold margin. Confirm the
actual device delays and the 165 load-release timing before release.

## Reproduction

Run in the dev shell. The search is optional. The generator replays
[saved signal copper](../boards/ci/candidates/x035-discrete.txt) against
the fixed layout and checks both fingerprints.

```sh
uv run python -m boards.ci.x035_ac_search build/sweep --discrete --jobs 4
uv run python -m boards.ci.x035_discrete_route build/discrete
kicad-cli pcb drc --format json -o build/discrete/drc.json build/discrete/ac-discrete.kicad_pcb
uv run python -m boards.ci.emc --x035 build/discrete/ac-discrete.kicad_pcb
uv run python -m boards.ci.scan_si build/discrete/ac-discrete.kicad_pcb
uv run python -m boards.ci.bypass build/discrete/ac-discrete.kicad_pcb
```

The reviewed board has SHA-256
`a21231c5bcb86d0dd2f5761c218eb025b9f5f08ee78e876baa1e66afb387aaef`.
KiCad UUIDs can change on regeneration. After cleanup and stitching,
track length is 20,031 mm with 2,411 vias. KiCad reports zero violations
and zero opens. The four external feeds reach their TVSs before branching.
Minimum jig clearance is 1.345 mm.

## Open checks

Keep this as a routing candidate. Before fabrication, resolve the following.

- Measure startup and jitter during scan, UART and debug activity.
- Keep watchdog observation and excitation separate from traffic.
  This capture omits traffic bypass. Verify fault coverage before
  settling the [X035 bypass decision](x035-node.md).
- Measure [contact loading](x035-ac-screen.md#fixture-probes) and both
  switched and shared rails during simultaneous traffic and rail cuts.
  Check the [output pulses](x035-ac-ibis.md) and scan device margins.
- Check the silkscreen name, v1 and 28 × 6 mm serial field on a physical
  sample for legibility, pen access and ink adhesion.
