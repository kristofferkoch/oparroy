# GW output model

Nexperia lists [lvc2g17.ibs](https://assets.nexperia.com/documents/ibis-model/lvc2g17.ibs) for the 74LVC2G17.
The [archived file](https://web.archive.org/web/20251121114112id_/https://assets.nexperia.com/documents/ibis-model/lvc2g17.ibs)
is NXP simulation data, IBIS 3.2, file rev 1.2 (2013-02-01).
Its disclaimer requires permission for redistribution. Keep the model
and generated decks private.

- Component 74LVC2G17_GW (SC88), pins 4 and 6, selector LVC2G17_OUTN,
  model LVC_XGOUTN_33. Use each output's own pin R/L/C (Pin table).
  Confirm equivalence to the [SOT363-2 package](facts.md) with Nexperia.
- Voltage Range and Temperature Range pair typical 3.3 V with 35 °C,
  slow 3.0 V with 95 °C and fast 3.6 V with −30 °C. C_comp follows
  the same columns. The 50 Ω Ramp gives typical 409 ps rising and
  499 ps falling intervals, each across part of the loaded swing.
- Pulldown and Pullup give nonlinear currents. Rising Waveform and
  Falling Waveform each supply two 50 Ω fixtures, to ground and the
  corresponding supply. These characterize switching into specified
  loads. They do not set an allowable peak pin current.

[Rev. 12](facts.md) Fig. 5 and Table 10 use 50 pF (including probe
and jig) and 500 Ω to ground with VEXT open at 3.0–3.6 V. Table 5
does not specify a pulse width or duty cycle for the output limit.
