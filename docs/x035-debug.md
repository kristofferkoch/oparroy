# Two-wire debug selector

The [G8R6 pin map](../datasheets/CH32X035/notes/ports.md) assigns clock
to PC19 and bidirectional data to PC18. Use one shared three-bit address
for both paths, with A0 as the low bit as in the
[existing fixture](../design/scan_plane.py). Add a separate disconnect
function. Address zero selects tile 0 when enabled. It cannot serve as
the disconnected state.

## Trace contract

For the [programmable board](ci-program.md), U39 is the probe. Follow
[external recovery](ci-program.md#external-recovery) before attaching a
common external driver. Use the [onboard sequence](ci-program.md#attach-sequence)
for commanded cuts. The following trace contract targets the external
jig with independent protection. Keep its loss-of-power tests intact.

Feed ordered [phases](../design/x035_debug.py) to `check_trace`. Record
every intermediate connection and driver change. Bit *i* of each mask
describes tile *i*. Derive `clock_paths` and `data_paths` independently
from observed connectivity. Copying the address into both defeats the
check. Driver flags indicate active output enables regardless of logic
level. `reset` means fixture reset. `power_good` requires independently
qualified tile rails.

1. Start isolated. Both probe outputs must float whenever disconnected.
   A fixture reset or loss of selected power must open both paths even
   with a stale enable. Never rely on a command arriving after a fault.
1. To change targets, disable at the old address and observe both paths
   open. Change address while disabled. Observe the new address with
   power good, reset released and enable low before making the connection.
   Require the same disarmed phase after a fault to prevent automatic
   reconnection on recovery.
1. When enabled and ready, connect exactly the addressed tile on both
   wires. A disconnected tile may drive data continuously. At the common
   line, release the outgoing data driver and observe a phase with both
   ends released before reversing direction. Clock may stay driven during
   that gap.

Run `uv run pytest -q tests/test_x035_debug.py` for both turnaround
directions, all 56 ordered address changes and all 256 power masks at
each address. The [tests](../tests/test_x035_debug.py) inject skipped
breaks, split paths, extra leaves, stale enables and overlapping drivers.

## External interlock candidate

The [X035 gates](../design/x035_clock.py) switch both roots with
`sdi_enable`. The 10 kΩ pull-down defaults to disconnect. It cannot
override a stuck driver. Keep the board isolated until the jig can
actively drive TPenable, monitor the following signals and independently
tri-state both probe outputs.

- Key the jig to one tile and strap its three-bit ID. Monitor that
  tile's TP1 (switched 3V3N) for power good. Keep the key fixed
  throughout an attachment. A commanded power bit gives no evidence
  of voltage at the device.
- Sense actual `swio_a0…2`, scan output disable and supervisor RUN.
  Require the address to match the key, scan outputs enabled, RUN
  high and qualified power good before requesting attach.
- Connect clock at TPclk and bidirectional data at the common `swio`
  node. Keep other drivers off that node. Use a common ground and
  board-referenced levels. Never source power from the probe.
- Disable probe drive and drop request **before** updating the scan
  latch. Wait for both roots to open. An address comparator cannot
  prevent transient selection during a live address change.

The [XSPICE candidate](../circuits/lib/x035_interlock.spi) accepts a
fresh request edge and asynchronously clears permission on any fault.
Returning to a valid state with request held high leaves both paths
open. This logic lives in simulation. The [contact map](#contact-map) provides the sense points.
Build and qualify the external interlock before use.

Run `uv run pytest -q tests/test_x035_interlock.py`. The
[bench](../tests/test_x035_interlock.py) reconstructs the switch
terminals and pulls from the flattened capture. Diagnostic biases
mark clock high and data low through the selected path. The bench
samples PC19 and PC18 separately after 37.5 ns in each 50 ns phase,
including all mismatched keys, reset, scan disable and power loss.
It keeps all leaf supplies high while dropping power good to expose
stale connections. The resistive switches, diagnostic loads, gate
delays and logic thresholds test settled connectivity only.

## Jig discharge screen

**Hold live cuts.** Opening both paths leaves charge on PC19. A
floating clock can violate the [X035 pad limit](../datasheets/CH32X035/notes/power-reset.md#supply-envelope)
even with instant isolation and zero leakage. Keep the jig engaged
through discharge on the discrete control. The programmable board
moves the eight bleeds to R323–R330. Fit each bleed only once.
Use one 10 kΩ ±1% resistor per tile from local
TP3 (clock) to local TP2 (ground). The existing 10 kΩ data pull
follows local 3V3N. A single resistor at the probe cannot drain
a disconnected leaf. Check the pull at both ends of a debug
transaction and verify continuity before enabling. Allow about
0.34 mA of additional clock drive at 3.3 V.

### Contact map

Use this table for the [discrete and programmable boards](ci-bringup.md#before-power).
Use the [front contact coordinates](ci-layout.md#tile-probe-and-monitor-contacts).
Global TP1, TP2 and TP3 carry probe clock, data and enable.
Each tile's **local** TP1–TP4 carry rail, ground, clock and data.
Keep the high impedance monitor for data separate from the programmer.

| Tile | Local TP1–TP4 on board | Ground centre x, y (mm) | Pitch along x |
| ---- | ---------------------- | ----------------------- | ------------- |
| 0    | TP8–TP11               | 37.5, 29                | +3 mm         |
| 1    | TP19–TP22              | 92.5, 29                | +3 mm         |
| 2    | TP30–TP33              | 147.5, 29               | +3 mm         |
| 3    | TP41–TP44              | 202.5, 29               | +3 mm         |
| 4    | TP52–TP55              | 202.5, 151              | −3 mm         |
| 5    | TP63–TP66              | 147.5, 151              | −3 mm         |
| 6    | TP74–TP77              | 92.5, 151               | −3 mm         |
| 7    | TP85–TP88              | 37.5, 151               | −3 mm         |

The [routed check](../boards/ci/x035_jig.py) follows actual copper
from the four contacts to each MCU. It checks probe roots, selector
outputs, all three address trees, shift-register disables and RUN.
The [discrete board](x035-discrete.md#reproduction) `a21231c5bcb8` gives ≥1.345 mm free radius to other footprint
boxes across 32 exposed 1.5 mm square lands. Keep barrel radius plus error ≤1.25 mm.
Use the [drawing comparison](x035-jig.md#drawing-comparison) for each
four-pin row. Include mask tolerances and keep tip radius plus error
inside the exposed half-width. Stroke, keying and compression need
the mating drawing and sample.

### External circuit trial

Use a separately powered jig. Keep the key fixed and arm only
after verified supply, ground, clock bleed and logic contact.
Inhibit the key on any contact fault. Connect neither jig rail
to a board supply. Feed TP102 only into the board-rail monitor.

1. Use a [TLV3201 DBV](../datasheets/TLV3201/notes/facts.md) on
   precision 5 V ±0.1%. Pin 5 takes power with 100 nF to pin 2
   ground. Pin 3 senses the keyed tile rail with 4.7 kΩ ±1% to
   ground, about 0.7 mA load. Pin 4 takes a divider of 18 kΩ above
   and 32 kΩ below, each ±0.1% including drift. Pin 1 feeds
   5 V tolerant interlock logic. Correct current measurements for
   the jig loads. A [TPS3808G33](../datasheets/TPS3808/notes/facts.md)
   gives only typical 20 µs assertion, too slow here.
1. Feed the [interlock](#external-interlock-candidate) into separate
   active drivers for TP3 and inverted probe permission. Budget
   50 ns after the latch and gate. Hold TP3 low with an active
   driver on faults. Require the correct board rail range on both
   logic and probe levels. Keep the actual probe outputs disabled
   until both roots settle and the mux connects.
1. Use a [TMUX1574 TSSOP](../datasheets/TMUX1574/notes/facts.md)
   at 3.3 V on pin 16 with 100 nF to pin 8 ground. Ground SEL (1),
   B throws (3, 6) and unused channels (9–14). Route probe clock
   and data to 2 and 5, then 4 and 7 to global TP1 and TP2.
   Drive active-low EN (15) high to isolate, with 4.7 kΩ to the
   jig 3.3 V for standby. The internal pull-down would otherwise
   enable the mux. Use push-pull logic for fast edges. Wait beyond
   35 µs and measure settling at the actual load before drive.

### Limits and fault tests

Run `uv run pytest -q tests/test_x035_jig_release.py tests/test_x035_route.py`.
The [ngspice trial](../circuits/lib/x035_jig.spi) and
[load cases](../tests/test_x035_jig_release.py) assume 3.35 V high
at both probe outputs relative to tile ground and a board switch
rail above that level. Fall from 3.3 V to zero in 33 µs. Before
the tile reaches 3.05 V both roots and probe switches must open,
giving 2.50 µs from the start of decay.

The divider spans 3.1945–3.2055 V. Budget 10 mV for comparator
error including hysteresis, 20 mV overdrive and +20 mV sense error.
Late detection then starts near 3.1445 V with 945 ns remaining.
Assume 100 pF sense load, 55 ns detector delay and 200 ns to
high impedance after EN changes. TI times the mux to **90%**
output, leaving the full disconnect delay unbounded. Qualify these
allocations on a ramp. Keep the comparator latched off after a trip.
Check the opposite corner for nuisance trips and allow margin
above threshold before arming.

Under those assumptions both roots open by 1.681 µs, the probe
by 1.876 µs. Lifting only the rail sense contact with the tile
powered opens both stages within 345 ns. Peak voltage above the
moving supply in the selected path gives the following results.

| Case                                       |   Clock |    Data |
| ------------------------------------------ | ------: | ------: |
| 120 pF per line, +5 µA, four 50 Ω switches |  152 mV |  215 mV |
| Same with four 0.1 Ω switches              |  216 mV |  218 mV |
| Omit clock bleed, zero leakage             | 3350 mV |  214 mV |
| 300 pF per line                            |  152 mV |  353 mV |
| +30 µA per line                            |  303 mV |  424 mV |
| 20 µs detection                            | 2147 mV | 2169 mV |
| 1 µs rail collapse                         | 1685 mV | 2312 mV |

The unclamped model shows the exposure. It predicts neither clamp
current nor survival. A delayed 2 µs mux release misses the time
limit even though the root keeps pad voltages inside the allowance.
The data pull alone at 10.1 kΩ converts 5 µA to 50.5 mV and
120 pF at 0.1 V/µs adds 121.2 mV of ramp lag. Verify total leakage
and capacitance, including switch packages, cable, probe and jig.
The auxiliary mux isolates the connector only. It cannot bound
leakage through board switches to other leaves. Board brownout,
jig loss, ground faults, arbitrary shorts, negative excursions,
contact bounce and stuck outputs remain unqualified. Do not assume
a valid power or connection indication during those faults.

## UART monitor during cuts

The [integrated board](scan-dvi.md#default-off-layout) shares the three
address bits with a third tree. U128 cannot disconnect this one. Each
address connects U39.16 (GPIO13) to one PB10 transmitter and its local
TP7. Disabling scan selects T0. The
[readback](x035-usb.md#sources-during-a-cut) checks that default path.

Keep the root passive. Before assigning the monitor or enabling the scan
outputs, call [configure_debug_rx](../firmware/supervisor/scan_pads.hpp)
and stop on failed readback. One pad write disables output even if
a peripheral requests drive, enables input and keeps the reset pull-down.
Never enable a pull-up. Reserve GPIO13 exclusively for receive. Check
[pin mux writes](../datasheets/RP2040/notes/pinout.md#uart-monitor-pad)
for changes to OD. The [host test](../firmware/supervisor/test_scan_pads.cpp)
covers all 256 prior pad bytes. The helper has no startup caller yet.

The [address sweep](../tests/test_x035_usb.py) follows the actual
[3157 throws](../datasheets/SN74LVC1G3157/notes/umw.md) for all 56 ordered
changes. With only the endpoints powered, 96 of 120 bit orders visit an
unpowered leaf if each changing bit settles once. These are possible
connections, not measured pulses or probabilities. Prefer one-bit steps
through qualified powered addresses. A T0 to T3 change can pass through
T1 or T2. If neither has power, defer the change or qualify one first.

Stopping bytes leaves an idle UART high. Release the transmitter or
hold it low while still powered. Observe the selected PB10 at TP7 before
cutting or switching onto a dead leaf. A charged common line can transfer
charge even with the supervisor output disabled. At zero VDD the
[0.3 V ceiling](../datasheets/CH32X035/notes/power-reset.md#supply-envelope)
and an [80 kΩ pull-down](../datasheets/RP2040/notes/pinout.md#reset-bias-and-gpio-current)
give a 3.75 µA total DC source budget in an ideal closed path. This
excludes transients and gives no bound on a disconnected leaf. Check
the PB10 to VDD difference on every affected tile through RUN, OE,
address skew and abrupt loss of power. Keep live cuts on hold pending
those measurements.

## Hardware evidence still needed

Use the [fitted UMW limits](../datasheets/SN74LVC1G3157/notes/umw.md)
within their stated load, supply and temperature ranges.

- Two root switches with simultaneous select transitions can differ by
  up to 5.1 ns on enable and 3.8 ns on disable under the data sheet
  conditions. Include select skew and actual loading. Wait for the
  slower path to settle before driving either wire. Measure both
  turnaround directions with the intended probe through all four
  switches per wire. Verify the outgoing driver releases before the
  incoming driver starts.
- Trip early enough that detector, logic, driver release and root
  disconnect all finish before the rail leaves its valid range.
  Budget 5.3 ns for the switch alone under the specified conditions.
  Check short faults, contact loss, power sequencing and glitches
  between samples. Verify select slew against 10 ns/V even on release.
- Two 1 µA select leakages across 10 kΩ give 20 mV nominal where the
  leakage spec applies. This DC estimate gives no release-time bound.
  Check injection into a cut tile on both pins. The data pull follows
  3V3N and the clock has no pull. The off leakage row gives no bound
  at the rail endpoints or with the switch supply down.

Verify target reset and bad-image recovery separately on each tile
and on the keyed node jig.
