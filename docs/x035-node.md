# Can two ports replace the bypass?

Bypass study for the [selected node family](../DESIGN.md#5-mcu-platform)
using the [G8R6](../datasheets/CH32X035/notes/facts.md).
Keep the CI bypass as a control. Test the topology independently of
the MCU and line coding.

## Treat a failed node as two cable ends

Each connector already has a wire in each direction. Terminate both
at a local full-duplex port. Keep the existing cable and continuous
power copper. The supervisor owns both ends of the resulting chain.

```text
supervisor L ⇄ 1 ⇄ 2 ⇄ 3    × 4 ×    5 ⇄ 6 ⇄ 7 ⇄ 8 ⇄ supervisor R
                  last left          last right
```

On loss of closure, expire outstanding transactions. Probe increasing
distances from each port with one request in flight. A relay forwards a
request out the other port and returns its matching reply toward the
requester. Only the addressed node turns the request around. A timeout
ends the search on that side for this pass. Compare the discovered IDs
with inventory. A cable cut should leave all eight IDs, a silent node
seven. Retain sequence, identity and replay checks across port changes.

Once mapped, consider sending one slotted command train per branch with
a supervisor-assigned last node. That node starts the return train and
each relay fills its own telemetry slot. This avoids polling every node
separately during steady degraded operation. A stale endpoint or missing
return forces rediscovery. Test sample skew and the latch deadline before
replacing normal circulation. Independent ports eliminate RX scanning,
but require arbitration when the physical loop heals.

### Evidence and limits

In a local extension of the [packet model](https://github.com/kristofferkoch/oparroy/pull/165)
at commit `fde106a`, set the cable cut outside the chain and replace
one node's accept method with an unconditional drop. Probe and write
by ID from both ends. Require fresh telemetry and exactly the other
seven positions. Eight failed positions × 256 initial RX selections
gave 2,048 successes. Disabling B lost coverage in every case.
This uses the V003 scanning assumptions. The topology benefit is
independent of the X035. The model starts between transactions.

A stuck driver must occupy only its adjacent receiver. Bound receive
work per port, drop malformed traffic before forwarding, cap length and
hop count and test continuous garbage during a valid exchange. A valid
but forged reply is a separate fault. Neither a watchdog reset nor a
CRC guarantees containment. A rail short, phantom powering, or a failed
MCU driving its input pads can defeat the model. Measure unpowered
clamp and supply currents with both neighbours transmitting.

The existing hardware can bridge a silent node on A independently of
firmware. Removing it loses that path, the independent TX brake and
some two-fault coverage. It also eliminates the slow select transition
and the two-span analog path. Each surviving link drives one cable.
A second cut can isolate a healthy island. Retain an internal watchdog
for local restart and require safe payload outputs during reset.

## Placement budget

Counted from the [plain node](../tests/golden/oparroy-node.net).
Exclude four bare test pads and two unpopulated footprints. Include
both connectors. Assume unchanged decoupling and no added bias parts.

| Candidate                                 | Fitted | Change                                 |
| ----------------------------------------- | -----: | -------------------------------------- |
| Captured V003                             |     29 | Baseline                               |
| Either MCU, no bypass, external reference |     22 | Remove C3, C4, D5, R12, R13, U2 and R6 |
| G8R6 with direct digital RX               |     20 | Also remove R7 and R8                  |

The nine deletions remove 23 soldered terminals. QSOP28 adds eight
over TSSOP20, leaving 15 fewer terminations per node before any new
parts. This is an assembly count. Reliability depends on fault rates,
shared failure modes and recovery time. Keep the four 470 Ω resistors,
four TVS parts, two supply capacitors and four diagnostic LEDs with
their three resistors. Count external pulls or extra decoupling if
measurements require them.

## Port experiment

Try [USART2 and USART3 with four DMA channels](../datasheets/CH32X035/notes/ports.md).
On the left connector, RX_A goes to PA3 and TX_B comes from PA2.
On the right, RX_B goes to PB4 and TX_A comes from PB3. The same
cable joins A to A and B to B. Keep PC18/19 for debug. The [pin allocation](../design/x035_pins.py)
uses 15 of 26 physical GPIO including reset, BOOT and both debug wires.
It carries the V003 demonstrator functions, including USART1 debug TX
and two LED outputs. PA3 trains with TIM2 CH4 before USART2 reception.
Use CPU reads for training and the potentiometer. Reserve DMA1 channels
2, 3, 6 and 7 for the two links. Run `uv run pytest tests/test_x035_pins.py`
to check the emitted channels and [package aliases](../datasheets/CH32X035/notes/quirks.md).

Use local 3.3 V buttons only. The allocation makes no 5 V terminal
claim. Verify the stock board wiring before enabling outputs. The CI
SWIO mux alone cannot supply the second debug wire. Leave the V003
tree intact and use a separate two-wire probe for this experiment.

At 1 Mbaud 8N1, each direction carries 800 kbit/s before headers and
CRC. Four continuously busy streams move 400,000 bytes/s with byte
DMA. Dual PWM period/high capture and two compare streams would need
4.8 million transfers/s at 800 kbit/s. Transfer counts omit bus width
and CPU cost. UART changes idle polarity, framing, discovery and latch
timing. A 32-byte packet takes 320 µs per hop if buffered whole.
Eight hops take 2.56 ms one way before processing. Use that as a
degraded-mode reference, not a normal-mode throughput claim.

### MCU capture

Run `uv run python -m design.x035_core > core.net` in the dev shell.
The [MCU block](../design/x035_core.py) derives one symbol pin per
[physical QSOP28 lead](../datasheets/CH32X035/notes/ports.md#g8r6-package-and-payload).
Joined GPIO names share one lead. The eleven unassigned leads produce
unconnected-pin warnings. The [package test](../tests/test_x035_core.py)
compares the pin list with the stock QSOP footprint and checks all
seventeen exported connections after flattening.

Use `X035Symbols(libraries)` as the parent circuit's symbol table and
instantiate `X035Core()`. Bind `sdi_clock` and `sdi_data` separately from
`debug_tx`. The parent supplies power, decoupling, reset, BOOT bias,
payload and cable interfaces. The four UART ports end at the MCU.
[Qualify isolation](../datasheets/CH32X035/notes/ports.md#power-and-disconnected-neighbours)
before connecting live neighbours.

### Local node capture

Run these commands in the dev shell to emit the annotated KiCad netlist
and matching C++ pin constants.

```sh
uv run python -m design.x035_node > x035-local.net
uv run python -m design.x035_node --header > x035-pins.hpp
```

Instantiate [X035Node()](../design/x035_node.py) with the same symbol
table as the core. Bind VDD, GND, the four UART ports, pot, buzzer and
both buttons. The remaining ports expose fixture access. The standalone
netlist assigns TP1 to VDD sense, TP2 to GND, TP3 to `sdi_clock` (PC19),
TP4 to `sdi_data` (PC18), TP5 to `reset` (PC3), TP6 to `boot` (PC17/PC10)
and TP7 to `debug_tx` (PB10). Respect the
[shared leads](../datasheets/CH32X035/notes/quirks.md) when driving BOOT.
A 3.3 V probe sources 3.3 mA through the trial 1 kΩ pull-down alone.
Check BOOT thresholds and the reset option before using the fixture.

The [indicators](../design/status_leds.py) assume 3.3 V ±3% for sizing.
Check effective capacitance of the 100 nF bypass and 10 µF bulk parts
under bias, then verify reset through supply ramps. Keep probes high
impedance while unpowered. The UART ports still need an
[interface](two-ports.md#receiver-screen) qualified for live neighbours
before cutting local power.

### Clock and cable screen

The [original UART objection](phy-analysis.md#1-line-coding-candidates)
still applies. At opposite full-temperature HSI corners the ratio
is 1.022 / 0.974 = 1.04928. With perfect start detection a slow
receiver samples the stop bit at 9.5 × 1.04928 = 9.968 fast bit
periods. Only 0.032 bit remains before a back-to-back start. At
0–70 °C the corresponding margin is 0.181 bit. Lower baud alone
does not fix fractional drift. Try per-link training over a known
edge sequence, with one timing master per link and a measured bound
on drift between training bursts. Check both directions and include
divider rounding and start detection. An idle guard after each byte
cannot protect data bits sampled early.

This standalone ngspice 45 screen uses the [cable model](cable-reach.md#1-cable-and-model)
with 30 pF per TVS, assumed 50 Ω driver and 10 pF input. Save as
`link.cir` and run `ngspice -b link.cir`.

```spice
* One 3 m span at nominal supply, no switch
Vin tx 0 pulse(3.3 0 1u 5n 5n 995n 2u)
Rout tx launch 520
Cnear launch 0 30p
R1 launch a 0.321
T1 a 0 b 0 Z0=102 TD=14.58n
R2 b far 0.321
Cfar far 0 30p
Rin far rx 470
Cin rx 0 10p
.tran 0.25n 3u
.meas tran f18 when v(rx)=1.8 fall=1
.meas tran f07 when v(rx)=0.7 fall=1
.meas tran r07 when v(rx)=0.7 rise=1
.meas tran r18 when v(rx)=1.8 rise=1
.end
```

At 3 m the falling edge crosses 1.8 and 0.7 V at 71 and 183 ns
after launch. The rising edge crosses 0.7 and 1.8 V at 30 and
102 ns. These bracket possible logic transitions. Common propagation
delay cancels in UART sampling. The crossing intervals are neither
measured jitter nor proof of errors. Sweep supply, temperature,
thresholds, opposite-wire activity, pull current and clock skew on
two independent boards.

If UART needs excessive training, keep the ratio-coded PWM and test
digital timer inputs first. Restore a shared midpoint divider if
threshold or noise margin demands it. WCH's [PWM capture example](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/OPA/CMP_TIM2/User/main.c)
uses CMP1 and TIM2 in slave reset mode. Two asynchronous streams
cannot reset the same counter independently. Prove a second counter
and DMA route before counting on dual PWM capture.

## Decision experiment

1. Keep the V003 CI board. Simulate a silent position by opening
   both directions on each adjacent span. Exercise all cuts and
   pull a cable mid-write. Record coverage, duplicate actions,
   recovery latency and stale samples. Inject garbage separately.
1. On two X035 boards test both USARTs simultaneously with unrelated
   clocks and 3 m cables. Compare byte errors and sample skew against
   PWM under the same loading. Verify idle bias after disconnects.
1. First qualify [power-off isolation](../datasheets/CH32X035/notes/ports.md#power-and-disconnected-neighbours). Only then repeat with an unpowered middle node attached.
   Check rail rise, both adjacent inputs, stuck outputs and traffic
   on the surviving branches. Keep the bypass if degraded service or
   containment misses the agreed limits.

## Reproduce the silent-node check

Use the same project Python environment as pytest. Export the pinned
model with `git show fde106a:tests/test_ring_recovery.py > recovery_model.py`
in a checkout containing that commit. Run the following beside the
exported module with assertions enabled.

```python
from itertools import product

from recovery_model import _A, _B, _Node, _Reply, _Request, _ring


class Dead(_Node):
    def accept(self, direction, packet):
        return None


for enable in (True, False):
    cases = misses = 0
    for dead in range(8):
        for inputs in product((_A, _B), repeat=8):
            ring = _ring(-1, inputs)
            ring.ring_b = enable
            ring.nodes[dead] = Dead(100 - dead, 0, inputs[dead])
            seen = []
            seq = 0
            for direction in (_A, _B):
                for hop in range(1, 9):
                    seq += 1
                    reply = ring.exchange(direction, _Request(seq, hop))
                    if reply is None:
                        break
                    index = hop - 1 if direction == _A else 8 - hop
                    node = ring.nodes[index]
                    assert reply.uid == node.uid
                    node.sample += 1
                    seq += 1
                    request = _Request(seq, hop, node.uid)
                    assert ring.exchange(direction, request) == _Reply(
                        seq, node.uid, node.sample
                    )
                    assert node.applied == seq
                    seen.append(index)
            cases += 1
            misses += sorted(seen) != [i for i in range(8) if i != dead]
    print(enable, cases, misses)
    assert misses == (0 if enable else cases)
```

## CI tile placement

[Local placement](../design/x035_tile.py) uses a 55 mm cell from the
[CI grid](ci-layout.md#placement-sketch). Rotate the whole cluster 180°
on the return row, keeping top-emitting LEDs on the front. The seven
1.5 mm square lands run reset, BOOT, reference, ground, clock, data and
debug TX from left to right on the top row. The proposed 3 mm pitch
clears the library's 2.59 mm courtyard. Confirm the mating drawing before
ordering any fixture.

[Measure the two rows](../tests/test_x035_tile.py) with
`uv run pytest tests/test_x035_tile.py` in the dev shell. With pad 1
toward pin 6 and pad 2 toward pin 7, each pad-centre span is 2.21 mm
for C1 and 4.19 mm for C2. Turning C1 end for end raises both spans
to 2.42 mm and crosses the escape order. Rotating only the QSOP moves
the C1 supply and return spans to 7.80 and 7.44 mm. These are straight
distances before routing. Recheck against the front end, scan chain,
power switching and actual supply and return copper on the complete board.
