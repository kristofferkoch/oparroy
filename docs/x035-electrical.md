# Protected prototype electrical limits

Use these engineering screens on the 47 Ω [delay board](x035-delay.md)
with Schmitt inputs, PCB SHA256
`d0fc718aa79ac27df3ef5cc1e81d02845bb910c2ce70454bba72743128db500a`.
All 1,095 mapped footprints match the DSL for connected pads, values and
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

**Keep the ADC idle for the attended build.** U115.1 takes unswitched
3V3 even while T6 is off. Its CS net contains only U39.3, U115.6
and R275.1. Leave GPIO1 released, keep GPIO2 (SCLK) quiet and
GPIO0 (SDATA) input-only. This removes any need for a guaranteed
driven low during initial operation.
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

### Attended cut procedure

The [AC capture](x035-ac-board.md#board-boundary) removes the direct
supervisor taps from T0/opa_p, T0/opa_p_b and SEG1_A. R120 (470 Ω)
takes its feed from switched T0/3V3N. U58 itself remains on 3V3.
The older [boundary checker](../design/ci_boundary.py) assumes the
opposite power polarity and different taps. Use the
[active-high checker](../design/x035_tps.py) for proposed commands.
It checks the reported intervals offline. It cannot enforce a delay
on hardware or detect a false duration.

1. For isolated T0 operation unplug the external hop, stop both
   transmitters, open both T0 breaks and keep every shunt released.
   Verify actual isolation before stimulus. Reset can close the breaks.
   Keep the programmer disarmed. Do not inject a live fault.
2. Release WD_DEFEAT (bit 53), assert KA_CUT (bit 64) and keep
   POWER_ON (bit 79) high. Wait at least 3 ms after both the last
   keep-alive edge and release of defeat. Scope U50.22 at C56
   against TP8 throughout decay. Stop if the pin exceeds its rail by
   0.30 V. Keep KA_CUT asserted while clearing POWER_ON.
3. For T1, T3, T5 or T7 disconnect the pot override and hold its PWM
   low continuously for 6 ms before clearing that tile's enable.
   Restart the interval if either condition breaks. Keep these drives
   idle until power has been independently requalified.
4. Start the 20 ms discharge check at actual switch shutdown.
   Monitor both TP8 and the guard at D21.1 on T0. On T6 monitor
   both sides of R277 including TP74. Keep VIN valid. A low rail can
   coexist with [1.93 V on the guard](x035-ac-cut.md#guard-and-rail).
   If the guard stays charged or a neighbour drives, isolate the
   source and investigate before restarting.

The capture has 10.3 µF directly on each switched rail. The 12.6 µF
stress case adds 0.2 µF for the guard and bias before applying +20%.
At 20 ms write `f = exp(−0.020/RC)`. The maximum constant backfeed
for the 100 mV target is `(0.100 − 3.4f) / (R × (1 − f))`.
Including the 82 mΩ shunt gives **376.7 µA** at 250 Ω and **277.5 µA**
at 300 Ω. The 321 µA stress case leaves only 55.7 µA at the first
point and fails at the second. Neither QOD resistance nor actual total
injection has a guaranteed bound here. Require the voltage measurement
even when the quiet intervals and calculated margin pass.

## Observe registers

On this board U20 pins 3–6 see T3, T2, T1, T0 raw watchdog selectors.
Pins 11–14 see T0, T1, T2, T4 rails. U21 pins 3–6 see T7 selector,
T6 selector, T6 rail and T5 selector. Pins 11–14 see T4 selector, T5
rail, T7 rail and T3 rail. The [earlier pin map](scan-plane.md#observe-input-screen)
does not apply. Neither switch stuffing choice buffers these inputs.

### Schmitt inputs and backfeed

Fit [SN74HCS165DR](../datasheets/SN74HCS165/notes/facts.md) at both
locations (C2864745, narrow SOIC-16). Avoid HC substitutions. The
47 kΩ and 10 nF decay spends 398 µs between 70% and 30% at 3.3 V,
averaging 302,000 ns/V against the most permissive
[HC limit](../datasheets/74HC165/notes/facts.md#parallel-input-slew)
of 625 ns/V. Even a 5.4 mV/µs rail rise takes 185,000 ns/V.

R437–R452 put 10 kΩ ±1% in each parallel sense branch. At a 3.4 V
difference and 9.9 kΩ, ignoring diode drop, the branch contributes at
most 344 µA and dissipates at most 1.17 mW. Eight simultaneous inputs
give ≤2.75 mA per package, all sixteen ≤5.50 mA. Compare with the
20 mA absolute input clamp and 70 mA total supply limits. This bounds
only those branches. Other pins, rail overshoot and the load on shared
3V3 still matter. A collapsing supply can still receive charge through
the upper clamps. Do not infer power-off isolation or valid logic.

With 10.1 kΩ and 5 pF input capacitance the added time constant is
50.5 ns, or 101 ns with 10 pF total. Allow extra time for source
impedance, wiring, probe load and the original watchdog RC. Check
slow or stalled inputs for excess supply current. At the IC pin,
require below 0.10 or above 0.80 times local VCC for 1 µs either side
of load release. Discard captures during transitions.

For shutdown, stop watchdogs, release debug and discharge tiles before
removing USB. Check unplug and brownout with a current-limited fixture.
Scope both resistor pads and local VCC through decay. Check for rail
rebound, monitor injection and verify the 100 mV restart requirement.
Keep inputs between ground and local VCC for normal operation.

[GPIO18 at U39.29](../datasheets/RP2040/notes/pinout.md#schmitt-clock-drive)
clocks both inputs. At 3.3 V, normalizing the 2 and 4.5 V rows gives
an illustrative 0.75 VCC rising maximum and 0.15 VCC falling minimum.
Against 2.62 V high and 0.50 V low, margins are +145 mV and **−5 mV**
at rated DC drive. A lightly loaded pad may pull closer to ground.
Verify ≤0.40 V low and ≥2.60 V high at both pin 2 inputs before
accepting this prototype. Repeat for U140.6 to both load inputs
and each serial input. U20.9 into U39.31 has 1.2 V high and 0.7 V
low DC margins at 20 µA with RP2040 pulls disabled. Confirm loaded
settling before sampling. None of the normalized thresholds is a
guarantee at 3.3 V.

### Routed Schmitt sensitivity

Run `python -m boards.ci.scan_delay PATH/TO/ac-efuse.kicad_pcb`.
The placement map selects the Schmitt screen automatically.
Keep the [original load sweep](x035-delay.md#routed-timing-results),
including 4 and 10 pF serial trials. The 200 affected cases comprise
48 serial edges, 64 COMMIT edges and 88 clock cases including skew.
The normalized 2 and 4.5 V thresholds motivate a 30–75% rising clock
window. Mirror the lowest falling point of 15% onto an 85% rising
crossing for data and pulse widths. Retain 5 ns hold, 310 ns combined
launch and setup and 125 ns clock phases as conservative screens.

| Link           | Hold margin | Setup margin |
| -------------- | ----------: | -----------: |
| U28.9 → U21.10 |     9.39 ns |    457.97 ns |
| U21.9 → U20.10 |     7.45 ns |    458.05 ns |

No sampled U20 or U21 threshold recrossings appeared. Keep source
high and low each **≥158 ns** on this board. U20 requires 157.70 ns.
COMMIT reaches the wide upper crossing by 37.49 ns at both receivers.
Allow 1 µs from load release to the next clock. In the previous HC layout sensitivity study,
applying 85% also to the active rising clock gives −1.85 ns hold at
U20 under the 5 ns reserve. Confirm the actual rising thresholds,
clock skew, loaded pulse widths and both data polarities. Slower clocks
cannot correct same-edge hold. These results support a conditional
prototype trial subject to the clamp and drive checks above.
