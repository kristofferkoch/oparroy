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

## Eight-tile power comparison

Prototype **TPS22919DCKR with a 10 kΩ ON pull-down and local 1 µF
input bypass per tile**. This costs eight more placements in total.
Keep the adjustable switch as a fallback for excessive inrush.
The [comparison](../design/x035_power_trial.py) leaves copper and
the production DSL unchanged. Reproduce all 39 ngspice cases with
`uv run python -m design.x035_power_trial >build/power.json`.

### Hardware and default state

Replace each QPW and RPW one for one. Wire the
[fixed-slew DCK](../datasheets/TPS22919/notes/facts.md) pin 1 to 3V3,
2 to ground, 3 to its existing 595 PWR output with 10 kΩ to ground.
Leave 4 open and short 5 to 6. Feed the existing switched bank from
6, upstream of the T6 shunt. Place the new 1 µF from 1 to 2.
Check the SC-70-6 land pattern. The nearest ViaC return capacitors
are 7.2–18.7 mm from the pass FET centres in the local placement
and serve other loops. Budget dedicated parts. Removing the extra
bulk in the lumped model cannot establish local bypass quality.

Use active-high enables. A zero latch and floating outputs both
request off. At a hypothetical 10 µA sourced leakage, 47 kΩ
would give 470 mV versus a 350 mV low limit. With 10 kΩ at +5%
the estimate is 105 mV. Ignore any helpful smart pull. Check
[actual 595 leakage](../datasheets/74HC595/notes/facts.md#parallel-drive)
and ON voltage throughout ramp and RUN. The 6 V leakage row does
not guarantee start-up behaviour at partial supply. Verify loaded
high, edge excursions and OE sequencing before changing the map.
Disable scan, clear all enables and verify echo before driving OE.
Inhibit programmer and external drives before intentional cuts.
A supervisor reset cuts all tiles once OE releases. A stale latch
must never restart them. A hung supervisor still driving OE can
leave power on.

The zero-placement AO3401A alternative moves RPW to 3V3. This
requests off only with floating or high outputs. It requires all
eight power bits **high** before enabling the 595s. Test partial
supply and gate tracking separately. A passive 220 Ω bleed adds
15 mA per powered tile and contaminates current measurements.

At JLCPCB on 2026-12-24 the 1–49 unit prices give USD 0.63 for
eight [AO3401A](https://jlcpcb.com/partdetail/AO3401A/C15127),
1.01 for eight [TPS22919](https://jlcpcb.com/partdetail/TexasInstruments-TPS22919DCKR/C2149796)
or 2.92 for eight [TPS22917](https://jlcpcb.com/partdetail/TexasInstruments-TPS22917DBVR/C2681320).
The two TI parts are Extended. Add passives, setup and placement fees.

### Measured simulations

Extract the [local capture](../design/x035_local.py) with 10 µF inlet,
31.3 µF always-on, 10.3 µF per tile and 82 mΩ on T6. This supersedes
the smaller standalone bank for this comparison. Add 20% on each
tile for 12.36 µF. Keep the [inlet and LDO proxy](ci-supply.md#x035-plug-and-cut-cycle)
at 4.5 V, 0.4 Ω, 500 mA and 1 ms plug ramp. Use 100 mA existing
and 10 mA per active tile as resistances, plus each driven 10 kΩ
pull. Model 321 µA independent injection per off tile, tapered
near the main rail. No useful MCU load during cut.

Start disabled. Begin eight ramps 5 ms apart at 15 ms. Cut at
55 ms and sample the worst residual 1 µs before the first restart
after 16 ms. Restart 5 ms apart unless specified. The windows
start at effective switch edges, excluding command latency.
Measure all tile voltages 4.99 ms after the last ramp begins.
Compare against 3.2 V main and final tile floors and 100 mV off.

| Candidate                                  | Extra placements | Residual mV | Minimum main V on restart | Lowest final tile V |
| ------------------------------------------ | ---------------: | ----------: | ------------------------: | ------------------: |
| PMOS pull-up, T6 cut alone, zero injection |                0 |        3280 |                     3.282 |               3.280 |
| PMOS pull-up + 220 Ω permanent bleed       |                8 |        79.6 |                     2.450 |               3.266 |
| Same + 68 Ω supply series resistor         |               16 |        76.5 |                     3.274 |               2.161 |
| TPS22919, 24 Ω internal discharge          |                8 |         7.7 |                     3.279 |               3.280 |
| TPS22919 + 100 Ω in series with QOD        |               16 |        39.9 |                     3.279 |               3.280 |
| TPS22917, 1 nF, 150 Ω internal discharge   |               16 |        48.8 |                     3.279 |               3.279 |

The first row fails to power-cycle. Even its first staggered startup
pulls the main rail to 2.438 V. PMOS cases use a 100 ns conductance
ramp and 85 mΩ. Large hard-switch peaks depend on omitted inductance
and transistor saturation. Use the results to identify charge sharing.

Ramp a voltage ceiling at 2.7 mV/µs through 90 mΩ for TPS22919
and 2300/900 mV/µs through 160 mΩ for TPS22917. Limit the ceiling
to available rail voltage and debit all forward current from that
rail. Neither proxy captures reverse conduction, switch UVLO,
actual discharge delay, overload or regulator loop dynamics.
Changing the transient step from 10 to 2 µs moves the restart
minimum by under 3 mV for fixed, timed, pull_bleed, fixed_heavy_all
and fixed_double_all.

### Limits and first power

- **Start one at a time.** TPS22919 staged peaks are 43.3 mA per
  switch and 226 mA at the source. Starting together reaches 457 mA.
  At 250 mA existing, 1 Ω loop, half bulk and 100 mΩ ESR the main
  minimum is 3.264 V staged and 2.459 V together. TPS22917 gives
  3.264 and 2.579 V. Require measured recovery before advancing.
  Keep 5 ms as a trial interval only. Especially with larger CT,
  account for delay before the ramp and check the actual tile rail.
- **Test fast parts.** TPS22919 at 3.2 mV/µs reaches 49.4 mA on
  one branch. Twice nominal slew reaches 76.6 mA. A 20 mA tile at
  typical slew reaches 53.1 mA. Both exceed the provisional 50 mA
  goal. TPS22917 at 2.2 nF gives 24.3 mA in the slew calculation
  model. No trial establishes a guaranteed start current.
- **Check shutdown loops.** A 3 ms active cut leaves 7.9 mV fixed
  versus 690 mV timed. At 300 Ω the timed part misses even 16 ms
  (139 mV). For the fixed part at 48 Ω and 2 mA feed the 16 ms
  result is 96 mV. Measure injection and off time on every tile.
  At 24 Ω, eight local QOD paths initially sum to 1.09 A during
  forced shutdown. This is local capacitor discharge, separate from
  USB current. Probe ground bounce and reverse shunt voltage. Adding
  100 Ω per QOD drops the sum to 212 mA but leaves 124 mV at
  1 mA feed. Keep the direct connection for the first trial.
- **Qualify the source separately.** Cold peak is 328 mA at 1 ms,
  133 mA at 10 ms and source-limited at 100 µs. With a hypothetical
  100 mA ceiling up to 14 ms, 100 mA of existing loads leaves only
  2.936 V before enabling tiles. At 75 mA it reaches 3.293 V.
  Raising the ceiling to 500 mA then permits staged startup in the
  model. This timing tests headroom only. Require actual source
  permission and rail stability. Check inlet charge, measured idle
  draw, thermal headroom, partial supplies, live neighbours and
  supervisor-only recovery before ordering.

## Pot override

For planned cuts of T1, T3, T5 and T7, follow the
[separate COMMIT sequence](x035-usb.md#sources-during-a-cut).
Select the local wiper while the tile is powered and verify release.
Actively drive the affected PWM outputs low and hold them low through
the cut. Trial a 6 ms drain before cutting, concurrent across the
affected channels, as backup against a stuck selector. Tri-stating
the source leaves charge on the filter. This trial adds no parts.
The delay cannot protect against asynchronous loss of power.

Run `uv run python -m design.x035_pot_cut` to reproduce the
[stuck-selector screen](../design/x035_pot_cut.py). Each tile has
10.3 µF across its rail. Discharge through the 24 Ω QOD proxy and
10 kΩ knob, starting at 3.4 V. Keep the powered mux on the charged
filter with zero switch resistance and 1 kΩ to MCU pin 10. Use
10.5 kΩ and 120 nF as sensitivity points. A 100 mV driven low and
5 µA net leakage into the filter give a 152.5 mV floor. After 6 ms
the filter reaches 180 mV even with the ADC disconnected.

| PWM command     | Peak open pad above VDD | Peak clamp proxy |
| --------------- | ----------------------: | ---------------: |
| High            |                 3.400 V |           788 µA |
| Float           |                 3.400 V |           758 µA |
| Low at cut      |                 1.889 V |           553 µA |
| Low 1 ms before |                 0.800 V |           178 µA |
| Low 6 ms before |                 0.157 V |             0 µA |

The two columns use separate models. The open input draws no current.
The second diverts current into VDD at the
[pad limit](../datasheets/CH32X035/notes/power-reset.md#supply-envelope)
of VDD + 0.3 V to illustrate source strength. High drive still supplies
269 µA at 9.99 ms. No clamp behavior or injection allowance follows
from that limit. Verify the low voltage, leakage, filter time constant
and pad tracking on hardware. Measure pin 10 against local VDD and
ground through the cut and RUN reset. Keep the override disconnected
until power qualifies again.
