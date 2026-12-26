# Power cuts with active neighbours

Keep an unpowered tile isolated during initial bring-up. Stop both
directions before disabling the tile. A zero supply reading alone can
hide charge on the guard and negative excursions at U1. For deliberate
loss of ground or a resistive return use a passive fixture first. A
common-ground CI tile cannot reproduce a lifted cable return.

Run `python -m design.x035_ac_cut` with ngspice. The
[model](../design/x035_ac_cut.py) connects two copies of the
[AC load](x035-ac-screen.md) across four 10 cm spans. This represents
both neighbours by one source with a shared ground. Use the
[contact-side BAS70-04](x035-ac-protection.md) model, 2 pF on each
local launch and nominal restore and steering diodes. Toggle both
incoming lanes together at 1 Mbaud through 22 Ω drivers with 5 ns
edges and a 3.4 V swing. Hold the second high for the single-input
case. Leave both reverse outputs high impedance (1 GΩ to local ground).
Assume no additional silicon conduction. Measure voltages relative to
the receiving ground through 600 µs unless noted.

## Guard and rail

Use 10.3 µF total local rail capacitance. With the input supply present
model [active discharge](x035-switch.md) at 24 Ω. Start cold with
both inputs static high. For the hot case disconnect the supply at
2 µs and turn on discharge while traffic continues.

| Case                               | Guard at end | Rail at end | Minimum U1 gate |
| ---------------------------------- | -----------: | ----------: | --------------: |
| Static high                        |          0 V |         0 V |             0 V |
| One lane switching                 |      1.470 V |      \<1 µV |        −0.332 V |
| Both switching                     |      1.929 V |      \<1 µV |        −0.335 V |
| Both with 20 pF probes             |      1.922 V |      \<1 µV |        −0.331 V |
| Hot cut                            |      1.960 V |      303 mV |        −0.243 V |
| D10 shorted                        |        43 mV |       43 mV |        −0.340 V |
| D10 shorted, 250 Ω discharge, 1 ms |       151 mV |      151 mV |        −0.340 V |

The coupling capacitors block steady DC but repeated edges pump the
shared guard through D7 and D8. D10 normally blocks that path into VDD.
A 10 mΩ shunt across D10 with weak discharge gives 99 mV at 600 µs
and crosses 100 mV by 1 ms. This is a negative control. The normal
hot-cut result at 600 µs is an intermediate discharge sample. Check
the [16 ms residual](x035-switch.md) separately.

Injecting 0.5 µA from guard to rail from 1.1 µs gives 27 µV with
250 Ω discharge or 30 µV with 1 GΩ at 600 µs. This imposed current
illustrates short-term accumulation. With no sink, even 0.5 µA into
10.3 µF adds about 49 mV/s. The [D10 data](../datasheets/RB751V-40/notes/facts.md)
at 30 V and 25 °C do not bound total leakage over temperature.
Measure the actual rail and guard through restart.

## Last return

Keep a 0.642 Ω feed and 330 Ω local load. Change only the return
resistance. Start each case at its own DC operating point. This
sensitivity test extends the [older contact study](x035-contacts.md)
to the AC circuit. It omits contact bounce and the second feed.

| Return  | Ground above source | Rail above local ground | Minimum U1 gate |
| ------- | ------------------: | ----------------------: | --------------: |
| 0.642 Ω |             0.007 V |                 3.386 V |         0.194 V |
| 100 Ω   |             0.817 V |                 2.577 V |        −0.144 V |
| 1 GΩ    |             3.398 V |                 0.001 V |        −0.332 V |

The negative excursions fall outside the [recommended input range](../datasheets/74LVC2G17/notes/facts.md).
They give no damage prediction. The model omits internal clamps,
partial-power output behaviour, TVS conduction, probe ground paths,
rail collapse of the source and MCU injection. Measure gate-to-ground,
guard, both supply terminals and cable current together. Do not bridge
the return with a grounded probe. Use differential or isolated probes.
Keep the [fault pulse checks](x035-ac-protection.md#fault-trade-off)
separate from this traffic test.

## Other drive paths

- Disarm [both debug wires](ci-program.md#attach-sequence), leave the
  monitor passive and open adjacent breaks. Remove both [SEG7 links](x035-delay.md#seg7-isolation)
  for independent T6 and T7 tests.
- Release T0 watchdog defeat, isolate keep-alive and allow
  [3 ms after the last edge](x035-usb.md#watchdog-discharge).
  PB7 can otherwise exceed the collapsing rail by 1.93 V in the stress case.
- Disconnect the [pot override](x035-switch.md#pot-override) and drive PWM
  low for 6 ms before the cut. The delays can overlap. Abrupt reset or
  loss of input power can defeat both delays. Check these on a passive
  load before applying repetitive faults to a populated tile.
