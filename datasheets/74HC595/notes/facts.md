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
