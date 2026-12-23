# Cable reach — findings

ngspice half of DESIGN.md §9's cable-reach question: maximum segment
length unamplified, and with a re-driver in the segment. Benches:
`circuits/cable-reach/` (`tb_reach`, `tb_redriver`, `tb_reach_noise`,
run via `scripts/sim-run` or `ninja sim-cable-reach-<tb>`), built on
the `circuits/phy-segment/` topology with the lumped Lseg/Cseg
swapped for a transmission-line span. The long-cable bench measurement
needs the test board — see §6.

## 1. Cable and model

The [3 m design target](../DESIGN.md#3-ring-topology-and-bypass)
uses **3M 3365/10 28 AWG flat ribbon**. The longer sweeps characterize
one actively driven span. The pinout flanks every data wire with GND pins, which
is the datasheet's "unbalanced" (ground-signal-ground) configuration
(facts: `datasheets/3M3365/notes/facts.md`, TS-0080 §Electrical):

- Z0 = 102 Ω, C = 47.5 pF/m, L = 0.49 µH/m, td = 4.86 ns/m,
  R = 0.214 Ω/m per conductor

Model (`phy-cable-segment.cir`): ngspice lossless `T` line (Z0, td)
with the conductor R split half per end. ngspice 45's LTRA (full RLGC)
runs but emits a stuck-at-zero output in practice, hence the
two-element form. Unmodeled, with reasons: dielectric G (binds at
100s of MHz·m, far past where the decode contract fails), skin effect
(second order against the 50–520 Ω source resistance at ≤ 100 MHz edge
content), and the R-split lumping error (10.7 Ω total at 50 m = 10 %
of Z0).

Topology per segment, mirroring phy-segment.cir: node TX pin (50 Ω,
5 ns edges) → **470 Ω series protection R** (§7 I/O checklist) →
74LVC1G3157 bypass/insert switch → cable span → far-end TVS
capacitance (30 pF) → 470 Ω series R → OPA comparator (VDD/2
threshold, ±13 mV offset swept where it matters). Contract per run,
same as tb_decode/tb_noise: 15/15 cells decode, high-times ≥ 100 ns
from the 625 ns midpoint, periods inside the 0.9–1.6 µs legal-cell
window, spurious rxout pulses < 160 ns (ICxF fCK_INT N=8 absorbs
~167 ns).

## 2. Numbers — unamplified (tb_reach)

15-cell mixed WS2812 stream, span swept 0.5 m–200 m:

| TX series R     | Reach (contract pass)                              | Binding effect                      |
| --------------- | -------------------------------------------------- | ----------------------------------- |
| 470 Ω (§7 BOM)  | **12 m** (13 m-class boundary between 12 and 15 m) | RC settle through 520 Ω into line C |
| ~0 (50 Ω drive) | **> 200 m** (sweep limit, not a found bound)       | not decode — see below              |

- **470 Ω**: margins flat ~179–183 ns through 10 m, 129.6 ns at 12 m,
  fail from 15 m. The failure mode is *not* reflections: the far-end
  edge is a monotonic staircase (both reflection coefficients
  positive) and the comparator crosses once per cell — the line just
  stops returning below threshold inside short low periods. Cells
  merge (11 of 15 at 15 m) and split into spurious pulses up to
  168 ns. Far-end 10–90 % edges degrade from 68 ns at 0.5 m to µs-class
  staircases past ~2 m.
- **50 Ω**: margins 172–180 ns flat at every length, periods
  1247–1253 ns, edges 5–13 ns. The unterminated far end doubles the
  launch to 3.7–4.4 Vpk — over the 3.3 V rail, absorbed by the §7
  protection: ≤ 2 mA injection into the OPA pin through its 470 Ω,
  inside the ±4 mA/pin limit (DS0 §3.2 T3-1). What actually binds this
  configuration is not decode but **latency**: far-end delay =
  td + ~205 ns of comparator, 1177 ns at 200 m — a §2 ring-circulation
  input, not a bit-integrity one.

**The 470 Ω TX series resistor, not the cable, sets unamplified
reach.** tb_decode's "margins flat to 1 nF" lumped baseline survives
only because 12 m of this cable *is* ~600 pF.

## 3. Numbers — with a re-driver (tb_redriver)

Two equal spans joined by an analog repeater (comparator re-slice at
VDD/2 → TX pin → 470 Ω — every ring node's analog chain minus
protocol re-timing):

| TX series R | Max passing span | Total | vs unamplified      |
| ----------- | ---------------- | ----- | ------------------- |
| 470 Ω       | 5 m              | 10 m  | **worse** than 12 m |
| ~0 (50 Ω)   | 100 m            | 200 m | = per-span reach    |

The 470 Ω result is the finding: the repeater re-drives the mid
comparator's 7.7 V/µs ramp instead of a clean 5 ns TX edge, and from
8 m spans the *second* span fabricates 220 ns spurious pulses while
the first span still decodes with 182 ns margin. A **dumb analog
re-slice repeater does not extend protected reach** — it spends some.
(Duty does re-center at the mid slice: tap-2 margins 233–238 ns where
spans pass.)

A **re-timing** element is the opposite case: every oparroy node
re-synthesizes T0H/T1H from its own timer (§2 cut-through), so each
span is the tb_reach problem unchanged and N re-timed spans give N ×
per-span reach with no cumulative penalty. Re-driver latency, if an
analog repeater is ever used: ~740 ns per re-slice + span at 100 m
(50 Ω config).

## 4. Noise at the reach boundary (tb_reach_noise)

tb_reach's passing 470 Ω lengths past ~2 m have µs-class staircase
edges — outside the 125 ns tb_noise covered, so the rerun
condition applied. tb_noise's aggressors (20 kHz + 1.1 MHz, 3.3 V,
12p + 6p coupling) onto the cable far end, voff swept ±13 mV:

