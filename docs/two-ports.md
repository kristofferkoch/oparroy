# X035 two-port qualification

The [node MCU is CH32X035](../DESIGN.md#5-mcu-platform). Use the
G8R6 with left USART2 and right USART3 for the first prototype.
Use the [AC-coupled prototype](x035-ac.md) for qualification. The
unencoded timing estimates and DC receiver screens below are controls.
The [package and SDK study](https://github.com/kristofferkoch/oparroy/pull/169)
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

### Receive windows

The [freestanding receiver](../firmware/protocol/dual_rx.hpp) keeps one
fixed buffer per port. The scheduler supplies a trusted launch tick,
expected byte count and end event. Neither port borrows time or space
from the other. At a UART error, lost DMA entry or handover, call
`fault()` before closing the window. Excess bytes also invalidate the
window. Only a new start re-arms that port. Call `expire()` during
silence and service each live window before its 32-bit clock wraps
through a full revolution.

Close after accounting for every byte and error flag. Only an exact
length before the deadline reaches the validator, once. It must check
integrity, identity and freshness before applying any command. The
[host tests](../firmware/protocol/test_dual_rx.cpp) use the experiment's
40-byte maximum and 1,250 µs window. They compare bytes directly.
Delimiting, wire format, validation policy, DMA scheduling, forwarding
and hardware timing remain separate work.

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

## Sustained forwarding

Budget **32 wire bytes per forwarding direction** for the streaming FIFO
experiment. Start with **six received characters including sync** before
forwarding a 55-character frame. Pace launches from the supervisor's
625 µs clock and fill unused whole characters with 0x55. Strip filler
at each relay and generate it locally. Requiring the same gap on every
output would consume the slack that absorbs clock mismatch.

Run `uv run pytest -q tests/test_two_ports.py -k 'forwarding or prefill'`.
The [model](../tests/test_two_ports.py) uses the [balanced encoding](x035-ac.md#acquire-from-silence)
and the [trained clock envelope](#independent-link-clocks). It rounds
10/(1.022 × r) down and 10 × r/0.974 up to 9.622 and 10.440 µs per
8N1 character. Call these F and S. Treat every serializer independently,
even the supervisor and the return path. This overstates physically
correlated extremes. Hold rates and phases fixed through the run.

| Nodes | Characters N | Slow wire µs | Fast source gap µs | Whole fillers | Fixed prefill | Peak observed | FIFO bound |
| ----: | -----------: | -----------: | -----------------: | ------------: | ------------: | ------------: | ---------: |
|     4 |           33 |      344.520 |             26.994 |             3 |             4 |             7 |         15 |
|     8 |           55 |      574.200 |             44.990 |             5 |             6 |            11 |         27 |

**Throughput.** Each wire must finish N characters per period P, so
P ≥ N × S suffices for aligned service. A source using a fixed filler
count needs ceil(N × (S − F) / F) characters. Four fillers at the
fastest eight-node source lose 6.502 µs per frame indefinitely.
Five suffice but at the slowest source 60 × S = 626.4 µs. Use absolute
periodic releases rounded up to the next local character boundary
instead. At 625 µs even the slowest wire has 50.8 µs of average spare
time at depth eight. Any mandatory per-frame rearm time also consumes
this budget. The model charges none.

**Underrun.** For input and output character times a and b, launch
sync at least L = a + 3 µs + (N − 1) × max(0, a − b) after incoming
sync starts. This covers both the first and last character and hence
every character between. The 3 µs processing allowance overlaps
serialization. Without exact rates use L = K × a + 3 µs, where
K = 1 + ceil((N − 1) × (1 − F/S)). One fewer can underrun at S → F.
Wait for both the previous frame to finish and the next TX character
boundary. Never insert filler inside a frame.

**FIFO bound.** Number wires from 1 through H = twice the depth,
including the streaming turnaround. Without grid rounding each frame
starts at its release plus accumulated leads. On wire h the actual
start is less than h × S later. Induct over wires and frames. Rounding
adds less than S, and if the previous frame blocks launch, its finish
is already on the grid and inherits at most its previous slip since
N × b ≤ P.

At completion of input character j (zero based), its latest TX start
is at most L + h × S + j × (b − a) − a later. Earlier queued characters
start at least b apart, including across frames. Count the current
character too and round up (L + h × S + (N − 1) × max(0, b − a)) / b.
Use h = H. For fixed K the maximum occurs at a corner of the rate
box (piecewise linear in a and in 1/b). For exact rates bound the
numerator by S + 3 µs + H × S + (N − 1) × (S − F) and divide by F.
This gives 13 and 24 slots respectively with exact rates. These are
sufficient capacities. The 128-frame sweeps of alternating fast,
midpoint and slow clocks with staggered phases peak at 4 and 6 with
exact rates. Neither sweep establishes a minimum.

**Latency and implementation.** At nominal clocks even with zero grid
wait, fixed prefill costs 55 × 10 + 15 × 63 = 1,495 µs round trip at
depth eight. This exceeds the illustrative 1,250 µs window. Exact rates
give 745 µs. Pipeline cycles and check the
separate [latch constraints](#latency-and-actuation-are-different-measurements).
The FIFO counts completed RX characters until TX start, freeing ties
first. Keep separate validation and DMA storage. The [block scheduler](../firmware/x035/README.md#scheduled-ac-link-blocks)
still needs whole blocks. Measure duplex DMA contention, slot rewrite,
CRC, drift and rearm before selecting a streaming implementation.
A lost character invalidates the continuous input assumption. Abort,
discard pending output and reacquire at a fresh mark.

## Packed branch deadlines

For an aligned steady-state train, charge the established 3 µs
receive-to-output allowance per character. Treat this as a required
implementation bound covering decode and encode, streamed CRC updates,
cached slot insertion and contention with the opposite direction and
DMA. It is about 144 core cycles at nominal 48 MHz. Neither the
allowance nor the contention has been measured.

Forward command symbols with their end-to-end CRC intact. The endpoint
starts telemetry after receiving sync, using the previous validated
sequence and cached samples. On the return stream, a relay decodes
whole bytes, replaces its own four-byte slot and streams the outgoing
CRC. Conservatively wait for the incoming bytes even at the replaced
slot. Hold every symbol containing a CRC bit until the incoming trailer
has passed its checks. If a child frame is invalid, suppress the trailer
and expire the incomplete return. Otherwise a relay could turn damage
from downstream into a valid new checksum.

For output symbol index I, let J be the index of the last incoming
character it needs, with sync at index zero. A relay cannot launch
earlier than the maximum of (J + 1) × RX character time minus
I × TX character time over the whole train, plus the service allowance.
This prefill covers the tail without inserting filler inside the
packet. The [host model](../tests/test_two_ports.py) propagates the
largest launch delay at each possible output rate. The delay is a
maximum of linear functions of the individual wire times. With one
additional TX character charged per relay for grid alignment, it
suffices to test the fast and slow corners on every wire.

| Branch depth | Nominal command µs | Nominal return µs | Envelope command µs | Envelope return µs |
| -----------: | -----------------: | ----------------: | ------------------: | -----------------: |
|            2 |                243 |               319 |             264.000 |            380.320 |
|            4 |                369 |               571 |             440.700 |            717.360 |
|            6 |                505 |               833 |             645.836 |           1083.654 |
|            8 |                641 |              1095 |             868.968 |           1467.944 |

Nominal assumes 1 Mbaud and zero grid wait. Envelope uses the
independent wire bounds above and includes grid wait. Each entry
measures through the last stop bit from that branch's launch.
For a healthy 4+4 split, each branch can finish the command within
625 µs in this screen, but the envelope extends early telemetry
beyond that period. A degraded 2+6 split also exceeds 625 µs for
the longer branch's command. The depth-eight envelope exceeds the
illustrative 1,250 µs receive window even for early telemetry.
These are separate from validated acknowledgements and sustained
throughput. The screen excludes acquisition, rearming, cable transit,
destination checks after arrival and latch jitter.

Reproduce with
`uv run pytest -q tests/test_two_ports.py -k 'streamed_return'`.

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

## Latency and actuation are different measurements

At 1 Mbaud with one byte of lookahead, the eighth node receives the
last command byte at 512 µs. The pipelined return finishes at 619 µs.
If the entire equal-length response starts only after validation, the
same model gives **1,026 µs** even before charging validation time.
Do not count the pipelined telemetry as acknowledgement of this write.
Require a later response after validation to confirm the
setpoint. In a periodic train report the last applied operation.

At depths two and six, with two bytes of lookahead, both individual
branches meet the latency and first-byte screens. Immediate application
on complete reception would still spread writes from 167 to 453 µs,
**286 µs across branches**. Keep the previous validated setpoint in a
pending buffer. In this example, latching on the next cycle's first-byte
marker would give 119 µs spread, before software jitter. Require a valid
latch indication and a matching map. Discard incomplete, expired or
superseded state. A missing marker on one branch can still split the
update. Measure both branches together and specify failure semantics.

## Intermittent contacts

The [two-port experiment](../tests/test_two_ports.py) tries one
supervisor rule. On a missed round trip, stop writes. Probe from both
ends. Shorten each eligible prefix immediately and admit longer paths
only after three consecutive identical **pairs** of inventories.
Compare the final staging probes with the actual observation, even
when a longer path remains on hold. These probes assume fixed physical
order and complete round trips within a quiet discovery interval.

- One flapping span keeps the same split even with two good samples
  between failures. All eight nodes remain eligible. One directed
  open suffices to invalidate a round trip.
- Alternate cuts at gaps *i* and *j* with *i < j*. The conservative
  map withholds nodes *i + 1* through *j* indefinitely despite each
  snapshot having only one cut. Adjacent flaps cost one reachable
  node. Alternating the end cables can withhold all eight.
- Three stable snapshots recover the best split even if one cut
  persists. Budget another quiet stage and verification before writes.
  Unstable staging gives no wall-clock recovery bound.
- Lost acknowledgement leaves a write uncertain through reassignment.
  The replay test preserves an absolute setpoint but a repeated toggle
  undoes the original effect. A new parent cannot resolve that ambiguity.

### Recovery cost on synthetic traces

The [replay](../tests/test_two_ports.py) compares two policies from an
already staged healthy map. Both supervisors see returned IDs only.

- **Circulate on A with automatic bypass.** Require a full loop return.
  The [local watchdog](../DESIGN.md#4-node-watchdog--bypass) bridges one
  silent MCU after two consecutive silent slots. Assume ideal signal
  integrity across the joined spans and immediate reinsertion on reboot.
  No switch bridges an open cable. A B-only break leaves A working.
- **Reroute with independent receivers.** Use the two prefixes above.
  Compare immediate expansion with a three-probe hold. Restage whenever
  the chosen split changes, even to rebalance after repair. A working
  assignment can continue through a change outside its two prefixes.

A slot fits one full inventory and a service opportunity. Contacts stay
fixed within it. A changed assignment costs one missed slot, one drain,
one fresh inventory, one stage and one verification. Service can resume
in slot six. During staging assume each slot checks the full inventory.
A mismatch loses the ACK set even if the cut returns before verification.
Drain again and restart the stability count. Only decision probes count
toward expansion. Drain slots provide no observations.

The last three columns count **withheld node-slots** over 24 slots.
Lower is better.
The denominator counts live IDs reachable by either a two-port round
trip or an intact A loop with immediate ideal bypass. For example, two
B breaks can isolate IDs from both prefixes while A still serves them.
Exclude a silent MCU and any island unreachable by either method.

| Trace at gap 2 unless stated                         | Reachable | A bypass | Immediate | Three probes |
| ---------------------------------------------------- | --------: | -------: | --------: | -----------: |
| Healthy                                              |       192 |        0 |         0 |            0 |
| Both wires open                                      |       192 |      192 |        40 |           40 |
| B only open                                          |       192 |        0 |        40 |           40 |
| MCU 4 silent, intact cables                          |       168 |       35 |        35 |           35 |
| Two open slots, then healthy                         |       192 |       40 |        40 |           80 |
| Six open slots, then repeat two healthy and one open |       192 |      192 |       184 |           40 |
| Six open slots, then move the cut to gap 6           |       192 |      192 |        80 |          120 |

A hold avoids repeated handovers during brief repairs. After a two-slot
outage it stages the degraded split on the repaired cable, then pays
another five slots to rebalance. Moving the cut can also leave reachable
IDs waiting for expansion. Neither threshold wins on every trace.

These are illustrative slot counts. Measure probe, drain, stage, watchdog
and service times separately for each path and replay observed contact
durations before choosing a threshold. The model assumes ideal detection
at slot boundaries and makes no electrical or wall-clock guarantee.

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
| Same buffer with two additional RX pull-downs     |           26 |                                   +1 |

The [four-pull simulation](x035-bias.md) adds a discharge path at each
MCU input. It still fails the negative-offset screen. The
[split bias trial](x035-bias.md#split-bias-trial) clears that model at
3 V but exposes pull-up current into cut rails.

Counts use the [plain netlist](../tests/golden/oparroy-node.net), unchanged
protection, indicators and supply capacitors. The dual buffer introduces
a common failure point for both receive paths. It also removes the
two-span bypass load and charge-pump tolerance problem when combined
with the topology change. Compare recovery time and coverage under
fault injection before claiming greater availability.

### Receiver screen

Compare the [independent LED loop trial](x035-loop.md) for a way to
keep signal contacts out of the power return.

**Reject both variants for live power-cut tests.** The
[pin limits](../datasheets/CH32X035/notes/ports.md#power-and-disconnected-neighbours)
and [buffer limits](../datasheets/SN74LVC2G17/notes/facts.md)
leave the following gaps. Reproduce the conditional calculations with
`uv run pytest -q tests/test_x035_cable.py` in the dev shell.

Model one wire in either direction. Keep 470 Ω at each end and the
two cable TVS parts. Put a 10 kΩ ±1% pull to receiver ground after
the far resistor. In the buffered variant connect this node to 1A
or 2A, then 1Y to PA3 or 2Y to PB4. Use the MCU supply for pin 5
and bypass to pin 2. The [placement count](#electrical-veto) includes
both pulls and this bypass. The direct comparison keeps the same
bias for the calculation, adding two parts to the bare count.

- **Live TX, dead RX.** Even the weakest modeled high exceeds 2 V.
  A direct X035 input at VDD = 0 needs at most 0.3 V. Any bias
  that meets the powered high requirement fails here with a floating
  input. The TI A pin tolerates the positive cable voltage but Y has
  no proven ±0.3 V bound into the dead MCU. A current limit into
  an open circuit gives no such bound.
- **Dead TX, live RX.** Assume a floating TX, total leakage of either
  sign up to 10 µA concentrated at the pull and ground difference
  up to 100 mV. Worst absolute TX voltage is 0.101 + 0.100 = 0.201 V.
  With cable removed the same leakage gives at most 0.101 V at A,
  below the 3 V falling threshold. Negative leakage can take A below
  the recommended 0 V floor. A live low with a negative ground shift
  has the same problem. Do not count either as qualified.
- **Ramp or lost ground.** Between zero and 1.65 V the receiver lacks
  an operating guarantee. Check Y against the instantaneous MCU rails
  throughout both ramps. Without a bounded ground difference even an
  ideal zero-ohm pull cannot establish a safe remote TX voltage.
  Require a guaranteed return path or isolation. Neither case clears
  the veto.

For nominal pull R, total leakage I and absolute offset D, require
1.01 R I < min(0.8, 0.3 − D) in volts. For a 3 V ideal high through
990.642 Ω including 50 Ω assumed driver resistance, require
(3 − D − 2) / 990.642 > 2 / (0.99 R) + I in amperes. These conditions
give about 2.25–19.80 kΩ. At 25 µA the chosen pull fails. At 100 µA
no pull works. Neither TI leakage test bounds the sum of TX, TVS and
input leakage at all intermediate voltages. Distributed leakage also
adds drops across the individual resistors.

The [3 m model](x035-node.md#clock-and-cable-screen) uses a 3 V
source here, 4 pF typical input and 3 V Schmitt limits. Sweep both
signs of offset and leakage and both resistance endpoints for one
1 µs low pulse between highs. First crossings span 64.4–149.4 ns
from their respective launches. The largest sampled reversal is
123 mV rounded up, below 400 mV minimum hysteresis. Adding 3.2 ns
propagation spread gives 88.2 ns against the provisional
[120 ns allowance](#independent-link-clocks). This estimates timing
only. The TI switching test stimulus differs, the threshold row
does not cover 3.3 V and the model omits clamps, adjacent traffic,
component extremes and pattern history. Keep the 3 m eye open for
verification with the final driver and protection network.

See the [stocked optical receiver screen](x035-optical-parts.md)
for drive limits with independent current loops.

## What carries over

Keep the cable, one supervisor with two origins, scan injection,
measurement chain, fault scripts, IDs, status indicators, host tooling,
DSL and verification discipline. Preserve the V003 implementation for
comparison. Rework the node symbol and pin budget, startup and linker
map, peripheral drivers, timing checks, debug fan-out, power-domain
checks, board placement and CI fixtures for the G8R6. The CI board
can emulate broken spans. Its single-wire programming tree and V003
tiles cannot qualify a two-wire X035 board. Exercise two adjacent
links on the [X035 CI board](../DESIGN.md#6-test-board) before running the full ring.
