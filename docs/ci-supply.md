# CI supply screen

Run `python -m design.ci_supply` in the dev shell. The JSON reports signed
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
for the fitted C6186. The model checks the regulator value and wiring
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

Run without a file to get `capture_sha256` and the twelve names in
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
The [ceramic output capacitor](../datasheets/AMS1117/notes/quirks.md)
still requires a supported stability solution or a reviewed rework
plan with load-step limits. Verify the complete populated rail.
