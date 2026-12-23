# TPS3808

[TI SBVS050N](../TPS3808-SBVS050N.pdf) from [TI](https://www.ti.com/lit/ds/symlink/tps3808.pdf).
Analog supervisor, no firmware or SDK.

The G33 monitors a nominal 3.07 V threshold (SBVS050N §4). Falling
accuracy ±1.5% over the full range. Fixed versions specify up to
2.5% hysteresis (SBVS050N §6.5). SENSE falling from 1.05 to 0.95
times the threshold gives 20 µs typical RESET assertion at 100 kΩ
and 50 pF, without a maximum. The SENSE pulse width row also gives
20 µs. Leaving CT open gives 12–28 ms release delay (SBVS050N §6.6).
