# CI scan drive and timing

The [original screen](x035-discrete.md#scan-edge-screen) chooses 1 and
5 ns in [scan_si.py](../boards/ci/scan_si.py). Both describe the entire
linear 0 to 3.3 V swing before source resistance. The 5 ns case takes
4 ns from 10% to 90%. Neither value specifies an RP2040 slew setting.

## Model coverage

- The [RP2040 product portal](https://pip.raspberrypi.com/categories/814-rp2040)
  yielded no public IBIS file. Use [Figure 171](../datasheets/RP2040/notes/pinout.md)
  typical static source and sink curves at each drive strength. Apply
  them to the drop between a moving command voltage and the pad.
  Beyond each curve, either hold current constant or extend the last
  slope. These alternatives test sensitivity. Neither bounds the silicon.
- For both [74HC165D](../datasheets/74HC165/notes/facts.md) parts use
  the typical 3.3 V model, pin RLC, input capacitance and clamps.
  Reconstruct Q7 from I/V and V/T tables. Replaying the six 50 Ω fixture
  waveforms gives a peak residual of 30.21 mV. This tests consistency
  with the file. Measure Q7 flight time relative to the same driver's
  package terminal crossing 1.65 V into 50 pF in parallel with 1 MΩ.
  An earlier arrival on lighter loads gives negative flight time.
  Add internal clock-to-output delay separately.
- The eleven [74HC595D](../datasheets/74HC595/notes/facts.md) parts
  have a 5 V model with [pin discrepancies](../datasheets/74HC595/notes/quirks.md).
  Exclude it. Sweep 4 and 8 pF for their inputs and RP2040 SDI together.
  Cross 20 and 50 Ω with 1 and 5 ns on Q7S.
- Retain the [routed line model](scan-plane.md#routed-edge-screen)
  on all 16 nets with no added source resistance. Independent lossless
  lines omit coupling and supply bounce. The pad approximation lacks
  dynamic drive and clamp characterization.

## Replay

Retrieve hc165.ibs from the archive linked in the part notes. The
[runner](../boards/ci/scan_drive.py) checks its digest. Keep vendor
files and generated decks local. Run in the project shell on the
[discrete layout](x035-discrete.md) with board SHA-256
`a21231c5bcb86d0dd2f5761c218eb025b9f5f08ee78e876baa1e66afb387aaef`.

```sh
python -m boards.ci.scan_drive build/marked/ac-discrete.kicad_pcb hc165.ibs --jobs 8 >build/sweep.json
```

Each ramp column counts cases with a reverse crossing at a sampled
30%, 50% or 70% threshold on SRCLK or COMMIT among four combinations
of curve extension and load. Four Q7S variants repeat each clock case.
Of 448 total cases, 228 flag a crossing. No data net flags one.
Counts carry no probability. The last two columns give worst interstage
requirements in ns across all cases at 4 MHz, including flagged edges.
A recrossing can invalidate a single-edge timing calculation.

| Drive | 1 ns | 2 ns | 3 ns | 4 ns | 5 ns | 10 ns | 20 ns | Max propagation + setup | Min propagation − hold |
| ----- | ---- | ---- | ---- | ---- | ---- | ----- | ----- | ----------------------- | ---------------------- |
| 2 mA  | 4    | 4    | 3    | 2    | 2    | 0     | 0     | 230.07                  | 18.82                  |
| 4 mA  | 4    | 4    | 2    | 2    | 2    | 0     | 0     | 233.95                  | 15.45                  |
| 8 mA  | 4    | 4    | 2    | 2    | 2    | 0     | 0     | 235.06                  | 13.90                  |
| 12 mA | 4    | 3    | 2    | 2    | 2    | 1     | 0     | 235.02                  | 13.68                  |

At 5 ns every constant-current extension flags and every linear
extension clears. Halving section length and step to 5 mm and 12.5 ps
preserves that split. At 10 ns the lone flag moves from 12 to 8 mA
on COMMIT with constant extension and 8 pF. Treat it as marginal.
At 20 ns the nominal grid clears the crossing screen.

At 5 ns U21.9 to U20.10 requires minimum clock-to-output minus hold
of 18.18, 14.78, 12.93 and 12.51 ns in drive order. At 1 MHz the
next-edge setup budget grows by 750 ns. Same-edge hold is unchanged.
Neither register specifies a guaranteed minimum delay at 3.3 V.

## Hold breakdown

For the 4 mA, 5 ns command, constant current extension and 8 pF
scenario, inspect `timing[].shift["PLANE/chain_obs1"].hold_terms`.
U21 launches rising Q7 data to U20. The [five contributions](scan-plane.md#routed-edge-screen)
give the same bound at both scan rates.

| Contribution                                           |          ns |
| ------------------------------------------------------ | ----------: |
| U20 clock midpoint minus U21 clock midpoint            |     +0.0342 |
| Early launch allowance                                 |     +4.4884 |
| Late capture allowance                                 |     +4.7757 |
| Data midpoint advance relative to the 50 pF Q7 fixture |     +4.9458 |
| Early data allowance                                   |     +0.5334 |
| Required minimum clock-to-output minus hold            | **14.7775** |

The two clock windows dominate. The 34 ps midpoint difference alone
tells little about hold. Changing clock routing can also change the
windows and ringing, so compare all terms after a reroute. Only apply
a device delay measured against the matching reference. These figures
give a model requirement, with actual device margin still unchecked.

## Bench decision

Start at 4 mA slow as a baseline. Exercise both slew settings at all
four strengths with the [trial helper](../firmware/supervisor/scan_pads.hpp).
Disable outputs before calling
`supervisor::set_scan_trial(ScanDrive::Ma4, ScanSlew::Slow)` with the
enums in scope. Read GPIO18, 19 and 21 back masked by 0x31. Expect
0x00/01, 0x10/11, 0x20/21 and 0x30/31 for slow/fast. Startup stays unchanged.

Measure SRCLK at U21.2 and U20.2 together with DS at U20.10. Capture
COMMIT at the loads, PL release, SDO and SDI at their receivers.
Record probe capacitance, rail, temperature, edge times and repeated
crossings. Check setup, hold, pulse width and sampling phase at both
rates. Obtain 3.3 V supplier limits and validate the routed model
before choosing production settings.
