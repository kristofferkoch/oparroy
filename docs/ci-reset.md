# CI reset pull-up sensitivity

The 595 enable analysis below describes the legacy control. The protected
1 MHz candidate replaces it with [HC594 storage clear](x035-clear.md). The
[ADC CS driven-low finding](#driven-low-screen) still applies to the current
supervisor and ADC interface.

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
Use the [595 high-level estimate](../datasheets/74HC595/notes/facts.md#input-limits)
of 0.7 times the rail and the [ADC high target](../datasheets/ADCS7476/notes/facts.md)
of 2.4 V.

## Model and interpretation

Hold the rail at 3.2 V. Start each lumped capacitor at 0 V and release
the node. Sweep 30, 50, 100 and 150 kΩ linear pull-downs, 0 and 1 µA of
sink current per receiver, and 30 and 200 pF total capacitance per net.
These are sensitivity points. They do not establish silicon corners,
extracted capacitance or a guaranteed reset interval. The 2 µs reading
shows the transient. The 100 µs sample approximates the settled level.

With 50 kΩ down and no leakage, trial 47 kΩ pull-ups settle at 1.649 V,
below both targets. At 30 kΩ down and 1 µA per receiver, the 10 kΩ
trial gives the ADC 2.3925 V. The 4.7 kΩ trial clears both settled
targets across the sweep. A test compares ngspice against the loaded
divider and its exponential step response.

## Release corners

Run the analytical screen on the captured resistors or evaluate a trial.

```sh
uv run --frozen python -m design.ci_reset --corners
uv run --frozen python -m design.ci_reset --corners --trial-ohms 47000
```

The second command must exit 1. A weak pull fails the reset high
target. A 4.7 kΩ enable pull clears the high target but fails the
rise screen. An 820 Ω enable pull exceeds the sink budget.

| Net                               | Pull        | High margin | Time to high | 10–90% rail | Sink bound |
| --------------------------------- | ----------- | ----------- | ------------ | ----------- | ---------- |
| GPIO22 → eleven 595 pin 13 inputs | R1 1 kΩ     | 0.885 V     | 250 ns       | 483 ns      | 3.649 mA   |
| GPIO1 → U101 pin 6                | R231 4.7 kΩ | 0.514 V     | 1505 ns      | 3762 ns     | 0.776 mA   |

The [parts database](../design/parts_db.py) specifies ±1% for C21190
and C23162. At a settled 3.2 V, use the highest pull-up resistance
and the [strongest reset pull-down](../datasheets/RP2040/notes/pinout.md#reset-bias-and-gpio-current)
of 50 kΩ. Allow 1 µA per receiver plus 1 µA for the pad. The
[595](../datasheets/74HC595/notes/facts.md#input-limits)
and [ADC](../datasheets/ADCS7476/notes/facts.md) specify input current
at the rails. Extending those values across the transition is a model
assumption. Multiply the parallel resistance by the net charging
current at zero volts to get the final level. Use that level and the
parallel RC time constant for threshold crossings.

Use 200 pF on each line as a stress case. The eleven Nexperia
inputs contribute 38.5 pF typical with no specified maximum.
Screen the enable against a provisional 500 ns rise from 10% to
90% of the rail. At 210 pF it fails. The fitted 595 specifies
139 ns/V at 4.5 V, equivalent to 500.4 ns across 80% of that rail.
At 3.2 V the model gives 189 ns/V averaged over that span. Confirm
the allowable rate and thresholds at the actual rail before
release. ADC rise time is diagnostic only. During transfers the
supervisor actively drives CS.

## Driven-low screen

```sh
uv run --frozen python -m design.ci_reset --driven-low
```

Expect exit 1 on the captured board. The CSV compares published test
points. The separate `--corners` check tests the sink current and
passive release only.

For driven low, divide a 3.6 V stress rail by the lowest pull-up
resistance and add the full leakage allowance in the opposite
direction. Each load must stay within the 4 mA pad drive setting.
The two asserted pulls account for 4.4241 mA of the
[50 mA GPIO and QSPI sink budget](../datasheets/RP2040/notes/pinout.md#reset-bias-and-gpio-current).
The command prints this subtotal to stderr. Other simultaneous
loads, including switching currents, remain unchecked.

- **GPIO22 enable.** The [fitted 595](../datasheets/74HC595/notes/facts.md#input-limits)
  gives VIL limits at 2, 4.5 and 6 V. Leave the comparison blank
  until the operating rail has a supported limit.
- **GPIO1 ADC CS.** Subtract the RP2040 rated VOL ceiling of 0.5 V
  at 3.3 V from the [ADC VIL target](../datasheets/ADCS7476/notes/facts.md)
  of 0.4 V at 3 V. The −0.100 V difference fails the target comparison.
  These supply points differ. Actual low margin on the shared rail
  remains unknown. A smaller pull current cannot establish a tighter
  VOL from typical curves. Obtain compatible limits or change the interface.

The 3.6 V stress case bounds current in this model only. The reported
VOL applies at the stated IOVDD and rated drive. Leave the difference
blank when the load exceeds that rating. Changing pull values does
not supply the missing voltage limits.

The reset proof assumes the released levels have settled. Confirm
the rail limits, resistor drift and routed capacitance. Check slow
and fast supply ramps and supervisor-only reset with the registers
still powered. Probe the farthest enable, ADC CS and a previously
asserted control. Bound exposure to the old word while enable rises,
then verify the zero word latches before enable falls.
