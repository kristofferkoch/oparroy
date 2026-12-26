# X035 scan storage clear

The guard and startup architecture carry into the
[protected 1 MHz delay candidate](x035-delay.md). The routed waveform counts
below describe the intermediate 594 board `3b7ca5453e80`; use the delay
candidate's 888-case study for current serial, clock and clear timing evidence.

The [protected capture](../design/x035_efuse.py) replaces eleven 595s
with [TI SN74HC594DR](../datasheets/SN74HC594/notes/facts.md).
Disabling scan drives the stored controls low after a short delay.
It destroys the previous power and address word. The serial register
retains data, so every restart needs a fresh zero frame.

## Pins and guard logic

Keep the narrow SOIC-16 footprint. Pins 1–7 and 15 drive QB–QH and QA,
8 is ground, 16 is 3V3, 14 takes serial data and 9 feeds the next stage.
Pin 10 stays high. Pin 11 shifts and pin 12 latches on rising edges.
Pin 13 changes from output enable to active-low storage clear.
Verify [pin 9 polarity and pin 13](../datasheets/SN74HC594/notes/quirks.md)
with a walking one before connecting a programmer. Never fit a 595
to this circuit.

The [guard](../design/x035_clear.py) uses six
[HCS14 inverters](../datasheets/SN74HCS14/notes/facts.md) and four
[HCS08 AND gates](../datasheets/SN74HCS08/notes/facts.md).
Both use TSSOP-14 with ground on 7 and 3V3 on 14.
GPIO22 retains the name `oe_n` and its 1 kΩ pull-up. GPIO21 drives
`commit_raw`. GPIO10 drives `prog_request` with a 10 kΩ pull-down.

```text
permit      = !oe_n
disable_buf = !permit
rclr_n      = !Schmitt(RC(disable_buf))
commit_src  = permit AND (commit_raw OR prog_request)
armed       = permit AND rclr_n
prog_grant  = armed AND prog_request
```

Xinhibit pins 2 and 4 invert the raw clock and request. Zguard pin 3
ANDs these signals and Xinhibit pin 6 inverts that result. Zguard pin 6
drives the COMMIT tree. Xinhibit pins 12 and 10 produce permit and
buffered disable. A 1 kΩ, 1 nF filter feeds Xinhibit pin 9 and pin 8
drives the clear tree. Probe `rclr_n` at TPwatchOE. Zguard pins 11 and
8 produce armed and grant. Xenable feeds the two programmer switches
through 100 Ω with a 10 kΩ pull-down on the enable line.

Disarming drops grant before clear changes the selected address.
A steady programming request holds COMMIT high while permitted.
Release of disable creates a rising COMMIT edge. That edge must reach
every storage clock while clear remains low.

## Startup and programming contract

The [startup sequence](../firmware/supervisor/tile_startup.hpp)
owns the scan chain exclusively.

1. Float debug outputs, drop request and drive GPIO22 high.
   Require USB authorization, bring raw COMMIT high and wait at least
   10 µs. Check the source level. The gated clock stays low.
1. Shift 104 zeros without pulsing COMMIT. Ignore SDI during this pass.
   Both [165s](scan-plane.md) remain in parallel load, so a serial
   loopback comparison cannot work yet.
1. Keep request low and raw COMMIT high. Drive GPIO22 low and wait
   another 10 µs. Shift two complete zero frames without a latch pulse.
   Sample SDI before every shift edge and check the first frame during
   the second, including spares and padding.
1. Pulse COMMIT only on successful verification. Repeat the two-pass
   check for each new frame. Power T0 through T7 one at a time, spacing
   power-on latch edges by at least 5 ms. On a fault disarm debug and
   disable the outputs. Restart from the beginning.
1. To program, first latch the target address and verify target power.
   Change request only with raw COMMIT stable high. Allow the gates
   to settle before driving debug. Float the pins and drop request
   before changing address, power or COMMIT again.

Firmware must clear stale requests and require fresh authorization.
The circuit has no request latch or independent power-good detector.
A stuck-high request can grant access on release. The startup helper
depends on a transport that detects faults and reports completed
physical edges.

## Timing screen

