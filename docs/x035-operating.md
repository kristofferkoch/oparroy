# Eight-tile power and temperature

Enable **one tile per 5 ms or slower** on the protected TPS22919 fixture.
Wait for a configured source that permits 500 mA. These scenarios assume
normal traffic with no debug contention, forced faults or external loads.
Check the host limit separately from the eFuse path.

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
- `disable_outputs()` releases OE. `enable_outputs()` pulls it low.
  `outputs_enabled()` reads back the actual enable state.
- `shift(bit)` samples SDI before each rising shift clock and returns
  that sample. Keep COMMIT high throughout both 104-clock shifts.
  The second shift checks the first shift's echo, including padding.
  Only `commit()` pulses COMMIT low and back high. Return success after
  the rising edge has completed. A queued DMA transfer is insufficient.
- `now_us()` reads the free-running unsigned 32-bit microsecond counter.
  Measure from the completed power latch. A late poll cannot batch starts.

Latch zero under disabled OE, then drive cumulative power frames in
tile order. All other bits stay zero. On a failed echo, failed commit,
unexpected OE release or loss of permission during startup, release OE
and latch Fault. Investigate the failure, requalify the supply and start
with a fresh instance and zero frame. Never resume a stale power mask.
Running means all eight commands latched. Verify rail voltage separately
before attaching debug or stimulus. Follow the
[cut sequence](x035-usb.md#sources-during-a-cut) for planned shutdown.

The host test drives this firmware against a serial register model.
The [supervisor application](ci-bringup.md#supervisor-recovery) still
needs a USB permission source, timer and physical scan transport. Confirm
OE and the eight ON edges with a scope before trusting the board.

## Reproduction

Enter the Nix shell. Use a fresh output directory and the protected
[layout generator](x035-efuse.md#protected-layout). Keep its reference
map alongside the board. The optional thermal dependency group builds
PyCairo against the native Cairo library.

```sh
uv run --frozen python -m boards.ci.x035_efuse_route build/protected
OPENBLAS_NUM_THREADS=1 uv run --frozen --group thermal python -m boards.ci.x035_power \
  build/protected/ac-efuse.kicad_pcb build/operating --sweep
```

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
| Active   |              85.4 mA |    100.9 mA | 186.3 mA | 238.7 mA |
| Heavy    |             127.6 mA |    192.7 mA | 320.2 mA | 104.8 mA |

Active uses 4.2 mA typical per MCU, flash read and 10 mA scan activity.
Heavy assumes 10 mA per MCU, 30 mA for the RP2040, flash program, 30 mA
scan activity and increased LED, IO and watchdog loads. The 3.3 V AC
training trial averages positive driver and guard supply currents after
the first byte. With the fitted contact clamps and 2 pF local, it gives
0.99 mA at 10 cm and 1.41 mA at 3 m per two-port circuit. Compare those
with the 1.8 and 3 mA tile link allowances. Measure actual activity and
ripple. These are estimates with no guaranteed upper bound.

## Startup transients

The [protected inlet](x035-efuse.md) drives a 4.5 V source case with
0.4 Ω loop and 500 mA source ceiling. Ramp the recovery load to the
operating load at 34–35 ms. Start at 40 ms to isolate the enable event.
This assumes prior authorization. Charge each 10.3 µF bank plus 0.2 µF
equivalent guard and bias load, with 20% extra capacitance. Include the
82 mΩ measurement shunt. Resistive loads draw slightly less as 3V3 falls.

| Heavy, 425 mA limit | Switch slew | Peak fused | Minimum 3V3 |
| ------------------- | ----------: | ---------: | ----------: |
| Staged              |   2.7 mV/µs |     349 mA |     3.266 V |
| Staged              |   5.4 mV/µs |     382 mA |     3.263 V |
| Simultaneous        |   2.7 mV/µs |     425 mA |     2.601 V |
| Simultaneous        |   5.4 mV/µs |     425 mA |     1.809 V |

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
  each remaining lead. Local cells of 0.25, 0.15 and 0.10 mm give
  43.57, 42.29 and 42.20 K/W of board spreading.
- Reduced cooling uses 6 W/m²K, 15 µm plating, FR4 at 0.25 W/mK
  and all heat through the tab. Board spreading reaches 57.02 K/W.

On board `bc6118028e1a`, the heavy 25 °C case at 5.0 to 3.3 V gives
58 °C nominal junction temperature. At 40 °C and 5.25 to 3.2 V,
0.69 W gives 79 °C nominal or 90 °C with reduced cooling. The
limit case scales the active load distribution to 414 mA output.
The 5.49 V sensitivity assumes OVLO has not tripped. These estimates
depend on solder, heat split, enclosure and airflow. Check populated
temperatures and margin to 125 °C before release.