- **PASS 2–10 m** at all offsets: margins 165–190 ns, zero spurious
  pulses — the staircase stays monotonic under ±250 mV-class steps.
- **FAIL 12 m**: one 224–248 ns spurious pulse per stream (past ICxF
  absorption) plus a lost cell. The 18 pF of aggressor capacitance
  alone tips 12 m — noise-off 12 m runs fail in this bench though
  tb_reach (no coupling caps) passed 12 m.

**Protected reach number: 10 m with crosstalk margin, 12 m best case
on a quiet line.** In-cable data-to-data crosstalk is not the concern:
the §3 pinout sits both data wires ground-signal-ground, so the GND
wire between them shields it; the bounded external-aggressor model is
the right case. Model limit: coupling is lumped at the far end (the
most sensitive point — slowest edges, one 470 Ω from the comparator),
not distributed along the span.

## 5. Power-loop drop — the §2.1 check

The [segment pinout](../DESIGN.md#3-ring-topology-and-bypass) uses two
3V3 and five ground conductors. With equal sharing and no payload
current the loop resistance is 0.214 × (1/2 + 1/5) ≈ 0.150 Ω/m.
A break next to the supervisor leaves eight nodes fed from one end.
For equal segment length L and equal node current I, the far-end drop
is (8 + 7 + … + 1) × I × 0.150 × L. At 3 m per segment that gives
0.162 V at 10 mA per node or 0.324 V at 20 mA. Allow separately for
connector resistance, supply tolerance, load steps and shared ground
current from payloads.

## 6. What remains (bench half of the work)

Measure the [target configuration](../DESIGN.md#9-open-design-questions)
with real clamps and comparator thresholds. A single active span cannot
establish bypass reach. The intermediate node adds two 470 Ω resistors,
the bypass switch and the RX tap between the two cables.

## 7. Amplifier guidance

For longer runs, place a re-timing node within the segment limit.
Analog re-slicing reduces
protected reach. Lowering the TX resistor toward 50–100 Ω extends the
simulated span but requires redesigning pin protection. Retain the
470 Ω network for the target cable length.

Related: the IDEAS.md line-capacitance self-survey (charge-time length
estimation) now has its calibration constant — 47.5 pF/m G-S-G on the
candidate cable.
