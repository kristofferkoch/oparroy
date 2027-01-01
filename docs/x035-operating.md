# Eight-tile power and temperature

The current, startup and thermal estimates use the
[protected 1 MHz delay candidate](x035-delay.md). The filled board
has SHA-256 `d0fc718aa79ac27df3ef5cc1e81d02845bb910c2ce70454bba72743128db500a`.
All 1,095 sites match the capture for pad nets, DNP flags and values.
Recheck after any load or copper changes. See the
[prototype limits](x035-electrical.md#power-and-restart).

Enable **one tile per 5 ms or slower** on the protected TPS22919 fixture.
Wait for a configured source that permits 500 mA. These scenarios assume
normal traffic with no debug contention, forced faults or external loads.
Check the host limit separately from the eFuse path.

## Attended prototype decision

The power model supports an attended bench build under these conditions.
Use a monitored 4.5–5.25 V source with a controlled 100 µs ramp and
≤0.4 Ω total cable loop. Keep the board open at ≤40 °C local ambient.
Use external current measurement. Keep the ADC idle, debug disarmed and
all tiles off until authorization. Stop above 100 mA during plug-in, at
425 mA fused or 500 mA total after authorization, or on any fault.
Do not assume that a USB host supplies the modeled ramp.

On the first isolated tile, measure switch slew before adding loads.
Require ≤5.4 mV/µs, ≥4.10 V at U30 input while regulated and 3.2–3.4 V
at the regulated loads. Check each additional tile individually. Stop
at an inferred junction of 110 °C. Confirm C26 effective capacitance
above 0.5 µF and check stability, load steps, discharge and restart
against the [scope criteria](x035-electrical.md#power-and-restart)
before exercising the array. Keep fault injection, automated retries,
enclosed operation and standalone host use outside this decision.

## Supervisor startup

[TileStartup](../firmware/supervisor/tile_startup.hpp) owns the chain
exclusively during all-eight startup. Give it a single non-reentrant polling
context. The [scan header](../firmware/supervisor/x035_scan.hpp) must match
the protected board generator byte for byte. Copy the regenerated header
alongside the firmware when changing the scan assignment. The board test
checks this match. Never use this sequence on the active-low PMOS control.

Call `poll(bus)` with these synchronous operations.

- `usb_authorized()` requires valid USB power permission and readiness
  to start the tiles. Latch any loss of permission until observed.
- `disarm_debug()` drops the programming request and floats the debug
  drivers. Keep them safe throughout startup. `debug_safe()` checks this.
  A stale high request can reattach when storage clear releases.
- `disable_outputs()` leaves GPIO22 high. `enable_outputs()` pulls it low.
  `outputs_enabled()` reads the enable command back at the pin. The
  [guard circuit](x035-clear.md#pins-and-guard-logic) delays storage clear relative
  to the programming disconnect. The 594 drives its outputs low under clear.
- `idle_commit()` sets raw COMMIT high. `commit_high()` reads that source.
  `shift(bit)` samples SDI before each rising shift clock and returns the
  sample. Keep the source high during shifts. `commit()` pulses it low
  then high and returns success only once the latch edge has completed.
- `now_us()` reads the free-running unsigned 32-bit microsecond counter.
  Measure from the completed power latch. A late poll cannot batch starts.

Once authorized, keep the supervisor disabled and raw COMMIT high for
at least 10 µs. Shift 104 zeros. The gate holds COMMIT low and forces
both 165s into parallel load. Ignore the preflush readback. Enable at
GPIO22 so the gated COMMIT rises while storage clear still holds. Wait
at least 10 µs for release. Shift a fresh zero frame twice, checking
the entire second echo including padding, then deliberately pulse COMMIT.
Repeat the two-pass verification and pulse for each cumulative power
frame in tile order. Before shifting a frame for COMMIT, require the
exact cumulative power bits and zeros everywhere else. Reject shunts,
breaks, stimulus and padding even if the frame would echo correctly.
Only the planned shutdown path may add T0 KA_CUT.

On failed echo, failed pulse, pin fault or loss of permission after
startup begins, disarm debug, disable and latch Fault. Investigate,
requalify the supply and restart with a fresh instance. Running means
all eight commands latched and a final 5 ms wait completed. Verify
rail voltage before attaching debug or stimulus. Follow the [cut sequence](x035-usb.md#sources-during-a-cut)
for planned shutdown.

## USB power commands

The [supervisor build](ci-bringup.md#supervisor-recovery) produces two
images with distinct build IDs. Keep `supervisor.uf2` for 100 mA smoke
tests. Use `supervisor-tps22919.uf2` only with the protected active-high
board or its simulated fixture. Confirm GPIO22, delayed storage clear,
gated COMMIT and all eight ON edges on the bench. Qualify the individual
tiles and the [attended limits](#attended-prototype-decision) before
authorizing the whole array.

Supply the intended supervisor serial number. Check the configured source
and current monitor before granting permission. The host's explicit
[START request](../DESIGN.md#supervisor-usb-protocol) asserts that the
source permits 500 mA. Firmware checks USB state and the declared budget.
It cannot measure available current, supply voltage or tile power.

```sh
uv run python scripts/supervisor_smoke.py --serial "$SERIAL" --power status
uv run python scripts/supervisor_smoke.py --serial "$SERIAL" --power start --allow-500ma
uv run python scripts/supervisor_smoke.py --serial "$SERIAL" --power stop
```

Closing the client leaves the current command in effect. After a host
timeout check the actual rails and query STATUS before taking any action.
Do not retry START automatically. Only the polling loop advances power
steps. Each transition uses the RP2040 timer and checks both shift passes.
The first gated edge under storage clear precedes the deliberate pulses.
The USB event hook releases GPIO22 on suspend, unplug or bus reset.
A failed transfer or sampled pin or echo fault also aborts active power
control. The supervisor keeps debug disarmed. A fault or completed stop
requires a fresh supervisor boot before another start.

For STOP before T0 starts, release OE immediately. Otherwise drive all
four PWM sources low, leave the local wipers selected, keep the current
tiles powered and latch T0 KA_CUT with WD_DEFEAT low. Wait at least
[6 ms](x035-switch.md#pot-override) for the filters and
[watchdog](x035-usb.md#watchdog-discharge), then verify and latch
all power bits low with KA_CUT still high. Release OE after the cut.
Check the physical release and last pump edge on the bench. Emergency
loss of permission skips the drain. Do not use RESET for planned cuts.

Run `meson test -C build/host supervisor-scan-pads supervisor-usb`
for simulated ramp, echo, permission loss and shutdown checks. The
model assumes a clear delay. Scope actual clear timing and check
transient pin faults, current and discharge separately.

## Reproduction

Enter the Nix shell. Use a fresh output directory and the protected
[layout generator](x035-delay.md#reproduction). Keep its reference
map alongside the board. The optional thermal dependency group builds
PyCairo against the native Cairo library.

```sh
uv run --frozen python -m boards.ci.x035_delay_route build/protected
OPENBLAS_NUM_THREADS=1 uv run --frozen --group thermal python -m boards.ci.x035_power \
  --delay build/protected/ac-efuse.kicad_pcb build/operating --sweep
```

For the earlier [protected layout](x035-efuse.md#protected-layout), generate
with `boards.ci.x035_efuse_route` and omit `--delay`.

The command verifies the saved pad map, population and U30 pad geometry.
It writes `report.json` with the PCB digest, load breakdown, SPICE results,
thermal assumptions and junction estimates. Each NPZ stores grid edges in
mm and layer rises in K/W, front first. Multiply by regulator loss for the
regulator-only temperature rise. Omit `--sweep` to keep only nominal and
reduced cooling. The sweep adds grid refinement, plating, no-via and
airflow comparisons. Run the [release review](ci-bringup.md) separately.

## Current

The [budget](../design/x035_operating.py) extends the
[recovery allowances](x035-usb.md#dc-estimate). Each group names a
representative heat source. Count the ADC and INA once on the shared
supply. Include eight enabled switch currents and enable pulls. Allow
11 mA of LDO ground current under load. Raw VBUS housekeeping lies
outside the fused total. The 425 mA comparison uses the low end of the
[TPS259470 setting](../datasheets/TPS259470/notes/facts.md).

| Scenario | Shared including LDO | Eight tiles |    Fused |   Margin |
| -------- | -------------------: | ----------: | -------: | -------: |
| Active   |              87.2 mA |    100.9 mA | 188.2 mA | 236.8 mA |
| Heavy    |             129.4 mA |    192.7 mA | 322.1 mA | 102.9 mA |
| Midrail  |             137.4 mA |    192.7 mA | 330.1 mA |  94.9 mA |

Heavy tile currents range from 23.19 mA on T6 to 24.47 mA on the
odd tiles. Midrail adds 0.5 mA for each of the sixteen parallel
[Schmitt inputs](x035-electrical.md#schmitt-inputs-and-backfeed) after
authorization. Apply 4 mA to each package in the heat model. This is
a sensitivity trial for slow inputs. No vendor maximum for sustained
midrail current is assumed. Check both packages during tile transitions.

The protected build has 83 selectors, eleven HC594s, two HCS165s and
one each of the HCS08 and HCS14. Allow 10 µA per selector and 80 µA
per scan or guard package as a static planning estimate. Include
guard transitions in the scan activity reserve. This adds 0.15 mA over
the earlier selector and 595 population. The recovery write allowance
is 76.83 mA before modeling the green LED and inlet. The eleven return
and two buffer capacitors raise shared 3V3 bypass from 39.8 to 41.1 µF.

Both scenarios add 1.718 mA above the common scan reserve. Model all
twelve 82 pF shunts at +5% charging through a full 3.3 V swing on
alternate shifts at 1 MHz. This adds 1.705 mA at the register drivers.
Charge each of the three address outputs once per two 104-bit frames.
Allow 100 pF per output as a sensitivity case and use the
[typical 16.3 pF per switching input](../datasheets/74LVC2G17/notes/facts.md#address-buffer-switching).
This adds 5.54 µA dynamic and the two packages add 8 µA static.
The series resistors dissipate part of the charging energy. Keep the
full estimate at the driver sites in the thermal model. Check actual
routed capacitance, midrail current and activity before release.

Active uses 4.2 mA typical per MCU, flash read and 10 mA scan activity.
Heavy assumes 10 mA per MCU, 30 mA for the RP2040, flash program, 30 mA
scan activity and increased LED, IO and watchdog loads. The 3.3 V AC
training trial averages positive driver and guard supply currents after
the first byte. With the fitted contact clamps and 2 pF local, it gives
0.99 mA at 10 cm and 1.41 mA at 3 m per two-port circuit. Compare those
with the 1.8 and 3 mA tile link allowances. Measure actual activity and
ripple. These are estimates with no guaranteed upper bound.

## Rail allocations

**The last staged start leaves 6.96 mA to the 425 mA screen.**
Use the following allocations for attended qualification. They constrain
the load we can accept. They do not establish what the assembled board
draws. Require the [inlet and recovery checks](x035-electrical.md#power-and-restart)
before enabling the array. Exclude external loads, fault stimulus,
debug contention and powered probes on the target reference.

Run from the project shell with the routed PCB and its sibling JSON map.

```sh
uv run --frozen python -m boards.ci.x035_rails build/protected/ac-efuse.kicad_pcb --startup > build/rails.json
```

The [screen](../boards/ci/x035_rails.py) records the PCB hash, checks
pad mapping and fingerprints the fitted values and pin numbers on
each supply. The [scan replay](x035-delay.md#what-the-driver-sees)
file gives 243 direct shared 3V3 attachments including bypasses and
test points, 16–19 on each switched rail and three on T6/F8_sns.
Reconcile the supplier archive and substitutions before carrying these
results to another file. The shunt, UIM sense pins and switch output
carry the T6 path. Count the load once downstream and the INA supply
once on shared 3V3.

### Load limits

- **Raw VBUS ≤2.5 mA** outside the eFuse output after charging. At
  5.25 V allow 610 µA for [U128](../datasheets/TPS259470/notes/facts.md)
  and put full voltage across each of Rdrive, Ren, Rflt, Rov and Rred
  at −5%, even with the red LED shorted. Sum 2.092 mA. Verify the
  residual for leakage and tolerances. Check exposed capacitor inrush
  separately at attach.
- **Shared ≤150 mA fused**, including ≤11 mA U30 ground. Retain the
  [midrail scenario](#current) with its 30 mA internal scan reserve
  and supervisor link allowance. Replace green LED current with
  3.4 V / 446.5 Ω, charge all three 47 kΩ address pulls at −5%, and
  replace the shunt and buffer switching estimates with the routed
  calculation below. This gives 144.39 mA before off-tile injection
  or programming. Allow 321 µA per unpowered neighbour as a
  [cut trial](x035-electrical.md#attended-cut-procedure). During single-tile
  debug, budget both wires at ≤300 pF each including probes and ≤1 MHz
  charging frequency, another 2.04 mA. This leaves 1.32 mA shared.
  Verify target flash draw within its tile limit. These ceilings do
  not qualify debug timing or authorize concurrent programming and traffic.
- **Each powered tile ≤25 mA** excluding its own ramp charge. The
  heavy case leaves 1.13 mA on T0, 0.53 mA on each odd tile, 1.14 mA
  on T2 and T4 and 1.81 mA on T6. Include local pulls, indicators,
  watchdog and payload alongside both links. Check MCU, flash, buzzer,
  LED duty, sustained training and worst traffic independently.
  [Typical MCU draw](ci-supply.md#x035-dc-budget) and the link model
  give no maximum. Measure each branch, including T0 watchdog release
  during STOP. Do not average excess on one tile across idle tiles.
- **One charging bank ≤68.04 mA** on top of the running allocation.
  Use (10.3 + 0.2) µF × 1.2 × 5.4 mV/µs. Check effective load,
  slew and completion before the next enable at least 5 ms later.
  The [switch](../datasheets/TPS22919/notes/facts.md) lacks a maximum
  slew guarantee. If the branch draws more, withhold the next start.
  Longer spacing cannot fix a single excessive ramp.

For scan, sum the fine ladder capacitances and allow 10 pF per input.
Add the +5% serial capacitors and typical buffer CPD as in the
[current study](#current). At 3.4 V and 1 MHz charge SRCLK every cycle,
serial data every other cycle, clear and COMMIT once per 104 clocks
and each address output once per 208 clocks. SRCLK totals 202.68 pF.
North, south and middle including CPD reach 104.41, 79.97 and 97.69 pF.
Total modeled charging across 21 trees is 2.811 mA. Keep endpoint
I/O and internal losses in the reserves. Check [pin pulses](x035-delay.md#first-article-scan-stress)
separately. Average charge cannot bound supply bounce.

### Host and dropout

| State                                        | Fused mA | VBUS mA | Host allowance mA |
| -------------------------------------------- | -------: | ------: | ----------------: |
| Recovery write estimate with green allowance |    84.45 |   86.95 |               100 |
| Disarmed scan stress                         |   146.96 |  149.46 |               500 |
| One target programming trial                 |   173.68 |  176.18 |               500 |
| Eight tiles with both links at allocation    |   350.00 |  352.50 |               500 |
| Last staged start at allocation              |   418.04 |  420.54 |               500 |

Keep all tiles off before configuration. The 100 mA smoke image
omits SCAN from discovery and rejects it on the wire. Use the configured
500 mA image and give [explicit permission](ci-bringup.md#disarmed-scan)
for each SCAN. Only Waiting accepts it. START requires its own grant.
Check actual boot, USB, flash reads and writes against 100 mA.
On permission loss disarm and stop. Qualify suspend and unplug separately.

For a 4.5–5.25 V source allow ≤0.4 Ω cable loop and **≤0.25 Ω**
combined connector, PCB and return losses to U30, excluding the
45 mΩ eFuse screen. At maximum staged load the low corner gives
4.5 − 0.42054 × 0.65 − 0.41804 × 0.045 = **4.208 V** at U30.
Loss is monotonic in both currents, so smaller loads retain
about 108 mV or more above the [4.10 V screen](../datasheets/TLV1117LV/notes/facts.md#ci-substitution-trial).
Require measured dropout ≤700 mV across load and temperature. At the
high corner keep overshoot below the [OVLO threshold](x035-efuse.md#circuit-and-recovery).
At 350 mA fused and 3.2 V out the steady U30 loss screen is 0.753 W.
Repeat the [thermal check](#steady-thermal-model) at the accepted load.

Require 3.25–3.40 V at U30 OUT while regulated. Allow ≤40 mΩ common
distribution loop at 418.04 mA and ≤0.70 Ω branch copper and return
at 25 mA. Allocate ≤225 mΩ to the switch and ≤83 mΩ to the T6 shunt.
This leaves ≥3.208 V on running T6 and ≥3.210 V elsewhere. Measure
differentially at each load and U30, including the shared consumers,
while another tile starts. Include the actual return path in each drop.
Exclude the charging tile from the running floor until settled. The
resistance figures are acceptance limits. Confirm them on the assembly,
especially the switch at 3.2 V and the shared return. The combined
[regulation spread](../datasheets/TLV1117LV/notes/facts.md#ci-substitution-trial)
alone cannot establish the required output floor.

### Startup cross-checks

At 4.5 and 5.25 V the optional [startup deck](#startup-transients)
with 139 mA shared output, 25 mA per tile and 0.5 µs steps reaches
413.54 mA fused, ≤414.36 mA at VBUS and 3.260 V minimum shared rail.
Minimum U30 input is 4.316 V at low line. This separate resistive
trial retains the original cable, switch, LED and PCB assumptions.
Use the allocation calculation above for the additional drop allowances.

All eight ramping together demand 894.32 mA before limiting. One extra
470 Ω high-side fault path at −5% to ground during the last start
raises demand to 425.65 mA. Exclude both cases. The [eFuse trip range](../datasheets/TPS259470/notes/facts.md)
extends above 500 mA. It cannot enforce host permission. Verify actual
limiting threshold, no fault indication and the transient and DC limits
at each step. Stop on a failed limit and review the capture or operating
mode before retrying.

## Startup transients

The [protected inlet](x035-efuse.md) drives a 4.5 V source case with
0.4 Ω loop and 500 mA source ceiling. Ramp the recovery load to the
operating load at 34–35 ms. Start at 40 ms to isolate the enable event.
This assumes prior authorization. Charge each 10.3 µF bank plus 0.2 µF
equivalent guard and bias load, with 20% extra capacitance. Include the
82 mΩ measurement shunt. Resistive loads draw slightly less as 3V3 falls.

| Heavy, 425 mA limit | Switch slew | Peak fused | Minimum 3V3 |
| ------------------- | ----------: | ---------: | ----------: |
| Staged              |   2.7 mV/µs |     351 mA |     3.266 V |
| Staged              |   5.4 mV/µs |     384 mA |     3.263 V |
| Simultaneous        |   2.7 mV/µs |     425 mA |     2.603 V |
| Simultaneous        |   5.4 mV/µs |     425 mA |     1.829 V |

For the heavy 5.4 mV/µs staged case, reducing the maximum transient step from
2 to 0.5 µs changes the peak from 384.284 to 384.294 mA. This leaves
40.7 mA to the modeled low limit. The transient uses aggregate loads
and omits individual scan-edge current spikes.

With the midrail load, 5.4 mV/µs staging at 4.5 V and a 0.5 µs step
gives 392.132 mA fused, leaving 32.868 mA. The regulated rail reaches
a minimum of 3.262 V. U30 input reaches 4.325 V, leaving 225 mV above
the input screen. At 5.25 V and 2 µs step, VBUS demand peaks at
392.948 mA after authorization. At 4.5 V and 10 mV/µs even staged
enables hit the 425 mA limit and U30 input falls to 3.997 V. The
modeled 3V3 rail still reaches 3.256 V at its minimum. Watching 3V3
alone misses the limiting event.

The 100 µs plug-in peaks at 90.44 mA at 4.5 V and 90.47 mA at 5.25 V,
leaving about 9.5 mA before authorization. At 4.5 V the first millisecond
draws 8.82 µC and 3V3 first reaches 3.2 V after 19.64 ms. Doubling the
eFuse ramp rate in `design.x035_efuse_sim.deck` with `slew_scale=2`
gives 102.65 mA. A 1 µs source edge reaches 500 mA. Check the actual
inlet slew and USB current before relying on the nominal result.

The simultaneous cases deliberately exercise limiting. Actual switch
slew has no guaranteed maximum here. Check the rail at the loads during
plug, restart and release, including regulator stability and hot-plug
overshoot. Keep 3V3 within 3.2–3.4 V.

## Steady thermal model

The [finite-volume solver](../boards/ci/x035_thermal.py) uses saved
copper contours at 50 µm raster pitch and 35/15/15/35 µm copper with
0.21/1.06/0.21 mm dielectric. Confirm this stackup before reuse.
It spreads heat laterally in parallel across width and in series along
the heat path. Model through-via barrels at 12 perimeter points.
Component holes receive no barrel credit. The sheets retain drill
centres. Apply combined convection and radiation on both faces.
Require the integrated sink power to match the one-watt source.

Use (VIN − VOUT) × IOUT + VIN × 11 mA for U30 loss. Add reciprocal
heating from nearby parts at their footprint centres. Approximate the
package drop using the [TI junction-to-board metric](../datasheets/TLV1117LV/notes/facts.md).
Keep the separate junction-to-ambient reference out of this sum.

- Nominal uses 10 W/m²K per face, 20 µm plating and FR4 at 0.30 W/mK.
  Apply 85% through the tab, 7% through the other output and 4% through
  each remaining lead. With 0.10 mm local cells, board spreading reaches
  42.31 K/W.
- Reduced cooling uses 6 W/m²K, 15 µm plating, FR4 at 0.25 W/mK
  and all heat through the tab. With 0.15 mm local cells,
  board spreading reaches 57.21 K/W.

The heavy 25 °C case at 5.0 to 3.3 V gives
58 °C nominal junction temperature. At 40 °C and 5.25 to 3.2 V,
0.696 W gives 79.1 °C nominal or 90.4 °C with reduced cooling. The
midrail case reaches 80.0 °C nominal or 91.6 °C with reduced cooling.
At that same 40 °C corner the 425 mA limit case reaches 105.9 °C
with reduced cooling, leaving just 4.1 °C to the prototype stop point.
The limit case scales the active load distribution to 414 mA output.
With reduced cooling at 55 °C ambient and 5.25 to 3.2 V, the
heavy case reaches 105.4 °C and the limit case reaches 120.9 °C.
That leaves just 4.1 °C to 125 °C in the limit case. Check the allowed
ambient and sustained load together. The 5.49 V sensitivity assumes OVLO has not tripped. These estimates
depend on solder, heat split, enclosure and airflow. Confirm the stackup and
define acceptance limits before ordering. Measure populated temperatures and
margin to 125 °C during first-article bring-up.
