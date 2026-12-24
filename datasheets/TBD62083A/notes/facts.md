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
are selection criteria. The part is not qualified or fitted.
