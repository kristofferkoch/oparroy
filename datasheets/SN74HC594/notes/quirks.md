# TI SN74HC594 pin table

- [SCLS040G §5](https://www.ti.com/lit/ds/symlink/sn74hc594.pdf)
  labels pin 13 RCLK in the table. The diagram, §6.8 and §8.4
  identify RCLR. Use pin 12 for the storage clock and 13 for
  active-low storage clear.
- SCLS040G §5 describes pin 9 as inverted. The §8.2 diagram takes
  the serial output from Q. [Nexperia Table 2](https://assets.nexperia.com/documents/data-sheet/74HC_HCT594.pdf)
  also identifies the serial output. Verify polarity and bit order
  with a walking one on the fitted TI chain.
