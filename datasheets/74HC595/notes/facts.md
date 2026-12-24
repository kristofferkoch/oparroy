# Nexperia 74HC595D,118

The [parts database](../../../design/parts_db.py) selects C5947 for
each of the eleven scan output stages. Source for this fixed-function
logic part is [Nexperia 74HC_HCT595 Rev. 12](../74HC_HCT595-v12.pdf), 20 March 2024.
The digital port has no SDK.

## Input limits

- Pin 13 is active-low OE. High tri-states the parallel outputs
  (Rev. 12 §6 Table 2, §7 Table 3).
- At 2, 4.5 and 6 V the maximum input transition times per volt are
  respectively 625, 139 and 83 ns/V (Rev. 12 §9 Table 5).
- At those rails VIH minima are 1.5, 3.15 and 4.2 V, and VIL maxima
  are 0.5, 1.35 and 1.8 V (Rev. 12 §10 Table 6). Neither table
  provides a 3.3 V row.
- Input capacitance is 3.5 pF typical with no maximum. Input leakage
  is ±1 µA maximum at 6 V with the input at either rail (Rev. 12
  §10 Table 6). Do not apply the TI device's 10 pF bound to C5947.

## IBIS

[Nexperia](https://www.nexperia.com/products/analog-logic-ics/logic/flip-flops-latches-registers-counters-dividers/shift-registers/series/74HC595-74HCT595.html) lists hc595.ibs.
The [archived file](https://web.archive.org/web/20251121113544id_/https://assets.nexperia.com/documents/ibis-model/hc595.ibs)
is revision 1.3, 22 July 2022. Only 5.0/4.5/5.5 V columns exist
(Model Selector and Voltage Range). Keep the file and decks local.
See the [pin mapping caveats](quirks.md).

## Serial timing

SHCP to Q7S delay rows at 2, 4.5 and 6 V leave the minimum blank.
There is no 3.3 V guarantee (Rev. 12 §11 Table 7).
