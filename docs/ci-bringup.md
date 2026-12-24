# CI release review and first power

**Hold fabrication.** This plan covers the [centre-fed discrete candidate](x035-discrete.md#reproduction)
with U39, U40 and U30, board hash beginning `a21231c5bcb8`.
Recheck designators, coordinates and programming paths on every spin.
No bench result is implied. Track work in the [queue](../KANBAN.md).

## Decisions before ordering

- **Who programs the eight tiles?** U39 can select a route through
  the scan chain. Its GPIO12 (pin 15) is deliberately open in the
  [capture](../design/x035_full.py). Neither common debug wire nor
  enable reaches U39. TP1 and TP2 feed U8 and U9. R1 holds TP3 low.
  A USB command to the supervisor alone cannot flash any tile.
  The [firmware pin list](../firmware/supervisor/pins.hpp) describes
  the V003 flash channel. Do not drive its tap or SWIO assignments here.
- For a **single USB cable**, reserve two free GPIOs for clock and
  bidirectional data plus a separate attach request. GPIO11 and GPIO12
  (U39.14 and .15) are adjacent candidates. Check PIO assignment and
  route feasibility. Provide mutually exclusive on-board and external
  drive, independent rail-qualified disconnect on both wires, turnaround
  and a safe way to reset and recover the target. Preserve local contacts.
  Prototype programming and verify on a stock G8R6 before committing
  copper. For an **external programmer**, qualify the keyed
  [probe and interlock](x035-debug.md#external-interlock-candidate).
  The simulated jig is not fitted. Keep independent SWD for U39 either way.
- **Who limits startup current?** Q1, Q4, Q5, Q8, Q9, Q12, Q13 and Q16
  all have 47 kΩ gate pull-downs. Disabled 595 outputs and a zero word
  both request all eight supplies on. Holding RUN low or entering USB
  recovery still powers the tiles. A supervisor reset during a cut
  can restart them together. Provide hardware default-off and controlled
  discharge if isolated startup is required. Revisit control polarity,
  reset pulls and the zero word together. A firmware delay cannot change
  the initial state. Verify [inrush and discharge](ci-supply.md#x035-plug-and-cut-cycle)
  and measure backfeed before relying on power cycling for recovery.
- **What is physically isolated?** Unplugging J1 and J3 opens the
  external hop only. Break switches default to pass. T6 and T7 share
  direct SEG7_A and SEG7_B even with the other breaks open. Define
  rework links or selective population for true single-tile operation.
  Verify residual voltage and current on every unpowered neighbour.
  The [AC fixture](x035-ac-board.md#board-boundary) omits traffic bypass.
  Settle fault coverage before ordering.
- **How do we recover from scan faults?** The [direct copper](scan-dvi.md)
  lacks series footprints. Reserve damping and probe access at both
  sources and evaluate branch damping. Close same-edge hold, COMMIT,
  OE, reset and slow sense input margins on final copper. Keep a means
  to force U39 reset and independently isolate debug without a working scan.

Before signing off, close the [rail budget](ci-supply.md#x035-dc-budget),
U30 thermal and stability checks, oscillator review, AC link stress,
supply cuts and [assembly review](ci-layout.md#final-pcb-markings).
Rebuild with the selected DSL. Check return paths, pad parity, DRC,
BOM, placements, mask, drill slots, connector fit and fixture drawings
against one board hash. Archive the matching scan header, parts and plots.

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
   the tile loads and pass devices and check residual rail drive. With all
   parts fitted budget for all tiles from plug-in.
1. Hold U39 RUN low with an open drain after verifying isolation.
   Scope J2 VBUS, U30 input/output, TP102, U39 core supply at C44,
   TP106 and all fitted tile rails. Check for current limiting, overshoot,
   oscillation and unexpected hot parts. Require regulated 3V3 within
   3.2–3.4 V, [core rail and startup](../datasheets/RP2040/notes/power-design.md)
   within limits and each intended switch state confirmed. Stop on a
   violation. A 165 observation bit cannot establish voltage margin.

## Supervisor recovery

1. Strap TP96 to TP97 and release TP99. Expect the
   [ROM volume RPI-RP2](../datasheets/RP2040/notes/flash-crystal.md#rom-usb-loading).
   Remove the strap after enumeration. Repeat with the Type-C plug flipped.
   If both orientations fail, verify power, RUN, the strap at U39.56,
   Y1 startup and USB continuity. For one-sided failure check J2 CC
   pulls and both D pairs. Use SWD at TP98 and TP100–TP102 if USB fails.
1. Load a board-specific flash UF2 that reports a build identifier over
   USB, leaves stimulus and debug idle and keeps OE released. A supervisor
   image with this behaviour still needs to be written. Verify U40
   persistence after cold start and RUN reset, then force ROM recovery
   again with valid flash. A successful ROM mount alone proves neither
   flash operation nor application USB.
1. Repeat during a supervisor-only reset. Observe R2 pulling OE high,
   ADC CS at U115.6 high, TP3 low, and actual tile gate states. Require
   no unintended shunts, drive overlap or rail collapse. Do not infer
   cleared latch contents from disabled outputs.

## Scan without faults

1. Use the generated [104-bit frame](scan-plane.md#x035-centre-band).
   Hold OE high, COMMIT high and SRCLK initially low. Shift a tagged
   pattern continuously **without COMMIT pulses**. Sample GPIO20 before
   each rising edge. After the first 104 samples require the GPIO19
   stream delayed by 104 clocks. Try isolated ones, zeros and alternating
   bits. Discard startup contents. Scope U23.11 and .12 and the far loads.
   Stop on any slip or recrossing. A slower clock leaves hold risk.
1. Flush at least 104 zeros, then pulse COMMIT low and return high
   with SRCLK stopped. Only enable via the GPIO22 open-drain sink after
   checking the zero state is safe for the fitted population. Check
   physical controls, then walk harmless address bits with TP3 low.
   Compare TP103–TP105 against all eight addresses. Verify settled
   observations in N+2 or later. Exercise reset with a benign nonzero
   word and prove stale controls cannot reappear.
1. On failure, isolate probe drive first and remove board power under
   control. Releasing OE alone can turn cut tiles back on.

## Tile recovery and traffic

1. Start with a powered, quiescent T0 and stable rails. Use a qualified
   WCH-LinkE or equivalent via the [local row](x035-debug.md#contact-map)
   with both roots isolated. TP8 senses supply, TP9 is ground, TP10 is
   PC19 clock and TP11 is PC18 data. Leave probe power disconnected.
   Check TP12 reset and TP13 BOOT against the
   [reset options](../datasheets/CH32X035/notes/startup.md#reset-and-debug-access).
   On tile n add 11n to each number. Verify options before driving reset.
1. Read ID and flash size. Program and verify the
   [smoke image](../firmware/x035/README.md) in user flash. Require
   status `0x600D0350` and stable UID words after warm and cold starts.
   Keep option bytes and system flash intact. Prove recovery from a
   nonresponsive test image. Repeat locally on each tile before blaming
   address selection or the common probe.
1. Qualify [both selector paths](x035-debug.md#trace-contract) with
   dummy loads first. Check reset, power loss, disarm, break before
   address changes, clock discharge and data turnaround. With interlock
   fitted, read all eight IDs through the selector and compare against
   the local map. Program one tile at a time and verify the other images
   stay unchanged. Disable the probe before any new scan commit.
1. Progress to one quiet link, both directions, two independent ports,
   then the full chain and external cable. Log rail minima, resets,
   frame errors and temperatures under load. Keep live open-return,
   fault injection and power cuts disabled until their separate
   [electrical limits](x035-ac-screen.md) and disconnect tests pass.
