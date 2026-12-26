# TLV1117LV33DCYR

TI [SBVS160C](../TLV1117LV-SBVS160C.pdf) ([vendor copy](https://www.ti.com/lit/ds/symlink/tlv1117lv.pdf)).
[JLCPCB C15578](https://jlcpcb.com/partdetail/TLV1117LV33DCYR/C15578)
lists the Extended part. Confirm stock and assembly tier before ordering.

- DCY SOT-223 has GND on 1, OUT on 2 and tab, IN on 3 (Table 5-1).
- Operate at 2–5.5 V input, 0–1 A output (SBVS160C §6.3).
  6 V is an absolute maximum (SBVS160C §6.1).
- TI lists 62.9 °C/W junction to ambient (SBVS160C §6.4).
  The same table lists 12 °C/W junction to board. Use this as a
  package approximation in the [copper study](../../../docs/x035-operating.md#steady-thermal-model).
  Board copper and airflow affect the result.
- SBVS160C §6.5 defaults to 25 °C ambient, 10 mA, VIN = nominal
  output + 1.5 V and 1 µF output. The 3.3 V grade specifies ±1.5%
  DC accuracy, 5 mV maximum line regulation (3.8–5.5 V, 10 mA),
  35 mV maximum load regulation (0–1 A). At 1 A dropout is
  455 mV typical, 700 mV maximum. At zero load IQ is 100 µA maximum.
  Do not extrapolate those bounds over temperature or use zero-load IQ
  as a guaranteed loaded limit.
  Operating junction range is −40 to 125 °C. Footnote 1 describes
  testing a 2.5 V device even though the table gives separate
  ≥3.3 V figures. Treat the dropout number as a screening value.
- SBVS160C §8.2.2.1 permits zero ESR and recommends X5R/X7R.
  Fit at least 1 µF nominal ceramic at OUT and keep effective capacitance
  strictly above 0.5 µF after bias, temperature and aging. IN needs no
  capacitor for stability. TI suggests 0.1–1 µF low ESR for transients
  and allows larger values for fast load steps.

## CI substitution trial

Run `python -m design.ci_power --tlv1117lv` for the X035 inlet.
The [parts table](../../../design/parts_db.py) reuses KiCad's TLV1117-33
pin map. Order **TLV1117LV33DCYR**, including the LV. The V003 control
fits [AMS1117](../../AMS1117/notes/facts.md).

- Keep Cin (C19702, 10 µF 10 V X5R) and Cout (C59461, 22 µF 6.3 V
  X5R). Cout needs to retain more than 2.27% of nominal (use the
  strict 0.5 µF limit above). Verify the local part at 3.4 V including
  tolerance, bias, temperature and aging before crediting it.
- At 4.5 V **at IN**, 3.4 V out and 700 mV dropout leave 400 mV.
  Deduct inlet losses. At 5.5 V the recommended input ceiling leaves
  no room for overshoot. Scope hot plug at the pins.
- Adding the separate 25 °C accuracy, line and load terms gives a
  screening spread of ±89.5 mV. These tests do not bound the combined
  corners. Sweep VIN, temperature and load against the 3.2–3.4 V port
  requirement. Confirm stability through cold start, tile restarts,
  abrupt load release and removal of USB with probes attached.
- At 5.5 V in, 3.2 V out and 500 mA, the pass device alone dissipates
  1.15 W. With TI's thermal metric that raises the junction by about
  72 °C before ground current. Measure the actual rise on the populated
  board. The 1 A electrical rating does not set the continuous budget.
  Check source authorization, loaded input current and inrush separately.
