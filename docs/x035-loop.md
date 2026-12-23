# Can independent LED loops survive lost ground?

**Consider this for a separate, keyed prototype only.** A dedicated
current loop per direction removes the DC path from the local supply
through a neighbour's data pin. It keeps both bus power conductors but
costs two of five ground returns. The boards still share power and
ground. The isolation applies only to the receiver inputs.

## Trial circuit

Use a fast optocoupler at each receive end. Its LED belongs electrically
to the sender. Keep the detector, its bypass and its idle-high output
on the receiver's switched supply. A lit LED must drive the output low.
Run the two directions in parallel, swapping sender and receiver for B.

```text
sender VDD → 240 Ω → wire 4 → A LED anode
sender TX_A ←──────── wire 5 ← A LED cathode    detector → remote RX_A

remote VDD → 240 Ω → wire 8 → B LED anode
remote TX_B ←──────── wire 7 ← B LED cathode   detector → sender RX_B
```

A low TX sinks current. A high TX leaves the LED dark. An unplugged
pair looks like idle high. Require fresh replies for liveness. A
receiver with no supply must tolerate continuous input light. Protect
each pair across its two conductors. **Never** put the receive-end
clamp, test probe ground or pull resistor across the barrier.

Leave pin 1 unused. Keep power on 3 and 9, ground on 2, 6 and 10.
Pins 4 and 8 are grounds in the
[existing connector](../design/segment.py). Mixing variants can ground
a feed and expose a TX to unintended current. Require incompatible
keying. With the [3 m wire model](cable-reach.md#1-cable-and-model),
the power loop rises from 0.449 to 0.535 Ω before contact resistance.
Recheck simultaneous loads and a broken ring. Each node needs two
receivers plus their bias, protection and bypass parts. This screen
selects no part and makes no change to the installed connector.

## Open contacts

Run `uv run pytest -q tests/test_x035_loop.py` in the dev shell.
The [ngspice sweep](../tests/test_x035_loop.py) groups the 512 subsets
of nine active contacts by surviving power and ground counts and the
four individual loop wires. Test all 192 groups with both drivers low,
3.3 V at the source and 3.3 kΩ local load. Disconnect the other cable.
Use 1 TΩ to represent opens and the insulation path under test.

- With either supply or return absent, the model gives less than
  1 µV across the local load. Opening either wire of a pair removes
  that direction's current. An independently powered transmitter can
  still light the LED at a dead receiver.
- Tie the A cathode to receiver ground through 6.8 kΩ as in a misplaced
  pull-down. With all grounds missing and everything else connected,
  the local load sees **0.966 V**. A signal wire carries return current.
- This compares conductive paths only. Neither insulation resistance nor
  capacitance is characterized. Test contact bounce, shorts, misalignment,
  two live feeds, transients, surge paths and both rail ramps separately.

## Current and timing trade-off

Use a [balanced pair](../datasheets/3M3365/notes/facts.md#electrical-ts-0080-electrical)
per loop, 172 Ω, 13.77 ns delay and 1.284 Ω total wire resistance.
Model VDD minus TX as a 1 µs pulse with 5 ns edges, a 50 Ω driver,
30 pF differential protection per end and 5 or 30 pF extra at the LED.
The illustrative diode uses IS = 10⁻²⁴ A, N = 1 and RS = 15 Ω.
Sweep 3.201 and 3.399 V with both 1% feed resistor endpoints.

A 470 Ω feed recrosses 2 mA on turn-on in **all eight cases**.
At 240 Ω the first and last 2 mA rises coincide, as do the first and
last 1 mA falls after release. The 1–2 mA crossing envelope spans
18.5–28.4 ns. Minimum current near the end of the low bit is 6.16 mA.
Peak LED current reaches 8.45 mA and reverse swing reaches 177 mV.
Check GPIO sink current, voltage and switching limits independently.

A candidate must work at the actual low-bit current, reject idle leakage
and fit optical delay spread, output slew and jitter into the remaining
110 ns of the [provisional allowance](two-ports.md#independent-link-clocks).
The assumed thresholds, diode and pair capacitance provide no such
guarantee. Check the changed cable geometry, repeated patterns and
temperature and ageing limits before committing to this interface.
