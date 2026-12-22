# CI reset pull-up sensitivity

Run in the development shell. Each command writes CSV and exits 1 if
a 100 µs sample misses its high target. A trial changes the two model
resistors only. The captured parts and PCB stay unchanged.

```sh
uv run --frozen python -m design.ci_reset
uv run --frozen python -m design.ci_reset --trial-ohms 10000
uv run --frozen python -m design.ci_reset --trial-ohms 4700
```

The [ngspice screen](../design/ci_reset.py) reads the annotated pull-ups
and checks the RP2040 GPIO and receiver count on each net. R1 drives
eleven 595 enable inputs and R231 holds the measurement ADC deselected.
Both GPIOs [reset with pull-downs](../datasheets/RP2040/notes/pinout.md).
Use the [595 high-level estimate](../datasheets/SN74HC595/notes/facts.md#facts-that-shape-the-scan-plane)
of 0.7 times the rail and the [ADC high target](../datasheets/ADCS7476/notes/facts.md)
of 2.4 V.

## Model and interpretation

Hold the rail at 3.2 V. Start each lumped capacitor at 0 V and release
the node. Sweep 30, 50, 100 and 150 kΩ linear pull-downs, 0 and 1 µA of
sink current per receiver, and 30 and 200 pF total capacitance per net.
These are sensitivity points. They do not establish silicon corners,
extracted capacitance or a guaranteed reset interval. The 2 µs reading
shows the transient. The 100 µs sample approximates the settled level.

With 50 kΩ down and no leakage, the 47 kΩ pull-ups settle at 1.649 V,
below both targets. At 30 kΩ down and 1 µA per receiver, the 10 kΩ
trial gives the ADC 2.3925 V. The 4.7 kΩ trial clears both settled
targets across the sweep. A test compares ngspice against the loaded
divider and its exponential step response.

Before choosing a part, bound pull strength, tolerances, pad leakage,
rail ramp, input thresholds and maximum driven-low current. Check cold
start and supervisor-only reset with the registers still powered. A
charged or discharging enable line can expose old stored outputs before
firmware shifts and latches the safe word. Verify the actual enable and
ADC levels on the bench.
