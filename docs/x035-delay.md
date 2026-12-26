# X035 protected 1 MHz scan candidate

Generate this variant with `boards.ci.x035_delay_route`. The protected
[eFuse board](x035-efuse.md) remains available as the comparison board.
The [damping study](x035-scan-margin.md) describes the pre-layout screen.

## Implementation

Keep all 13 register positions and the existing 104-bit map. A 500-step
scan-order comparison on the control retained the 628.8 mm serial proxy
and 6882.3 mm parallel proxy. Register pin exchanges would change the bit
map. Compare passive orientations instead, keeping the resistance on the
driver side of each serial link and the shunt near its receiver. Use
individual 0402 parts so that the damping arms can follow their pins.

- Place 1 kΩ 1% and 82 pF 5% C0G on each of the twelve internal serial
  hops, including the two links ending at the 165s. Retain 68 Ω at R355.
- Add 150 Ω to each 594 SRCLK input and 330 Ω to each storage clock
  and storage clear input. Add 330 Ω to the guard input on clear.
  Fit R423 (100 Ω, 1%, 0402) at U129 pin 8 before the first clear
  branch. Keep all twelve 330 Ω receiver arms after it, including
  the programming guard. The two 165 clocks stay unchanged.
- Use two 74LVC2G17GW devices with local 100 nF bypass. Split A0 into
  independent groups of seven and five switches. Drive A1 as one group
  of six. Terminate each buffer output with 33 Ω and each downstream
  input with 220 Ω. Ground the unused input. Leave A2 direct with
  150 Ω at each of its three receivers.
- Add eleven 100 nF plane transfer capacitors at congested layer
  changes. The 98 extra placements bring the count to 1077.
  The placement and routed copper are replayed with geometry and
  signal hashes. Revisit both when changing any part or track.

The startup state machine waits at least 1 µs after each synchronous
shift, including echo verification and the final bit. A frame therefore
takes at least 104 µs. The target transport must sample before the edge,
complete the edge before returning and implement a minimum-duration
delay. Verify SRCLK and the address settling interval before granting
programming access on hardware. The repository has a host test double.

## Reproduction

Use the project KiCad libraries, Python with pcbnew, ngspice and kicad-cli.
From the repository root in the project environment run

```sh
python -m boards.ci.x035_delay_route build/delay
pcb=build/delay/ac-efuse.kicad_pcb
python -m boards.ci.scan_delay "$pcb" > build/delay/timing.json
python -m design.x035_clear_sim > build/delay/clear.json
python -m boards.ci.emc --x035 "$pcb" > build/delay/return.json
python -m boards.ci.emc --x035 "$pcb" --cables-only --max-return-ohm 5 > build/delay/cables.json
kicad-cli pcb drc --format json --exit-code-violations -o build/delay/drc.json "$pcb"
python -m pytest tests/test_x035_delay.py tests/test_x035_efuse_route.py
```

The timing screen checks component values and extracts series and shunt
branches from the generated board. For each hop use 24 data cases with
20/50/100 Ω drive, 1/5 ns ramps, 4/10 pF input loads and matched low
or high endpoints of both tolerances. Exercise 64 seeded mixed loads per
broadcast network and two additional light-launch/heavy-capture clock
cases per link. Treat the 30–70% threshold interval as uncertain. Hold
uses the earliest data crossing after an 800 ns previous bit, zero
minimum internal delay and 5 ns required hold. Setup uses the latest
settled crossing, a 1000 ns period and 310 ns reserved for launch and
setup. Pair launch and capture clock thresholds within one run.

These are sensitivity assumptions. The linear line model omits nonlinear
drivers, package parasitics, clamp currents, coupling and rail bounce.
Check data edge limits, buffer current, address settling and controller
I/O timing on the prototype. The delayed-clear sweep models sequencing
with lumped loads. It does not measure the new address trees.

## Routed timing results

The 888 transients comprise 288 serial cases, 576 mixed cases and
24 skew stress cases. No sampled threshold recrossings were found.

| Quantity                  | Worst observed                  |
| ------------------------- | ------------------------------- |
| Internal hold margin      | +8.83 ns at U23 → U24           |
| Internal setup margin     | +527.62 ns at U22 → U23         |
| U23 → U24 setup margin    | +536.92 ns                      |
| U23 → U24 midpoint skew   | +3.79 ns                        |
| Data 10–90% transition    | 262 ns                          |
| Mux select slice          | 6.85 ns/V on A2 against 10 ns/V |
| Buffered mux select slice | 5.21 ns/V on A0 north           |

### Clear drive

A 100 Ω resistor placed at an ideal driver predicted 24.5 mA peak.
R423 sits beside U129 and retains the two layer changes on the
short lead. This preserves the register order, gate pinout and nearby
timing parts. Rotating the resistor to put pad 1 toward the driver lets
the trunk leave pad 2 without crossing the source lead. The extracted
model includes the trace and vias ahead of R423.

Across 64 mixed-load cases, U129 pin 8 peak demand fell from 91.6 mA
to 30.2 mA. The latest 70% crossing across the guard and eleven
storage clears moved from 15.8 ns to 34.5 ns. These are separate worst
cases. [TI SN74HCS14](https://www.ti.com/lit/ds/symlink/sn74hcs14.pdf)
specifies ±35 mA continuous per output. Use that as a conservative
screen for the fast-edge regression. TI gives no pulse guarantee here.

Probe U129 pin 8 and U22 pin 13 and check supply bounce. The north
address output still demands 46.2 mA transiently in the model.
Check driver waveforms on hardware. The 10 ns/V screen averages over
narrow slices, so it cannot guarantee instantaneous slew.

The delayed clear model had zero overlaps in 9216 cases with a 290.7 ns
minimum margin. The [eFuse model](x035-efuse.md) with 41.1 µF on 3V3
gave a 90.4 mA normal attach peak and 500 mA on fast attach. A hard
short and forced overtemperature latched off until power cycling.
