# X035 jig registration

**Hold the jig order.** The V003 board gives a pitch control.
The X035 layout, mating probe drawing and manufacturing tolerances
are still required. The [synthetic example](../tests/test_x035_jig.py)
exercises the calculation only.

## Drawing comparison

Record the board revision and plot hash, probe and socket part numbers,
drawing revisions and units. Mark the board face and pin 1 on both views.
Use the fixture locating feature as the origin, a second locator for
+x, and mark the positive y side on the board. Project the probe onto
this view in its seated orientation. Check the key against a third,
asymmetric feature. A mating-face drawing may need reflection. Never
align by moving the contacts until they fit.

For a pogo head, fill these four rows independently from the two drawings.
Map by continuity from the target and the probe, including cable reversal.
Keep the reference contact separate from any fixture power feed.

| Role       | Board pad and net | Guaranteed exposed rectangle | Probe pin and centre | Tip radius | XY error |
| ---------- | ----------------- | ---------------------------- | -------------------- | ---------- | -------- |
| clock      | —                 | —                            | —                    | —          | —        |
| data       | —                 | —                            | —                    | —          | —        |
| ground     | —                 | —                            | —                    | —          | —        |
| target_ref | —                 | —                            | —                    | —          | —        |

1. Use integer µm. Record each rectangle as `Land(x, y, half_width, half_height)`
   inside the intersection of finished copper and mask opening. Exclude
   paste, holes and edge exclusions. Round available dimensions down.
1. Record each `Probe(x, y, radius, error)` at working compression.
   Use the largest tip footprint. Sum worst-case lateral errors from
   copper registration, locating play, guide drilling, tip runout,
   centre rounding and angular play at this contact. For angular play
   θ at distance r from a pivot, bound displacement by
   `2 × r × sin(|θ| / 2)`. Include each contribution once and round
   the bounds up. Keep the drawing or measurement behind each value.
1. Pass both dictionaries keyed by role to
   [registration](../design/x035_jig.py). It rejects missing roles,
   overlapping landing rectangles and tips with zero or negative
   remaining edge margin. Archive the signed offsets, minimum
   adjacent pad and probe pitches and returned margins. Check actual
   copper clearance separately from the guaranteed contact areas.
1. Check neighbouring bodies, barrel spacing, board support, stroke,
   clamp load and reversed insertion on an unpowered sample. Verify
   continuity to the intended endpoints and isolation from all others.
   For a keyed connector use its mating drawing, pin table, engagement
   and keep-outs instead of the rectangular pogo calculation.

## Pitch control

The [saved V003 layout](../boards/node/oparroy-node.kicad_pcb)
has 1.5 mm square TP1–TP3 pads at 3.81 mm pitch. Centre the
[specified 2.54 mm strip](node-layout.md#placement) on TP2. Each
outer tip centre misses its pad centre by 1.27 mm, leaving a
**−0.52 mm** edge margin even for point contacts and full exposed
copper. Moving along the strip improves one end at the other's
expense. The [control](../tests/test_x035_jig.py) reads these pads
from the board. It tests pitch independently of the missing second
debug wire.
