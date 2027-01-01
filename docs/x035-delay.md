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
  of six. Terminate each buffer output with 47 Ω and each downstream
  input with 220 Ω. Ground the unused input. Leave A2 direct with
  150 Ω at each of its three receivers.
- Add eleven 100 nF plane transfer capacitors at congested layer
  changes. Fit SN74HCS165DR at U20 and U21. R437–R452 add 16 front
  0402 sense resistors for 1095 footprints total. Keeping the SOICs
  fixed preserves the scan frame. Reroute the T2, T4 and T6 supply
  trunks around the former input pads so only the sense taps see
  10 kΩ. Keep debug layer changes near return capacitors. See the
  [input limits](x035-electrical.md#observe-registers).
  The placement and routed copper are replayed with geometry and
  signal hashes. Revisit both when changing any part or track.

The startup state machine waits at least 1 µs after each synchronous
shift, including echo verification and the final bit. A frame therefore
takes at least 104 µs. The target transport must sample before the edge,
complete the edge before returning and implement a minimum-duration
delay. Verify SRCLK and the address settling interval before granting
programming access on hardware. The [RP2040 transport](../firmware/supervisor/rp2040/main.cpp)
samples before the rising edge and requests 2 µs waits on either side
of it. Verify the loaded waveform separately.

KiCad 10.0.9 reports zero violations and zero opens on `d0fc718aa79a`.
Relative to the previous 47 Ω layout, the cleaned board adds 23 vias
and 73.1 mm of track before ground stitching. The extra space for the
resistors comes from rerouting local power and debug lines. The generated
scan header remains byte-identical.

## Receiver capture on the protected board

Keep the fitted Schmitt receivers. The [CC routing study](../datasheets/CH32X035/notes/shared-pads.md#cc-comparator-routing-on-g8r6)
finds no documented CC comparator path to a timer or UART. The
[protected capture](../design/x035_delay.py) also leaves both CC leads
open. Inspect `x035_delay.capture(KiCadLibraries.from_env())` for the
[quoted variant](ci-quote.md#protected-1-mhz-x035-quote). For each
`T0` through `T7`, the following connections hold on `CORE/U1`.

| Lead | Connection             | Firmware use                     |
| ---- | ---------------------- | -------------------------------- |
| 4, 5 | No net                 | No access to either segment      |
| 8    | Tile reset             | Keep PC3 under fixture control   |
| 12   | AC/U1 pin 6, 74LVC2G17 | PA3, USART2 RX, TIM2 CH4 remap 0 |
| 19   | AC/U1 pin 4, 74LVC2G17 | PB4, USART3 RX, TIM2 CH4 remap 2 |

### Firmware-only comparison

1. Outside service, drive the same [training pattern](x035-ac.md#acquire-from-silence)
   from each neighbour in separate runs. Arrange a test transmitter on
   the normally receiving end for the reverse test. Keep the production
   [clock roles](two-ports.md#independent-link-clocks) unchanged.
1. Stop TIM2 and disable its outputs and capture requests before each
   [remap](../datasheets/CH32X035/notes/gpio-pinout.md#timer-and-usart-remap-tables-on-g8r6).
   Keep PC3 as reset and complementary outputs off. Select only CH4 as
   a direct input. Preserve unrelated AFIO fields. Keep USART2 TX DMA
   idle while [DMA1 channel 7](../datasheets/CH32X035/notes/dma.md)
   serves capture.
1. Compare the [falling edges at bits 14 and 78](x035-ac-screen.md#capture-interval)
   with the transmitter's measured interval. Count missing edges and
   reject overcapture. As a negative control, leave the selected
   transmitter silent and exercise the other path. Expect no training
   sequence. Restore remap 0, clear stale capture and UART state and
   reacquire before service.

This measures digital timing after the Schmitt gate. It cannot measure
analog margin at the gate input. For a later experiment use a breakout
with accessible CC leads. Sweep a current-limited input within pad
ratings and poll CC status at two thresholds. Separately disable PD and
capture a logic-level waveform on the same lead. Compare with a known
[general comparator](../datasheets/CH32X035/notes/opa.md#comparators)
feeding TIM2 on a board with a spare reference input. Keep reset and
link pins intact on this fixture.

### Reversible T7 experiments

Use one tile on a bench board. These are proposed experiments. References
come from `annotate(x035_delay.capture(libs)).refs` in the
[quote flow](../design/ci_quote.py). Check the assembly revision,
pin 1 orientation and continuity against the delivered board first.
Make changes unpowered, inspect U119 leads 3–6 for bridges and keep
PA12/13 and PC14/15 floating with pulls off unless a step requires
otherwise. Keep PC3 reset and both SDI pins. Leave R435/R436 fitted
for ordinary traffic. Neither experiment needs a cut.

**1. Measure the CC ladder with one resistor.** Tack 5.1 kΩ (1%)
from U119 pin 4 (CC1) to local ground (R305 pad 2). With the PD
transmitter off, select the 180 µA source and sweep the six CC
thresholds. Log the port bit and measured pin voltage after settling.
The nominal plateau is 0.918 V. The [specified current range](../datasheets/CH32X035/notes/shared-pads.md#cc-as-a-cable-interface)
and resistor tolerance alone give 0.727–1.113 V before leakage.
Expect opposite decisions at 0.66 and 1.23 V if the plateau is in
range. Do not require a particular result at 0.96 V. Disable the
source and verify the voltage falls to ground. A low plateau warrants
checking the disputed pull-down and actual source current. This checks
DC sensing on a powered MCU. It says nothing about cable bandwidth.

**2. Timestamp both live receivers on one counter.** Remove the test
resistor and disable USBPD. Start with A alone, then add B. Tack a
short insulated wire through a 1 kΩ series resistor at each source.

| Tap on T7                           | Jumper destination | TIM2 remap 6 |
| ----------------------------------- | ------------------ | ------------ |
| R305 pad 1 = U117.6 = U119.12 (PA3) | U119.4 (PC14)      | CH2          |
| R306 pad 1 = U117.4 = U119.19 (PB4) | U119.5 (PC15)      | CH3          |

Leave the 10 kΩ pull-downs fitted. Avoid U117 pins 1 and 3 (analog
gates) and TP92/93 (segment side). These taps copy the regenerated
logic signals into digital inputs while preserving both UART paths.
The resistors limit stub loading. Measure added delay and check the
original UARTs against an unmodified baseline. Use short bursts with
known relative timing. First send on A alone, then B alone, then both.
Check for swapped channels, missing edges and overcapture. Swap the
two jumpers to separate input-path skew from timer-channel skew.

Keep the other TIM2 channels, complementary outputs and brake off.
Remap 6 also selects PC19 for CH1, so leave its SDI configuration intact.
[DMA1](../datasheets/CH32X035/notes/dma.md) channel 7 serves CH2 and
conflicts with USART2 TX. Channel 1 serves CH3 and conflicts with ADC.
Quiesce those requests and suspend ordinary training on T7 during
capture. The other tiles need no rework. Continuous ring service
during this experiment is unverified. Remove both jumpers, restore
normal routing and repeat the baseline before returning T7 to service.

## LED polarity

View the front of the board with USB on the left. **All 34 cathodes
face the bottom edge.** Pin 1 sits below pin 2. Check the cathode bar
in the assembly preview for the two 0603 inlet indicators and the 32
1206 tile indicators. Verify each package against its reel orientation.

Keep the LED centres, tile identities, scan order and parallel control
assignments fixed. Either common vertical orientation rotates 16 tile
LEDs and both inlet LEDs. Cathodes down keep the upper row's power,
work and upstream link indicators facing the same way as before. Reroute the
affected LED feeds and ground escapes. Shift the T4 and T7 watchdog
sense segments by 0.3 mm to clear the ground vias. The
[board test](../tests/test_x035_efuse_route.py) reads both pad
positions after replay.

On the earlier 47 Ω replay `48676e8f74f2`, KiCad 10.0.9 reports zero violations and
zero opens. The position export has 34 front LEDs at 90°. Relative
to the mixed-orientation SEG7 layout, cleanup retains ten more vias
and 58.9 mm more track before ground stitching. All extracted scan
trees match. The 36 cable nets have no gaps or unscored transitions.
The sampled maximum is 4.45 Ω. Review the 111 distance flags against
a justified [return budget](x035-efuse.md#cable-return-impedance).

## SEG7 isolation

Fit two front 0603 links, 0 Ω C21189. R435 connects T6 TX (TP83)
to T7 RX (TP92) on A. R436 connects T7 TX (TP93) to T6 RX (TP84)
on B. Pad 1 faces T7 on both parts. Pin swaps cannot exchange
directional channels. Keep the scan order, parallel assignments,
probe sites, local TVSs and steering networks unchanged. A horizontal
link at (65.5, 148.5) mm replaces part of the diagonal A run.
On B the straight placement at (66.1, 134.4) overlaps TP93's courtyard.
Move to (66.7, 136.9) and turn back to TP84. Neither change adds
a via or uses the rear assembly side.

Power down and remove both links to open the data paths. Check TP83
to TP92 and TP93 to TP84 for loss of direct continuity before powering
either tile. Refit both for normal operation. The grounds stay common.
Use the [power-cut procedure](ci-bringup.md#first-article-checks)
for the other connections. Thermal figures from the previous
copper remain comparison results.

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
cases per link. Use 30–70% for HC devices and the [wider Schmitt windows](x035-electrical.md#routed-schmitt-sensitivity) for U20 and U21. Hold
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
| Internal hold margin      | +7.45 ns at U21 → U20           |
| Internal setup margin     | +457.97 ns at U28 → U21         |
| U23 → U24 setup margin    | +536.93 ns                      |
| U23 → U24 midpoint skew   | +3.79 ns                        |
| Data 10–90% transition    | 262 ns                          |
| Mux select slice          | 6.85 ns/V on A2 against 10 ns/V |
| Buffered mux select slice | 6.04 ns/V on A1 middle          |

### Clock pulse and serial reserves

The [HC594](../datasheets/SN74HC594/notes/facts.md) 2 V row gives
5 ns hold and 185 + 110 = 295 ns launch plus setup. Keep the 5 ns
hold and 310 ns launch plus setup screens throughout, including the
[Schmitt links](x035-electrical.md#routed-schmitt-sensitivity).
Verify both data polarities with the distributed 1 kΩ / 82 pF loads.
Use 125 ns for both clock phases throughout. For each
receiver, `min_source_pulse_ns` adds the latest settled crossing
minus the earliest possible crossing across all clock cases.
The linear model mirrors rising responses for falling edges and
allows consecutive edges to use different corners. Apply the largest
result separately to high and low intervals between source ramp starts.
A 1 µs wait after shifting cannot establish the high time inside
the shift operation. Check both intervals on the RP2040 transport
and both pulse widths at the limiting receiver before raising the rate.

The 888-case replay gives a maximum of 157.70 ns at U20 pin 2.
Reserve at least **158 ns high and 158 ns low** at the source.
Check controller duty cycle and jitter. Probe U20 pin 2 against
U39 pin 29 and check U21 → U20 for same-edge hold.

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
address output draws a modeled peak of 38.6 mA at 3.2 V.
With fixed impedances and ramp times, scale the linear model's peak
currents by 3.4/3.2 for the address outputs and 3.4/3.3 for clear.
At 3.4 V this gives 31.1 mA on clear and 41.0, 37.5 and 39.4 mA
on north, south and middle. U138 drives north and south together.
Adding their separate maxima gives 78.5 mA before internal switching
current. Compare with the [LVC2G17 stress limits](../datasheets/74LVC2G17/notes/facts.md)
of 50 mA per output and 100 mA per supply or ground pin. The output
limit applies within the rails. These stress limits give no repetitive
pulse guarantee. Probe U138 pins 6 and 4 together with pin 5 relative
to pin 2. Check both
polarities, excursions and supply bounce before accepting the driver.
Check driver waveforms on hardware. The 10 ns/V screen averages over
narrow slices, so it cannot guarantee instantaneous slew.

The delayed clear model had zero overlaps in 9216 cases with a 290.7 ns
minimum margin. The [eFuse model](x035-efuse.md) with 41.1 µF on 3V3
gave a 90.4 mA normal attach peak and 500 mA on fast attach. A hard
short and forced overtemperature latched off until power cycling.

### Programmer address lines

The supervisor shifts a three-bit tile number into the scan registers.
The same bits select the clock, bidirectional data and debug UART
monitor paths. For example, A2:A1:A0 = 101 selects T5. Follow the
[attach sequence](ci-program.md#attach-sequence) and leave the
programmer disconnected while changing the address. The select pins
hold steady during a transfer. They do not toggle at the scan clock rate.

| Bit | Scan source | Test point | Driver → source resistor     | Switch selects |
| --- | ----------- | ---------- | ---------------------------- | -------------: |
| A0  | U19.7       | TP103      | U138.6 → R425, U138.4 → R426 |          7 + 5 |
| A1  | U19.2       | TP104      | U139.6 → R424                |              6 |
| A2  | U18.1       | TP105      | Direct, separate 150 Ω arms  |              3 |

TP103 and TP104 are upstream of the buffers. Probe the driver outputs
to check switching stress and pin 5 against pin 2 to check local bounce.
See the [physical bypass review](ci-layout.md#protected-delay-board).

The following sensitivity run uses the same 64 seeds per buffered
branch as the routed screen. In the extracted tree substitute only the
source resistor before calling `scan_delay.trial`. Keep the 220 Ω arms.
Scale linear peak currents from 3.2 to 3.4 V. Report the worst 3.2 V
slice across all three branches. No sampled threshold recrossings
occurred in these 576 cases.

| Source      | R425 peak | R426 peak | R424 peak | Worst slice |
| ----------- | --------: | --------: | --------: | ----------: |
| 33 Ω        |   49.0 mA |   43.6 mA |   46.7 mA |   5.21 ns/V |
| 47 Ω fitted |   41.0 mA |   37.5 mA |   39.4 mA |   6.04 ns/V |
| 68 Ω        |   32.9 mA |   31.0 mA |   32.0 mA |   7.08 ns/V |

Higher values trade peak current for longer transitions. All three
stay below the 10 ns/V slice screen. Confirm loaded waveforms and
address settling on the bench.

For R424–R426 quote **47 Ω, 1%, 0402**. One candidate is UNI-ROYAL
0402WGF470JTCE ([C25118](https://www.lcsc.com/product-detail/C25118.html)).
Confirm stock and the assembly mapping for all three placements.
The 0603 entry for 47 Ω does not fit these pads.

## First-article scan stress

**Restrict the prototype to attended characterization.** Accept the
modeled clear and buffered address pulses for isolated measurements
with debug disconnected and tiles off. Keep repetitive COMMIT and
address cycling out of service until measured loads and vendor pulse
guidance support them. The order alone establishes no electrical margin.
Match copper, [part numbers](../design/x035_delay_parts.py) and any
substitutions to the delivered assembly first.

### What the driver sees

The [routed replay](#reproduction) on local PCB SHA256
`12e492dc0ba185f715aaf7a123771e7b9cf152de1156ea5f17c3d54407a2418d`
reproduces the [timing results](#routed-timing-results) with U20 and
U21 selected. This file differs in hash from the [handoff](x035-dfm.md).
The pad check and matching extrema cannot identify the production files.

For each broadcast tree take the largest absolute source current in
`rows` and scale linearly to 3.4 V. Use 3.2 V for north, south, middle
and A2, 3.3 V elsewhere. For the second trial keep that seed's loads,
resistors and drive impedance. Change only the PWL ramp to 5 ns
(end at 7 ns). Peaks in mA, rounded independently.

| Driver and net | Seed |   Ω | Ramp ns | Peak | 5 ns |
| -------------- | ---: | --: | ------: | ---: | ---: |
| U129.8 clear   |   15 |  20 |     0.5 | 31.1 | 23.6 |
| U138.6 north   |    2 |  15 |     0.5 | 41.0 | 26.0 |
| U138.4 south   |   15 |  15 |     0.5 | 37.5 | 18.5 |
| U139.6 middle  |    2 |  15 |     0.5 | 39.4 | 25.1 |
| U19.7 A0       |   15 |  50 |       1 | 43.8 | 20.6 |
| U19.2 A1       |   18 |  50 |       1 | 42.1 | 13.6 |
| U18.1 A2       |   51 |  50 |       1 | 38.1 | 20.8 |
| U140.6 COMMIT  |   15 |  20 |     0.5 | 42.9 | 36.1 |
| U39.29 SRCLK   |   15 |  20 |     0.5 | 43.0 | 37.3 |

**Check COMMIT first.** Even the slower trial crosses the
[HCS08](../datasheets/SN74HCS08/notes/facts.md#commit-drive) 35 mA
continuous screen. The three [HC594](../datasheets/SN74HC594/notes/facts.md)
address outputs cross it at 1 ns. U19's two independent maxima sum to
85.9 mA against 70 mA continuous through either rail pin. That sum
excludes other outputs and internal switching and assumes aligned peaks.
These flags neither establish damage from a short pulse nor authorize it.
Compare SRCLK separately with the [RP2040 bank budget](../datasheets/RP2040/notes/pinout.md#reset-bias-and-gpio-current).
The 20 Ω source is a sensitivity case. The
[transport](../firmware/supervisor/rp2040/main.cpp) selects slow slew,
which does not prescribe a 5 ns edge.

For a negative control repeat clear seed 0 with 10 Ω and a 0.25 ns
ramp. At 3.4 V the source reaches **40.1 mA** against the
[HCS14](../datasheets/SN74HCS14/notes/facts.md) 35 mA screen, while
the maximum absolute voltage across R423 divided by its modeled 99 Ω
gives only **27.9 mA**. At 20 Ω and 0.5 ns the pair gives 31.1 and
25.2 mA. Copper before R423 charges too. A resistor trace alone cannot
clear the driver. The faster corner tests sensitivity outside the sweep.

### Measurement and stop criteria

1. Follow [first power](ci-bringup.md#before-power). Use low-capacitance
   probes with short local returns. Record probe load, bandwidth and
   deskew. Repeat at higher bandwidth or lighter loading if the peak
   changes materially. Capture both polarities and local supply and
   ground together. Stop for any rail excursion outside 3.2–3.4 V during normal operation,
   signal excursions outside local rails, a second threshold crossing
   or any unintended grant. Test startup separately.
1. Trigger on clear assertion and release at U129.8, compare R423
   pads, TP106, U22.13 and U140.13. Require at least 125 ns clear low
   and 5 ns from release to SRCLK. Scope the first zero COMMIT at
   U140.6 and U23.12 with TP3 low. Check the [Schmitt levels and load
   recovery](x035-electrical.md#schmitt-inputs-and-backfeed). Check
   [clock phases](#clock-pulse-and-serial-reserves) at U39.29 and U20.2,
   and same-edge data at U21.9 and U20.10. Require 5 ns hold after
   capture. Screen HC594 inputs at ≤400 ns rise and fall (strictest
   listed row). The 262 ns serial result uses 10–90%. The 82 pF shunt
   alone exceeds TI's 50 pF timing fixture, so retain loaded timing
   verification even with positive simulated margins.
1. With the [programmer disconnected](ci-program.md#attach-sequence),
   walk one address bit at a time before trying 000 ↔ 111. Check
   U19.7, U19.2 and U18.1 at the package. Measure U138.6 and U138.4
   together, then U139.6, each against pin 2 with pin 5 monitored.
   Compare both pads of R424–R426. Check U5.6, U14.6, U12.6 and U41.6
   on the four select branches and extend to every load before grant.
   Reject any select slice above 10 ns/V or unsettled select at grant.
1. Correlate measured slopes and ringing with a loaded driver model
   before inferring pin current. Include package inductance and clamp
   paths when fitting overshoot. Compare quiet neighbours with simultaneous
   switching to expose coupling and shared return bounce. The linear
   sweep mirrors edges and omits asymmetric nonlinear drive, clamps and
   moving rails. The [GW model](../datasheets/74LVC2G17/notes/ibis.md)
   can refine the address estimates. Keep an unresolved peak, clamp
   event or package current above the screens open for vendor review
   or rework. Slower repetition alone cannot fix a fast edge.
