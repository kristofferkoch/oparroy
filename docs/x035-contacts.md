# X035 partial contacts

**Keep an open return off live silicon.** The
[DC screen](../tests/test_x035_contacts.py) finds a violation of the
[receiver input range](x035-bias.md) before the last return opens.
Its extrapolation beyond the input range identifies where the model
breaks down. It cannot predict clamp current or prove a safe sequence.

## Fixture boundary

Use the [IDC pin order](../DESIGN.md#3-ring-topology-and-bypass).
Isolate the opposite feed, leave UNREG (1) unused, and keep data
pins 5 and 7 connected. Switch feeds 3 and 9 and returns 2, 4, 6, 8
and 10 separately. A prefix of any break or make order is a subset
of these seven contacts. The 128 subsets cover every settled state
under the memoryless assumption. They cannot distinguish two histories
that leave different charge on the same capacitor.

Model a 3.3 V source, a remote 330 Ω load and
[3 m conductors](cable-reach.md#1-cable-and-model) of 0.642 Ω each.
Sweep each surviving return at 0.642, 10 or 100 Ω, with the same
value on all surviving returns in each run. Each TX selects its own
ground or positive rail. Each wire has 50 Ω source impedance, two
470 Ω resistors and one 10 kΩ pull to the receiving ground. Ignore
leakage, TVS and clamp conduction. Solve for the two remote rail
potentials and check current balance at both nodes for all four
drive combinations, including combinations a brownout could disable.

## Counterexamples

With pin 5 low at the source and pin 7 high at the remote end,
connect one feed and vary the last return. Ground is relative to the
source. The gate input is relative to the remote ground.

| Last return | Ground  | Remote VDD − GND | Pin 5 gate |
| ----------- | ------- | ---------------- | ---------- |
| 0.642 Ω     | 6.4 mV  | 3.287 V          | −5.8 mV    |
| 100 Ω       | 761 mV  | 2.534 V          | −692 mV    |
| Open        | 3.203 V | 96 mV            | −2.915 V   |

With both rails disconnected, drive pin 5 high and model pin 7 held
at remote ground. Two equal data paths put that ground at 1.65 V
with zero differential supply. A meter referenced to source ground
can therefore show voltage on a dead rail. With a floating output the
divider assumption fails.

Start with passive substitutes. Compare ground-first and feed-first
reconnection, the last resistive return and data-only contact.
Measure both rail potentials, differential supply and both data
currents. Include the other feed, debug returns, nonlinear protection,
charge storage and actual TX disable behavior before setting live
fault limits.
