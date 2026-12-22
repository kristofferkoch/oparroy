# PCBA research

Input to DESIGN.md §6; feeds the DSL parts DB's
assembler-stock field (§7). Compiled by research agents; sources cited
inline. Prices in USD unless marked otherwise.

## Verdict

**JLCPCB** for prototypes. Cheapest at 2-off by a wide margin, min 2
assembled boards, instant pricing, all key parts verifiably in-library.
**PCBWay** is the fallback for parts JLCPCB can't stock (1-pc MOQ, true
consignment) at ~2–4× the price. Seeed Fusion (owner's starting point)
is viable but quote-driven with a non-searchable parts library — it
sources from DigiKey/Mouser anyway, so nothing is refused, just
slower/pricier. Elecrow/ALLPCB are email-quote shops with no library to
design against.

## JLCPCB pricing (verified 2026-09-26)

From [JLCPCB's assembly price page](https://jlcpcb.com/help/article/pcb-assembly-price)
and [FAQ](https://jlcpcb.com/help/article/pcb-assembly-faqs):

- **Economic PCBA** (single-side SMT, 2–50 pcs): setup **$8.18**,
  stencil **$1.53**, SMT **$0.0016/joint**, feeder loading **$0 Basic /
  $3.07 per unique Extended BOM line**.
- Standard PCBA (double-side, THT-heavy, fine pitch): setup
  $25.56/$51.12 — avoid if avoidable.
- Assembly MOQ **2**; PCB fab MOQ **5** (spare blanks come free).
- X-ray **$1.64/board** for leadless packages (QFN) at prototype qty.
- **VOEC-registered**: Norwegian 25% VAT collected at checkout, no
  import surprise ([VOEC help](https://jlcpcb.com/help/article/norway-vat-on-e-commerce-voec-rules)).
- Non-library parts: pre-order LCSC parts into Parts Manager (can't be
  shipped back out); true consignment exists but is bureaucratic
  (HK warehouse, contracts, 30%/min-$30 recall fee) — not worth it at
  2-off.

**Estimated 2-off test board** (~60 placements, ~8–10 unique Extended
lines, TSSOP CH32V003 + QFN RP2040): ~$10 fixed + ~$25–30 Extended fees

- ~$5–10 parts + ~$3 X-ray + ~$2 fab → **~$55–80 before shipping**
  (~$10–25 shipping to Norway, unverified at checkout).

## CI prototype quote

The [first CI build](../DESIGN.md#6-test-board) uses five Economic assemblies.
JLCPCB checkout quotes supplied by the project owner on
2026-12-22 cover five 240 × 180 mm, four-layer, 1.6 mm ENIG boards. The
quote uses the partially routed CI board and 516 top-side placements
across 39 BOM lines per assembly. These are price comparisons only.
Requote the released files. Budget separately for shipping, VAT and the
hand-fit parts listed in the [quote instructions](ci-quote.md).

| Tier         | Assembled |  Bare |        PCB |        PCBA |       Total |
| ------------ | --------: | ----: | ---------: | ----------: | ----------: |
| Economic     |         2 |     3 |     €68.45 |     €101.17 |     €169.62 |
| **Economic** |     **5** | **0** | **€68.45** | **€162.69** | **€231.14** |
| Standard     |         2 |     3 |     €70.13 |     €140.69 |     €210.82 |
| Standard     |         3 |     2 |     €70.13 |     €162.75 |     €232.88 |
| Standard     |         5 |     0 |     €70.13 |     €201.91 |     €272.04 |

The configurator offers two or five Economic assemblies for this build.
Five cost €1.74 less than three Standard assemblies. The five-unit
Economic assembly subtotal includes €93.78 for components, €40.40 for
Extended parts fees, €7.69 for setup, €1.45 for the stencil and €14.62
for SMT assembly. The PCB subtotal includes €20.17 for ENIG.
Use displayed subtotals because rounded line items can differ by a cent.

JLCPCB's
[assembly capabilities](https://jlcpcb.com/capabilities/pcb-assembly-capabilities)
list four layers, green mask, 1.6 mm and ENIG as an Economic option
with a standard stackup. Confirm the exact parts and USB-C shell process
in the configurator. The [fee schedule](https://jlcpcb.com/help/article/pcb-assembly-price)
and [cost guide](https://jlcpcb.com/blog/reduce-pcb-assembly-cost-prototype)
charge Standard for each unique part, including Basic. Economic exempts
Basic and Preferred Extended parts. Check the quoted tier for each line
before substituting components.

## CI board size and cost snapshot

Fees checked against [JLCPCB's assembly price
page](https://jlcpcb.com/help/article/pcb-assembly-price) on 2026-10-24. The
placement sketch used for this estimate has 570 footprints, approximately **522 populated
placements** after DNP parts and test points, **1,865 populated solder
joints**, and **48 unique value/footprint combinations**.

- Ordinary SMT assembly at **$0.0016/joint** is only **$2.98/board**. The
  published pre-reflow soldering rate is **$0.016/joint** ($29.84/board if it
  applies to the whole chain); the checkout quote determines its applicability.
- The current **240 × 180 mm** sketch occupies **432 cm²**, below the **650 cm²**
  PCBA large-board threshold. The earlier 320 × 240 mm sketch occupied 768 cm²
  and incurred the published **$57.46 large-size charge**.
- Four-layer area and finish drive bare-board cost; components, unique
  BOM/feeder lines, setup, and inspection dominate assembly before ordinary
  SMT joint count does. ENIG commonly costs 20–40% more than HASL
  ([JLCPCB pricing overview](https://jlcpcb.com/blog/pcb-pricing-breakdown)).

Planning estimate for the earlier large outline, not a checkout quote: five
4-layer, 1.6 mm, ENIG boards with single-side assembly and standard lead time
budget at **$70–130 bare** or **$450–700 assembled**, including approximately
**$25–45/board in components** and **$100–190/order in assembly setup, feeders,
inspection, and large-board fees**. Shipping, VAT treatment at checkout, rush
service, and sourcing/MOQ surprises are excluded.

The [240 × 180 mm sketch](ci-layout.md#board-size-and-enclosure-target) cuts
area by 44% and avoids the large-board threshold. Estimated saving against that
large-outline estimate is **$90–150 per five-board order**, mostly the
surcharge and bare-board area; the BOM and ordinary SMT joint charge do not
materially change. Recheck the live quote against the compact Gerbers.

## Inventory snapshot (queried 2026-09-26)

Stock and tier as of today; re-check in JLCPCB's quote tool before
ordering — pages are JS-rendered and stock moves.

| Part                          | LCSC C#  | Package  | Tier     | Price (low qty)           | Stock  |
| ----------------------------- | -------- | -------- | -------- | ------------------------- | ------ |
| CH32V003F4P6                  | C5187096 | TSSOP-20 | Extended | $0.286 (1–49), $0.137 @4k | ~9k    |
| CH32V003J4M6                  | C5346354 | SOP-8    | Extended | $0.218                    | ~1.8k  |
| CH32V003A4M6                  | C5346357 | SOP-16   | Extended | $0.269                    | ~1.6k  |
| CH32V003F4U6                  | C5299908 | QFN-20   | Extended | $0.288 (+X-ray fee)       | ~1.9k  |
| RP2040                        | C2040    | QFN-56   | Extended | $0.99–1.93 (+X-ray fee)   | ~54k   |
| SN74LVC1G3157DBVR (TI)        | C10426   | SOT-23-6 | Extended | $0.072                    | ~51k   |
| SN74LVC1G3157DBVR (UMW clone) | C3040658 | SOT-23-6 | Extended | $0.047                    | ~124k  |
| TS5A3166DBVR (TI)             | C353035  | SOT-23-5 | Extended | $0.36                     | ~15.7k |

Check [tier-specific loading fees](#ci-prototype-quote) against the
current BOM before comparing assembly options.

## Gotchas (design-shaping)

1. **WS2812-class LEDs are "Standard PCBA only"** (moisture bake) and
   force the pricier tier for the whole board — use plain LEDs.
1. TSSOP over QFN where a choice exists (X-ray fee, reworkability).
1. Keep single-side SMT to stay Economic.
1. Some library parts have per-part MOQs (pay for 15, need 2) — check
   each line in the quote tool.
1. Include Basic lines in the Standard feeder count when comparing tiers.
1. Economic assembly panels require mouse-bites, not V-cut.

## Alternatives surveyed

- **PCBWay**: MOQ 1, instant tooling quote + 24h parts quote, true
  consignment with overage rules (0603: min 50+30 over; ICs: 1–5 extra
  — painful at 2-off). Community datapoints put 2-off turnkey at
  ~$150–300. Boards \<50×100 mm must be panelized.
- **Seeed Fusion**: PCBA from 1 pc; all-OPL BOMs historically ~$25
  setup + $0.10–0.30/component (2017–2018 figures, unverified today);
  OPL catalog not publicly searchable — CH32V003/RP2040 coverage
  **unverified**. Sources non-OPL parts from DigiKey/Mouser/TME.
- **Elecrow / ALLPCB**: RFQ-by-email, no library, ~$100–200 for 2-off;
  no reason to prefer over JLCPCB here.
- No disruptive 2025/2026 entrant for cheap prototypes.

## Not verified

- Live per-part stock/MOQ/tier on JLCPCB's own site (jlcsearch mirror
  may lag); TS5A3166 tier assumed Extended.
- Exact Norway shipping price (checkout-only).
- PCBWay/Seeed VOEC registration.
- Current Seeed OPL rates and consignment fees.
