# Programmable CI board

Use U39 as the USB endpoint and two-wire programmer for one of eight
CH32X035G8R6s. Hold fabrication. The routed candidate gives U39 physical
access. Firmware, individual reset and flashing on hardware remain open.
Follow the [bring-up plan](ci-bringup.md) and [release queue](../KANBAN.md).

## Reproduction

Run in the project dev shell.

```sh
uv run python -m boards.ci.x035_program_route build/program
uv run pytest -q tests/test_x035_program.py tests/test_x035_debug.py
kicad-cli pcb drc build/program/ac-program.kicad_pcb
```

Keep the KiCad project beside the PCB for the design rules. The
[capture](../design/x035_program.py) and [replay](../boards/ci/x035_program_route.py)
emit the board, netlist, reference map, scan JSON, `x035_scan.hpp` and
`x035_program.hpp`. Use these headers together. The V003 tap assignments
conflict with this board. The [frozen control](x035-discrete.md) keeps
its own copper and timing results.

## BOOTSEL

Press SW9 while applying power or releasing RUN. For automation close
TP96 to TP97 instead. Follow [USB recovery](ci-bringup.md#supervisor-recovery).
Both use R80, the existing 1 kΩ resistor to QSPI_SS. R81 still pulls
the flash side high. SW9 uses the [same switch](../datasheets/TS-1187A/notes/facts.md)
as the tile buttons. Keep the fixture off QSPI_SS itself.

## Programmer wiring

| U39 GPIO | Pad | Path                                             |
| -------- | --: | ------------------------------------------------ |
| 10       |  13 | Request, R334 10 kΩ to ground, U128.3            |
| 11       |  14 | Clock via R331 27 Ω to TP1 and U8.4              |
| 12       |  15 | Bidirectional data via R332 27 Ω to TP2 and U9.4 |

U128 is a 74LVC1G3157 with C171 (100 nF). High OE selects ground
on pin 1. Low OE passes the request. Pin 4 drives TP3 through R333
(1 kΩ) against R1 (10 kΩ to ground). With TP3 low, U8 and U9 select
open throws. With TP3 high, U1–U7 and U41–U47 route clock and data
respectively. R323–R330 bleed each PC19 clock to ground through 10 kΩ.
Omit duplicate bleeds from the jig. The two 27 Ω links reuse the USB
resistor value as a starting point. Qualify the edges in both directions.

The 240 × 180 mm outline has 920 sites including contacts and mounting
holes. The 15 additions are SW9, U128, C171 and twelve 0603 resistors.
Keep all [106 contacts](ci-layout.md#supervisor-recovery).

## Individual reset options

PC3 (pin 8) reaches a local test point on each tile. U39 has no direct
control on this revision. Leave PC17 BOOT independent. Verify the
[reset option and timing](../datasheets/CH32X035/notes/startup.md#reset-and-debug-access)
before driving PC3. Keep the reset pin reserved in all test images.

The 104-clock map has 88 parallel outputs across eleven 595s and
16 observation clocks. Of the 88 outputs, 79 have loads. The other
nine reach only their own pad. Read these from the routed board and
the generated scan JSON. The spare net names predate the pin swaps.

| 595 | Free package pins | TX indices in pin order |
| --- | ----------------- | ----------------------- |
| U19 | 3, 4, 5, 6        | 100, 99, 98, 97         |
| U22 | 5                 | 74                      |
| U26 | 2, 3              | 37, 36                  |
| U28 | 5, 7              | 18, 16                  |

Start with eight spare Q outputs feeding one [octal sink](../datasheets/TBD62083A/notes/facts.md).
One asserted bit grounds one PC3. Zero releases it to its local bias.
Check that a floating input releases reset when OE is high. Verify
the local pull-up before counting on just one placement. Compare
central routing with distributed sinks near the tiles. Never drive
a cut tile high from the always-powered 595. Regenerate indices after
pin optimization. With scan reset, detach debug before changing
the reset mask and test how soon RVSWD can attach after release.

A zero-placement alternative uses eight of U39 GPIO8, GPIO9 and
GPIO23–29. Preload low and switch only output enable. Release to
high impedance with pulls disabled. This permits a reset edge without
COMMIT. The [reset pull-downs](../datasheets/RP2040/notes/pinout.md#reset-bias-and-gpio-current)
remain during supervisor reset and ROM boot. Check the resulting PC3
voltage and all power sequences. Reject the direct option if it needs
firmware to establish a valid level during startup.

## Attach sequence

Give the supervisor exclusive ownership of debug, COMMIT and tile
power changes for the entire session. Reject conflicting commands.

1. Float GPIO11 and GPIO12. Disable internal pulls during handoff.
   Hold GPIO10 low. Verify TP3 low and both switches open.
1. Validate the tile number before indexing. Commit A0, A1 and A2 at TX
   indices 96, 101 and 54 respectively, preserving all other controls.
   Address zero selects T0. Confirm TP103–TP105, RUN, OE, selected
   supply and reset. A scan bit cannot prove rail voltage.
1. On a stable, powered target request attach. Check TP3,
   then start [RVSWD](../datasheets/CH32X035/notes/sdi-debug.md).
   Release the outgoing driver before turnaround. Verify UID against the
   local map before erasing. Write and read back the smoke image. Check
   all seven peers for unexpected writes.
1. On completion, abort or timeout, stop the transaction engine and
   prevent queued transfers from restarting it. Float both GPIOs and
   drop request before any COMMIT, cut or reset. Keep power on if
   disarm fails. Measure isolation and discharge on the bench and
   enforce the qualified delay before permitting a cut. Check both
   [pad voltages](../datasheets/CH32X035/notes/power-reset.md#supply-envelope)
   throughout rail decay. Require a fresh attach after cancellation.
1. Treat interrupted writes as an invalid image. Restore stable power,
   reset, reattach and confirm the UID. Erase and rewrite user flash,
   verify readback and check a fresh boot. Preserve option bytes and
   system flash. Use local recovery if attach fails.

U128 inhibits attach while OE is high. It cannot detect a failed tile
supply or latch a trip. A stale high request can reconnect on OE
release. Default to disarmed before enabling the scan outputs.
Unexpected rail loss while attached can overstress the pads. Exclude
live cuts while attached from onboard operation. The stronger
[external jig contract](x035-debug.md#trace-contract) covers a separate
fault model.

## External recovery

With board power removed, remove R331, R332 and R333 before driving
TP1–TP3 from an external jig. Check isolation by continuity. R1 remains
in circuit. With links fitted use those contacts only for observation.
For direct [tile recovery](ci-bringup.md#tile-recovery-and-traffic)
keep both roots open. Keep U39 SWD independent.

## Layout comparison

Use the [scan search](../boards/ci/x035_ac_search.py) on the new capture
and placement. Compare the placed order, shortest order and four seeds
of legal swaps per placement. Lower cost wins on the chord estimate.

| Case                   | Serial mm | Parallel mm | Crossings |    Cost |
| ---------------------- | --------: | ----------: | --------: | ------: |
| Band, existing pin map |    628.78 |     6312.94 |       599 | 9440.02 |
| Band, seed 3           |    628.78 |     6291.88 |       601 | 9422.96 |
| Offset, seed 3         |    636.94 |     6328.31 |       596 | 9461.62 |
| Inset, seed 2          |    625.01 |     6330.32 |       625 | 9500.39 |
| Wide, seed 3           |    659.97 |     6454.81 |       579 | 9582.91 |

Keep the band order, existing map and centre-fed clock. The best new
assignment saves 21.06 mm of estimated parallel length at two extra
crossings and would invalidate existing fanout. Among six permutations
of GPIO10–12, request/clock/data gives 31.63 mm total octilinear distance
to the first resistors versus 32.02–32.82 mm. The estimates exclude
obstacles. Route the local clocks through the bleed lands, move two
button paths and adjust SDI around the new ground escape. Recheck scan
timing including OE loading before release.
