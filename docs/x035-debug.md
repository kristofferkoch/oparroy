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

## Hardware evidence still needed

This is a proposed interlock contract. The existing single-wire tree has
no such disconnect control. A phase has no assigned duration. Capture
the actual switch paths, measure disable and enable skew, bound fault
response against rail decay and check leakage and pull currents into
a cut tile. Establish the turnaround margin with the intended probe.
A sampled trace can miss shorter glitches. Verify target reset and
bad-image recovery separately on each tile and on the keyed node jig.
