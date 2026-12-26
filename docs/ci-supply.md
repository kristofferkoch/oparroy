# CI supply screen

Run `python -m design.ci_supply --discrete` for the selected AC board.
Use `--x035` for the earlier placement comparison. Omit both flags for the hierarchical V003 control. The JSON reports signed
margins for the instrumented capture. Negative values fail. Exit 1 means
a missing load budget or a failed margin. Exit 2 rejects invalid input. Exit 0 covers only the supplied
steady-state scenario. Host permission, startup, stability and final
thermal resistance remain separate release checks.

## DC limits

The default trial puts 500 mA on 3V3, allows 500 mA input and uses the
full 4.5–5.5 V inlet and 3.2–3.4 V output windows from
[`CiPower`](../design/ci_power.py). These are stress assumptions.
The CC pull-downs cannot establish which load the host supports.

Use the [AMS1117 operating limits](../datasheets/AMS1117/notes/facts.md#electrical-quick-table)
for the V003 control C6186. The model checks the regulator value and wiring
and rejects additional VBUS consumers.

- **Current.** Add 11 mA maximum ground current to the output load.
  The trial needs 511 mA. A 500 mA source leaves at most 489 mA for
  the board. Check the 0.8 A characterized output limit separately.
- **Low input.** Subtract the drop across the worst supply and return
  loop from minimum source voltage, then subtract 3.4 V. Even with
  zero drop, the 1.1 V remainder misses the conservative full-load
  dropout screen by 200 mV and the 1.5 V operating differential by
  400 mV. Require 4.9 V at VIN for the latter screen. The 1.3 V
  dropout bound applies at 0.8 A. Failing that screen at a lower load
  leaves regulation unproven.
- **High input.** Assume zero loop drop. At 5.5 V in and 3.2 V out,
  loss reaches (5.5 − 3.2) × 0.5 + 5.5 × 0.011 = 1.2105 W, above
  the 1.2 W specification limit. With a trial 40 °C ambient and
  90 °C/W junction-to-ambient resistance, the linear model projects
  148.95 °C against 125 °C. At those assumptions the thermal ceiling
  alone allows about 384 mA. Measure the tab path and bound spreading
  on the final copper before assigning a board thermal resistance.

Use `--inlet-v MIN MAX` for a narrower source range within the declared
window. Set `--loop-ohm` to the resistance downstream of that reference
point, including both conductors and board losses. Avoid counting cable
drop twice. Vary `--source-ma`, `--ambient-c` and `--theta-ja` for each
supported supply and environment.

## Load evidence

Run the V003 control without a file to get `capture_sha256` and the twelve names in
`unbudgeted_ports`. For each operating state, use `--draws-ma FILE`
with a JSON object containing two keys.

- `capture_sha256` identifies the reviewed capture. It covers the
  solved, unannotated instrumented netlist and the supply model
  including the original voltage contracts.
- `draws_ma` maps every consumer to a minimum and maximum current in
  mA. For example, `"T0/3V3": [10, 20]` would reserve 20 mA for tile
  zero. The sum of maxima drives every current-dependent margin.

Recheck old port-only files before putting their contents under
`draws_ma`. Store the digest with the reviewed currents. Regenerating
it automatically at test time defeats the check. A switched load can
affect other tiles through scan and ring drivers, so any netlist change
invalidates the entire file. This includes comment edits. The digest
cannot detect changes outside the netlist and supply model, including
firmware, part limits, copper and host policy. Review those separately.
`--load-ma` alone runs a stress trial and leaves the ports unbudgeted.

Count each tile's switched loads under its 3V3 feed, including loads
elsewhere on that tile's 3V3N. Include the always-on switches, shunts,
scan outputs and measurement chain under their respective supply
ports. The boundary cable loops back to the board. The screen assumes
no external drain at J0 and ignores capacitor leakage. Revisit each
budget after internal changes. Port acceptance limits in the DSL
describe electrical compatibility and do not establish consumption.

The report separately counts the sixteen high-side fault legs and
watchdog defeat. With each leg switched to ideal ground, 3.4 V across
[470 Ω ±1%](../design/parts_db.py) gives an independent ceiling of
124.22 mA in total. Include those currents once, only where applicable
to the fault state. Check the actual return paths and clamp limits
before exercising faults.

Bound each host state, programming, normal operation and permitted
fault combinations. Verify startup and restart with transient analysis.
The V003 [ceramic output capacitor](../datasheets/AMS1117/notes/quirks.md)
still requires a supported stability solution or a reviewed rework
plan with load-step limits. Verify the complete populated rail.

## X035 DC budget

Run the [protected eight-tile study](x035-operating.md) for the staged
startup, operating load and U30 temperature on the selected copper.

Use the same [load file](#load-evidence) with the digest from the matching capture.
The [X035 layout capture](../design/x035_full.py) flattens the hierarchy.
The screen obtains the original voltage contracts from the power entry
and checks the actual regulator, shunts and rail connections in the flat
netlist. Each `rail:part` key counts a fitted attachment once per rail,
including connectors and logic inputs. Exclude the regulator, bypasses
and bare test pads. For probes that draw power, extend the budget first.

The [discrete capture](../design/x035_discrete.py) has 239 keys.
There are 135 on 3V3, 101 on the eight switched rails and three on
the shunt input. The earlier `--x035` board has 202 keys. Of these,
138 sit on 3V3, 61 on the eight 3V3N rails and three on the measurement
shunt input. Budget the load once at its consumer. For example, include
the MCU at `T6/3V3N:T6/CORE/U1`. Do not count the same load again in
series through QPW and RSH. Include leakage and driver currents at the
appropriate sources. Each 165 needs its separate VCC and switched sense
input contributions. Recheck all entries on a digest change.

The [MCU active numbers](../datasheets/CH32X035/notes/ports.md#power-and-disconnected-neighbours)
give 8 × 4.2 = 33.6 mA **typical** at the stated peripheral-on condition.
The [measurement amplifier](../datasheets/INA241/notes/facts.md) reaches
3.2 mA at zero sense voltage and the
[ADC](../datasheets/ADCS7476/notes/facts.md) 1.6 mA at 1 MSPS.
These examples leave the supervisor, cable drives, indicators, other
loads and operating states open. Never use typical draws as upper bounds.

Fit [TI TLV1117LV33DCYR](../datasheets/TLV1117LV/notes/facts.md#ci-substitution-trial)
on PWR/U1. Use **C15578, Extended**. The non-LV symbol supplies the pin
map only. Keep the SOT-223 footprint and both ceramics. The TI part
accepts zero ESR and avoids the V003 operating differential shortfall.
The screen rejects a value substitution or a missing input or output
capacitor. Review the assembler quote and loaded current before release.

Use `python -m design.ci_supply --x035 --loop-ohm 0.4 --load-ma 300`.
Keep 11 mA for regulator ground current as an explicit comparison
allowance. TI specifies the IQ maximum at zero load only. At the
4.5 V low corner, subtract 311 mA × 0.4 Ω, 3.4 V and the 700 mV
dropout screen. That leaves 275.6 mV. Treat this as a 25 °C screen
with the test-device caveat in the TI notes. At the 5.5 V high corner
there is no positive input surge margin. Limit the source and
measure at the pins.

Read `dc_load_ceiling_a` as the largest load clearing all DC margins
for the supplied trial. At 40 °C and 90 °C/W the junction limit
dominates at 384.3 mA with the stated allowance. A 300 mA load
projects 107.55 °C, and 500 mA projects 148.95 °C. At a 2 Ω loop
the low corner caps the load at 189 mA. These bounds assume the
source permits 500 mA. A null result rejects even zero load. The
AMS-specific 1.2 W and 1.5 V limits apply only to V003.

On routed board `0aeb7c394996`, U30 is PWR/U1. The front
`regulator-thermal-tab` fill totals 236.81 mm². Only the 224.99 mm²
polygon containing both pin-2 centres includes the tab. Eight 3V3 via
centres fall inside that polygon. Use the filled F.Cu polygon areas
and point containment in KiCad to reproduce the measurement. The other
11.82 mm² island and the internal plane need a spreading model. Do not
assign the [2500 mm² example](../datasheets/AMS1117/notes/facts.md#electrical-quick-table)
to this footprint. Check effective local output capacitance above 0.5 µF over bias, tolerance,
temperature and aging. Qualify a regulator and output network for the full
parallel ceramic bank and input range. Test populated load steps in
both directions, record VIN and 3V3 at the tab and supervisor, and
reject departures from 3.2–3.4 V, sustained ringing or reset.

## X035 restart

Run `python -m design.x035_restart`. Exit 1 flags a rail floor or
last-tile endpoint failure on the fitted switch model. The
[ngspice screen](../design/x035_restart.py) checks all eight AO3401A
paths, 47 kΩ gate pulls to ground and the T6 82 mΩ shunt. With scan
outputs disabled the pulls request **all tiles on**. Cold plug therefore
needs its own check. Nominal 3V3 capacitance is 31 µF plus eight
10.1 µF banks, or 369 µC to reach 3.3 V, before load current.

Start with a steady 3.3 V bulk bank and discharged selected branches.
Use the [single-tile switch and source assumptions](#tile-restart)
with a 0.1 µs ramp, 10 mΩ per bank and 200 mA spare after 2 µs.
The source stays available after that initial delay. Give each tile a
resistive load drawing 10 mA at 3.3 V. Include T6's shunt in series.
Observe through 2 ms after the last command. Compare ideal 50 mA
forward current limits per branch as a hypothetical hardware change.

| Trial                                           | Minimum 3V3 |
| ----------------------------------------------- | ----------: |
| One ordinary tile                               |     2.504 V |
| One ordinary tile, 100 µs ramp                  |     2.610 V |
| Measurement tile                                |     2.520 V |
| Eight together                                  |     0.922 V |
| Eight, 1.5 ms apart                             |     2.504 V |
| Eight, 1.5 ms apart, 100 µs ramp and 100 mΩ ESR |     2.617 V |
| Eight together, limited                         |     1.394 V |
| Eight, 1.5 ms apart, limited                    |     3.288 V |
| Same, 90 mA spare and half capacitance          |     3.103 V |

Spacing alone cannot protect the first restart. Evaluate default-off
switches with controlled turn-on before fab. Check the scan reset truth
table and injection paths before changing gate bias. The limited trial
shows sensitivity to available current. It cannot select a component.
`peak_a` measures combined branch current in the resistive proxy.
The deck omits actual FET saturation, USB current, input impedance,
regulator dynamics, backfeed and brownout behavior. Use the minima as
risk indicators and scope triggers only.

## Tile restart

Run `python -m design.ci_restart` in the dev shell. Exit 1 flags a
3V3 excursion below the 3.2 V DC floor. Treat that floor as a scope
trigger, not a reset threshold. The screen asks whether starting one
discharged output tile can disturb an otherwise steady rail.

Assume the other seven switches remain open, no live signals feed
the cut tile, and the existing source current exactly serves the
existing load. Count fitted `Device:C` parts directly between each
rail and ground in the solved capture. The always-on rail has 29.3 µF
including stitching and scan bypasses. Tile 4 has C1 and C2, 10.1 µF
behind [the high-side switch](instrumented-ci.md#3-per-node-power-cut--and-the-tile-rail-split).
The measurement tile has an additional shunt and needs its own path.
With no extra source current or tile consumption, charge sharing alone
gives 3.3 × 29.3 / (29.3 + 10.1) = 2.454 V at equilibrium.

The [ngspice deck](../design/ci_restart.py) starts the two banks at
3.3 V and 0 V. Sweep each capacitance independently at half and full
nominal, with 10 or 100 mΩ ESR per bank. Ramp conductance linearly
from zero to 1 / 85 mΩ in 0.1 or 100 µs. The
[AO3401A limit](../datasheets/AO3401A/notes/facts.md#electrical-quick-table-aos-ds-product-summary--electrical-characteristics)
sets the trial resistance at full drive. The ramp is hypothetical.
After 2 µs, enable a 3.3 V source through 0.1 Ω with 200 mA spare
current, ramping its contribution over 10 ns. This approximates
incremental charge delivery only. It omits the USB input network,
regulator loop, tile consumption, parasitic inductance and FET
current saturation.

All sixteen runs cross the floor. Rail minima span 1.973–2.915 V.
At nominal capacitance and 10 mΩ ESR, increasing the ramp from 0.1
to 100 µs moves the minimum from 2.470 to 2.582 V and the modeled
switch peak from 29.37 to 1.89 A. The larger peak illustrates the
limits of a resistive switch model. Neither peak predicts USB current.
Both rails reach 3.3 V within 1 mV at the 299 µs sample in every run
with the assumed spare current. This sample cannot establish actual
regulator recovery or exclude brownout cycling.

On a qualified fixture, trigger on the falling PWR gate or 3V3 falling
through 3.2 V. Record VIN, 3V3 at the supervisor, 3V3N and input
current from before the command through recovery. Check reset cause
and scan state. Resolve back-feed, source limits and regulator
stability before using the result to choose gate damping or restart
spacing.

## X035 plug and cut cycle

Run `python -m design.x035_inrush` for the
[coupled ngspice trial](../design/x035_inrush.py). Exit 1 flags a missed
rail or discharge target. Keep hot restart disabled on the routed fixture.

- Fit the eight [switched banks](#x035-restart) and local 10 µF input.
  Start with all tiles connected. Ramp the source from zero to 4.5 V
  over 1 ms through a 0.4 Ω loop, limited to 500 mA, with no reverse
  current. Count 100 mA of always-on loads and 10 mA per powered tile
  at 3.3 V as resistances. Give each 3V3 bank 10 mΩ ESR.
- Model the [TI regulator](#x035-dc-budget) as an instantaneous
  unidirectional series element. Target the lower of 3.3 V and
  VIN − 0.7 V through 0.1 Ω, clipping forward current at 1 A.
  Ramp the 11 mA ground-current allowance linearly up to 2 V VIN.
  This approximation runs through undervoltage. The device's actual
  transfer, current clamp, reverse feed, temperature and loop response
  are unknown. Numbers near dropout indicate risk only.
- Sample cold rails at 14 ms. At 15 ms open T0 or all switches.
  Credit no off-state tile load. Reconnect after 16 ms with a 0.1 µs
  conductance ramp. Check T0 below 100 mV just before reconnect.
  Check the main rail minimum from reconnect through 3 ms and the T0
  and measurement tile endpoints at 2 ms against 3.2 V.
- With no bleed or injection, T0 retains **3.281 V**. The circuit
  cannot guarantee a reset by opening the pass device alone.
  Other trials assume a **switched 250 Ω** discharge and up to
  **321 µA** feed per cut tile. This stress budget reserves 271 µA
  for the [two-port candidate](x035-bias.md) and 50 µA elsewhere.
  The model tapers the feed to zero over the last 10 mV below 3.3 V.
  Neither the discharge path nor the current cap is fitted. Confirm
  actual leakage including probe, scan and measurement paths.

| Trial                                          | Cold peak mA | Restart peak mA | VIN min V at restart | 3V3 min V at restart |
| ---------------------------------------------- | -----------: | --------------: | -------------------: | -------------------: |
| T0                                             |          500 |             500 |                3.831 |                3.006 |
| Eight together                                 |          500 |             500 |                2.109 |                1.005 |
| Eight, 100 µs ramp                             |          500 |             500 |                2.107 |                1.162 |
| Eight, half bulk and tile C, 100 mΩ ESR        |          477 |             500 |                2.395 |                0.739 |
| T0, 5.25 V, 0.1 Ω, 1 A source                  |          819 |            1000 |                5.121 |                3.006 |
| T0, 1 Ω, 250 mA existing                       |          500 |             500 |                3.776 |                2.990 |
| T0, ideal 50 mA branch limit, 10 ms inlet ramp |          243 |             230 |                4.408 |                3.278 |
| Eight, ideal 50 mA each, 1 ms inlet ramp       |          500 |             500 |                3.926 |                3.177 |

Source current hitting the ceiling leaves demand above it unresolved.
The 100 mA source trial reaches only 1.629 V at the 14 ms rail sample.
For the nominal bleed case, the residual reaches 85.9 mV. Raising
the tile capacitance 20% leaves 96.6 mV. Include initial voltage,
tolerance and all cut paths when sizing the bleed. A 100 µs switch
ramp cannot rescue the eight-tile trial. With eight fast switches,
the main rail reads 1.541 V after 100 µs but 3.282 V after 2 ms.
A final voltage alone misses the disturbance.

Reserve controlled turn-on and discharge per tile. Require a qualified
source, one-at-a-time restart and a measured power-good interlock.
Observe VIN, cable current, supervisor 3V3, 3V3N and reset cause
through startup, cut and repeated restart. Reject a source collapse,
rail below 3.2 V after regulation, incomplete discharge or reset.
The model excludes line inductance, controller UVLO, active loads,
gate charge, actual switch delays and brownout feedback. A 10 ms inlet
ramp is an external-source hypothesis, outside firmware control.
