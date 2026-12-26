# 74LVC2G17 — X035 AC trial

See the [GW output model](ibis.md).

[Vendor sheet](../74LVC2G17-C80500-v12.pdf) via [LCSC C80500](https://datasheet.lcsc.com/datasheet/pdf/df73e86b8822ee2ea9fc0915b8db982b.pdf).

Nexperia 74LVC2G17GW,125 uses SOT363-2. Inputs 1 and 3 drive 6 and 4,
GND 2, VCC 5 (Tables 1, 3). Check the land pattern against Fig. 10.

- Table 11 at **3.0 V**, −40 to 85 °C gives rising 1.30–2.20 V,
  falling 0.60–1.50 V, hysteresis 0.40–1.20 V. Through 125 °C
  the maxima become 2.40, 1.70 and 1.40 V. No 3.3 V row.
- Table 7 at 3.0 V through 85 °C gives VOH ≥ 2.3 V and VOL ≤ 0.55 V
  at 24 mA magnitude. At 100 µA allow 0.1 V from either rail.
  Input capacitance 3.5 pF typical. Input leakage ±1 µA at VCC 5.5 V
  and input 0 or 5.5 V. IOFF ±2 µA at VCC 0 and input or output 5.5 V.
- Tables 8 and 10 give 1–5.7 ns through 85 °C for 3.0–3.6 V,
  2.7 V stimulus, 50 pF, 500 Ω, open VEXT and ≤2.5 ns input edges.
  Cable edges need characterization.
- Table 6 recommends input 0–5.5 V and output 0–VCC. Table 5 stress
  limits are −0.5 to 6.5 V input, −0.5 to VCC + 0.5 V active output
  or −0.5 to 6.5 V output at zero supply. Note 1 conditions excursions
  on current. Negative clamp limit 50 mA magnitude, output ±50 mA
  within rails, supply and ground 100 mA magnitude each.

## Static supply screen

Rev 12 §11 Table 7 lists 4 µA maximum ICC at 5.5 V with rail inputs
and zero output load. ΔICC reaches 500 µA at VI = VCC − 0.6 V under
the table conditions. Neither row bounds arbitrary midrail bias.
This logic device has no SDK.

## GW lead geometry

[Rev. 12](../74LVC2G17-C80500-v12.pdf), Fig. 10, SOT363-2,
dimensions in mm. Pitch e = 0.65, lead width bp = 0.15–0.30,
span HE = 1.8–2.4 and foot length Lp = 0.26–0.46.
This drawing specifies the package outline only.

## Address-buffer switching

[Rev. 12](../74LVC2G17-C80500-v12.pdf), Table 8 and notes 1, 3,
lists typical CPD = 16.3 pF per buffer at 25 °C, VCC = 3.3 V and
full-rail input swing. Dynamic power equals VCC² times the sum of
CPD × input frequency per switching input and CL × output frequency
per output. No maximum CPD is listed.
