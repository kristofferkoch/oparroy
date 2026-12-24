# TBD62083A reset driver candidate

The [Toshiba data sheet](https://toshiba.semicon-storage.com/info/TBD62083AFG_datasheet_en_20160511.pdf?did=29893&prodName=TBD62083AFG)
lists eight DMOS sinks with output clamps and an SSOP18 option
(TBD62083AFNG, p. 1, Features). The [archived revision](../TBD62083A-2026-05-13.pdf)
specifies 1 µA maximum output leakage at 50 V, 85 °C and input 0 V
(p. 5, Electrical Characteristics). Check the actual reset circuit
across its own supply and temperature range. The
[Toshiba application note AKX00407-1](https://toshiba.semicon-storage.com/info/TBD62083AFG_application_note_en_20160516_AKX00407.pdf?did=30610&prodName=TBD62083AFG#page=4)
gives 2.5 V minimum on and 0.6 V maximum off for the 62083A input,
describes internal input pull-downs and allows COMMON open (p. 4,
Control of output ON/OFF and treatment of unused pins). This discrete
driver has no firmware interface or SDK.

For PC3 reset, evaluate COMMON open to avoid tying switched supplies
together. Check output leakage against reset bias, input noise with
the 595 disabled and clamp coupling across unpowered domains. These
are selection criteria. The [trial](../../../docs/ci-reset-bank.md) fits one unqualified driver.

## Pin and drive contract

The [data sheet](../TBD62083A-2026-05-13.pdf) maps input i on pins
1–8 to output 19−i on pins 18–11. Ground pin 9. Pin 10 joins the
clamp cathodes (p. 2, Pin explanations and Equivalent circuit).
Input current is at most 0.1 mA at 2.5 V. The 2.5 V turn-on test
uses 100 mA at 2 V. The 0.325 V maximum at 100 mA uses **5 V**
input (p. 5, Electrical Characteristics). Neither test guarantees
the reset low voltage at 3.3 V drive.

AFNG body 4.4 ±0.1 by 6.5 ±0.1 mm, 6.4 ±0.2 mm across leads,
0.65 mm pitch, 0.24 ±0.08 mm lead width and 0.45 ±0.2 mm foot
(p. 9, SSOP18-P-225-0.65 drawing). Compare the generic SSOP-18
pattern against toe, heel and solder-mask tolerances before release.
