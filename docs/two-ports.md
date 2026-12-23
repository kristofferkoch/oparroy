# Two-port node decision experiment

Keep the [V003 baseline](../DESIGN.md#5-mcu-platform) as a control.
Prototype the CH32X035G8R6 with a left USART2 and a right USART3. Decide
the topology, receiver and MCU separately. The [package and SDK study](https://github.com/kristofferkoch/oparroy/pull/169)
covers the G8R6 pins, power limits and cable model. Reproduce the screens
below with `uv run pytest -q tests/test_two_ports.py`.

## One forwarding rule

Each cable already carries a full-duplex link. Each supervisor port
probes increasing distances until the round trip fails. Match replies by
factory ID. Of the two lists, choose nonoverlapping prefixes covering
the observed IDs with the shortest possible longer branch. A healthy
eight-node network splits 4+4. Monitor the unused middle link with probes
so a latent break there is visible. A one-way failure retires the entire
link for service.

Assign each ID a parent port, slot, endpoint flag and configuration
generation. Send one fixed-length train down each branch concurrently.
A relay forwards toward its child, the assigned endpoint starts the return,
and the relay inserts its own previously sampled telemetry into the return.
The first byte can start a pipelined transfer because the endpoint and
frame size are already known. Use the same rule after a cut. Preserve
both wires. Do not forward a request back to its sender as a reply.

The [model](../tests/test_two_ports.py) walks each wire in order for
a probe and reverses the path for the reply. IDs are physical positions
in the oracle. All nine cuts, 18 single-wire opens and eight silent
positions preserve round trips to every survivor. Each of 36 pairs of
cable cuts isolates the intervening island. A failed node that also
takes down a shared rail is outside this result.

## Write safety during handover

Stop service on a failed round trip. Drain both ports, inventory both
directions, then stage a fresh generation with one parent per ID.
Before sending writes, require every ID to acknowledge its generation
and parent. Probe both full lists again and restart discovery if either
changed. A repair at the middle cable changes reachability even when
the chosen prefixes stay 4+4. The model reconnects each of nine cuts
after zero through eight stage acknowledgements. It assumes quiet
staging and stable links during the final probes. Another break during
service can still interrupt a write.

For fault injection use four header bytes (kind, generation, sequence,
count), four bytes per slot (symbolic ID, action, 16-bit argument)
and CRC32. IDs stand for a verified binding to the full factory ID.
Assume delimited transfers with no generation or sequence reuse during
the experiment. Drop each byte in turn at depths one through eight.
A receiver needs the complete, intact train and its own ID in its slot
before it consumes the sequence or applies the output. A later ACK
echoes the validated command under a separate kind and checksum. A
missing reply byte leaves the outcome unknown. Expire a partial transfer
at 1,250 µs from launch, including a last byte arriving at the deadline.
This illustrative two-period bound covers the modeled 1 Mbaud streaming
round trip. Give a later ACK its own transfer window.

A reset clears the assignment. An external effect can survive it.
If node 1 toggles, loses its reply and boots on the opposite branch,
a retry with fresh routing metadata toggles it back. Reassert only
the latest absolute setpoint after checking identity. For a missing
non-idempotent result, report **unknown**, inhibit automatic retries
across resets and reassignment, and require reconciliation before
issuing another action. Safe automatic replay would require a stable
operation ID with a durable result committed atomically with the effect.
The model checks per-node integrity. Other nodes may have received a
complete train before a downstream cut.

Cut-through moves unverified bytes. Keep an end-to-end command integrity
check independent of slot rewriting. Never apply a command until the
complete train validates. A return started early can report the last
validated sequence, not success of the command still arriving. Bound
frame duration and byte count per port, expire partial frames and
quarantine a noisy input without draining it in a CPU interrupt loop.
A missing trailer, FIFO overflow, inconsistent map or CRC error must
leave the pending output invalid. These are implementation obligations.
The model does not exercise actual DMA, corrupt packets, forged valid
commands, arbitration during a reset or recovery time.

## Independent link clocks

Fix training direction by connector, independent of which branch owns
the node. Every right-facing port sends a known pattern from its own
clock. The next node measures 64 bit periods between like edges on
PA3 via TIM2 CH4 and rounds ticks per bit into USART2 BRR for **both**
directions of that one link. USART3 keeps the local nominal divisor.
The supervisor plays the corresponding role at each end. Train all
spans in parallel and switch PA3 to UART reception after a guard.
A branch reversal changes no clock roles. Never copy a rounded incoming
divisor down the chain. Confirm actual register writes and capture
routing with the [WCH driver](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_usart.c).

At 48 MHz the nominal 1 Mbaud divisor is 48. The full-temperature
oscillator corners alone can put the two ends 4.93% apart. The
calibration screen assumes at most two ticks of total interval error
including quantization, half a tick of rounding per bit and 0.5%
relative change between training and service. For nominal divisor D,
the shortest measured bit is D × 0.974 / 1.022 ticks. Bound fractional
error by (0.5 + 2/64) divided by that minimum, compound the drift,
and take the worse ratio r in either direction.

For 8N1 reserve 9.5 × (r − 1) bits for sampling drift, r/16 for
start detection and **120 ns** for differential edge delay and jitter.
Use the shortest bit period in the envelope. These are provisional
allowances. Verify the real sampling aperture, temperature slew, noise
and edge distortion after isolation. At 1 Mbaud the remaining allowance
is −151 ns untrained and +146 ns trained. Raising post-training drift
to 3% fails. Measure drift to choose the retraining interval. Avoid
periodic retraining on a schedule chosen without that measurement.

## Timing screen

Use the [existing 625 µs update and 160 µs skew reference](../DESIGN.md#2-physical-layer).
Assume eight overhead bytes plus four bytes per node each way, including
space for an integrity check. The endpoint streams the reply. For each
wire, each byte starts when both the UART is free and the requisite
incoming bytes have arrived plus 3 µs of forwarding delay. Use the
slowest byte duration in the envelope on every wire. No separate
turnaround, inter-frame gap, training, payload work or recovery cost
is charged. Skew here is the difference in first-byte arrival times
on a single branch. Actual output skew also depends on when firmware
validates and latches. Simultaneous branch launch is assumed.

| Mbaud | Ticks | Sampling reserve | 4 nodes round trip | 8 nodes round trip | 8 nodes skew |
| ----: | ----: | ---------------: | -----------------: | -----------------: | -----------: |
|     1 |    48 |           146 ns |             418 µs |             776 µs |       167 µs |
|   1.2 |    40 |            83 ns |             352 µs |             655 µs |       143 µs |
|    1⅓ |    36 |            51 ns |             320 µs |             595 µs |       131 µs |
|   1.5 |    32 |            20 ns |             287 µs |             535 µs |       119 µs |
|     2 |    24 |           −43 ns |             222 µs |             415 µs |        95 µs |

These rows assume two bytes of lookahead including the byte being
sent. At 1 Mbaud, forwarding after one byte gives 619 µs at depth eight,
leaving under 6 µs. Waiting for an eight-byte header costs 856 µs even
at depth four. Treat 1 Mbaud with slower degraded service as the first
experiment. If full-rate degraded service matters, test divisor 36 and
measure the remaining 30 µs. Missing a round-trip target does not by
itself rule out pipelining consecutive cycles. A pipelined protocol
must specify which sample and acknowledgement belong to each latch.

## Electrical veto

The X035 input absolute maximum is VDD + 0.3 V (WCH DS0 v2.3 Table 3-1).
When a tile loses supply, an idle-high neighbour can drive a near-zero
load through two 470 Ω resistors. Small current means small resistor
drop. The receive pin can exceed its limit. Local pull-ups can also
drive a dead neighbour's TX. Internal watchdog reset cannot fix either.
Never attach a live driver to an unqualified unpowered pad.

A candidate per node is a [dual Schmitt receiver with partial power-down support](https://www.ti.com/product/SN74LVC2G17),
one local bypass capacitor and two cable-side pull-downs. Power the
receiver with the MCU. Face the protected inputs toward the cables.
Avoid pull-ups that source current into an unpowered transmitter. A
disconnected UART reads a sustained break, which the receiver must
quarantine. Check worst leakage times pull resistance against the dead
TX limit. Also check ramp behaviour between zero and valid supply,
ground loss, debug lines and PVT thresholds. Partial power-down support
alone does not prove those cases. Re-run the 3 m edge model with actual
bias and hysteresis before choosing parts.

| Variant                                           | Fitted parts | Change in soldered terminals vs V003 |
| ------------------------------------------------- | -----------: | -----------------------------------: |
| Captured V003                                     |           29 |                                    0 |
| V003 without pump, switch or bridge               |           22 |                                  −19 |
| Bare G8R6 UART, electrically unqualified          |           20 |                                  −15 |
| G8R6 with six-pin buffer, capacitor and two pulls |           24 |                                   −3 |

Counts use the [plain netlist](../tests/golden/oparroy-node.net), unchanged
protection, indicators and supply capacitors. The dual buffer introduces
a common failure point for both receive paths. It also removes the
two-span bypass load and charge-pump tolerance problem when combined
with the topology change. Compare recovery time and coverage under
fault injection before claiming greater availability.

## What carries over

Keep the cable, one supervisor with two origins, scan injection,
measurement chain, fault scripts, IDs, status indicators, host tooling,
DSL and verification discipline. Preserve the V003 implementation for
comparison. Rework the node symbol and pin budget, startup and linker
map, peripheral drivers, timing checks, debug fan-out, power-domain
checks, board placement and CI fixtures if the G8R6 wins. The CI board
can emulate broken spans. Its single-wire programming tree and V003
tiles cannot qualify a two-wire X035 board. Build a small two-link
fixture before funding a full layout change.
