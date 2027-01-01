# Project notes for agents

## Making changes — PRs only, one worktree per PR

- **All changes land via pull request.** Never commit directly to
  `main`; open a PR, even for one-line fixes.
- **Each PR gets its own git worktree.** From the main checkout,
  run `scripts/new-worktree ../oparroy-wt-<name> <branch>` for every
  new PR, including the first in a fresh session. This fetches the latest
  `origin/main`, fast-forwards a clean primary `main` or `work` when
  possible, and branches from the fetched commit. If fetching fails,
  resolve the error and retry before creating the worktree. Work
  entirely inside that directory. Worktrees keep simultaneous agents
  from stomping on each other's checkout — never share a working tree
  between tasks. When the PR merges, remove the worktree
  (`git worktree remove ../oparroy-wt-<name>`) and delete the branch.
- **Open PRs ready for review, never as drafts.** Mergify skips
  drafts, so a draft PR sits until someone flips it manually —
  plain `gh pr create` skips that step.
- **Queue by author.** When a ready, conflict-free PR
  by `kristofferkoch` targets `main` and passes `redball`, Mergify
  queues it automatically. Other authors need a maintainer to comment
  `@mergifyio queue`. Mergify rebases and tests against the
  latest `main` (`.mergify.yml`) — no session needs to stay open
  waiting for CI. If a PR must not merge on green, say so in the
  PR body.
- **One commit per concept when feasible.** A PR is typically a single
  commit, but when it carries separable changes — a parser feature,
  a rule built on it, a doc note — split it into one commit per
  concept so review, cherry-pick, and revert stay cheap.
- **Every commit in a PR must pass CI.** Redball's `redball` gate folds
  over every commit's run on the branch (`pr_needs_all_commits`), not
  just the head: an intermediate commit that fails a gate (such as
  `hooks`) keeps `redball` red after the head goes green. Fold fixes
  into the commit that introduced the breakage (rebase/`fixup` and
  `--force-with-lease` the PR branch), and order commits so a link's
  target exists before the commit that links it. Check `hooks` on each
  commit with `scripts/check-sparse hooks`. See
  [the CI guide](docs/ci.md).
- **Agent-authored commits carry a provenance trailer.** End the
  commit message with a `Co-authored-by` line naming the harness with
  its version, the model name/version, and the model settings that
  shaped the work (thinking effort, etc.), e.g.:
  `Co-authored-by: Kimi Code CLI 2.2.0 (kimi-code/k3-256k, effort: high) <noreply@moonshot.ai>`
- **Rehearse CI input declarations locally.** Redball exports each
  scoped stage's declared files without Git metadata. After adding files
  or changing `source` in `redball.toml`, run `scripts/check-sparse <gate>`
  from the committed tree before pushing. See [the CI guide](docs/ci.md).
