# FDV301N candidate for CI button and reset sinks

[onsemi FDV301N/D Rev 10](../FDV301N-D-Rev10.pdf)
([vendor source](https://www.onsemi.com/pdf/datasheet/fdv301n-d.pdf)).
The SOT-23 drawing shows gate, source and drain in the same positions
as the [button NFET](../../2N7002/notes/facts.md#pinout-jscj-ds-front-page)
(DS p. 1). This discrete device has no SDK.

- At 2.7 V gate drive and 200 mA, maximum on-resistance is 5 Ω at
  25 °C and 9 Ω at TJ = 125 °C (DS p. 2, Electrical Characteristics).
  Threshold spans 0.70 to 1.06 V at 250 µA. Check off-state noise.
- Gate-source absolute limits are −0.3 to +8 V (DS p. 2, Maximum
  Ratings). Check undershoot at the remote gate against the local
  source during COMMIT and OE changes.
- Typical Ciss, Coss and Crss are 9.5, 6 and 1.3 pF at VDS = 10 V,
  VGS = 0 V, 1 MHz. Total gate charge is at most 0.7 nC at VDS = 5 V,
  ID = 0.2 A and VGS = 4.5 V (DS p. 3, Electrical Characteristics).
  Recheck actual edge loading at 3.3 V.

[JLCPCB C15310](https://jlcpcb.com/partdetail/FDV301N/C15310)
lists onsemi FDV301N as extended, USD 0.0385 at 1–199 on 2026-12-24.
Recheck inventory, assembly fees and orientation before ordering.
