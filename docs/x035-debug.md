# Two-wire debug selector

The [G8R6 pin map](../datasheets/CH32X035/notes/ports.md) assigns clock
to PC19 and bidirectional data to PC18. Use one shared three-bit address
for both paths, with A0 as the low bit as in the
[existing fixture](../design/scan_plane.py). Add a separate disconnect
function. Address zero selects tile 0 when enabled. It cannot serve as
the disconnected state.

## Trace contract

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
open. This logic lives in simulation. The PCB still needs an external
interlock and accessible sense contacts.

Run `uv run pytest -q tests/test_x035_interlock.py`. The
[bench](../tests/test_x035_interlock.py) reconstructs the switch
terminals and pulls from the flattened capture. Diagnostic biases
mark clock high and data low through the selected path. The bench
samples PC19 and PC18 separately after 37.5 ns in each 50 ns phase,
including all mismatched keys, reset, scan disable and power loss.
It keeps all leaf supplies high while dropping power good to expose
stale connections. The resistive switches, diagnostic loads, gate
delays and logic thresholds test settled connectivity only.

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
