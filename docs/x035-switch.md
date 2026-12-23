# X035 switched supply candidate

Screen **TI TPS22917DBVR** before changing the eight tiles. The
[standalone capture](../design/x035_switch.py) preserves the existing
tile bypasses and measurement shunt. It does not alter a routed pad,
scan bit or firmware header. The AO3401A still controls each tile on
the routed board.

Run `python -m design.x035_switch --netlist` for the ordinary branch.
Append `--measurement` for the shunted variant. Omit `--netlist` to
screen the turn-on and discharge assumptions. Exit 1 flags negative
margins, including the deliberate 300 Ω discharge trial.

## Footprint and polarity

Use [C2681320](https://jlcpcb.com/partdetail/TexasInstruments-TPS22917DBVR/C2681320),
Extended. The [parts table](../design/parts_db.py) records the stock
snapshot. KiCad's `Power_Management:TPS22917DBV` matches the
[DBV pin table](../datasheets/TPS22917/notes/facts.md#connections).
The SOT-23-6 replaces a three-pin pass FET. Reserve a net addition of
two capacitors per tile, 16 placements across the board.

| Pin | Signal | Trial wiring                        |
| --- | ------ | ----------------------------------- |
| 1   | VIN    | 3V3, local 1 µF to ground           |
| 2   | GND    | Ground                              |
| 3   | ON     | POWER_ON with 47 kΩ to ground       |
| 4   | CT     | 1 nF to pin 1                       |
| 5   | QOD    | Short to pin 6                      |
| 6   | VOUT   | 3V3N, through the 82 mΩ shunt on T6 |

The existing [PWR bit](scan-plane.md#3-bit-maps) cuts power on a high. This
candidate **enables on a high**. The pull-down requests all tiles off
whenever scan outputs float. Before adopting it, invert the power
semantics in the DSL and generated control map. Recheck reset-state
proofs, power-class crossings and every path that can feed a disabled
tile, including T6 measurement bias. A supervisor reset that disables
scan output also cuts power to all tiles. Do not rely on tile state
surviving independent supervisor recovery with this candidate.

## Trial sequence

1. Isolate both debug roots and stop live tile drives. Latch all
   enables low before releasing scan output disable.
1. Enable one tile. Confirm its own rail has settled and supply
   current has recovered before enabling another or driving its pads.
   Check the switched rail with the keyed fixture. The scan logic
   level alone cannot confirm regulation.
1. Remove drives before a cut. Disable the selected switch and
   keep VIN up. Check residual charge and absence of backfeed
   before restart. Abort on source collapse or unexpected scan reset.

The 1 nF [C1588](https://jlcpcb.com/partdetail/1940-CL10B102KB8NNNC/C1588)
is a 50 V X7R ±10% timing capacitor. At the
[3.6 V timing point](../datasheets/TPS22917/notes/facts.md#timing-and-isolation)
1 nF gives 3.8 ms to turn on and 1.6 ms rise, both typical. A 1.5 ms
fixed restart interval can overlap turn-on. For sensitivity, use
the faster 5 V coefficient, 900 pF effective CT, 12.12 µF load
(+20%) and 10 mA active draw. Peak demand in this calculation is
12.12 × 2300 / 900 + 10 = **40.97 mA**. This clears a 50 mA target
on paper. A 470 pF part fails it. Measure effective CT, actual
startup load and maximum slew at the intended voltage and temperature.
No guaranteed current clamp protects a shorted output.

Use a constant 321 µA cut-rail injection stress, comprising 271 µA
from the [cable trial](x035-bias.md) and a provisional 50 µA for
all other paths. Start at 3.4 V with 12.12 µF and allow 16 ms of
active discharge. On T6, including the shunt, the residual is
48.7 mV with 150 Ω QOD, 97.2 mV at 250 Ω and 136.9 mV at 300 Ω.
Only the first two meet 100 mV. The internal discharge resistance
lacks a guaranteed upper bound. Reserve external jig discharge at
the rail test pad if needed. Verify current direction and amplifier
recovery across the T6 shunt during discharge.

The reverse blocker allows a transient before it trips. A small
backfeed can still raise a floating tile rail. Check both sudden
VIN removal and a slowly collapsing source while the tile remains
charged. Include each powered cable neighbour and probe. Do not
credit the internal QOD when VIN is gone or use the reverse leakage
limit to justify leaving a signal driven through power-off.
