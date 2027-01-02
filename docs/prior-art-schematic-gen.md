# Prior art: automatic schematic generation

## 1. The requirement

[Design review](../DESIGN.md#7-design-capture-dsl) asks two different
questions.

- **Which signal reaches which port?** A thick line hides the member
  mapping. Use a compact HTML summary and expand one bundle at a time.
  On [the ring](../design/segment.py), `downstream.a` carries `TX_A` to
  `upstream.a` on the next tile as `RX_A`. Member `b` carries traffic
  the other way. Show the parent net, taps and declared directions
  alongside local names. A `TX` to `RX` rename may be intentional.
  `SDA` to `SCL` deserves scrutiny even when both pins are bidirectional.
- **Does this circuit look right?** A reader recognizes a charge pump
  from the orientation of the clamp and pump diodes and the path to
  the storage capacitor. Use conventional symbols and a familiar
  arrangement for one small circuit at a time.

The [Graphviz dump](../src/oparroy/dsl/dot.py) flattens hierarchy
and draws a node for each part and net. It remains useful for tracing
raw connectivity.

## 2. Tool survey

### yosys `show`

[`show`](https://yosyshq.readthedocs.io/projects/yosys/en/0.35/cmd/show.html)
emits a Graphviz dot graph of the selected design; dot lays it out.
Fine for a handful of RTL cells; beyond that the layout has no schematic
conventions (no port sides, no symbol shapes, gates as labeled boxes)
and collapses into spaghetti — it is a debugging aid you steer with
`select` filters, not a review document. Same league as our dot dump.

### netlistsvg

[netlistsvg](https://github.com/nturley/netlistsvg) draws SVG schematics
from yosys JSON netlists. Architecture: cell→symbol **skin files** (SVG
templates with named port anchor points), layout by
[elkjs](https://github.com/kieler/elkjs) — the JavaScript port of
Eclipse ELK — running a Sugiyama-family layered layout with **port
constraints and orthogonal edge routing**. Ships a digital skin and an
analog skin (resistors, BJTs, vcc/gnd symbols). Input is flat JSON; no
hierarchy.

Status: v1.0.2 released 2020-12-12, npm registry untouched since
2022-05 — effectively unmaintained, though packaged in nixpkgs. It
remains what yosys-adjacent tooling reaches for (TerosHDL's schematic
viewer pipes yosys → netlistsvg).

Takeaways: ELK-layered plus skins produces recognizably
schematic-looking output; the skin indirection — symbol templates with
port anchors — is the right shape for symbol graphics. The
unmaintained-JS-dependency is the cost.

### d3-hwschematic

[d3-hwschematic](https://github.com/Nic30/d3-hwschematic) uses d3.js
and ELK to expand and collapse nested modules in the browser. Port
anchors lie on the container boundary. The useful interaction for
oparroy is selective expansion. A bundle table can expose its member
bindings without a graph layout engine.

### SKiDL `generate_schematic`

The most informative datapoint, because it attacks the same problem at a
harder setting: emitting **editable** `.kicad_sch`. devbisme's build log
[SKiDL Has Schematics! (2023-07-14)](https://devbisme.github.io/skidl/generating-editable-schematics-2023-07-14.html)
is the honest account: about 18 months (2021-11 → 2023-07) of a skilled
author's effort from contributed prototype to release 1.2.0. What it
took:

- **Placement**: force-directed (net attraction vs overlap repulsion on
  an alpha schedule), parts grouped into connected/floating blocks,
  Kernighan-Lin orientation optimization, a retry loop inflating part
  bounding boxes 1.25× per attempt until routing succeeds.
- **Routing**: PCB-style — coarse routing cells derived from part
  bounding-box edges, global routing with per-edge capacity, terminal
  assignment, greedy switchbox detailed routing, then "beautifier"
  passes (stub→straight, dogleg→L, cycle removal).
- **Verdict after all that**: "the quality of the schematics still
  needs improvement." And the structural observation that drove most of
  2023's rework: **"you can't route your way out of a bad placement."**

Takeaways: bespoke placement+routing is a research project with a
mediocre ceiling — do not build one. Also note what SKiDL targeted:
*editable* schematics in eeschema, much harder than a static review
SVG, because the output must survive human round-trip editing.

### KiCad netlist import

There is no netlist→schematic path in KiCad at all: eeschema imports no
netlists. pcbnew's netlist import drops new footprints in a pile at the
origin for the human to place
([KiCad forums](https://forum.kicad.info/t/reloading-footprints-in-pcbnew/1089));
the old "place footprints automatically" was an unstack helper, not
placement. KiCad still provides symbol geometry through its libraries.

### Commercial ESL / reverse-engineering tools

The commercial niche that does netlist→schematic is reverse engineering:
[ScanCAD's Schematic Generation Module](https://scancad.net/schematic-generation-module/)
ingests OrCAD/PADS/DxDesigner/EDIF/IPC-D-356 netlists and emits
"intelligent" schematics — sold as a viewer/debugger with human cleanup
expected, not as review-grade drawings. Mainstream ESL design entry
(Mentor/Cadence/Altium) draws nothing automatically at schematic level;
decades of attempts have produced no tool whose output experienced
engineers accept without rework. The market verdict matches SKiDL's:
full schematic auto-drawing at human aesthetic standards is unsolved.

## 3. The graph-drawing literature underneath

- **Layered (Sugiyama) framework** — the standard for directed
  node-link diagrams with flow: cycle removal → layer assignment →
  crossing minimization → coordinate assignment → edge routing. The
  [PGF/TikZ graph-drawing manual's layered-layout
  chapter](https://tikz.dev/gd-layered) is a good compact spec.
  Crossing minimization is NP-hard; practice is barycenter/median
  sweeps. Brandes–Köpf (2001) is the standard fast coordinate
  assignment. Graphviz `dot` (Gansner–Koutsofios–North–Vo 1993), ELK
  Layered, and grandalf all implement this family.
- **Orthogonal drawing** — bend minimization as a flow problem
  (Tamassia 1987) inside the topology–shape–metrics pipeline: the
  classic way to get the 90° wiring schematics want.
- **Ports and hyperedges** — what separates a *schematic* layout engine
  from a graph drawer: pins live at fixed points on symbol outlines
  (port constraints), and a net is a hyperedge touching N pins, not a
  set of pairwise edges. [ELK
  Layered](https://eclipse.dev/elk/reference/algorithms/org-eclipse-elk-layered.html)
  handles both natively (port sides, orthogonal and hyperedge routing) —
  the concrete capability netlistsvg and d3-hwschematic borrow. ELK's
  architecture paper: [arXiv:2311.00533](https://arxiv.org/html/2311.00533v1).
- **What the literature does not solve: schematic semantics.** No
  layout engine knows that GND points down, that series passives chain
  on a horizontal signal path, that a current mirror wants symmetry,
  that a decoupling cap is a stub off a rail. That gap is the
  difference between a valid drawing and a readable schematic, and it is
  why auto-drawn analog schematics read as wrong even when the topology
  is right.

## 4. Layout templates

A layout engine can reduce crossings and still obscure the circuit.
[Grandalf](https://github.com/bdcht/grandalf) provides layered placement
in Python with straight or spline routes. [ELK](https://github.com/kieler/elkjs)
supports orthogonal routing and port constraints. Neither supplies the
conventions that make a transistor stage or a charge pump recognizable.

Start with the [watchdog](../design/watchdog_chargepump.py). The
template places `Rs` and `Cp` in series from the left. At `x`, draw
D1's clamp vertically to ground and its pump diode horizontally toward
`sel`. Put `Cs` and `Rb` below the output. Both diode symbols share
D1's pin 3. Reuse symbol geometry and pin anchors where available.

A human or an LLM can draft a template. Review and commit it as a
layout for a specific topology. Keep signal flow left to right, supply
rails above and ground below. Give common transistor configurations
their own arrangements so a reader can recognize the stage at a glance.

Match roles to the captured parts and pins before drawing. Take values,
references and actual net membership from the DSL. Verify that the
drawing preserves every connection, including polarity and junctions.
If a topology changes, report the unmatched pins or branches instead
of silently drawing the expected circuit. A byte-identical SVG golden
checks presentation separately.
