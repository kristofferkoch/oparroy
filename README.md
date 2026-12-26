# oparroy

A read+write, fault-tolerant ring communication protocol for **extremely
cheap** microcontroller nodes, inspired by the WS2812 single-wire
protocol.

Unlike WS2812's write-only daisy chain, oparroy closes the chain into a
ring so nodes can both send and receive. The design goal is to keep
every surviving node readable and writable after a single connector or
MCU failure.

- The [X035 prototype](docs/two-ports.md) uses a separate port for
  each neighbour. The supervisor probes from both ends and assigns
  each reachable node to one branch.
  Follow a bit through the [interactive AC link guide](https://kristofferkoch.github.io/oparroy/)
  and see how the receiver recovers after silence.
- The V003 implementation provides a comparison for receiver selection,
  external bypass and fault recovery.
- Status LEDs make faults visually locatable to node and segment
  without instruments.

**Extremely low node cost is the central design principle** (sub-3-NOK
MCU class); every other driver — resilience, repairability,
testability — is achieved subject to it. Supervisor and test
infrastructure, by contrast, may cost freely.

## Hardware direction

- **Node MCU — [CH32X035](DESIGN.md#5-mcu-platform)**. The first
  target is the [G8R6](datasheets/CH32X035/notes/facts.md). Exercise
  USART2 and USART3 concurrently with independent DMA channels.
- **Supervisor — RP2040**. Reuse fault injection and measurement
  tooling. Replace the single-wire programming path for X035 tiles.
- **PHY** — qualify the cable interface, clock training and fault
  containment on the eight-tile CI board. Fabricate it first, then
  build product-form nodes after bring-up.
- **Segment interconnect** ([DESIGN.md §2.1](DESIGN.md#21-ring-power-rail), [§3](DESIGN.md#3-ring-topology-and-bypass)): 2x5-pin IDC
  connectors (2.54 mm box headers on 3M 3365/10 ribbon) carry both
  counter-rotating data rings plus power — a single 3.3 V
  rail that is both the signaling rail and node power, and a raw
  5–18 V rail for payloads with their own buck. The [design target](DESIGN.md#3-ring-topology-and-bypass)
  is **up to 3 m per segment** on 3M 3365/10 ribbon. Bench confirmation
  remains open. Include two adjacent spans if the design retains bypass.
- **Node I/O**: potmeter, buttons/matrix, capacitive touch, I2C
  accelerometer, LEDs, buzzer — nodes are smart peripherals serving
  cooked data (Bela/Trill pattern, see
  [docs/bela-lessons.md](docs/bela-lessons.md)).
- **Test board**: 8 ring nodes + supervisor, full fault injection
  (per-segment open/short, per-node power cut, keep-alive cut), everything
  scriptable for hands-off hardware-in-the-loop testing. Doubles as
  the **demonstrator**: some nodes carry human-facing I/O
  (potentiometer, buttons, LEDs, buzzer), each input overridable by
  the supervisor so scripted runs stay hands-off ([DESIGN.md §6](DESIGN.md#6-test-board)).
  4-layer, self-documenting silkscreen. Prototypes assembled by
  **JLCPCB Economic PCBA**; part
  selection is inventory-driven — minimize unique Extended BOM lines.

## Firmware direction

- **Freestanding C++, no standard library** — RAII, typed volatile
  structs over memory-mapped I/O, `constexpr` config; no
  exceptions/RTTI/heap.
- Foundation library modeled on **SerenityOS's AK**, landed in
  `firmware/lib/`: `ErrorOr<T>` with `TRY` propagation and fallible
  `try_*` APIs, `VERIFY` with a target failure hook, fixed-capacity
  `StaticVector`/`Span`, and a `StaticArena` slot pool.
- **Ring protocol core** in `firmware/protocol/` — bit cells and
  node/ring forwarding logic ([DESIGN.md §2](DESIGN.md#2-physical-layer)) — proven by **KLEE**
  symbolic-execution harnesses and **libFuzzer** harnesses whose seed
  corpora double as the meson test suite; branch coverage is measured
  on the release build (`scripts/coverage-release`).
- The V003 comparison pin map is captured in the DSL — 17 of 18 CH32V003 GPIO
  assigned with a budget check — and emits `firmware/node/pins.hpp`
  directly ([DESIGN.md §7](DESIGN.md#7-design-capture-dsl)).
- All of it under the project-owned coding standard:
  [code-std.md](code-std.md) holds the language-independent rules and
  links the per-language standards
  ([code-std-cpp.md](code-std-cpp.md),
  [code-std-python.md](code-std-python.md)) — borrowing from
  JSF AV / MISRA / AUTOSAR / CERT, statically checked
  from the first commit ([DESIGN.md §8](DESIGN.md#8-verification-strategy)).

## Tooling

- **Design capture is code**: the home-rolled Python DSL
  (`src/oparroy/dsl/`, [DESIGN.md §7](DESIGN.md#7-design-capture-dsl)) is the single source of truth —
  an IR with subcircuit composition (ports, port arrays, bundles,
  multipacking, component sockets), a validation pass (limit ranges,
  interval containment, waivers as data), and emitters for KiCad
  netlists, ngspice simulation netlists, and firmware pin headers.
  Footprint assignment and annotation/back-annotation are explicit,
  repeatable stages between capture and pcbnew, so emission is not a
  one-shot export. The parts DB carries assembler-stock status
  (inventory-driven selection), and a `.kicad_pcb` layout property
  checker audits the physical layout (stackup, trace budgets,
  bypass-path copper independence, mechanical contracts). KiCad is
  used for layout only. Learn the DSL from
  [docs/dsl-tutorial.md](docs/dsl-tutorial.md); the API map is
  [docs/dsl-reference.md](docs/dsl-reference.md). Circuit captures live
  in `design/` — the full
  V003 board is captured (CH32V003 + PHY front-end + charge-pump
  watchdog + status LEDs + segment connectors) — with ngspice benches
  in `circuits/` run via `scripts/sim-run`.
- **Datasheets are extracted, not just stored**: `datasheets/<PART>/`
  holds vendor PDFs plus LLM-readable markdown sidecars (facts,
  per-peripheral notes, quirks) — see `datasheets/README.md`.
- **Meson + ninja** build the firmware ([DESIGN.md §8](DESIGN.md#8-verification-strategy)): one build
  dir per toolchain, freestanding flag set in `meson.build`.
  - host (clang; host objects + LLVM bitcode for KLEE):
    `meson setup build/host --native-file meson/native/clang.ini`
  - V003 comparison build (RV32EC objects):
    `meson setup build/rv32ec --cross-file meson/cross/rv32ec.ini`
  - then `meson compile -C build/<dir>`; the reproducibility gate
    `ninja -C build/host check-reproducible` builds every
    configuration twice and compares artifact hashes.
- **nix flake** provides everything non-Python (riscv/arm cross GCC,
  clang 19 + KLEE, AFL++, ngspice, KiCad, uv itself), pinned by
  `flake.lock` — `nix develop` enters the shell (`.envrc` provided for
  direnv users); **uv** owns Python alone (3.14, ruff strict, ty,
  pytest): `uv sync`, then `uv run pytest` / `uv run ruff check` /
  `uv run ty check`. The shell rejects an existing `.venv` linked to a
  different Nix Python; after a `flake.lock` update changes that
  interpreter, recreate the environment with `rm -rf .venv && nix develop -c uv sync --frozen`. This protects long-lived worktrees from mixing
  Python's loaded glibc with pcbnew's required version. CI and sparse rehearsals
  create fresh environments, so they cannot detect this local drift.
- **Pre-commit hooks** (`pre-commit install`): clang-format,
  clang-tidy (replaying the host build's `compile_commands.json`), and
  the markdown pipeline
  (mdformat + markdownlint-cli2 + lychee link checks) — cheap checks
  only, ~2 s warm. Hooks are `language: system` against the
  nix-pinned tools, so the flake stays the single tool source.
  Local pre-commit checks external URLs. CI runs lychee offline to
  check local files and anchors even when external sites are down.
- **CI** (`.github/workflows/ci.yml`): GitHub Actions runs every gate
  — pytest, firmware host build + unit tests, KLEE proofs, bounded
  fuzz runs, ngspice benches, the rv32ec cross build, the
  reproducibility gate, and the pre-commit suite — inside the nix dev
  shell, so CI exercises byte-identical tools to a laptop. Each gate
  sparse-checks-out only its declared inputs, so an undeclared
  dependency fails CI even when the full tree builds locally;
  `scripts/check-sparse <gate>` rehearses a gate against a sparse
  worktree before pushing (file content comes from `HEAD` — commit
  source edits first).

## Repository layout

| Path                         | Contents                                                                                                                                                  |
| ---------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `AGENTS.md`                  | Doc-split and writing conventions for agents                                                                                                              |
| `IDEAS.md`                   | Not-yet-planned ideas (append-only stash)                                                                                                                 |
| `DESIGN.md`                  | Settled design decisions + open design questions                                                                                                          |
| `KANBAN.md`                  | Single home for planned work (cards, Next/Backlog)                                                                                                        |
| `code-std.md`                | Project-owned coding standard: general rules (living)                                                                                                     |
| `code-std-cpp.md`            | C++ coding standard (living)                                                                                                                              |
| `code-std-python.md`         | Python (DSL) coding standard (living)                                                                                                                     |
| `README.md`                  | This file                                                                                                                                                 |
| `flake.nix` + `flake.lock`   | Pinned dev shell: all non-Python tools ([DESIGN.md §8](DESIGN.md#8-verification-strategy))                                                                |
| `pyproject.toml` + `uv.lock` | Python side: the DSL package (ruff strict, ty, pytest)                                                                                                    |
| `src/oparroy/`               | Design-capture DSL package (`dsl/`: IR, checks, emitters)                                                                                                 |
| `design/`                    | DSL circuit captures: node board, pin map, parts DB seed                                                                                                  |
| `circuits/`                  | ngspice benches: PHY segment, watchdog, cable reach                                                                                                       |
| `tests/`                     | Python tests (pytest) + golden netlists, `.kicad_pcb` fixtures                                                                                            |
| `meson.build` + `meson/`     | Firmware build: flag set, native/cross toolchain files                                                                                                    |
| `.envrc`                     | direnv hook into the flake shell                                                                                                                          |
| `.pre-commit-config.yaml`    | Hook wiring; tools nix-pinned, `language: system`                                                                                                         |
| `.github/workflows/`         | CI: every gate inside the nix shell                                                                                                                       |
| `firmware/`                  | Node/supervisor firmware: foundation lib, ring protocol                                                                                                   |
| `scripts/`                   | Build, sim/proof/fuzz, coverage + pre-commit scripts (sh)                                                                                                 |
| `docs/`                      | Reference documents (research reports, sub-designs); [dsl-tutorial.md](docs/dsl-tutorial.md) + [dsl-reference.md](docs/dsl-reference.md) document the DSL |
| `datasheets/`                | Vendor PDFs + extracted markdown sidecars per part                                                                                                        |
| `LICENSE`                    | MIT, copyright 2026 Kristoffer Koch                                                                                                                       |

Doc conventions follow the IDEAS → KANBAN/DESIGN graduation model:
stray thoughts live in IDEAS.md, planned work in KANBAN.md cards,
settled decisions in DESIGN.md. See
[AGENTS.md §Documentation](AGENTS.md#documentation--the-ideas--kanban--design-split).

## Status

The [X035 rollout](KANBAN.md#next) starts with boot and recovery,
a power-off-safe interface and two independent links. The existing
node and eight-tile board files, PWM firmware, proofs and simulation
benches target the V003 comparison design. Keep those boards out of
fabrication. Their results do not qualify the X035.
