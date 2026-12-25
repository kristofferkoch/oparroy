# Programmable CI board

Use U39 as the USB endpoint and two-wire programmer for one of eight
CH32X035G8R6s. Hold fabrication. The routed candidate gives U39 physical
access. Use the [reset bank trial](ci-reset-bank.md) for individual
PC3 control. Firmware and flashing on hardware remain open.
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

The table and assembly counts here describe `ac-program` only.
For `ac-integrated`, use the [integrated link map](#integrated-link-map)
before touching any resistors.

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

The [reset trial](ci-reset-bank.md#wiring-and-scan-mask) uses eight
of these outputs for one octal sink. Keep U39 GPIO8, GPIO9 and
GPIO23–29 free. Direct wiring adds routing beside U39 and leaves
[reset pull-downs](../datasheets/RP2040/notes/pinout.md#reset-bias-and-gpio-current)
on the tile reset lines during supervisor startup.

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

## Integrated link map

Check the paired placement map on the [default-off board](scan-dvi.md#default-off-layout).
**Do not remove R331–R333 on this assembly.** They pull down T2 RESET_ASSERT
and T3 BTN_A and BTN_B. With those parts out, the gates can float during
OE disable.

| Function                | Capture path | ac-program | ac-integrated |
| ----------------------- | ------------ | ---------- | ------------- |
| GPIO11 to TP1, 27 Ω     | Xclock       | R331       | R315          |
| GPIO12 to TP2, 27 Ω     | Xdata        | R332       | R316          |
| U128.4 to TP3, 1 kΩ     | Xenable      | R333       | R317          |
| GPIO10 pull-down, 10 kΩ | Xidle        | R334       | R318          |
| PC19 bleeds, 10 kΩ      | Xbleed0–7    | R323–R330  | R307–R314     |

## External recovery

Remove board power. Identify the assembly and verify both ends of
[the three links](#integrated-link-map) against its placement map.
Remove **only** Xclock, Xdata and Xenable before driving TP1–TP3
from an external jig. Check isolation by continuity. R1 remains
in circuit. With links fitted use those contacts only for observation.
For direct [tile recovery](ci-bringup.md#tile-recovery-and-traffic)
keep both roots open. Keep U39 SWD independent.

## Static cut paths

Run the [pad audit](../boards/ci/x035_cut.py) with the matching placement map.

```sh
python -m boards.ci.x035_cut build/integrated/ac-integrated.kicad_pcb
```

On `4a0c835237b7`, the ideal switches isolate both programmer roots
whenever OE is high or request is low. Sweep eight addresses, both OE
levels, both request levels and all 256 power masks. In 1024 of 8192
combinations the roots reach a tile commanded off. These are every
request with OE low and the selected power bit clear. The count is
a truth table. It gives no failure probability. The data leaf pulls up to its
own switched supply through 10 kΩ. Driving data high can feed that rail
even without conduction through the MCU clamps. Disarm before COMMIT
and require a fresh [attach](#attach-sequence) after OE release.

With J1 and J3 linked pin for pin and breaks passing, each of the 18
directions has a 150 Ω launch, 470 Ω receive resistor and 2.2 nF
series capacitor before the receiver gate. This blocks steady drive
through the ideal capacitor. Pulses and clamp currents still need a
[hardware check](ci-bringup.md#decisions-before-ordering).

The SHV faults bypass that protection on the transmit side. A high
shunt can reach a driver through 470 Ω plus 150 Ω. SHV_A reaches
the local transmitter. SHV_B reaches the next transmitter, including
T5/SHV_B into T6 and SUP/SHV_B into T0. T6 has no injector.
Clear shunts on both sides in a separate frame before cutting a tile.
The audit follows pad nets and selected throws. It does not bound
transients, leakage or discharge and assumes no external drive.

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
