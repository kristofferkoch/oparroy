# AC launch protection

The [protected fixture](x035-efuse.md#protected-layout) routes U2 → 150 Ω →
contact with JSCJ **BAS70-04** (C77298) at D5/D6 on all nine interfaces.
The [capture](../design/x035_efuse.py) keeps the series-pair symbol and
SOT-23 footprint. Pin 1 goes to ground, pin 2 to guard and pin 3 to
R1.2 or R2.2. This keeps steering on the driver end of each break switch.
D1–D4 stay at the contacts and D7/D8 remain BAT54S at the receiver.
The standalone trial retains the original load for comparison.
BAV99 buys another 0.40 ns at 3 m and 0.18 mA on the fast edge but
allows larger fault excursions.
Check JLCPCB stock, pin numbering and land pattern before
assembly. The listings establish catalog presence only.

## Switching and calibration

Run `uv run python -m design.x035_ac_protection` with ngspice in the
dev shell. The [sweep](../design/x035_ac_protection.py) changes both
transmitters together. Pin means the control placement. Contact means
the resistor comes first from U2. Each column uses the same candidate
on both channels.

| Pair     | Clamp node | Peak mA at 0 / 2 / 5 pF local | 10 cm error ns | 3 m error ns | 3 m with probe ns | 3 m slow ns |
| -------- | ---------- | ----------------------------: | -------------: | -----------: | ----------------: | ----------: |
| BAT54S   | Pin        |         154.6 / 167.7 / 186.8 |          20.73 |        32.98 |             39.49 |       34.38 |
| BAT54S   | Contact    |            21.6 / 35.1 / 55.5 |          21.77 |        36.05 |             42.57 |       37.35 |
| BAS70-04 | Pin        |            45.8 / 59.5 / 80.1 |          19.92 |        31.81 |             38.20 |       33.12 |
| BAS70-04 | Contact    |            19.8 / 33.5 / 54.0 |          20.14 |        32.47 |             39.06 |       33.78 |
| BAV99    | Pin        |            38.9 / 52.6 / 73.2 |          19.73 |        31.54 |             37.82 |       32.80 |
| BAV99    | Contact    |            19.6 / 33.3 / 53.8 |          19.86 |        32.07 |             38.54 |       33.25 |

Peak is the largest absolute per-pin current over simultaneous falling
and rising edges on 2 cm, 10 cm and 3 m distributed lines. Impose 3.6 V,
5 Ω and 500 ps full ramps with a 5 ps step ceiling. Local capacitance
sits directly on each driver in addition to any steering diodes there.
At 10 cm, contact BAS70-04 and 2 pF local, a 2 ps ceiling reproduces
33.25 mA. Changing the ramp to 250 ps or 1 ns gives 48.26 or 24.58 mA.
Even the preferred arrangement has little room at 250 ps. Keep probes
off the driver side.

These imposed slopes omit package and silicon dynamics. The
[private GW replay](x035-ac-ibis.md) covers the original load.
Repeat it with the actual layout load and confirm repetitive current
limits with Nexperia. Use [50 mA](../datasheets/74LVC2G17/notes/facts.md)
as a screening limit. It gives no pulse waiver or package-current proof.

Timing uses 2 pF local and the [3 V screen](x035-ac-screen.md) with
22 Ω and 5 ns. Report the bit 14 to 78 interval error against 41.67 ns.
Probe adds 20 pF per contact. Slow uses the unprobed 10 ns sensitivity
case with 7 pF gate load. Contact BAS70-04 leaves 9.20 ns nominal,
7.89 ns slow and 2.61 ns probed at 3 m before capture, jitter and
buffer variation. The 1 ns sensitivity gives 29.84 ns error.
The sacrificial training character remains necessary.

## Fault trade-off

Apply −2 V against low or +5 V against high through 100 Ω at send B.
Use 3.3 V power, 22 Ω drivers, 10 cm links, 2 pF local and 5 ns ramps.
Sample D5 conduction and signed U2 departure from the driven rail at
400 ns during the 500 ns pulse.

| Pair     | Clamp node | Lower / upper mA | Low / high excursion mV |
| -------- | ---------- | ---------------: | ----------------------: |
| BAT54S   | Pin        |     0.005 / 3.71 |              −149 / +62 |
| BAT54S   | Contact    |    12.95 / 14.40 |               −53 / +21 |
| BAS70-04 | Pin        |   \<0.001 / 1.55 |             −149 / +106 |
| BAS70-04 | Contact    |      7.77 / 9.46 |               −92 / +61 |
| BAV99    | Pin        |  \<0.001 / 0.015 |             −149 / +137 |
| BAV99    | Contact    |      6.02 / 8.71 |              −105 / +67 |

BAT54S clamps hardest. The resistor-first connection exposes the pair
and shared guard directly to cable current. All cases leave the
recommended output range during injection. The model treats the TVS as
capacitance only and omits internal pin clamps. These plateau samples
cannot qualify ESD, sustained miswiring or unpowered faults. Verify
TVS current sharing, guard rise and diode pulse ratings before release.

## Junction assumptions

Use constant capacitance per junction at the published test bias.
Keep the [BAT54S](../datasheets/BAT54S/notes/facts.md#hongjiacheng-c7420333)
10 pF at 1 V model for the baseline and D7/D8. Compare JSCJ
[BAS70-04](../datasheets/BAS70-04/notes/facts.md) at 2 pF and
[BAV99](../datasheets/BAV99/notes/facts.md) at 1.5 pF, both at 0 V.
Approximate the 25 °C forward maxima with exponential junctions and
series resistance using 1 and 15 mA for BAS70-04 and 1 and 10 mA
for BAV99. These are sensitivity curves. Real charge versus voltage,
reverse recovery and temperature can change the ranking.

## Layout tests

Run the [launch check](../boards/ci/x035_ac_layout.py) alongside DRC on the
[protected fixture](../boards/ci/x035_efuse_route.py). Keep its generated
reference map next to the PCB.

```sh
python -m boards.ci.x035_ac_layout build/protected/ac-efuse.kicad_pcb --loads loads.json
```

For each of T0–T7 and SUP, U2.4 must drive R2.1 alone and U2.6 must
drive R1.1 alone. D6.3 and D5.3 must join R2.2 and R1.2 respectively.
Keep both 150 Ω resistors on the front beside U2. Allow no local
test pads, vias or layer changes. Use provisional ceilings of 3 mm
pad centre to pad centre and 5 mm total local track including branches.
These targets allow a short escape and some routing detour. Review them
against the selected stackup and extraction. DRC checks connectivity.

Supply extracted external pad and trace capacitance in pF as a JSON
object keyed by all 18 drive nets, for example `"T0/AC/drive_a": 1.7`.
The check fails on missing values, nonpositive loads or loads above
2 pF. Without the file it still reports geometry and flags each
unverified load. Keep extraction tied to the board revision under test.
The [simulation test](../tests/test_x035_ac_protection.py) checks the
BAS70-04 trial at 2 pF and reproduces the overload at 5 pF.

The [routed regression test](../tests/test_x035_efuse_route.py) checks
the emitted pad map, parts and actual tracks on all 18 signals. The
[route snapshot](../boards/ci/candidates/x035-bas.txt) replaces whole
nets on the integrated control before the protected inlet is appended.
Move U2 1.30 mm and C2 1.45 mm toward the UART pulls. Rotate R1 and R2
to put their source pads alongside pins 6 and 4. Mirror the displacement
on the rotated row. Keep the scan order, switch assignments, TVS and
probe sites fixed.

| All nine sites | Pad span mm | Front track mm | Vias | Bare-board estimate pF |
| -------------- | ----------: | -------------: | ---: | ---------------------: |
| U2.4 → R2.1    |       1.665 |          1.778 |    0 |                  1.645 |
| U2.6 → R1.1    |       1.744 |          1.861 |    0 |                  1.664 |

The [return checks](x035-efuse.md#protected-layout) distinguish these
short tracks from the longer contact nets.

### Bare-board load estimate

Run `python -m boards.ci.x035_ac_layout build/protected/ac-efuse.kicad_pcb --estimate`
after clean DRC. This checks a conservative static model of local PCB
copper. It does not supply the independent extraction for release.

Use the [CI stackup](../design/ci_pcb.py) with 35 µm front copper,
210 µm to In1 and 150 µm minimum conductor clearance. Model all space
with relative permittivity 4.5. Hold other conductors at zero potential.
For a 1 V launch, use a trial potential that falls linearly to zero
within distance d = 0.15 mm of its copper. The electrostatic solution
minimizes field energy. Twice the trial energy therefore bounds the
modeled capacitance from above. The squared gradient is at most 1/d²
in the shell and zero elsewhere.

For a convex pad or trace prism with area A, perimeter P and thickness t,
the shell volume divided by d² is
`(2A + Pt)/d + π(t + P/2) + 4πd/3`. Sum the shells independently,
counting overlaps repeatedly. Use rectangular area and perimeter for
roundrect pads and a capsule for each straight segment. Multiply by
0.00885419 pF/mm times 4.5. Revisit the assumptions if clearance,
pad shapes, copper thickness or dielectric change. Exclude component
bodies, solder, probes and package effects. Verify loaded slew and
repetitive current before release.
