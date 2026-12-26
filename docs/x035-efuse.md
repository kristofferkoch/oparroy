# X035 CI USB inlet

Use the [protected capture](../design/x035_efuse.py) with the
[protected layout](#protected-layout).
Use the [594 startup and interlock](x035-clear.md) with both damped
scan trees and the eight active-high tile switches. The guard drives
COMMIT through Y5. TP106 monitors storage clear, downstream of GPIO22.
The [routed control](scan-dvi.md#default-off-layout) still has direct VBUS.
Do not order its copper with this netlist.

## Circuit and recovery

The four USB VBUS contacts feed 1 µF and IN on the
[TPS259470LRPWR](../datasheets/TPS259470/notes/facts.md). OUT feeds the
10 µF reservoir and TLV1117LV. Fit 10 nF on dVdt for a nominal 0.2 V/ms.
Leave ITIMER and AUXOFF open. Fit 6.65 kΩ on ILM. Check that resistor
against the top of TI's recommended range including tolerance. Compare the
425–575 mA spread with [all-eight startup](x035-operating.md) and
host permission. Start tiles individually after USB configuration.

- **POWER**. Green [C12624](https://jlcpcb.com/partdetail/C12624)
  follows supervisor 3V3 through 470 Ω. Check brightness at minimum rail.
- **FAULT**. Red [C2286](https://jlcpcb.com/partdetail/C2286) runs from
  raw VBUS through 4.7 kΩ. FLT low releases Qflag and the 47 kΩ pull-up
  enables Qred. Both switches are [2SK3018](../datasheets/2SK3018/notes/facts.md).
  The 360 kΩ and 1 MΩ divider keeps FLT below 5 V at 5.5 V nominally.
  Check gate leakage, transient voltage and faint glow on hardware.
  Limit use to a 5 V USB source. The upstream indicator circuit needs
  independent protection review before any sustained higher voltage
  or reversed supply test.
- **Recovery**. Remove the fault, unplug USB, let VBUS discharge and the
  switch cool, then reconnect. EN has only its 390 kΩ and 180 kΩ divider.
  RUN resets the RP2040 and cannot clear an eFuse latch. Current limiting
  can light red while green still glows. UVLO and OVLO can leave both dark.

With 1% EN resistors, 0.1% OVLO resistors (34.8 kΩ over 10 kΩ), TI's
threshold limits and ±0.1 µA input leakage, EN rises at 3.657–3.966 V.
OVLO trips at 5.288–5.491 V and releases at 4.810–5.011 V. This narrows
the earlier 4.5–5.5 V inlet assumption. Keep transient overshoot and
divider drift in the LDO review. A 5 V source can remain locked out
after a surge until unplugged.

## Reproduce

```sh
python -m design.x035_efuse > build/protected.net
python -m design.x035_efuse_sim > build/inlet.json
python -m design.x035_efuse_sim short > build/short.cir
pytest -q tests/test_x035_efuse.py
```

The [ngspice screen](../design/x035_efuse_sim.py) uses the captured
capacitors at +20% except nominal dVdt, the [flash write estimate](x035-usb.md#dc-estimate),
0.4 Ω cable loop, 45 mΩ switch, disabled tiles and the instantaneous
LDO approximation. It models green and red at 2.95 and 1.9 V plus
10 Ω each. The flag filter, 50 mV reverse detector, 100 K/W and
0.2 mJ/K thermal network at 25 °C are sensitivity assumptions.
The model limits current immediately and blocks reverse current ideally.
It omits blanking, fast-trip spikes, cable inductance, local capacitor
ESR, silicon startup delays and reverse leakage. No trip time, peak
short current, LED brightness or USB compliance guarantee follows.

With 4.5 V rising in 100 µs and a 500 mA source ceiling, peak current
is 89.85 mA, first-ms charge 8.82 µC and 3V3 reaches 3.2 V in 19.64 ms.
Doubling slew breaks the 100 mA screen. A 1 µs source edge hits the
500 mA ceiling charging the exposed capacitor, with 9.08 µC in the
first ms. Scope hot insertion and cold start on the intended shared hub.

Apply faults at 50–120 ms, normally with a 5 V, 1.5 A test source.
Observe at 110 ms and again at 150 ms. Disconnect at 155 ms for 100 ms.
The model recovers to 3.293 V after reconnection. Measure the actual
off interval with all external probes attached.

| Stimulus                           | Response                                                                   |
| ---------------------------------- | -------------------------------------------------------------------------- |
| 7 Ω across protected 5 V           | 500 mA limit, 2.39 V on 3V3, red on. Recovers when unloaded.               |
| 50 mΩ across protected 5 V         | Thermal latch, rail down, red stays on at 0.66 mA after fault removal.     |
| Same short, 100 mA source          | VBUS drops to 3.45 V. UVLO interrupts the ramp. No sustained red or latch. |
| Forced +140 K                      | Thermal latch until USB removal.                                           |
| 5.65 V surge                       | Both LEDs dark. Returning to 5 V holds off. Returning to 4.5 V restarts.   |
| 3.3 V brownout                     | Opens, then restarts at 5 V.                                               |
| 5.2 V applied downstream via 0.5 Ω | Reverse path blocked in the model, both indicators on.                     |

## Assembly review

[JLCPCB](https://jlcpcb.com/capabilities/pcb-assembly-capabilities)
lists 0.40 mm minimum pitch for Economy and 0.35 mm for Standard.
The [RPW footprint](../boards/lib/Oparroy.pretty/TI_RPW0010A.kicad_mod)
has 0.45 mm minimum side pitch. Check the corner lands, central IN/OUT
strips, split paste apertures, mask web and pin 1 against TI and the
assembly preview. Confirm the stencil thickness with the assembler.
Keep open vias outside paste. Verify stock, rotations, precision resistor
orders and placement before releasing a new board hash.

## Protected layout

Generate the [four-layer board](../boards/ci/x035_efuse_route.py) in a
fresh directory. Use the paired placement map and scan header. The
connector stays at (3.5, 108) mm. POWER and FAULT sit on the front
at x = 2.45 mm, y = 89.2 and 93.1 mm respectively. The USB plug
approaches from the left below the two labels. Keep the red driver on
raw VBUS. The RPW input and output strips escape separately on the
front at 0.30 mm. The trunk widens to 0.50 mm. Keep the 10 µF reservoir
and regulator on FUSED_5V. The nine inlet control and indicator nets
stay on the front throughout. All 18 [AC launches](x035-ac-protection.md#layout-tests)
place 150 Ω between U2 and the BAS70-04 pair.

```sh
python -m boards.ci.x035_efuse_route build/protected
board=build/protected/ac-efuse.kicad_pcb
kicad-cli pcb drc "$board" --format json -o build/protected/drc.json
python -m boards.ci.x035_ac_layout "$board" --estimate
python -m boards.ci.emc --x035 "$board" >build/protected/returns.json
python -m boards.ci.emc --x035 "$board" --contacts-only >build/protected/contacts.json
python -m boards.ci.emc --x035 "$board" --cables-only >build/protected/cables.json
```

The 979-footprint [594 board](x035-clear.md) passes KiCad DRC with zero opens.
The return screen checks 142 nets including the 18 local driver nets.
It finds no incomplete nets or plane gaps. All 18 local runs stay on
the front. The other nets have 354 transfers. The screen exits 1 on
the same 27
[remote reset transfers](ci-reset-bank.md#integrated-reset-routes-without-extra-parts).
The longest is T5/RESET_ASSERT at (121, 139.9) mm with a 19.80 mm
distance to the farther bypass pad. Keep fabrication on hold until
those returns, the contact findings and the [release review](ci-bringup.md) close.

The contact screen follows R1.2 and R2.2 to the cable or break switch.
The cable screen adds R3.1 and R4.1 on the receive side. This includes
SEG4_A and SEG8_A, which the transmit screen misses. Following straight
tracks through unsplit tees inside the via antipad clears five apparent
gaps on the original board, including T3/TX_A#a. Both boards have zero
gaps and zero incomplete nets with that correction.

| Scope                | Transfers before → after | Beyond 5 mm before → after | Back copper (mm) before → after |
| -------------------- | ------------------------ | -------------------------- | ------------------------------- |
| SEG4_A               | 4 → 3                    | 4 → 3                      | 122.7 → 3.8                     |
| SEG8_A               | 7 → 4                    | 6 → 3                      | 92.3 → 52.1                     |
| SEG8_B               | 6 → 3                    | 4 → 1                      | 83.9 → 78.4                     |
| 18 transmit contacts | 73 → 70                  | 69 → 66                    |                                 |
| 34 cable nets        | 125 → 118                | 118 → 111                  |                                 |

The three segments gain 29.8 mm of total trace length while moving
164.4 mm off the back layer. Both contact and cable screens still exit 1.
The screen counts only shared 3V3-to-GND bypasses. Check the actual
return loops before treating switched-rail capacitors as bridges.

### Cable return impedance

The cable report also gives a frequency-dependent estimate for transitions
between GND and 3V3. A continuous B.Cu run already has an adjacent 3V3
reference. Its length alone does not cause a violation. The model estimates
the extra impedance of changing references at one via and changing back
at another. F.Cu-only paths have no such term. The geometry check remains
independent and still rejects missing planes and gaps.

By default the 5 mm rule still sets the exit status alongside coverage
and geometry. To experiment with an explicit impedance budget, run

```sh
python -m boards.ci.emc --x035 "$board" --cables-only --max-return-ohm 4 >build/protected/example-4ohm.json
```

The 4 Ω example exercises the failure path. It has no sign-off authority.
With an explicit budget, each pair above the limit and each unscored
transition counts as a violation in addition to plane crossings. Incomplete
nets always fail. Distance flags remain visible. Standard and transmit-only
screens keep their original criteria.

Read `plane_model.pairs[].transfer_indices` as zero-based indices into
`transfers`. Each `ohm` array lists magnitudes at 70 MHz then 350 MHz, with
0.5, 1 and 2 nH mounting inductance in each group. `peak_ohm` is the largest
of those six samples. These frequencies approximate 5 and 1 ns loaded
edges using 0.35 divided by rise time. Faster edges and resonances between
samples need a wider sweep.

The checker pairs all vias on each connected same-net B.Cu track or arc
section. Branch pairs represent alternate current paths. Do not add them.
Unpaired or ambiguous transitions, nets with incomplete routes or plane
gaps, and nets relying on stitched bridges receive no model credit.

The [solver](../boards/ci/plane_impedance.py) assumes the nominal X035
240 × 180 mm rectangular planes at the origin, 1.06 mm core, relative
permittivity 4.5 and loss tangent 0.02. Recheck these assumptions when
changing the stackup. It solves a cosine expansion with open edges,
copper skin loss, 0.35 mm Gaussian port width and a 0.1 mm grid.
The [board adapter](../boards/ci/cable_returns.py) includes fitted
100 nF, 1 µF and 22 µF capacitors directly across 3V3 and GND at their
pad midpoints, with 40 mΩ assumed ESR. Switched rails are excluded.

The result is the magnitude of Zaa + Zbb − Zab − Zba for simultaneous
equal and opposite currents. It omits trace propagation, actual branch
currents, local plane perforations and the external cable. Compare against
a budget derived from loaded edge measurements and permissible noise
before using the result for release. It does not predict emissions or
fault behavior.

### Delay-board cable sweep

On the [47 Ω candidate](x035-delay.md) `48676e8f74f2`, retain all
111 distance flags. To check sensitivity to faster edges, run

```sh
python -m boards.ci.emc --x035 "$board" --cables-only --return-sweep --max-return-ohm 5 > wide.json
```

Expect exit 1. The sweep samples 10–700 MHz at 10 MHz intervals with
three ESL values at each frequency. All 118 transitions participate
in 91 pairs across the 36-net screen. No gap or unscored transition
remains. At 350 MHz the largest magnitude is 4.448 Ω on T0/RX_B#a.
The first samples above 5 Ω occur at 390 MHz. Across the sweep 39
pairs exceed 5 Ω. At 680 MHz and 0.5 nH, SEG8_B reaches 19.153 Ω
between (21.3, 121.2) and (60.8, 81.3) mm.

For a 100 mV **illustrative** allowance, 5 Ω supports 20 mA at a
single frequency. The 680 MHz peak reduces that to 5.22 mA. Do not
apply the [threshold shift sensitivity](x035-ac-screen.md#capture-interval)
as a measured return budget. Verify loaded spectra and allowable noise
on both ends, especially SEG8_B, with both links active. A 1 ns rise
time gives a 350 MHz knee but still excites higher frequencies. Keep
the fast-edge case open until measured or bounded. Check a closer
return capacitor or front routing first if SEG8_B needs revision.
