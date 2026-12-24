# RP2040 — quirks

Doc-vs-doc mismatches, silicon errata, and tribal knowledge, one
sourced bullet each.

- **QSPI chip-select naming mismatch.** The RP2040 datasheet pin list
  names pad 56 `QSPI_CSn` (DS §5.5.2.2 Table 616), while the
  hardware-design app note, its schematics, and the BOOTSEL
  documentation call the same net `QSPI_SS` (AN §2.2). The supervisor
  capture uses `QSPI_SS` (the app-note name, which carries the
  boot-strap meaning); treat `QSPI_CSn` as an alias.
- **The app note's DNF on the QSPI_SS pull-up is flash-specific.** AN
  §2.2 marks R2 (10 kΩ pull-up) Do-Not-Fit because it proved
  unnecessary *with the W25Q128JVS in the example*. The Winbond
  W25Q16JV datasheet requires /CS to track VCC at power-up and
  suggests a pull-up to do it (W25Q16JV DS §4.1) — the DNF does not
  transfer; fit the pull-up for W25Q16JV.
- **Slow slew can still give nanosecond edges on a terminated link.**
  PicoDVI reports clock rise/fall of 1.0882/1.1128 ns and D0 rise/fall
  of 1.0924/1.1304 ns at [252 Mb/s](https://github.com/Wren6991/PicoDVI/blob/34bc82555860de4b35ed87e9383536660f91fcef/img/table_vga60.png).
  At [372 Mb/s](https://github.com/Wren6991/PicoDVI/blob/34bc82555860de4b35ed87e9383536660f91fcef/img/table_720p30.png) the corresponding pairs
  are 1.1005/1.1060 ns and 1.1065/1.1482 ns.
  The [author](https://github.com/Wren6991/PicoDVI/blob/34bc82555860de4b35ed87e9383536660f91fcef/Readme.md#improved-output-circuit) reports reducing
  drive and slew. The [published firmware](https://github.com/Wren6991/PicoDVI/blob/34bc82555860de4b35ed87e9383536660f91fcef/software/libdvi/dvi_serialiser.c#L16-L54)
  sets 2 mA slow on clock and data. The captures omit register readback.
  The [fixture](https://github.com/Wren6991/PicoDVI/blob/34bc82555860de4b35ed87e9383536660f91fcef/img/dc_coupling.png) puts 270 Ω per leg into
  about 50 Ω to 3.3 V. Keep these small-swing TMDS measurements separate
  from the [scan model's full-swing command](../../../docs/scan-drive.md#model-coverage).
