# UMW SN74LVC1G3157DBVR

The [UMW August 2025 data sheet](../UMW-SN74LVC1G3157-2025-08.pdf)
comes from [UTD Semiconductor](https://www.umw-ic.com/static/pdf/3b2298e9971958d4e7d0f74b2b29a2e6.pdf).
The CI [parts DB](../../../design/parts_db.py) selects C3040658. The
analog switch has no firmware or SDK.

- SOT23-6, marking CC5F. Select pin 6 low joins A (4) to B0 (3),
  high to B1 (1). GND is 2 and VCC is 5. TI numbers the throws
  differently but uses the same physical connections (UMW §3, §10).
- Keep switch terminals and select within 0…VCC and drive select at
  ≤10 ns/V at 2.3…3.6 V. Do not float select (UMW §6).
- At −40…85 °C, use 2.4 V high at VCC = 3…4.2 V and 0.3 VCC low at
  VCC = 3…5.5 V. Select leakage is ±1 µA for 0 < VIN < 5.5 V.
  IOFF lists ±1 µA for 0 < A, B < VCC with VCC = 1.65…5.5 V.
  The label reads “Closed state leakage”. Do not extrapolate to the
  rail endpoints or an unpowered switch (UMW §7.1).
- Full-range resistance at VCC = 3 V and IA = −24 mA is 18 Ω typical,
  50 Ω maximum by simulation (UMW §7.1, note 7).
- At 3.0…3.5 V and −40…85 °C, Figure 1 gives enable 2.5…7.6 ns
  and disable 1.5…5.3 ns. Propagation 0.8 ns maximum and break
  before make 0.5 ns minimum are simulation values. Figure 2 uses
  50 pF and 600 Ω (UMW §7.2, notes 7–8).
- B off and A on capacitances are 5 and 15.5 pF typical at 5 V,
  25 °C and 1 MHz, excluding package loading (UMW §7.2, note 10).
- Quiescent ICC at 5.5 V with rail inputs and zero output current is
  10 µA maximum (UMW §7.1). Include control and signal paths separately.
