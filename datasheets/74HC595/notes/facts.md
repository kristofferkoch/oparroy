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

## Parallel drive

- Rev. 12 §10 Table 6 specifies VOH ≥ 4.4 V at −20 µA and
  ≥ 3.7 V for Qn at −6 mA at 4.5 V across −40 to +125 °C.
  At 6 V with the output at either rail, |IOZ| is at most 5 µA
  through +85 °C and 10 µA through +125 °C. No 3.3 V row.
- The [Nexperia model listing](https://www.nexperia.com/products/analog-logic-ics/logic/flip-flops-latches-registers-counters-dividers/shift-registers/serie/74hc595-74hct595/)
  links the [HC archive](https://web.archive.org/web/20251121094559id_/https://assets.nexperia.com/documents/spice-model/hc.zip).
  Each hc_t\*.cir v1.3 HC595pck maps a data input and active-low OE to
  NINV3 and SO pk16. This is a combinational output approximation.
  The hct.cir example uses 6 ns edges and 50 pF at 4.5 V.
  The so.s pk16 lead resistances and inductances match the first
  hc595.ibs component (Pin table) on Q0–Q7, supply, ground, DS and OE.
  Use pin 15 or 1–7 for Qn and add IBIS pin capacitance separately.
  The HC595_TRISTN_50 V/T fixtures use 100 Ω.

## Output stress

Rev. 12 §8 Table 4 limits Qn current to ±35 mA with VO between
−0.5 V and VCC + 0.5 V. Q7S has a separate ±25 mA rating. Supply
and ground limits are +70 and −70 mA. The table gives no short
pulse derating. Check both pin and aggregate current during COMMIT.

The [Philips HCMOS family guide](https://assets.nexperia.com/documents/user-manual/HCT_USER_GUIDE.pdf#page=36)
(1997-11-25, §8.2, Fig. 37 discussion) describes the bus-driver 35 mA
rating as DC and explicitly anticipates higher switching transients.
Use peak crossings as diagnostics. The guide supplies no specific
simultaneous pulse envelope for the 595 ground pin.

## Static supply screen

Nexperia §10 Table 6 lists HC ICC at 6 V with rail inputs and no
output current, 80 µA maximum through 85 °C and 160 µA through
125 °C. Treat this as a proxy at 3.3 V. Add output, transition and
clock current separately. No SDK applies.
