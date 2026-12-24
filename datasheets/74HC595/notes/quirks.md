# IBIS mapping

- [hc595.ibs revision 1.3](facts.md#ibis) lists SO16 D first in its
  header but calls the first component 74HC595_xx. Its Pin table maps
  pin 12 STCP to HC595_TRISTN, a three-state output. STCP is an input
  (74HC_HCT595 Rev. 12 §6 Table 2). Do not drive this pin in simulation
  or apply the 5 V output curves to a 3.3 V board.
