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
