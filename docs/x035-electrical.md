# Protected prototype electrical limits

Use these engineering screens on the 47 Ω [delay board](x035-delay.md),
SHA-256 `48676e8f74f279af5be7e8eb5d41d53dae50a52d596e869ee042806388da6525`.
All 1,079 mapped footprints match the DSL for connected pads, values and
DNP flags. Run `python -m pytest tests/test_x035_delay.py` for the capture,
USB ramp and debug checks. Keep the fixture attended, open on the bench
and at or below 40 °C ambient. Stop on any failed criterion. The limits
below are prototype acceptance targets. They do not establish production
margins or USB compliance.

## Supervisor recovery and ADC

With USB removed, verify TP99 → U39.26 (RUN), TP100 → U39.24 (SWCLK),
TP101 → U39.25 (SWDIO), TP98 ground and TP102 reference. Do not source
power from SWD. Exercise [ROM and independent SWD recovery](ci-bringup.md#supervisor-recovery)
before tile power. Scope GPIO22 at R2.1 and storage clear at TP106.
Keep GPIO10 low and GPIO11/12 floating through power changes. If
TP3 fails to fall, leave target power stable, stop transfers and resolve
the fault before any cut. For external control, power down completely,
remove **R325, R326 and R327** (Xclock, Xdata and Xenable), and verify
isolation at both pads. Keep R1 fitted. On this board U140.8 drives R327
through the grant logic. Never apply the earlier board's reference numbers.
Require a fresh [attach](ci-program.md#attach-sequence) after reset.

Leave GPIO1 released and ADC conversions disabled for initial tests.
Monitor current externally. R275 is 4.7 kΩ to 3V3. With ±5% allowance
and 2 µA leakage, 3.4 V / 4.465 kΩ + 2 µA gives 0.764 mA sink,
below 4 mA. With a 50 kΩ reset pull-down, 4.935 kΩ and 2 µA opposing,
3.2 V yields 2.904 V released. Verify U115.6 ≥2.4 V after rail settling
and through RUN-only reset. No falling CS edge or SCLK burst is permitted
during recovery. The [RP2040](../datasheets/RP2040/notes/pinout.md#reset-bias-and-gpio-current)
allows 0.5 V low. The [ADC](../datasheets/ADCS7476/notes/facts.md#supervisor-cs-screen)
specifies 0.4 V at 3 V. Neither the current estimate nor a drive-strength
change closes that 100 mV discrepancy. Before allowing conversions,
scope U115.6 against U115.2 under maximum concurrent load and verify
≤0.30 V low and ≥2.50 V high through the sampling window across 3.2–3.4 V.
Verify known input codes and the 50 mA aggregate GPIO sink/source limits.
Keep production release contingent on matched vendor limits or buffering.

## Power and restart

Use a monitored source with data, ≥4.5 V at the source and no more than
0.4 Ω total loop resistance. Keep every tile off during attach.
The [inlet](x035-efuse.md) model draws 90.4 mA during a 100 µs ramp.
A 1 µs ramp reaches the 500 mA source ceiling. Use controlled ramp-up
and stop on limiting or >100 mA before authorization. A generic host
port has no established margin. Require explicit 500 mA authorization,
zero COMMIT and a fresh disarmed request before enabling tiles.
Follow [5 ms staging](x035-operating.md#supervisor-startup). Measure
VBUS current separately from eFuse output. Stop at 425 mA fused,
500 mA total or any fault indication. At 500 mA the modeled source
leaves 4.30 V at J2. Require ≥4.10 V at U30.3 under load to allow
3.40 V plus the [700 mV dropout screen](../datasheets/TLV1117LV/notes/facts.md).
This leaves 200 mV for the inlet and PCB.

C26 is 22 µF X5R. Retaining 0.5/22 = 2.27% only reaches the stability
boundary. Require >0.5 µF effective at U30.2 after tolerance, bias,
temperature and aging. Obtain the fitted part curve or measure it.
Scope C26 and the farthest powered tile at both edges of each enable,
load removal, flash write, scan burst and recovery. Require the settled
rail and its subsequent transients within 3.2–3.4 V, decaying ringing,
no sustained oscillation and recovery to within 50 mV of the new DC
level before the next 5 ms step. Check [U30 temperatures](x035-operating.md#steady-thermal-model)
after thermal equilibrium. Stop if the inferred junction reaches 110 °C.

Disarm debug, clear both adjacent shunts, disconnect neighbours and
follow [watchdog and pot discharge](x035-ac-cut.md#other-drive-paths).
Keep input power present. For an initial 3.4 V, 12.6 µF including
guard allowance and 321 µA backfeed, use
`V(t) = IR + (3.4 − IR) exp(−t/RC)`. With 250 Ω plus the T6 shunt
the 16 ms residual is **101.0 mV**, above the 100 mV target. At 20 ms
expect 86.1 mV, or 113.0 mV at 300 Ω. Wait at least **20 ms** and
verify ≤100 mV without rebound until restart. Withhold restart on a
stall. Confirm individual pad limits throughout decay. Neither elapsed
time nor a scan bit proves discharge. Exclude automatic retries, live
traffic during cuts and abrupt cut injection from initial operation.

## Observe registers

On this board U20 pins 3–6 see T3, T2, T1, T0 raw watchdog selectors.
Pins 11–14 see T0, T1, T2, T4 rails. U21 pins 3–6 see T7 selector,
T6 selector, T6 rail and T5 selector. Pins 11–14 see T4 selector, T5
rail, T7 rail and T3 rail. The [earlier pin map](scan-plane.md#observe-input-screen)
does not apply. Neither switch stuffing choice buffers these inputs.

For the fitted [74HC165](../datasheets/74HC165/notes/facts.md#parallel-input-slew),
compare against the most permissive published point of 625 ns/V.
The 47 kΩ and 10 nF decay spends 398 µs between 70% and 30% at
3.3 V, averaging 302,000 ns/V. Even a 5.4 mV/µs rail rise takes
185,000 ns/V. Both exceed every tabulated point. Masking data or
waiting to capture cannot correct the electrical exposure. Do not
qualify the HC population for routine switching from these results.

### Schmitt assembly option

[SN74HCS165DR](../datasheets/SN74HCS165/notes/facts.md) matches both
SOIC-16 sites and all pins. Use D, 1.27 mm pitch. Check C2864745 at
checkout or [DigiKey](https://www.digikey.com/en/products/detail/texas-instruments/SN74HCS165DR/13563029)
for hand fitting. Treat both positions together. Record the fitted
variant in the capture, BOM, timing report and power review before use.
Allow extra midrail current during slow transitions. Sample only after
the signal has settled below 0.10 or above 0.80 times local VCC and
remains there for 1 µs either side of load release. Reject stalled or
asynchronous transitions in that window. These are bench targets.

The upper input diode introduces a new rail path. One 12.6 µF local
bank falling 1.59 mV/µs through the IC alone would demand 20 mA,
the absolute clamp limit. Four equal inputs could exceed 70 mA per
package. No series resistor limits the rail-to-input path. A live tile
or charged watchdog capacitor can outlast collapsing shared 3V3.
Require each input to remain between ground and the local 165 supply,
including unplug and brownout. Use a passive fixture to check relative
decay before risking boards. For supervised shutdown, stop watchdogs,
release debug and discharge tiles before removing USB. A software wait
cannot protect a sudden disconnect. Reject unrestricted substitution
until the decay and current paths are bounded or isolated.

[GPIO18 at U39.29](../datasheets/RP2040/notes/pinout.md#schmitt-clock-drive)
clocks both inputs. At 3.3 V, normalizing the 2 and 4.5 V rows gives
an illustrative 0.75 VCC rising maximum and 0.15 VCC falling minimum.
Against 2.62 V high and 0.50 V low, margins are +145 mV and **−5 mV**
at rated DC drive. A lightly loaded pad may pull closer to ground.
Verify ≤0.40 V low and ≥2.60 V high at both pin 2 inputs before
accepting this prototype option. Repeat for U140.6 to both load inputs
and each serial input. U20.9 into U39.31 has 1.2 V high and 0.7 V
low DC margins at 20 µA with RP2040 pulls disabled. Confirm loaded
settling before sampling. None of the normalized thresholds is a
guarantee at 3.3 V.

### Routed Schmitt sensitivity

Run `python -m boards.ci.scan_delay --schmitt PATH/TO/ac-efuse.kicad_pcb`.
Use the HC capture and its placement map for this substitution study.
Keep the [original load sweep](x035-delay.md#routed-timing-results),
including 4 and 10 pF serial trials. The 200 affected cases comprise
48 serial edges, 64 COMMIT edges and 88 clock cases including skew.
The normalized 2 and 4.5 V thresholds motivate a 30–75% rising clock
window. Mirror the lowest falling point of 15% onto an 85% rising
crossing for data and pulse widths. Retain 5 ns hold, 310 ns combined
launch and setup and 125 ns clock phases as conservative screens.

| Link           | Hold margin | Setup margin |
| -------------- | ----------: | -----------: |
| U28.9 → U21.10 |     9.41 ns |    457.97 ns |
| U21.9 → U20.10 |     7.47 ns |    458.05 ns |

No sampled U20 or U21 threshold recrossings appeared. Keep source
high and low each **≥158 ns** for this option. U20 requires 157.70 ns.
COMMIT reaches the wide upper crossing by 37.49 ns at both receivers.
Allow 1 µs from load release to the next clock. As an adverse control,
applying 85% also to the active rising clock gives −1.85 ns hold at
U20 under the 5 ns reserve. Confirm the actual rising thresholds,
clock skew, loaded pulse widths and both data polarities. Slower clocks
cannot correct same-edge hold. These results support a conditional
prototype trial subject to the clamp and drive checks above.
