# CI release review and first power

**The prototype is in production.** Use the [protected 1 MHz capture](../design/x035_delay.py)
and its [routed delay candidate](x035-delay.md) for power sequencing and scan
review. Use the [programmable board](ci-program.md) for the debug paths. The
routed PMOS boards use opposite power polarity. The
[discrete control](x035-discrete.md#reproduction) with board hash
beginning `a21231c5bcb8` lacks SW9 and the onboard programmer.
Recheck designators, coordinates and programming paths on every spin.
No bench result is implied. Track work in the [queue](../KANBAN.md).

The delay candidate is the release baseline. Keep the earlier 595 and undamped
594 boards as comparisons. Match the order files and supplier changes to this
baseline before applying its limits. Record any differences by serial.

Use the [electrical review](x035-electrical.md) for the protected 47 Ω
assembly, including the current debug links and off-rail checks.

## Schmitt prototype disposition

For board `d0fc718aa79a`, retain the copper for an attended, isolated
first article. The [assembly handoff](x035-dfm.md#five-board-prototype-handoff)
lists the supplier decisions to verify against the actual order. Keep
the hand-fit items separate.

Use [controlled startup](x035-operating.md#attended-prototype-decision)
and the [cut procedure](x035-electrical.md#attended-cut-procedure).
Check one tile first. Keep the ADC idle and exclude live fault injection.
Verify [return paths and oscillator startup](ci-layout.md#protected-delay-board)
under load before increasing traffic. Retain the SEG7 links for ordinary
operation. Leave AC tuning and traffic bypass experiments for the bench.

## First-article checks

- **How do we isolate a failed target?** U39 owns both debug wires.
  Qualify [disarm and recovery](ci-program.md#attach-sequence) before
  enabling the programmer. Keep TP1–TP3 sense-only with the links fitted.
  The [V003 assignments](../firmware/supervisor/pins.hpp) do not apply.
- **Can the host support startup?** Qualify
  [the protected inlet](x035-efuse.md) with all tiles off.
  Check the [switch defaults](../DESIGN.md#6-test-board) during plug-in,
  RUN reset, USB recovery and stale COMMIT. Measure discharge and
  backfeed before relying on power cycling for recovery.
- **What is physically isolated?** Unplugging J1 and J3 opens the
  external hop only. Break switches default to pass. With power off,
  remove **both** [SEG7 links](x035-delay.md#seg7-isolation) for
  separate T6 and T7 tests. Open the other adjacent breaks too.
  Verify residual voltage and current on every unpowered neighbour.
  The [AC fixture](x035-ac-board.md#board-boundary) omits traffic bypass.
  Reserve one board for a wired modification if bypass tests become
  necessary. Holding the MCU in reset stops watchdog excitation.
  The resulting low select reaches PB7 and the observation register
  without connecting RX to TX. Review the [cut cases](x035-ac-cut.md)
  before driving a neighbour.
- **How do we recover from scan faults?** Check the
  [guarded 1 MHz scan](x035-delay.md) with serial delays and receiver damping.
  Close same-edge hold, COMMIT, clear and slow sense input margins on final
  copper. Apply the [scan stress checks](x035-delay.md#first-article-scan-stress)
  on the first article. Keep a means to force U39 reset and
  independently isolate debug without a working scan.

Before signing off, close the [rail budget](ci-supply.md#x035-dc-budget) and
final-candidate U30 thermal model. Define regulator stability and load-step
acceptance limits. Review the oscillator, AC link stress, supply-cut sequencing
and [assembly outputs](ci-layout.md#final-pcb-markings). Rebuild with the
selected DSL. Check return paths, pad parity, DRC, BOM, placements, mask, drill
slots, connector fit and fixture drawings against one board hash. Archive the
matching scan header, parts and plots. Measure populated temperatures,
regulator stability and supply cuts during first-article bring-up.

## Before power

1. Record serial, PCB hash, fitted options, jumper state, supply limits,
   probe type and firmware hashes. Inspect orientation, exposed pads,
   solder bridges and power-to-ground resistance. Verify each contact
   by continuity with power off. **TP63 is T5 supply. Never pull it low
   to reset the supervisor.** Check [U39 recovery](ci-layout.md#supervisor-recovery)
   and [tile contacts](x035-debug.md#contact-map) separately.
1. Leave external links and programmers disconnected. Keep TP3 low.
   Use a single current-limited, monitored USB source with a data path.
   Establish a permitted limit for the actual population before connecting
   a host. No parallel VBUS or probe supply. For a supervisor-only assembly trial, omit
   the tile loads and pass devices and check residual rail drive. On a populated
   TPS22919 board verify all eight rails stay off. Budget for all tiles
   from plug-in on the PMOS control.
1. Hold U39 RUN low with an open drain after verifying isolation.
   Scope J2 VBUS, U30 input/output, TP102, U39 core supply at C44,
   TP106 and all fitted tile rails. Check for current limiting, overshoot,
   oscillation and unexpected hot parts. Require regulated 3V3 within
   3.2–3.4 V, [core rail and startup](../datasheets/RP2040/notes/power-design.md)
   within limits and each intended switch state confirmed. Stop on a
   violation. A 165 observation bit cannot establish voltage margin.

## Supervisor recovery

Build the [USB smoke image](../DESIGN.md#supervisor-usb-protocol) in
the Nix dev shell. Use a stock RP2040 Pico for the first check. The
[shared test ID `1209:0001`](https://pid.codes/1209/0001/) permits in-house
testing only. Never manufacture, redistribute or sell devices using this ID.
The host also checks the product string `oparroy supervisor` before sending
commands. Select a board with `--serial` when several match.

```sh
cmake -S firmware/supervisor -B build/supervisor -G Ninja
cmake --build build/supervisor
# With the target in ROM BOOTSEL
picotool load -x build/supervisor/supervisor.uf2
uv run python scripts/supervisor_smoke.py
uv run python scripts/supervisor_smoke.py --reset run
# Wait for re-enumeration and compare the build ID
uv run python scripts/supervisor_smoke.py
uv run python scripts/supervisor_smoke.py --reset bootsel
picotool info
```

Check for short and aligned echoes, error recovery and the same build ID
after a cold boot. The smoke image requests 100 mA and never starts tiles.
Keep the separate [500 mA image](x035-operating.md#usb-power-commands)
for attended TPS22919 trials after individual qualification.
On the CI board verify flash compatibility and power limits first.

1. Hold SW9 while releasing TP99. Repeat with a TP96–TP97 closure
   for automation. Expect the
   [ROM volume RPI-RP2](../datasheets/RP2040/notes/flash-crystal.md#rom-usb-loading).
   Release the button or strap after enumeration. Repeat with the Type-C plug flipped.
   If both orientations fail, verify power, RUN, the strap at U39.56,
   Y1 startup and USB continuity. For one-sided failure check J2 CC
   pulls and both D pairs. Use SWD at TP98 and TP100–TP102 if USB fails.
1. Load a board-specific flash UF2 that reports a build identifier over
   USB, leaves stimulus and debug idle and keeps OE released. Verify U40
   persistence after cold start and RUN reset, then force ROM recovery
   again with valid flash. A successful ROM mount alone proves neither
   flash operation nor application USB.
1. Repeat during a supervisor-only reset. Observe R2 pulling OE high,
   ADC CS at U115.6 high, TP3 low, and actual tile gate states. Require
   no unintended shunts, drive overlap or rail collapse. Do not infer
   cleared latch contents from disabled outputs.

## Disarmed scan

On the protected board, first confirm a configured 500 mA source and
the powered image in Waiting. The [rail budget](x035-operating.md#host-and-dropout)
requires this permission even for a disarmed scan. The 100 mA image
rejects SCAN. Keep START withheld.

Run `uv run python scripts/supervisor_smoke.py --serial "$SERIAL" --scan --allow-500ma`
with external pull-ups on GPIO22 and raw COMMIT. Keep the debug wires floating and
the programming request low. The [diagnostic](../firmware/supervisor/scan.hpp)
drives only SDO and SRCLK. It shifts the same tagged word twice and
flushes zeros for 104 more clocks before releasing the pins. It samples
SDI before each rising edge. The software waits two timer ticks per
half period to allow for timer phase. Check at least 1 µs between
rising edges on the bench. A failed pin check or USB permission loss stops the scan, releases
the pins and discards the partial capture. Repeat the full startup
preflush before enabling outputs.

The [guard](x035-clear.md#pins-and-guard-logic) holds the 165s in
parallel load while GPIO22 is high. Expect raw levels and a mismatch
on a protected board. Even a matching word cannot establish latch or
power state. Use `--expect-scan-echo` only on a fixture that emulates
a 104-clock delay under clear. The first pass can contain old data.

Run `meson test -C build/host supervisor-usb supervisor-scan-pads` to
exercise the [serial model](../firmware/supervisor/test_usb.cpp).
It also models enabled transactions with a separate COMMIT after each
verified pair. The first pass of N+2 returns the earliest settled
response to N. Capturing too soon at N+1 costs another transaction.
The settling time in the test is synthetic.

## Scan without faults

1. Set up the [driver measurements](x035-delay.md#measurement-and-stop-criteria)
   before enabling scan. Use the generated [104-bit frame](scan-plane.md#x035-centre-band).
   Follow the [594 startup sequence](x035-clear.md#startup-and-programming-contract)
   through the first verified zero COMMIT. Keep tiles off and TP3 low.
   Scope GPIO22, storage clear at TP106 and the guarded clock at U23.12.
   The 165s cannot echo a test pattern with GPIO22 high.
1. With scan enabled and raw COMMIT high, shift a tagged pattern
   **without COMMIT pulses**. Sample GPIO20 before each SRCLK rising
   edge. After the first 104 samples require the GPIO19 stream delayed
   by 104 clocks. Try isolated ones, zeros and alternating bits. Scope
   U23.11 and the far loads. Stop on any slip or recrossing.
1. Shift two complete zero frames and check the second echo. Pulse
   COMMIT low and return high with SRCLK stopped. Check
   physical controls, then walk harmless address bits with TP3 low.
   Compare TP103–TP105 against all eight addresses. Verify settled
   observations in N+2 or later. Exercise reset with a benign nonzero
   word and prove stale controls cannot reappear.
1. On failure, isolate probe drive first and remove board power under
   control. Releasing OE requests all TPS22919 switches off and can
   restart cut tiles on the PMOS control.

## Tile recovery and traffic

1. On the TPS22919 board check USB configuration and available current.
   With the programmer isolated, set only the T0 `POWER_ON` bit in a clean
   frame and COMMIT. Verify its rail, main 3V3 and the other seven rails.
   Keep the other tiles off for isolated recovery. For link tests,
   [start subsequent tiles](x035-switch.md#limits-and-first-power)
   one per COMMIT, preserving the powered set. Wait for measured recovery
   before advancing.
1. Start with a powered, quiescent T0 and stable rails. Use a qualified
   WCH-LinkE or equivalent via the [local row](x035-debug.md#contact-map)
   with both roots isolated. TP8 senses supply, TP9 is ground, TP10 is
   PC19 clock and TP11 is PC18 data. Leave probe power disconnected.
   Check TP12 reset and TP13 BOOT against the
   [reset options](../datasheets/CH32X035/notes/startup.md#reset-and-debug-access).
   On tile n add 11n to each number. Verify options before driving reset.
   On boards fitted with U129 keep the reset mask zero for local
   recovery. Before automatic operation run the
   [bank checks](ci-reset-bank.md#electrical-qualification) with debug
   detached. Never drive PC3 high against an active sink.
1. Read and record UID and flash size. Program and verify the
   [smoke image](../firmware/x035/README.md) in user flash. Require
   status `0x600D0350` and stable UID words after warm and cold starts.
   Check the captures against the recorded UID with
   [the readback tool](../firmware/x035/README.md#compare-probe-dumps).
   Keep option bytes and system flash intact. Prove recovery from a
   nonresponsive test image. Repeat locally on each tile before blaming
   address selection or the common probe.
1. Qualify [both selector paths](x035-debug.md#trace-contract) with
   dummy loads first. Check reset, disarm, break before address changes,
   clock discharge and data turnaround. Confirm a cut request during
   programming leaves power on. Verify [safe detach](ci-program.md#attach-sequence)
   before a commanded cut. Read all eight UIDs through U39 and compare against
   the local map. Program one tile at a time and verify the other images
   stay unchanged. Disable the probe before any new scan commit.
1. Progress to one quiet link, both directions, two independent ports,
   then the full chain and external cable. Log rail minima, resets,
   frame errors and temperatures under load. Keep live open-return,
   fault injection and power cuts disabled until their separate
   [electrical limits](x035-ac-screen.md) and disconnect tests pass.
