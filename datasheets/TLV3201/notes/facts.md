# TLV3201

[TI SBOS561C](../TLV3201-SBOS561C.pdf) from [TI](https://www.ti.com/lit/ds/symlink/tlv3201.pdf).
Analog comparator, no firmware or SDK.

- DBV pin 1 OUT, 2 ground, 3 IN+, 4 IN−, 5 VCC (SBOS561C §5).
  Supply 2.7–5.5 V at −40…125 °C (SBOS561C §6.3).
- At 5 V use 4 mV maximum input offset across temperature at
  mid-supply, 5 nA maximum input bias current, typical hysteresis
  1.2 mV. Common mode extends 0.2 V past each rail. Minimum CMRR
  60 dB (SBOS561C §6.5). No maximum hysteresis row.
- At 5 V and 15 pF, the table lists 20 and 100 mV overdrive cases
  and a 55 ns upper delay across −40…125 °C for each polarity
  (SBOS561C §6.6). A slow ramp differs from a step.