Run `python -m design.x035_clear_sim` with ngspice on PATH.
The [model](../design/x035_clear_sim.py) starts at a permit transition
with a stable 3.2–3.4 V supply. It sweeps assumed 2–40 ns gate delays,
±5 ns skew, resistor and capacitor tolerances, Schmitt thresholds,
enable loads through 40 pF and address loads through 90 pF.

The minimum interval between estimated switch isolation and the first
address falling below 2.4 V is −92 ns for the simultaneous-clear
control and +291 ns with delayed clear. The limiting RC cases agree
with ngspice within 0.01 ns. After a 10 µs disable, the modeled
release margin is 293 ns including 50 ns of clock distribution delay.
These values depend on the assumed loads and delays. TI gives no
3.3 V minimum propagation guarantee for the gate or cascade paths.

At 90 pF and 150 Ω the modeled local address slope reaches 14 ns/V
against the [switch limit](../datasheets/SN74LVC1G3157/notes/umw.md)
of 10 ns/V. Check the most loaded address with the actual driver.
Measure clear skew and slew across all eleven loads, 165 load timing,
1 and 4 MHz shift setup and hold, reset during COMMIT, short disable
pulses and brownout. An edge already in flight can still latch.
The logic sweep assumes settled transitions. It cannot qualify a
power ramp or a collapsing supply.

## Routed scan

Run the [scan screen](../boards/ci/scan_damp.py) on the filled board.

```sh
python -m boards.ci.scan_damp build/protected/ac-efuse.kicad_pcb --capacitive
```

On board `3b7ca5453e80`, COMMIT starts at U138 pin 6. Sweep independent
20 and 50 Ω drivers with 1 and 5 ns ramps and uniform 4, 8 and 10 pF
inputs. Eight of 48 combinations show threshold recrossings. COMMIT
at U27 pin 12 flags with 20 Ω, 1 ns and 4 pF. SRCLK at U22 pin 11
flags with 50 Ω, 1 ns and 10 pF. Both persist with half the line section
length and time step. No 8 pF case flags. The lossless model omits
gate propagation and the fitted devices’ nonlinear drive and clamps.

A separate sweep of the clear tree flags eight of twelve corners.
The latest modeled settling is 17.3 ns. The 10 µs wait covers settling
but cannot prevent a false clock or guarantee same-edge serial hold.
At 10 pF the serial path into the tile 1 chain needs a minimum launch
delay minus receiver hold of 18.2 ns in the worst sampled case.
Probe clear and both clocks at the loads and confirm serial timing
before release. Slowing the scan rate alone cannot fix hold.

## Assembly cost

The [JLCParts snapshot](https://github.com/yaqwsx/jlcparts/tree/a30018252d72cdd8e33b2b709a558c46e0e8bc9f/data)
for 2026-12-22 gives these USD prices for five boards before attrition.

| Order                                                                                   | Package  | Quantity |  Stock | USD each |
| --------------------------------------------------------------------------------------- | -------- | -------: | -----: | -------: |
| [SN74HC594DR C91727](https://jlcpcb.com/partdetail/TexasInstruments-SN74HC594DR/C91727) | SOIC-16  |       55 |   9480 |   0.2928 |
| [SN74HCS14PWR C2866133](https://jlcpcb.com/partdetail/C2866133)                         | TSSOP-14 |        5 |     36 |   0.1954 |
| [SN74HCS08PWR C2868022](https://jlcpcb.com/partdetail/C2868022)                         | TSSOP-14 |        5 |    470 |   0.2872 |
| [Previous 74HC595D C5947](https://jlcpcb.com/partdetail/Nexperia-/C5947)                | SOIC-16  |       55 | 283069 |   0.0904 |

The registers add $2.23 per board and the two gates cost $0.48
together before removing the old switch, changing passives or paying
assembly fees. C91727 is Extended and C5947 is Basic. Recheck the
live quote, especially HCS14 stock. SOIC-14 alternatives SN74HCS14DR
C2871555 and SN74HCS08DR C2868021 require different footprints.

## Receiver damping

See the [routed receiver comparison](x035-scan-margin.md) for the
wider load sweep, the mux select screen and candidate resistor sites.
