# Nexperia 74HC165D,653

The [CI BOM](../../../design/parts_db.py) selects C5613. This fixed
logic part has no SDK. [Nexperia](https://www.nexperia.com/products/analog-logic-ics/i-o-expansion-logic/shift-registers/series/74HC165-74HCT165.html)
lists hc165.ibs. The [archived file](https://web.archive.org/web/20251121112139id_/https://assets.nexperia.com/documents/ibis-model/hc165.ibs)
is NXP revision 1.0, 4 April 2014. Keep vendor files and decks local.

- Use 74HC165_D, pin 1 PLn, 2 CP, 10 DS and 9 Q7. The complementary
  pin 7 has a different selector (hc165.ibs Component and Pin).
- HC165_IN_33 and HC165_STDOUTN_33 cover 3.3/3.0/3.6 V. The input
  die capacitances are 2.8774/1.2578/5.2328 pF before the separate
  pin network. Output waveforms use 50 Ω to zero and to the selected
  supply (hc165.ibs Model, Voltage Range, C_comp and Waveform).
- Use the Q7 reference load of 50 pF and 1 MΩ to 0 V. Typical
  Vmeas is 1.65 V. The temperature columns are 35, 95 and −30 °C
  (hc165.ibs HC165_STDOUTN_33 Model and Temperature Range).
- [74HC_HCT165 Rev. 8 §11 Table 7](../74HC_HCT165-v8.pdf)
  gives CP to Q7 delays at 2, 4.5 and 6 V and a typical 5 V value at
  15 pF. It gives no minimum delay or 3.3 V guarantee.

## Static supply screen

Nexperia §10 Table 6 lists HC ICC at 6 V with rail inputs and no
output current, 80 µA maximum through 85 °C and 160 µA through
125 °C. Treat this as a proxy at 3.3 V. Add output, transition and
clock current separately. No SDK applies.

## Serial timing

[Rev. 8 §11 Table 7](../74HC_HCT165-v8.pdf), HC rows, −40 to 85 °C,
2.0 and 4.5 V respectively. CP to Q7 takes at most 205 and 41 ns
at 50 pF. DS setup to CP requires 100 and 20 ns, DS hold requires
5 ns at both voltages, and CP high and low each require 100 and
20 ns. These are discrete test points.

## Parallel input slew

[Rev. 8 §9 Table 5 and §10 Table 6](../74HC_HCT165-v8.pdf) list
maximum HC input rise and fall time per volt of 625, 139 and 83 ns/V
at VCC of 2, 4.5 and 6 V respectively. The corresponding VIL maxima
are 0.5, 1.35 and 1.8 V and VIH minima are 1.5, 3.15 and 4.2 V.
No 3.3 V row or exception for parallel data while PL is high appears.
