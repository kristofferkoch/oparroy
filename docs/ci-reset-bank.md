# Individual tile reset trial

**Hold fabrication.** U129 adds one placement to the
[programmable control](ci-program.md). All 921 sites fit the same
240 × 180 mm outline. The electrical trial keeps every local reset
contact and uses no additional U39 pins.

## Wiring and scan mask

Use the Toshiba [TBD62083AFNG](../datasheets/TBD62083A/notes/facts.md)
in SSOP-18. [JLCPCB C4153827](https://jlcpcb.com/partdetail/C4153827)
lists TBD62083AFNG(Z,EL) as extended, 3,020 overseas stock, USD 0.6562
at 1–9 on 2026-12-24. Recheck stock, assembly fees and orientation
before quoting. The generic KiCad land extends to ±3.2 mm while the
maximum lead span reaches ±3.3 mm. Review toe coverage with the
assembler before selecting the production footprint.

U129.9 goes to ground. Leave clamp COMMON on pin 10 open. Keep the
[PC3 reset function](../datasheets/CH32X035/notes/startup.md#reset-and-debug-access)
enabled on every tile. High on a 595 output turns on one sink.
Low releases the pin to the tile's own bias. OE high floats the 595
outputs. Release then depends on the driver's input pull-downs.
BOOT remains local.

| Tile | 595 pad | TX index | U129 in → out | PC3 pad | Contact |
| ---- | ------- | -------: | ------------- | ------- | ------- |
| 0    | U19.3   |      100 | 1 → 18        | U50.8   | TP12    |
| 1    | U19.4   |       99 | 2 → 17        | U61.8   | TP23    |
| 2    | U19.5   |       98 | 3 → 16        | U72.8   | TP34    |
| 3    | U19.6   |       97 | 4 → 15        | U82.8   | TP45    |
| 4    | U22.5   |       74 | 5 → 14        | U93.8   | TP56    |
| 5    | U26.3   |       36 | 7 → 12        | U103.8  | TP67    |
| 6    | U28.5   |       18 | 8 → 11        | U114.8  | TP78    |
| 7    | U28.7   |       16 | 6 → 13        | U119.8  | TP89    |

U26.2 stays spare. The 104-clock order, all previous controls and
the RX map stay fixed. Use the generated `t0_reset_assert` through
`t7_reset_assert` indices in `x035_scan.hpp`. Preserve the other bits
on each COMMIT. Follow [safe detach](ci-program.md#attach-sequence)
before asserting or releasing a reset. Never use OE as a reset pulse.
OE also changes the tile power controls. Flush stale state before
enabling outputs.

## Layout decision

Compare four rotations at each site with independent minimum-cost
assignments of eight of nine Q pins to inputs and eight outputs to
reset contacts. The proxy sums octilinear distances in mm and ignores
obstacles. Several assignments tie. Favor monotonic pin order at U19.

| Centre in mm | Best combined mm | Constraint                                    |
| ------------ | ---------------: | --------------------------------------------- |
| 83, 118      |             1130 | Short input runs to U19                       |
| 118, 87      |             1211 | Conflicts with existing scan and debug tracks |
| 95, 67       |             1274 | Long runs back to the lower bank              |

Select (83, 118.7) mm at 0° to leave room at COMMIT. Compare the
placed order, shortest legal order and 8,000 swaps with seed 3 per
[scan placement](../boards/ci/x035_ac_search.py). The seed scores
are 9714.65 for band, 9761.96 for offset, 9836.31 for inset and
9863.46 for wide. Retain the existing band map at 9992.63 to reuse
the centre-fed copper and firmware assignments. Its 628.78 mm chain
already has the shortest legal order at this placement.

Move the local A0 segment under U19 to free the four outputs. Keep
reset tracks and vias outside x = 45–72 and y = 80–100 mm around
U39 and the oscillator. Reuse the other signal routes. After cleanup
the board gains 1529.44 mm of track and 127 vias before ground stitching.
The longest PC3 net is T3 at 200.55 mm including its local contact.

## Reproduce and review

```sh
uv run python -m boards.ci.x035_reset_route build/reset
uv run pytest -q 'tests/test_x035_program.py::test_programmer[reset]'
kicad-cli pcb drc build/reset/ac-reset.kicad_pcb
uv run python -m boards.ci.emc --x035 build/reset/ac-reset.kicad_pcb > build/reset/returns.json
```

The [mask test](../tests/test_x035_program.py) shifts all 256 reset
masks through the pad-derived chain with OE low and high. It models
ideal switching. KiCad reports zero violations and opens. The separate
return check **exits 1**. No screened track crosses a plane gap, but
92 of 144 layer changes on the 16 reset nets exceed the 5 mm transfer
target. The worst distance is 19.18 mm. All other screened nets meet
the target. The regression ceiling records the open findings. It
does not qualify the return path or predict induced voltage.

## Electrical qualification

- Confirm 595 drive margins at the loaded rail against the
  [driver input limits](../datasheets/TBD62083A/notes/facts.md#pin-and-drive-contract).
  Measure asserted PC3 voltage at the MCU. Toshiba's 5 V drive test
  does not give that bound at 3.3 V. Check each sink and all eight on.
- Measure release, noise and unwanted reset with maximum neighbouring
  activity. WCH shows [100 nF at RST](../datasheets/CH32X035/notes/startup.md#reset-bias).
  This one-placement trial omits that capacitor. Verify the internal
  pull-up against leakage, probe load and coupling. Compare local
  filtering if margin is inadequate. Include discharge through U129
  and pad tracking on power loss when evaluating capacitance.
- Check that every asserted pulse at PC3 exceeds 300 ns after the
  configured reset ignore interval. Confirm a fresh boot and unchanged
  peer reset flags. Test supervisor-only reset, ROM boot, OE release
  and a cut neighbour. Measure backfeed through the common clamp
  network and verify the detached-to-attach timing on a failed image.

## Local NFET comparison

Use Q17–Q24 to pull the individual PC3 nets low. Each source goes to
GND. R335–R342 pull each gate to ground through 47 kΩ when the 595s
float. The existing recovery pads and all eight BOOT straps stay local.
The same 104 clocks carry every reset mask. The reset bits move between
variants, so use the header from the matching board generation.

| Tile | 595 pad | TX bit | NFET | Gate pull |
| ---- | ------- | -----: | ---- | --------- |
| 0    | U22.5   |     74 | Q17  | R335      |
| 1    | U19.4   |     99 | Q18  | R336      |
| 2    | U19.3   |    100 | Q19  | R337      |
| 3    | U26.3   |     36 | Q20  | R338      |
| 4    | U26.2   |     37 | Q21  | R339      |
| 5    | U28.7   |     16 | Q22  | R340      |
| 6    | U28.5   |     18 | Q23  | R341      |
| 7    | U19.6   |     97 | Q24  | R342      |

Compare horizontal and vertical SOT-23 sites and four rotations near
each contact. Check both land patterns against occupied copper and
preserve probe access. The two top gates at T1 and T3 sit farther
out to clear the tile circuitry. Move the R338 label clear of the
serial field. Assign eight of nine spare outputs by minimizing the
sum of octilinear pad-to-gate distances over 362,880 permutations.
Two choices tie at 565.05 mm versus 892.05 mm with U129's tile map.
Give T2 the east pad of the tied pair. U19.5 stays free.

Repeat the [placement search](#layout-decision) with the FET loads.
Band wins at 9943.60, ahead of offset (10002.41), inset (10018.66)
and wide (10127.00). Retain the band order and existing non-reset
assignments at 10195.11. This keeps the 628.78 mm serial chain,
centre-fed clock and COMMIT routes. Rework the A0 selector branch
under U19 to escape both top-bank controls. Require all its transfers
to meet the 5 mm screen. Moving the worst T3 gate transition away
from the board edge costs two vias and about 12 mm of track, but
removes a 38.70 mm return distance.

Compare the same [programmable control](ci-program.md) after cleanup
and before stitching for the track and via deltas. Include the local
recovery contacts in PC3 lengths. Screen all 16 reset nets after fill.

| Measurement                           |     U129 |   Local |
| ------------------------------------- | -------: | ------: |
| Added placements                      |        1 |      16 |
| Added track (mm)                      |  1529.44 |  853.65 |
| Added vias before stitching           |      127 |      70 |
| Total board vias after stitching      |     2593 |    2517 |
| Total PC3 copper (mm)                 |  1148.63 |  182.69 |
| Longest PC3 net (mm)                  |   200.55 |   31.65 |
| Longest gate or driver input net (mm) |   161.61 |  158.77 |
| Selector A0 net (mm)                  |   279.93 |  317.24 |
| Reset transfers beyond 5 mm           | 92 / 144 | 39 / 70 |
| Worst return distance (mm)            |    19.18 |   20.22 |

Prefer local sinks for qualification. They shorten the weakly biased
PC3 nets and remove the shared clamp. The trade is 15 more placements,
a longer A0 route and a slightly worse maximum return distance.
Of the 39 misses, 19 sit on PC3 and 20 on gate drives.
Check selector settling before attach. Both variants pass KiCad DRC
and connectivity. Both fail the separate return check. Hold fabrication.

The [local capture](../design/x035_local.py) reuses the
[2N7002](../datasheets/2N7002/notes/facts.md) from the two button
overrides on each of T1, T3, T5 and T7. Its 5 V and 10 V resistance
limits leave 3.3 V operation unqualified. Evaluate the
[FDV301N](../datasheets/FDV301N/notes/facts.md) across all 16 sinks.
Check 595 VOH at minimum supply, gate undershoot, off-state leakage,
false turn-on and release through 47 kΩ when OE floats. The
[AO3400A](../datasheets/AO3400A/notes/facts.md) gives lower resistance
but loads the gates more heavily. Keep the eight AO3401A high-side
tile power switches separate. The mask test assumes ideal switches.

```sh
uv run python -m boards.ci.x035_local_route build/local
uv run pytest -q 'tests/test_x035_program.py::test_programmer[local]'
uv run python -m boards.ci.emc --x035 build/local/ac-local.kicad_pcb > build/local/returns.json
```

### Local reset transfer capacitors

Compare the same local reset nets with 18 extra 100 nF 0603 capacitors
on the front. A ground via alone cannot bridge In1.Cu ground to In2.Cu
3V3. Each [trial site](../design/x035_local.py) gets a 1 mm escape to
each plane. Keep the signal routes, scan order, pin map and 5 mm screen
fixed. The [return check](../boards/ci/return_transfer.py) measures the
farther pad of the nearest eligible capacitor. It cannot bound impedance.

```sh
uv run python -m boards.ci.x035_local_route build/returns --returns
kicad-cli pcb drc build/returns/ac-returns.kicad_pcb
uv run python -m boards.ci.emc --x035 build/returns/ac-returns.kicad_pcb > build/returns/returns.json
```

KiCad reports 2551 vias after fill, up 34 from the local control.
Of 70 reset transfers, 12 remain beyond 5 mm, down from 39.
Nine serve PC3 and three serve gate drives. The worst is the T5 gate
at (160.9, 152.45) mm, 19.59 mm from the farther bypass pad. Reserve
space near the repeated PC3 escapes and move the remaining gate
transitions before adding more capacitors. The return check exits 1.

Use this as a placement comparison only. The trial adds 1.8 µF to the
always-on rail. Include that charge in the USB startup budget before
carrying any sites into a new capture. Retain the control as the default.

### Integrated reset routes without extra parts

Keep the [5 mm screen](ci-layout.md#single-ended-return-paths) on the
[default-off fixture](scan-dvi.md#default-off-layout). The rule estimates
where return current can change planes. It cannot tell whether a gate
switches or PC3 sees a valid reset pulse. A slow command rate still
allows a fast driven edge. Prioritize the long 595 gate traces and
simultaneous transitions. Check the shorter PC3 lines for pickup when
released and for discharge current on assertion.

Move four existing front-side 100 nF parts. C161 stays near T1, C165
serves T2, C166 serves the T3/T4 gate escapes, and C169 serves both
sides of the T6 reset switch. Keep C160 at the flash. Reroute the
T1/T2/T6/T7 drains and T2/T6 gates. The placement map, fitted input
capacitance and serial order stay fixed.

| Routed measurement        | Original integrated |   Revised |
| ------------------------- | ------------------: | --------: |
| Gate changes beyond 5 mm  |             20 / 46 |   16 / 44 |
| PC3 changes beyond 5 mm   |             19 / 24 |   11 / 24 |
| Longest transfer distance |            20.22 mm |  19.80 mm |
| Total gate copper         |           737.37 mm | 732.38 mm |
| Total PC3 copper          |           182.69 mm | 184.54 mm |

Reject the alternate C161 position near T0. It leaves 26 misses but
puts the T1 gate change 41.42 mm from the nearest eligible bypass.
The selected board has no plane gaps. All 27 remaining misses serve
reset. Even including fitted 1 µF parts across the same planes leaves
27\. The return screen still exits nonzero.

Use the [vendor models](fdv-gates.md#models-and-replay) with the fitted
gate loads. Sweep extra loop inductance at **every** signal via to test
sensitivity. No conversion from millimetres to inductance is assumed.
The nominal via model remains in all three runs.

```sh
board=build/integrated/ac-integrated.kicad_pcb
for n in 0 2 5; do
    python -m boards.ci.sink_gate "$board" hc.zip hc595.ibs --integrated --extra-via-nh "$n" >"fall-$n.csv"
    python -m boards.ci.sink_gate "$board" hc.zip hc595.ibs --integrated --extra-via-nh "$n" --enable >"enable-$n.csv"
done
```

Filter the nets column for RESET_ASSERT to retain single and shared
package cases involving resets. A negative gate swing on release
does not imply a reset on another tile. Use the
[quiet output masks](x035-usb.md#u28-quiet-outputs) with the same flags
to look for positive excursions on other gates.

On board `4040b2e89869`, 88 cases per edge and inductance include a
reset gate. The lowest enabled high at 100 ns is 2.913 V with nominal
vias, 2.914 V with 2 nH added per barrel and 2.915 V with 5 nH.
Driven lows settle below 1 mV by 100 ns. The minimum gate voltage
falls from −0.968 to −1.206 and then −1.685 V.
The last case drives T1, T2 and T7 together on U19.
A separate 5 nH falling-edge stress sweep on the original integrated
board fails to converge. Do not infer an upper bound.

For U28 mask 7, the quiet T6 reset gate peaks at 0.345 V on driven
release, 0.325 V with 2 nH added and 0.304 V with 5 nH added.
Across all masks the largest quiet excursion on any gate is
0.350 V on T5 button A. The model
omits drain feedback, adjacent coupling and local source movement.
It supplies no PC3 pulse or EMI evidence. Keep the no-extra-parts
layout for qualification. Scope T5/T6 gate to source and PC3 to
local ground through mask 7, all outputs falling, OE release and
RUN. Check T2 during simultaneous U19 switching. Look for unwanted
resets and confirm intentional pulses at the MCU.

### Protected prototype waiver

Accept the 27 known reset reference changes for supervised prototype
bring-up on the protected X035 fixture. Keep the 5 mm screen and its
nonzero exit status. The [board test](../tests/test_x035_efuse_route.py)
allows 16 gate and 11 PC3 exceptions only at the listed vias and within
their reviewed distances. A resolved finding can disappear. A new site,
a longer detour or a missing bypass requires review. Plane gaps, missing
connectivity and the cable-side findings remain outside this waiver.

Reset is intermittent. The earlier gate sweeps above show settling
by 100 ns and small quiet-gate excursions in the cases modeled. Fast
edges and negative excursions remain concerns. The screen measures
geometry and the sweeps omit PC3 and EMI. Retain the existing routing
and capacitance for this build. Before wider use, run the T2/T5/T6
scope checks above. Reopen the layout on unexpected resets, missed
commands, excessive pin excursions or a driver or stackup change.