- **Evidence over assertion.** Tool and check output is derived from
  verified state, never echoed from inputs or assumed — a check that
  didn't run reports "not checked", never "passed". Every guard
  carries a negative-control test: neutralize the guard, prove the
  test fails, restore. (Adopted from Konnect's reliability contract —
  [konnect-lessons.md §5](docs/konnect-lessons.md#5-serving-tools-to-llm-agents).)

## PCB routing

Before each routing pass, compare placement and legally interchangeable
pin assignments. For the CI board, follow the
[pre-routing comparison](docs/ci-layout.md#before-each-routing-pass),
including scan order. Record the trade-offs in the PR. Revisit the
comparison after design changes and keep the DSL authoritative.

## Documentation — the IDEAS / KANBAN / DESIGN split

- **`IDEAS.md`** — stray, not-yet-planned thoughts. Append; never lose
  them. If the user mentions an idea in passing — interesting, but not
  the current task — add it to IDEAS.md before moving on.
- **`KANBAN.md`** — the single home for planned work and the execution
  view over it. Cards are vertical slices (or carry a `Shape:` tag when
  they aren't), carry their own descriptions plus `Blocked by:` /
  `Unblocks:`, and live in Next / Backlog. There is no In Progress and
  no Done column: the change that ships a card deletes it; git history
  is the archive. When ordering matters, KANBAN wins.
- **`DESIGN.md`** — settled design decisions, plus a §Open design
  questions section for decided-to-be-decided problems that aren't yet
  work cards.

When an idea graduates, **move** it (out of IDEAS.md into a KANBAN card,
or into DESIGN.md if it is a design decision) — don't leave a copy
behind.

**Card IDs (`T##`) never leave KANBAN.md.** Cards are deleted as they
ship, so a `T##` cited anywhere else — docs, README, commit messages,
PRs — becomes an orphan reference the moment the card lands. Name the
subsystem, decision, or doc section instead ("the node pin map",
"DESIGN.md §7"); provenance lives in git history and in KANBAN's own
card text while the card is alive.

## Voice and format

Tight, active, present tense. Concrete over abstract — name the part,
the pin, the exact failure mode. **No timestamps on decisions, changes,
or status** — never "settled 2026-09-26", "landed 2026-09-28", "raised
2026-09-29" in docs or comments; git blame and git log are the timeline.
Write a date only when the date is itself the fact — a price/stock
snapshot, a datasheet revision, an external event — and then write it
absolute, never a relative "recently" / "now" that rots. Cite doc
sections with markdown links to the heading anchor —
`[code-std.md#4-tests](code-std.md#4-tests)` in markdown, bare
`code-std.md#4-tests` in code comments — never a bare `§N`. Link
rather than duplicate; the linked doc stays the single source
of truth.

Keep substantial blocks of another language in separate source files or
templates with the native extension so editors and linters can read them.
For SPICE, keep the deck in `circuits/` and supply the calculated values
and generated parts from Python. Include templates in each consuming
stage's source pack.

## Datasheets — extraction is mandatory

- **`datasheets/<PART>/`** holds one part's canonical vendor PDFs
  (version in the filename); **`datasheets/<PART>/notes/`** holds the
  LLM-readable markdown sidecars: `facts.md` (index + overview), one
  file per peripheral/topic (`opa.md`, `timers.md`, …), and
  `quirks.md`. See `datasheets/README.md`.
- **Standing instruction:** whenever you extract a fact from a datasheet
  — a register, a pin function, an electrical limit — write it into the
  part's matching `notes/<topic>.md` immediately, cited by document and
  section (`(RM §17.2)`). Never leave a datasheet fact living only in
  the conversation.
- **Standing instruction:** cross-check the datasheet against the
  vendor SDK, even though we don't use the SDK directly. Verify as you
  document, not after: when writing up a peripheral (e.g. UART), read
  the SDK's driver for it and confirm our understanding matches — init
  sequences, register writes, bit orders, errata workarounds. Where the
  SDK does something the datasheet doesn't explain, that's an
  undocumented quirk: record it in `notes/quirks.md`.
- Silicon quirks, doc-vs-silicon mismatches, SDK-vs-doc mismatches, and
  tribal knowledge (issue trackers, bench findings) go in
  `notes/quirks.md`, one sourced bullet each.

## Project shape

Hardware + firmware + design-automation project. Design capture is a
home-rolled Python DSL (single source of truth) that emits KiCad
netlists, constraint checks, firmware headers, and simulation netlists —
KiCad is used for layout only. DSL core (IR, subcircuit composition with ports,
port arrays and bundles, and a flattening pass, instrumentation
transforms with provenance tags and the reset-state equivalence proof
over them,
validation pass, KiCad netlist emitter, ngspice simulation-netlist
emitter, KiCad library access, typed
jellybean parts and connector blocks, the parts DB with
assembler-stock status, footprint-assignment and
annotation/back-annotation stages, dot dump, firmware pin-header
generation with the GPIO-budget check) lives in `src/oparroy/dsl/`; circuit captures
live in `design/` (DESIGN.md §7 DSL shape). Firmware is freestanding
C++ (no standard library; RAII, typed volatile structs over memory-mapped I/O)
under an aviation-grade rule set, statically checked, KLEE-verified
from the start (DESIGN.md §8).
Tool provisioning: nix flake for everything non-Python (compilers,
provers, ngspice, KiCad, uv itself); uv owns Python alone — 3.14,
pinned to match nixpkgs' pcbnew build so the dev shell's `PYTHONPATH`
export makes `import pcbnew` work in the project venv (one interpreter
runs the test suite and KiCad scripting), ruff (strict), ty, pytest. Test philosophy: hands-off hardware-in-the-loop
from day one (see DESIGN.md §6, §8).

## Executable DSL laws

Agents may add laws to [the registry](tests/dsl_laws.py). Never delete
a law, weaken its assertions or replace its test with a skip. Keep the
law name stable when moving a test. Run `scripts/check-sparse laws`
to check the same cases as CI. Each law needs a passing pytest call.
