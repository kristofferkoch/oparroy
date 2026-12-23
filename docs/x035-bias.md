# Two-port receiver bias screen

**Keep the direct connection and the buffered candidate out of fabrication.**
The direct connection fails the power-off voltage argument. The buffered
candidate has a promising timing screen, but negative ground offset
violates the buffer's recommended input range in four simulation cases.

## Static limits

The [G8R6 port notes](../datasheets/CH32X035/notes/ports.md#power-and-disconnected-neighbours)
give the unpowered limit of +0.3 V and the 3.3 V logic-high minimum of
1.8 V. Even ignoring leakage, two 470 Ω resistors driven from 3.3 V
would need a shunt to ground of at most 94 Ω to keep a dead input
below 0.3 V. That same divider delivers at most 0.3 V to a live
high-impedance input. Reject a fixed divider.

Extend the [two-pull candidate](two-ports.md#electrical-veto) with a
10 kΩ pull on each SN74LVC2G17 output. Keep the receiver
on the local switched rail. Test each of the two paths below per port.

```text
remote TX → 470 Ω → cable → 470 Ω → gate → buffer → local RX
                                     │                 │
                                   10 kΩ             10 kΩ
                                     │                 │
                                 local GND         local GND
```

- A gate pull-down parks a disconnected link low. The live receiver
  must quarantine a continuous break. Never drive this cable with a
  pull-up from a live neighbour. With the remote TX unpowered, budget
  the full assumed 10 µA leakage through 10.1 kΩ and 940.642 Ω, plus
  100 mV ground difference. The magnitude bound is 211 mV.
- An output pull-down gives the disabled buffer's leakage a path other
  than an unpowered MCU RX. With 10 µA into 10.1 kΩ the screen gives
  101 mV. Removing this pull without bounding the external impedance
  loses the argument. A capacitor holds charge even after its source
  stops driving. This static test assumes settled voltages.

These are deliberately conditional current budgets. [TI SCES381O](https://www.ti.com/lit/ds/symlink/sn74lvc2g17.pdf)
section 5.5 specifies Ioff
at 5.5 V and zero supply. Measure total leakage including TVS, output,
unpowered pad and board across the operating envelope. Verify the rail
is held at zero. Check both signs relative to each chip's own ground.
A floating ground or a powered debug adapter defeats the simple model.

The four discrete pulls, six-pin receiver and local capacitor bring the
bare 20-part proposal to **26 fitted parts**, three fewer than the V003
baseline but one more solder termination. A four-resistor array may
reduce placements. Neither count establishes reliability.

## Reproduce the screen

Run `ninja -C build/host sim-cable-reach-tb_uart_bias`. The
[deck](../circuits/cable-reach/tb_uart_bias.cir) uses the
[3 m ribbon model](cable-reach.md#1-cable-and-model), assumed 50 Ω
source, 5 ns edges, 30 pF per TVS and 4 pF gate capacitance. Drive a
single low bit at 1 Mbaud. Sweep both 1% pull limits, ±10 µA assumed
leakage and ±100 mV ground offset. The static TX and RX replicas share
only the trial pull value, so their extrema include both tolerances.

Use the 3.0 V buffer threshold row as a reference. First crossing of
1.3 V and last crossing of 0.8 V bracket the falling edge. First
crossing of 1.3 V after launch and last crossing of 2.0 V bracket the
rise. This conservative rectangle ignores correlation of the two
thresholds. The first rising crossing of the entire record can be
ringing on the falling edge. It is not the next transmitted edge.

The maximum difference between opposite edge delays is **86.5 ns**
in the sweep. The lowest settled high is 2.900 V and highest settled
low is 0.102 V. At negative ground offset, the minimum reaches
−100.2 mV, outside the recommended range starting at 0 V. The
regression expects all four such counterexamples and all eight
completed runs. A green test preserves the finding. It grants no
hardware approval.

The model excludes driver variation, actual Schmitt propagation,
multiple threshold recrossings inside a decision window, adjacent-wire
activity, supply ramps and open ground. It does not establish 3.3 V
thresholds from the 3.0 V row. Next measure ground offset at both ends
under load, qualify input limits over the actual rail range and require
a bounded startup and discharge sequence at the TX, RX and SDI pads.

## Can a positive bias rescue the gate?

**No fixed receiver-side resistive bias passes the ±100 mV screen.**
This result uses the same DC hypotheses as the [single-span tests](../tests/test_x035_cable.py).
It covers a linear bias network tied to fixed local rails at the gate,
with a floating dead TX and zero rail held at its ground. It excludes
active switching, isolation, alternate returns and nonlinear clamps.

Replace the bias network by voltage B in series with resistance R.
Let S = 990.642 Ω include the live driver's 50 Ω, the cable and both
series resistors. Let k = R / (R + S), D be the maximum ground offset
and I the leakage magnitude concentrated at the gate. Use the 3 V
reference and the [buffer limits](../datasheets/SN74LVC2G17/notes/facts.md).

1. With TX off and positive leakage, the dead pad must satisfy
   B + IR + D ≤ 0.3 V. No current flows through the open TX path.
1. With TX on and negative leakage, the worst gate voltage for drive
   U is k(U − D) + (1 − k)(B − IR). Require at least zero for U = 0
   and at least 2 V for U = 3 V.
1. Substitute the largest possible B from the first constraint. The
   two bounds on D are L = 0.3(1 − k) − 2ISk and L + 3k − 2,
   in volts. At 10 µA the first decreases and the second increases.
   Their smaller value peaks where they meet, k = 2/3.

Even with perfect resistors and ideal output levels this leaves
**86.79 mV** at 10 µA, or exactly 100 mV with zero leakage and zero
margin. A 33 kΩ pull to 3 V and 2.1 kΩ pull to ground, each ±1%,
illustrate the tradeoff. Sweep both tolerances and both signs of
offset and leakage independently.

| Offset magnitude | Low above 0 V | High above 2 V | Dead TX headroom |
| ---------------- | ------------- | -------------- | ---------------- |
| 50 mV            | 19.4 mV       | 11.2 mV        | 47.2 mV          |
| 100 mV           | −13.9 mV      | −22.0 mV       | −2.8 mV          |

Each column takes its own worst corner. The 50 mV case only clears
these three inequalities. Measure return drop before pursuing bias
changes. Neither row qualifies the ramp, the opposite power cut,
the TX current budget or the cable eye.
