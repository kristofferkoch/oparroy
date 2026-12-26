# Supervisor-only USB recovery

Use the [integrated layout](scan-dvi.md#default-off-layout) for the
[active-high candidate](../design/x035_tps.py). The [local routed board](ci-reset-bank.md#local-nfet-comparison)
remains a PMOS control. Do not order either from this screen.

Replace all eight high-side branches with the
[TPS22919 connection](x035-switch.md#hardware-and-default-state).
The same 595 pads drive `POWER_ON` bits. Zero or disabled outputs
request all tiles off. Keep the T6 shunt downstream of QOD.
Use the paired scan header. Repeat the reset-state and isolation proofs
before using firmware. A flat layout copy cannot inherit those proofs.
Verify ON, OE, stale COMMIT and PC3 through power ramps and RUN.

```sh
uv run python -m design.x035_usb --netlist >build/ac-tps.net
uv run python -m design.x035_usb >build/usb.json
```

## Sources during a cut

An off switch does not isolate the pads. The
[board readback](../tests/test_x035_integrated.py) finds these paths on
the [integrated board](scan-dvi.md#default-off-layout). Use its TX indices
only with the matching header. A high select joins 4 to 1 on the
[3157](../datasheets/SN74LVC1G3157/notes/umw.md).

- **T0 watchdog.** R110 (470 Ω) feeds U58 from T0/3V3N. U58 stays
  on permanent 3V3. The switched feed removes the steady pull from
  permanent 3V3 to U50.22 (PB7). Allow [C54 to discharge](#watchdog-discharge).
- **Pot inputs.** TX 55, 50, 102 and 103 select filtered U39 PWM for
  T1, T3, T5 and T7 respectively. A high output sees 10 kΩ before
  the mux and 1 kΩ after it. The 100 nF filter sits after the 10 kΩ
  and can still drive MCU pin 10 through the mux and 1 kΩ after PWM
  stops. Return to the local wiper while the target is powered.
- **UART monitor.** With OE high, R13–R15 pull the address to zero.
  U10, U11 and U13 then connect U39.16 directly to U50.25. U128 only
  inhibits the programmer. Keep U39.16 an input with no pull-up,
  including during recovery, and verify its reset bias on hardware.

OE high disables the outputs without erasing the latch. Keep OE high
through a fresh all-zero COMMIT and verify the serial echo before
enabling. An echo alone cannot prove that COMMIT reached each latch.
The [command check](../design/x035_tps.py) treats each re-enable as a
fresh start. Require a powered, independently qualified tile before
asserting either override. Clear it in a separate commit, verify the
mux has released and then cut. A shared edge cannot enforce that order.
Run `uv run pytest -q tests/test_x035_usb.py` for these transitions.

This command check provides no hardware interlock on asynchronous
power loss. Follow [programmer disarm](ci-program.md#attach-sequence),
clear segment fault drives and check both [live neighbours](ci-bringup.md#decisions-before-ordering).
Scope the target rail and pad together through RUN and OE changes,
including a charged PWM filter. Qualify the
[disconnected pad limits](../datasheets/CH32X035/notes/power-reset.md#supply-envelope)
before exercising live cuts.

## Watchdog discharge

For a planned cut with OE active, keep T0 powered and commit
`WD_DEFEAT` low (TX 53) and `KA_CUT` high (TX 64). Confirm U58 has
released and U57 has isolated the keep-alive. Wait at least **3 ms**
after the later of release and the last pump edge. Then commit
`POWER_ON` low (TX 79) with `KA_CUT` still high. The command check
takes elapsed time from its caller. Firmware must implement the delay.
Overlap this trial with the [pot drain](x035-switch.md#pot-override)
and keep the [UART input passive](x035-debug.md#uart-monitor-during-cuts).

Run `uv run python -m design.x035_watchdog_cut`. With VIN present,
the typical 24 Ω [discharge path](../datasheets/TPS22919/notes/facts.md)
and 10.3 µF give 247 µs. C54 (10 nF) bleeds through R120 (47 kΩ)
in 470 µs per time constant. Compare peak PB7 minus 3V3N with the
[0.30 V limit](../datasheets/CH32X035/notes/power-reset.md#supply-envelope).

| Delay | Nominal, 3.3 V | Sensitivity case |
| ----- | -------------: | ---------------: |
| None  |        0.767 V |          1.926 V |
| 3 ms  |      \<0.001 V |          0.250 V |

Start PB7 at the supply. For sensitivity use 3.4 V, half rail
capacitance, +20% C54, +5% R120, 330 Ω across the rail and 5 µA
net into PB7. At 1 ms delay the peak still reaches 0.453 V.
At 10 µA the 0.494 V leakage floor defeats any delay. Neither
current is a measured bound. Leaving an ideal U58 closed gives
0.027 V peak nominally, but OE can release it at any time.

The passive model omits further pump charge, diode conduction and
pad clamps. It predicts unclamped voltage, without establishing
injection current. Scope U50.22 and 3V3N together after the last
keep-alive, through commanded cuts, abrupt OE or RUN changes and
loss of VIN. Check the leakage floor and peak difference before
accepting this sequence. An unexpected shutdown can skip the wait.

### Abrupt power loss

The same command reports a separate `clamp` sweep. Start C54 and
3V3N at 3.3 V. Open U58 and stop pumping. Prescribe the local rail
and give PB7 the entire injection path. Use an illustrative knee
above VDD and 20 Ω dynamic resistance. Integrate current for 2 ms.
The knee sweep tests sensitivity. The 0.30 V **voltage rating**
does not specify conduction onset or allowable current.

| Rail shape         |   Knee |    Peak | Time above 1 µA |  Charge |
| ------------------ | -----: | ------: | --------------: | ------: |
| 247 µs exponential | 0.30 V | 43.7 µA |          475 µs | 7.61 nC |
| 247 µs exponential | 0.50 V | 29.5 µA |          308 µs | 3.84 nC |
| 247 µs exponential | 0.60 V | 21.5 µA |          227 µs | 2.23 nC |
| 115 µs exponential | 0.50 V |  159 µA |          310 µs | 15.1 nC |
| 100 µs linear fall | 0.50 V |  319 µA |           82 µs | 23.5 nC |
| 33 µs linear fall  | 0.50 V |  989 µA |           29 µs | 26.5 nC |

The 115 µs case halves rail capacitance and adds a 330 Ω load.
At 500 µs exponential decay the rail outlasts C54 and the model
gives zero injection. A 33 µs linear fall needs about 1 A from
10.3 µF. It tests the [falling slew limit](../datasheets/CH32X035/notes/power-reset.md#supply-envelope).
USB removal does not impose that waveform. Falling VIN can weaken
[QOD](../datasheets/TPS22919/notes/facts.md).

C54 alone holds 33 nC and 54 nJ. Even returning its whole charge to
10.3 µF would raise that rail by only 3.2 mV. Occasional loss looks
unlikely to sustain a rail or heat the pad appreciably. Retain the
planned delay for repetitive cuts. There is no validated PB7 clamp
curve here. U58.4 sees SEL directly. On the delay board U20.6 sees SEL through 10 kΩ. OE release can reconnect
PB6 through U57 and a further edge through the 22 nF pump changes
the charge budget. Check the last PB6 edge alongside SEL, local VDD
and VIN on hardware. A shorted supply requires a separate fault model.

## DC estimate

The [screen](../design/x035_usb.py) counts fitted 3V3 consumers
once per package. Keep scan disabled, external contacts unloaded,
fault shunts open and all tiles off. Assume valid logic inputs.
Budget current through both linear regulators without a voltage
conversion credit. Use these mixed-condition figures to plan tests.

| Load                                                                                                                                  | Basis                                                                |             mA |
| ------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------- | -------------: |
| [RP2040 BOOTSEL](../datasheets/RP2040/notes/power-design.md#bootsel-consumption)                                                      | Idle / active maximum averages                                       |    19.2 / 21.0 |
| [W25Q16JV](../datasheets/W25Q16JV/notes/facts.md#usb-programming-load)                                                                | Standby / read / erase or program                                    | 0.05 / 20 / 25 |
| [UMW selectors](../datasheets/SN74LVC1G3157/notes/umw.md)                                                                             | 84 × 10 µA                                                           |           0.84 |
| [595](../datasheets/74HC595/notes/facts.md#static-supply-screen) and [165](../datasheets/74HC165/notes/facts.md#static-supply-screen) | 11 + 2 at 80 µA                                                      |           1.04 |
| [Supervisor buffers](../datasheets/74LVC2G17/notes/facts.md#static-supply-screen)                                                     | Two at 4 µA                                                          |          0.008 |
| [Switch shutdown](../datasheets/TPS22919/notes/facts.md)                                                                              | Eight at 0.8 µA                                                      |         0.0064 |
| [INA241](../datasheets/INA241/notes/facts.md) and [ADC](../datasheets/ADCS7476/notes/facts.md)                                        | Zero sense and full-rate conversion allowances                       |            4.8 |
| Pull-ups                                                                                                                              | All five low at 3.4 V with −5% resistance, including OE as a reserve |          5.414 |
| Cut-rail injection                                                                                                                    | Charge 321 µA per tile to this supply                                |          2.568 |
| [TLV1117LV](ci-supply.md#x035-dc-budget) ground current                                                                               | Comparison allowance                                                 |             11 |
| Unallocated                                                                                                                           | Trial reserve for internal regulator, analogue, I/O and leakage      |              5 |

| State                           | Estimated VBUS mA | Margin to a 100 mA test source |
| ------------------------------- | ----------------: | -----------------------------: |
| Idle recovery                   |             49.93 |                          50.07 |
| Active USB, flash standby       |             51.73 |                          48.27 |
| Active USB, flash read          |             71.68 |                          28.32 |
| Active USB, flash erase/program |             76.68 |                          23.32 |

The RP2040 figures average seconds. HC and selector rows use other
test voltages. The 11 and 5 mA allowances lack upper-bound evidence.
The guard diode, two connectors and sixteen 470 Ω fault legs
receive no sustained load in these scenarios. Check guard charge,
probe loads, selector bias, USB cable drop, powered neighbours and
flash activity on hardware. A stuck fault leg can add about 7 mA.
Do not reuse the recovery totals for running firmware or suspend.

## Plug-in current

The eight new input capacitors bring the always-on 3V3 bank to
39.3 µF. The direct 10 µF VBUS bank and that output bank require
roughly 175 µC at 4.5 and 3.3 V before counting operating load.
The tile switches cannot slew-limit these capacitors.

Use the [instantaneous regulator approximation](ci-supply.md#x035-plug-and-cut-cycle)
with resistive write-case load, 4.5 V and 0.4 Ω loop. Compare a
hypothetical 0.1 Ω inlet switch with 1 µF ahead of it, the existing
10 µF downstream and a linear ceiling starting after the source ramp.

| Source ramp | Source cap | Inlet ramp |       Peak mA | Charge in first ms, µC |
| ----------- | ---------: | ---------: | ------------: | ---------------------: |
| 100 µs      |     500 mA |     Direct | 500 (limited) |                    237 |
| 1 ms        |     500 mA |     Direct |           296 |                    212 |
| 10 ms       |     500 mA |     Direct |          98.5 |                   5.70 |
| 1 ms        |     100 mA |     Direct | 100 (limited) |                   91.1 |
| 100 µs      |     500 mA |      10 ms |          98.6 |                   9.54 |
| 1 ms        |     500 mA |      10 ms |          98.6 |                   4.50 |

Every case reaches 3.293 V by 14 ms. A 10 ms inlet has little
headroom. Repeat `plug` with 12 µF, 47.16 µF, 76.677 mA, a 100 µs
source ramp and 500 mA ceiling. Inlet ramps of 10, 12 and 15 ms
peak at 103.0, 98.6 and 94.2 mA. Keep this as a comparison for
[the protected inlet](x035-efuse.md). The tile switches cannot limit
the initial charge demand. Test hot insertion on the intended CI hub
and cable with other ports active. Watch for adjacent port disconnects,
current limiting, partial power and supervisor resets. Repeat with a
cold hub start. Check full-load dropout after
[staged startup](x035-switch.md#limits-and-first-power).

These charge intervals are diagnostic. The model excludes controller
start-up, host negotiation and regulator loop response. Capture VBUS,
3V3 and RUN together during insertion, BOOTSEL and erase. Check
actual source permission and perform the [USB-IF inrush assessment](https://www.usb.org/document-library/usbet20).

## Reset and button sinks

Trial [2SK3018 C8562](../datasheets/2SK3018/notes/facts.md) at all
16 sites with 10 kΩ pull-downs. Keep the same G1/S2/D3 footprint
and no external termination. The TPS replaces the P-channel AO3401A.
The [AO3400A](fdv-gates.md#unterminated-alternatives) remains an
independent Basic option. The lighter sink saves about USD 0.88
per board before Extended setup at the linked prices. Confirm the
supplier revision and compare assembly quotes.

Replay the [original board and model inputs](fdv-gates.md#models-and-replay)
with the new load and pull. Use the existing routes as estimates.

```sh
uv run python -m boards.ci.sink_gate build/local/ac-local.kicad_pcb hc.zip hc595.ibs --small-sink
uv run python -m boards.ci.sink_gate build/local/ac-local.kicad_pcb hc.zip hc595.ibs --small-sink --enable
```

Across 336 simulations with 13 and 39 pF, VGS spans −0.968 to
3.591 V. The lowest enabled high at 100 ns is 2.907 V. The highest
pin peak reaches 49.5 mA and simulated shared ground movement reaches
0.652 V. Keep the U28 simultaneous release check. The manufacturer's
capacitance figures are unverified. Total gate charge at the actual
bias remains unknown.

For the [passive release calculation](fdv-gates.md#unterminated-alternatives),
use 25 pF wiring, +5% resistance and 12 µA hypothetical net leakage.
With 10 kΩ, the 13/39 pF gates reach the 0.7 V marker in 0.72/1.21 µs
versus 12.38 µs for 630 pF under the same assumptions. The leakage
floor falls from 592 mV at 47 kΩ to 126 mV at 10 kΩ. The pull costs
330 µA per asserted sink at 3.3 V, up to 5.28 mA for all sixteen.
Check quiet gate pickup during drain ramps and actual off leakage.
Confirm PC3 current and drain voltage, especially before adding
reset capacitance. A 13 Ω maximum at 1 mA and 25 °C does not
establish transient discharge capability.

### U28 quiet outputs

Append `--bank U28` to both replay commands above. Each mask selects
the high data bits in this order, least significant first, for the
[routed control](fdv-gates.md#models-and-replay).

| Bit | Pin   | Net             |
| --- | ----- | --------------- |
| 0   | U28.3 | T5/BTN_A        |
| 1   | U28.1 | T5/BTN_B        |
| 2   | U28.7 | T5/RESET_ASSERT |
| 3   | U28.5 | T6/RESET_ASSERT |

Keep all four loads on the shared power pins. Drive selected data
high to low with OE active, or assert OE with the selected data high.
Hold other data low. Each command covers 16 masks, two loads and
four corners. Both sets of 128 runs complete.

- On driven release, mask 14 lifts the quiet T5 button A gate to
  0.349 V at fast 3.6 V, −40 °C and 13 pF. The maximum across quiet
  gates at 3.3 V is 0.244 V. All four falling together at fast 3.6 V
  and 39 pF produce 0.652 V of ground bounce and 180 mA peak through
  pin 8. The latest sample at or above 0.7 V on any gate is 19.74 ns
  from simulation start. The command starts at 2 ns.
- On OE assertion the highest quiet gate reaches 0.0304 V. Blank
  quiet columns mean every data bit is high.
- **OE deassertion remains open.** Reversing the OE edge on masks
  7 and 15 fails to converge in all 16 trials with a 2 µs window and
  maximum steps from 200 to 25 ps. Neither driven release nor the
  passive estimate establishes a safe recovery delay.

The 0.7 V marker does not establish cutoff. The model omits drain
feedback, other U28 loads, local ground movement and trace coupling.
Measure quiet VGS and PC3 during adjacent switching, OE release and
tile rail ramps before accepting the sink.
