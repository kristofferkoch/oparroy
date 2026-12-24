# FDV301N reset and button gate screen

**Hold substitution for both uses.** The undamped 595 can drive a
simulated gate below the [−0.3 V absolute limit](../datasheets/FDV301N/notes/facts.md)
even at 3.3 V. The result depends strongly on the process and gate
charge assumptions. Prototype 27 Ω and 33 Ω at the source. Retain
the 47 kΩ pull-down. Fitting every source adds 16 placements.

## Models and replay

Run the [screen](../boards/ci/fdv_gate.py) on the
[routed local trial](ci-reset-bank.md#local-nfet-comparison) with the
[HC archive](../datasheets/74HC595/notes/facts.md#parallel-drive)
and [hc595.ibs](../datasheets/74HC595/notes/facts.md#ibis). Keep vendor
files and decks local. This screen substitutes the FDV301N load at
the 16 fitted 2N7002 positions. The production capture stays unchanged.

```sh
uv run python -m boards.ci.x035_local_route build/local
uv run python -m boards.ci.fdv_gate build/local/ac-local.kicad_pcb hc.zip hc595.ibs >build/gates.json
```

The measured board SHA-256 is
`adcbcfbf558197d5e47b653812ccbf390e93ac410c1a17d6d653d64d29c45b16`.
KiCad can regenerate UUIDs. Compare the pad paths as well as the file
identity. Trace every branch to the gate and pull-down. Snap to the
unique nearest endpoint within 71 µm on the same face.
Use the [scan ladder](scan-plane.md#routed-edge-screen) with 3.3 mΩ/mm
for planar tracks (about 35 µm × 150 µm copper). Keep both faces
at 65 Ω and 6 ps/mm. Model via barrels and capacitance.

Use the vendor HC595pck NINV3 core, with ideal data and OE commands
at the die. Include the IBIS R/L for the actual Q, VCC and GND pins
and terminal C on Q and VCC. Do not duplicate the SPICE package.
The model generates the edge from a data input. It does not simulate
register timing, a real COMMIT waveform or simultaneous switching.

The IBIS output model has no 3.3 V column. Compare the SPICE core
at the native IBIS rails with the Qn falling V/T curves into 100 Ω.
With a 6 ns input, typical 5 V into 100 Ω to supply gives 3.43 V
swing in 0.583 ns (80–20%) versus IBIS 3.99 V in 1.361 ns. At the
fast 5.5 V corner these are 4.31 V in 0.657 ns versus 5.03 V in
0.604 ns. Neither model consistently bounds the other. The runner
reports both fixture polarities for all three corners.

## Routed results

Sweep the two [small-signal loads and charge slope](../datasheets/FDV301N/notes/facts.md#gate-and-off-state-screen).
The extra charge case smoothly increases differential capacitance
from 22 to 100 pF around 0.85 V with 0.1 V smoothing. It tests a
change in load during turn-off. No onsemi transient macromodel,
drain feedback, local source bounce, trace coupling or FET clamp
is present. Reference VGS to ideal tile ground. Sweep 1 and 6 ns
commands for fixed loads. The 6 ns case follows the HC fixture.
The 1 ns case stresses the predriver. The charge case uses 1 ns.
Temperatures and rails are sensitivity points.

| Process and rail     | Load   | Worst button V | Worst reset V | Buttons below limit | Resets below limit |
| -------------------- | ------ | -------------: | ------------: | ------------------: | -----------------: |
| Typical 3.3 V, 25 °C | 9.5 pF |         −0.059 |        −0.080 |                   0 |                  0 |
| Fast 3.3 V, 25 °C    | 9.5 pF |         −0.316 |        −0.505 |                   2 |                  3 |
| Fast 3.3 V, −40 °C   | 9.5 pF |         −0.518 |        −0.762 |                   8 |                  8 |
| Fast 3.3 V, −40 °C   | 22 pF  |         −0.251 |        −0.433 |                   0 |                  2 |
| Fast 3.3 V, −40 °C   | Charge |         −0.277 |        −0.516 |                   0 |                  4 |
| Fast 3.6 V, −40 °C   | Charge |         −0.343 |        −0.626 |                   4 |                  5 |
| Fast 3.6 V, −40 °C   | 100 pF |         −0.012 |        −0.102 |                   0 |                  0 |

All 880 cases finished. Two required a smaller time step. The worst
fixed-load result is T3 reset at −0.950 V, about 2.65 ns below the
limit (fast, 3.6 V, −40 °C, 9.5 pF, 6 ns). No pulse-duration
exemption is assumed. Halving section length to 5 mm and maximum
step to 12.5 ps changes minima by at most 6.6 mV across 16 checks
on T1–T3 reset and T3 button A (fast, cold, 9.5 pF, 1 ns).

At fast 3.6 V, −40 °C, 1 ns the worst fixed-load minima across
all 16 nets are −0.212, −0.095, −0.022, −0.001 and approximately
0 V for 22, 27, 33, 47 and 68 Ω respectively. 33 Ω also clears
both charge scenarios. The programmer already uses 27 Ω. Test both
with a low-capacitance probe directly across gate and source.

## DC and release

The loaded high before each falling command stays above 2.989 V.
The largest final low at 100 ns is below 0.73 mV. A high gate draws
about 70 µA through 47 kΩ at 3.3 V. Verify 2.7 V or more at the gate
at minimum supply. [VOH](../datasheets/74HC595/notes/facts.md#parallel-drive)
has no guaranteed 3.3 V row at that current.

- Buttons have 10 kΩ to the switched rail and 1 kΩ to the MCU.
  Using 9 Ω as a screen gives about 3 mV at the switch with a
  high-impedance input. With the NFET off, 10 µA leakage would
  drop 0.10 V across the pull-up. Compare against the
  [GPIO limits](../datasheets/CH32X035/notes/ports.md#two-independent-ports).
  Check leakage with actual gate bias and the switched rail off.
- PC3 depends on [internal bias](../datasheets/CH32X035/notes/startup.md#reset-bias)
  with no specified tolerance. Verify released voltage, reset flags
  and low pulse width on every tile. Include the discharge current
  if fitting the WCH 100 nF example.
- Enabling OE with data high reaches at least 3.592 V at 100 ns in
  the fast 3.6 V runs. Disabling OE did not converge reliably. Estimate
  discharge separately. With 100 pF plus about 25 pF of wiring and
  pin load, 47 kΩ takes about 9.6 µs from 3.6 to 0.7 V. A hypothetical
  10 µA sourced leakage leaves 0.47 V and extends that to about
  15.3 µs. Threshold does not guarantee turn-off. Measure release,
  power cuts and stale-latch recovery before assigning a delay.

## T1 reassignment

The original optimization only permutes nine spare outputs. U23
and U24 are full. Holding the serial order fixed, score all 87 other
595 positions with the [scan estimator](../boards/ci/scan_order.py).
The best single exchange is U19.4 (T1 reset, TX 99) with U23.2
(T1 SHG_B, TX 69). Estimated parallel length drops 23.76 mm and
crossings fall from 687 to 675. Four 8,000-step searches with seeds
0–3 all choose U23 for T1 reset. Seed 3 scores 9943.60 versus
10195.11 placed, but changes 50 parallel assignments including
observations. Try the narrow exchange first.

On a disposable copy rip up only these two nets, swap pads and route
on the existing stitched board. Keep the RP2040 exclusion and
compare both net orders and endpoint directions. Select the shorter
combined result. The two nets drop from 219.05 to 160.30 mm and
14 to 12 vias. The driver-to-Q18 path drops from 148.42 to 58.51 mm.
KiCad finds no opens or violations. The reset's remote transfers
rise from three to four and SHG_B retains three on a separate screen.
At fast 3.3 V, −40 °C, 1 ns the 22 pF result improves from −0.362
to −0.212 V, but 9.5 pF still gives −0.427 V. Address both the
displaced control and the return paths before changing the DSL,
scan header or routed board.
