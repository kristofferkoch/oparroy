# Stocked receivers for X035 optical loops

**Reject direct GPIO drive for release.** Prefer the TLP2361 for a
bench comparison with a regulated LED driver. The optical loop sends
VDD through a resistor and one wire to the remote LED. The second wire
returns its cathode to the sending TX. The detector runs on the local
receiver supply. TX low lights the LED and drives RX low. Keep both
LED terminals isolated from receiver ground.

## Sourcing

The local `kicad-jlcpcb-tools` assembler feed
snapshot dated 2026-12-21 lists both as Extended. Recheck inventory
and pricing before ordering. Fit two per node with local bypasses.

| Toshiba SO6                                           | LCSC    |  Stock | Recommended IF | IFHL max | Delay max | Distortion max |
| ----------------------------------------------------- | ------- | -----: | -------------: | -------: | --------: | -------------: |
| [TLP2361](../datasheets/TLP2361/notes/facts.md) TPL,E | C107626 | 17,119 |         2–6 mA |   1.6 mA |     80 ns |          25 ns |
| [TLP2362](../datasheets/TLP2362/notes/facts.md) TPL,E | C37658  | 17,767 |      7.5–14 mA |     5 mA |    100 ns |          35 ns |

At 3.3 V the TLP2361 push-pull 20 µA rows give 0.1 V low and
3.2 V high against [0.7 and 1.8 V](../datasheets/CH32X035/notes/ports.md).
Use a floating RX without the SDK weak pull. Check partial power and
output capacitance. The TLP2362 needs a pull-up.

## Direct drive

Use [PA2 and PB3](../datasheets/CH32X035/notes/gpio-pinout.md#port-limits)
as sinks. At 3.399 V even a short across the LED with 240 Ω −1%
draws 14.31 mA DC per TX, below the 40 mA absolute sink ceiling.
Include both ports in the 200 mA ground budget. This establishes
neither VOL nor transient drive. The 50 mA test point exceeds the
absolute limit. Assume VOL ≤0.4 V and VOH ≥VDD −0.4 V throughout
3.201–3.399 V only for this calculation. Do not infer loaded edge
times from 50 pF tests or assume equal PA and PB source strength.

- At 7.5 mA through 240 Ω +1% and 1.284 Ω of wire, the weakest
  drive leaves only 0.973 V for TLP2362. A possible monotone LED
  curve through 1.4 V at 7.5 mA and 1.55 V at 10 mA fails.
- For TLP2361 at 25 °C use 1.65 V at 2 mA to check minimum current.
  Assuming monotone VF, use 1.35 V as a lower bound at 6 mA.
  With 1% tolerance, 343.66–568.53 Ω suffices for these DC checks.
  The 240 Ω feed lacks upper-current margin. Try 470 Ω.

## Edge screen

Run `uv run pytest -q tests/test_x035_opto.py`. The
[ngspice test](../tests/test_x035_opto.py) uses the
[balanced pair](../datasheets/3M3365/notes/facts.md#electrical-ts-0080-electrical)
at 3 m, 30 pF protection per end and 20 pF typical LED capacitance.
Fit a diode to each 2 mA VF endpoint with assumed N = 1 and RS = 15 Ω.
Use a 1 µs differential pulse, 6 ns rise and 18 ns fall. Sweep the
two drive extremes and both feed tolerance endpoints.

Six of eight cases recross 1.6 mA. Add 150 Ω ±1% in series with
100 pF ±5% across the LED. At the 32 combined endpoints the
1.6 mA crossing occurs once, 69–110 ns after launch. Settled LED
current spans 2.64–4.28 mA with 4.97 mA peak. **One case still
recrosses 1.3 mA**, the threshold ceiling through 105 °C. Neither
ceiling identifies the actual switching point.

The first 0.2–1.8 mA interval reaches 32 ns. The 0–2 mA, ≤5 ns
Toshiba switching test does not cover these waveforms. Do not credit
25 ns distortion in the [120 ns budget](two-ports.md#independent-link-clocks).
Verify delivered current, idle LED voltage, release threshold,
hysteresis, delay, output loading, temperature and ageing with a
real driver. A current limiter alone cannot guarantee clean edges.
