# Konnect — lessons for oparroy

[Konnect](https://github.com/mixelpixx/Konnect) began as an AI-assisted
KiCad 10 plugin: a single static Rust binary serving MCP tools for
schematic capture, layout, routing, checks and manufacturing export over
KiCad's official IPC API. The original evaluation reviewed the
v0.13.0-era tree at
[`9488e5f`](https://github.com/mixelpixx/Konnect/commit/9488e5f09717cb508cb25779dc16586d1f06f758);
the v0.13.0 tag itself points at `6bbe3e4` and remains the original
repository's last release. That tree is AGPL-3.0 + commercial, so its
lessons remain mechanisms to reimplement, never code to lift.

Development moved to
[Konnect-EDA](https://github.com/Orchis-ai-LLC/Konnect-EDA). The original
repository is archived at
[`676efce`](https://github.com/mixelpixx/Konnect/commit/676efce43c9779f9f9e59a9181cb0746c6452650);
everything after `9488e5f` there is README-only relocation text, so the
original source lessons below still have an exact evidence pin. The
latest successor release is
[v0.26.0-rc.1](https://github.com/Orchis-ai-LLC/Konnect-EDA/releases/tag/v0.26.0-rc.1),
published 2026-12-20 at public-repository commit
[`5a80c4d`](https://github.com/Orchis-ai-LLC/Konnect-EDA/commit/5a80c4d7e483f5c7ee1d379817520734ba973822).
That repository publishes documentation and binaries, not implementation
source: its tag commit identifies the public release snapshot, not an
auditable source tree.

The successor is commercial and closed source. Its
[license](https://github.com/Orchis-ai-LLC/Konnect-EDA/blob/5a80c4d7e483f5c7ee1d379817520734ba973822/LICENSE)
permits free personal or business use before 1.0, forbids redistribution,
restricts reverse engineering, and leaves the 1.0 license-key terms to that
release; personal, hobby, student and individual-developer keys are
promised free, business use paid. The original AGPL tree stays available.
Successor claims below come from its release notes and public docs, not a
source audit.

Sections 1–6 follow the original repo's crate layout; their file paths
refer to the `9488e5f` tree. The refresh findings first record what
changed after that evaluation.

## Refresh findings

### Release and platform split

Konnect-EDA's public release sequence is
[v0.14.1](https://github.com/Orchis-ai-LLC/Konnect-EDA/releases/tag/v0.14.1)
(2026-11-15),
[v0.15.0](https://github.com/Orchis-ai-LLC/Konnect-EDA/releases/tag/v0.15.0)
(2026-11-21),
[v0.25.0](https://github.com/Orchis-ai-LLC/Konnect-EDA/releases/tag/v0.25.0)
(2026-12-07) and v0.26.0-rc.1 (2026-12-20). The v0.25.0 release notes
describe the version jump as the start of the move toward 1.0.

- **v0.25.0 is the full KiCad 10 MCP release.** It documents 237
  registered tools plus seven meta-tools, still discovered through
  on-demand toolsets. Linux x86_64 binaries require glibc 2.35 or newer;
  Flatpak KiCad discovery honors `XDG_CONFIG_HOME`, and IPC endpoint
  discovery retries per call so KiCad can start after the MCP client.
  Linux passes automated tests but still lacks per-platform QA
  ([release notes](https://github.com/Orchis-ai-LLC/Konnect-EDA/releases/tag/v0.25.0),
  [`README.md`](https://github.com/Orchis-ai-LLC/Konnect-EDA/blob/d889909a85a6adb77c93dc68055fef92cb6d0799/README.md),
  [`docs/TROUBLESHOOTING.md`](https://github.com/Orchis-ai-LLC/Konnect-EDA/blob/d889909a85a6adb77c93dc68055fef92cb6d0799/docs/TROUBLESHOOTING.md)).
- **v0.26.0-rc.1 is a different guided product surface.** It requires
  KiCad 11, was tested against nightly `10.99.0-7387`, refuses older
  KiCad, and was tested only on Windows 11. Linux and macOS binaries are
  published but untested. With no KiCad window holding the project, it
  starts `kicad-cli api-server` itself and saves after every call. This is
  real headless KiCad, distinct from the original's guarded edits to a
  closed board file ([v0.26.0-rc.1 release
  notes](https://github.com/Orchis-ai-LLC/Konnect-EDA/releases/tag/v0.26.0-rc.1)).
- **The guided branch narrows the model-facing API.** Six phases cover
  part grounding, schematic capture and verification, board setup,
  routing and manufacturing. Each has an exit gate recomputed from saved
  files; an unavailable check needs a recorded override reason, and the
  manufacturing audit lists every override. The broad toolsets become an
  internal engine called through `call_op`. The release notes say 21
  guided tools, while the same tag's generated
  [`tool-directory.md`](https://github.com/Orchis-ai-LLC/Konnect-EDA/blob/5a80c4d7e483f5c7ee1d379817520734ba973822/tool-directory.md)
  says 20 and lists 240 registered + seven meta-tools in the underlying
  engine. Its README also still describes the full KiCad 10 product. Do
  not assume an engine operation is callable through the RC's guided MCP
  surface.
- **KiCad 11 support is demonstrated but incomplete.** The RC reports
  live and headless schematic/board acceptance, including a child sheet
  on screen and refusal when an update would drop a component class.
  Library tables still come from files because that nightly has no API
  handler; stackup thickness and dielectric writes require a closed
  board; project-file and stackup writes refuse while a KiCad window
  holds the project. KiCad must be started once before headless use to
  create global library tables. These are upstream's test claims, not
  independent oparroy measurements.

### Live-board operations and reliability

The v0.14.1 → v0.26.0-rc.1 notes and generated tool directory add useful
operations, but their strongest lesson is how many wrong-success paths
had to be closed:

- **Board identity and evidence stay explicit.** Exact editor/document
  selection, `board_source` and `source_evidence` distinguish live IPC
  from saved-file answers. Placement, pad and route mutations read back
  the requested board. `run_drc` still defaults to the saved file;
  `sync_live_board: true` first saves the matching open board. Unchecked
  counts are `null`, never zero. This extends the original
  evidence-derived-response rule
  ([`tool-directory.md`](https://github.com/Orchis-ai-LLC/Konnect-EDA/blob/5a80c4d7e483f5c7ee1d379817520734ba973822/tool-directory.md),
  [`docs/TROUBLESHOOTING.md`](https://github.com/Orchis-ai-LLC/Konnect-EDA/blob/5a80c4d7e483f5c7ee1d379817520734ba973822/docs/TROUBLESHOOTING.md)).
- **Locks became mutation boundaries.** v0.14.1 admitted that live tools
  could move, rotate or delete locked footprints and tracks. v0.25.0
  says live and closed-board tools refuse locked footprints, tracks and
  vias; the v0.26 engine also honors locked groups where KiCad 10.0.7+
  exposes them. This is a required guard for any interactive cleanup
  experiment, not a convenience feature.
- **Small, read-back operations grew.** `set_component_placements`
  applies a placement batch in one live undo step or one revision-aware
  closed-board write. `delete_via` and `modify_via` target UUIDs and read
  back results. `tidy_reference_designators` has a dry-run mode, uses
  KiCad's measured bounding boxes and project silk clearance, leaves
  locked or unplaceable text alone, and returns per-item outcomes. It is
  listed in the v0.26 engine, which the guided branch does not expose
  directly.
- **Whole-design checks moved toward KiCad as oracle.** v0.25.0 runs
  KiCad ERC in `run_design_review` and bases connectivity/netlist audits
  on KiCad's own netlist. A design-requirements record adds hash-checked
  updates, stale-evidence detection, rail budgets and component voltage
  checks. The RC adds datasheet-grounded checks and deterministic phase
  gates, but its own known-limit list includes resistor power, switching
  regulator losses, firmware-set driver current and several protection
  checks. These are candidate check contracts, not proof that AI capture
  should displace oparroy's DSL.
- **Failure handling continues to fail closed.** v0.15.0 preserves
  footprint metadata or refuses unsupported live updates, makes trace
  edits all-or-nothing, and blocks exports from overwriting their input.
  v0.25.0 adds revision conflict refusals, rollback for failed project
  renames and all-or-nothing JLCPCB packages. The troubleshooting
  contract still requires inspection rather than retry after
  `ipc_outcome_unknown`, with `retry_safe: false`.
- **The v0.26 engine adds an arbitrary-shell escape hatch.** `pcb_shell`
  is stdio-only and has a caller-set 1–600 s timeout, but detached jobs
  can outlive the call. Any local evaluation needs tool allowlisting and
  operating-system sandboxing around the MCP client, even on a copied
  project.

### Autorouting and headless behavior

The original hash-bound DSN/SES design survives, with a wider profile
and stronger return-leg checks:

- v0.15.0 made SES-import DRC use the project's rules instead of KiCad
  defaults, but could still commit a board with DRC errors. v0.25.0 adds
  rollback when an error-severity violation names an imported track, arc
  or via; unrelated findings remain reported rather than gated. Final
  `run_drc` on the saved board is still required for schematic parity
  ([v0.15.0](https://github.com/Orchis-ai-LLC/Konnect-EDA/releases/tag/v0.15.0),
  [v0.25.0](https://github.com/Orchis-ai-LLC/Konnect-EDA/releases/tag/v0.25.0)
  release notes).
- DSN export supports two copper layers or four with typed power-plane
  layers and their zones. It still refuses rule areas, signal-layer
  zones, cutouts, unlocked routing and routed copper arcs. SES planning
  checks netclass widths and copper-to-edge clearance before mutation.
  The RC additionally names refusals for existing arcs, back-side
  footprints, more than four copper layers and oval non-plated slots.
  This remains a constrained routing profile, not a general KiCad
  round-trip.
- Freerouting 2.5.0 requires Java 25. Its native headless MCP server is
  still an owned loopback-only child; routing completion is reported
  separately from process completion. Konnect disables Freerouting
  analytics, but the public tool directory says Freerouting's GitHub
  latest-release request cannot be disabled. "Local routing" therefore
  still has an outbound version check
  ([`tool-directory.md`](https://github.com/Orchis-ai-LLC/Konnect-EDA/blob/5a80c4d7e483f5c7ee1d379817520734ba973822/tool-directory.md)).
- The optional authenticated KiCad-native Specctra bridge remains KiCad
  10-only because KiCad 11 removes SWIG. The Rust exporter is the KiCad
  11 path. Separately, the RC's `kicad-cli api-server` makes KiCad itself
  headless; neither statement changes the strict SES manifest and
  readback requirements.

### Fit for oparroy's copied-candidate workflow

**v0.25.0 is the coherent evaluation candidate for interactive local
inspection and explicit geometry cleanup on Linux with KiCad 10.** It has
the broad MCP surface, lock guards, exact-source reporting and Linux
artifacts. The v0.26 RC instead targets a guided KiCad 11-nightly design
flow, has only Windows 11 test mileage, and does not expose its engine
operations individually. It is a separate experiment, not a drop-in
upgrade for the cleanup workflow.

Run any experiment on a copied candidate with no write access to the
canonical project. Prefer read-only inspection and dry-run plans, then
bounded moves with readback and KiCad DRC. Review the resulting geometry
diff and re-express each accepted transformation in oparroy's
deterministic layout scripts; regenerate and run the normal checks
instead of promoting the edited `.kicad_pcb` to source of truth. The
RC's phase-gate pattern is also transferable: recompute exit conditions
from artifacts, record why an unavailable check was waived, and carry
that waiver into the final audit.

## 1. KiCad IPC API instead of SWIG/pcbnew

At the original source pin, Konnect's whole board backend is KiCad 10's
IPC API — protobuf over NNG — with zero pcbnew/SWIG
(`crates/konnect-ipc/`). The mechanisms worth stealing are the failure
disciplines, not the transport:

- **Vendored protos, probe-don't-sniff capabilities.** The ~15 `.proto`
  files are copied verbatim from KiCad's source. There is no version
  handshake in the protocol, so capability is established by *runtime
  probing*: a command KiCad doesn't implement answers
  `AS_UNHANDLED`/`AS_UNIMPLEMENTED`, which is captured as typed,
  authoritative evidence — "never inferred from a version string"
  (`client.rs`, `pcb_components.rs`). `GetVersion` is decoration on the
  error, never the gate.
- **Typed failure classification drives recovery.** Every IPC failure
  lands in `Unreachable` (never reached KiCad — file fallback may be
  safe), `Rejected` (KiCad answered — fail closed), or `Uncertain`
  (delivered, no authoritative reply — *never retry, never
  file-fallback*). NNG req/rep retransmission is not exactly-once, so a
  timed-out request may still have executed; Konnect treats
  unknown-outcome as a first-class state instead of blind-retrying.
- **Fresh socket per request, bounded timeouts.** No persistent
  connection — a wedged KiCad can't hang the client past 30 s. And
  socket *discovery never connects*: a raw connect that doesn't
  complete NNG's handshake wedges KiCad's REP server for all clients
  until restart (their issue #498, pinned by a regression test).
- **Envelope success is not success.** `CreateItems`/`FlipItems` can
  return `IRS_OK` with zero items affected; only per-item status +
  returned KIID match + a fresh post-commit readback count as evidence.
- **Undo grouping is the transaction unit.** `BeginCommit` → ops →
  `EndCommit`; large syncs chunk creates (≤32 footprints) inside one
  commit so one Ctrl+Z reverts the whole batch. Rollback on
  unknown-outcome is itself unsafe (it can race an unfinished mutation),
  so recovery re-snapshots and requires byte-identical state before
  dropping — and still reports an error.
- **File fallback is gated, not assumed.** Editing the `.kicad_pcb`
  underneath KiCad is allowed only when transport was *unreachable*,
  no sibling `~<file>.lck` lock exists (never parsed — staleness is
  unprovable), and the server never saw the board live; any answer from
  KiCad at all fails closed, because its next save silently discards
  the file edit. Closed-board edits are revision-checked
  compare-and-swap with a geometry whitelist and named refusals.

**Lesson:** the IPC API is our escape hatch from the
Python-3.14-pinned-to-nixpkgs-pcbnew dance — the wire protocol is small
and has Python bindings (`pynng` + protobuf), so an oparroy IPC client
wouldn't carry the SWIG version lock at all. But note the asymmetry:
most of oparroy's KiCad coupling is *file*-level (netlist emission,
back-annotation, layout checks on saved boards), where Konnect's
guarded-file-edit machinery matters more than IPC. For the parked
layout-replication generator: closed-board file replication with
compare-and-swap + lock veto is the safer path, and oparroy is better
positioned for it than Konnect — the DSL knows tile congruence
statically. One IPC gotcha to design around either way: footprint
children serialize in *absolute* board coordinates despite the proto
comment claiming relative — an anchor-only move silently strands copper
(`transform.rs`).

## 2. Defensive round-trips against external tools

The Specctra/Freerouting autorouting path
(`crates/konnect-core/src/specctra.rs`, `specctra_ses.rs`,
`freerouting_mcp.rs`) is the most transferable engineering in the
original repo — a template for handing a design
to an external tool and taking the result back safely:

- **Hash-bound manifest.** DSN export works only from an IPC snapshot,
  re-snapshots after capture and bails if the board moved, and writes a
  JSON manifest with the SHA-256 of the exact source bytes plus full
  bidirectional name maps (layers, components, pads, nets, padstacks).
  SES import re-verifies the *live* board's hash against the manifest
  before planning anything — the revision binding on the return leg.
- **Fail-closed profile, rejection before mutation.** Anything the
  importer can't represent exactly (unlocked tracks, arcs, zones,
  unknown SES tags, placement drift beyond 1e-9) is a refusal, not an
  approximation. The generated DSN is even re-parsed with an
  independent parser as a self-check.
- **One transaction, provable rollback.** The import applies in a
  single named commit; on any post-commit failure a compensating commit
  deletes exactly the created KIIDs and proves the board re-serializes
  byte-identical to the pre-import snapshot. Source files are never
  overwritten — outputs are create-new-only atomic writes, and exactly
  the files a failed call created are cleaned up.
- **Owned child processes.** Freerouting runs as a spawned Java child,
  HTTP pinned to loopback (a test asserts no `0.0.0.0`), timeouts at
  three levels, kill-on-drop, and tests that prove reaping on timeout
  and cancellation. External-tool schemas are validated against a
  contract before use, not trusted.

**Lesson:** this maps directly onto oparroy's DSL↔KiCad flows —
hash-bind any export to the exact source snapshot, validate the return
completely *before* mutating, mutate in one transaction, prove the
post-state, roll back byte-exactly. Also the *locked-routing trick*:
pre-routed geometry marked locked survives the round-trip and is
inventoried on return — exactly the mechanism for "route one CI-board
tile, stamp it out as locked, autoroute the rest" if we ever want a
router in the loop.

## 3. KiCad file editing discipline

Konnect edits `.kicad_sch` without KiCad via its own S-expression
engine (`crates/konnect-sexp/`, `crates/konnect-schematic-editor/`).
The design decisions are hard-won (each cites a corruption incident):

- **Targeted text edits, never re-serialization.** The parsed tree is
  read-only; writes are byte-range `SexpEdit`s applied in reverse
  offset order, with string/escape-aware balanced-block finders that
  are indentation-agnostic. A parse→dump round-trip caused "single-line
  collapse" corruption in their Python predecessor.
- **Deny-list preservation.** Within a typed element, every
  *unmodelled* child is kept verbatim and re-emitted; an earlier
  allow-list silently dropped `(lib_name …)` and "rewired the netlist
  without any error" (#143).
- **Atomic write recipe.** Sibling scratch file (never a shared temp
  dir — rename must stay on one filesystem) with a unique
  name-per-(file, pid, counter), `create_new`, destination's
  permission bits copied, fsync the file *and* the parent directory,
  then rename. Plus compare-and-swap: re-read under an advisory lock,
  require byte-equality with what the edit was computed from, verify
  after rename.
- **Conformance-oracle testing.** Their round-trip tests run against
  *every schematic KiCad ships* (demo corpus, skipped silently when
  absent), comparing per-UUID blocks; plus property tests (never panic
  on garbage, "every item parsed or counted"). Fixture rule: "a
  hand-authored fixture shares the assumption the code got wrong."

**Lesson:** direct upgrades for `src/oparroy/dsl/kicad_pcb.py` and
`pcb_merge.py`: text-surgery edits to preserve user formatting in
back-annotation merges, deny-list child preservation, the
compare-and-swap conflict model, and the KiCad-demo-corpus conformance
suite (hypothesis for the parser properties). The UUID-targeted command
model — each change carries its exact source block as precondition and
yields an exact inverse — is the blueprint if pcb_merge ever wants
per-footprint conflict granularity.

## 4. JLCPCB catalog without the API

Konnect's parts search sidesteps the JLCPCB/LCSC API entirely
(`crates/konnect-core/src/tools/integration.rs`):

- **Source is a third-party feed**: the kicad-jlcpcb-tools project's
  SQLite FTS5 snapshot, served from GitHub Pages — free, no auth, no
  rate limits, one bulk download. The `parts` table carries
  `LCSC Part`, `MFR.Part`, `Library Type` (Basic / Preferred /
  Extended verbatim), `Stock`, `Price` (a `qty:price` string; absent
  means *unknown*, never zero).
- **Local re-import, atomic install**: validated schema, re-indexed
  SQLite, `PRAGMA quick_check`, atomic rename with backup rollback.
  No auto-update — refresh is user-initiated; search results are
  cached with a 5-minute TTL so a fresh download shows through.
- **Staleness as policy**: their agent skill doc instructs treating the
  catalog as "discovery evidence, not a live stock or price guarantee,"
  recording the catalog date; their pick-and-place correction exporter
  always returns `PREVIEW_REQUIRED` — the human verifies in JLCPCB's
  placement view. Tests pin verbatim feed rows as a TSV fixture with a
  README recording download date and part count.
- **Basic-first ranking solved**: tier order Basic > Preferred >
  Extended, then known-price before unknown, price ascending, stock
  descending — a ready-made ranking for "suggest a Basic substitute."
  They deliberately do *not* bundle the GPL JLCKicadTools correction DB
  — license hygiene even for data.

**Lesson:** this settles the parked parts-DB stock-refresh idea's open
questions. (a) *Rate limits/auth*: skip the API; mirror the feed.
(b) *Edit in place vs overlay*: overlay — keep `design/parts_db.py`
hand-authored, build a local SQLite/JSON cache keyed by LCSC code that
`check_stock` reads, and have the refresh script emit *proposed edits*
(a diff) for PR review rather than rewriting data-as-code. (c) Record
the feed snapshot date per refresh — the existing as-of-date discipline
in `Stock`, now machine-sourced.

## 5. Serving tools to LLM agents

Konnect's context economy and reliability machinery
(`crates/konnect-core/src/router/`, `observability.rs`, `mcp/error.rs`,
`docs/RELIABILITY_CONTRACT.md`):

- **Starter kit + on-demand toolsets**: 2 tools pre-loaded (~2K tokens)
  instead of ~230 (~23K); `load_toolset` pulls in a domain on demand,
  and an unloaded-tool error names its owning toolset so recovery is
  one hop. Call logs (ring buffer + JSONL) record args/result byte
  counts — poor-man's token accounting — and the model self-diagnoses
  via `get_recent_calls`/`server_stats`.
- **Structured error taxonomy**: ~20 stable `kind` tags
  (`invalid_argument{field}`, `stale_target`,
  `mutation_outcome_uncertain`, `conflict{paths}`), each carrying the
  fields recovery needs, with a drift-pinning test so log vocabulary
  and served vocabulary can't diverge.
- **Reliability contract with a ratchet**: outcome envelope
  (`complete/partial/failed/uncertain` + counts that must sum + typed
  retry hint), evidence rules ("a response field must be derived from
  the result, never echoed from the request"; "not checked ≠ none
  found"), a **negative-control rule** (neuter each new guard, watch
  its test fail), and a machine-checked legacy-debt inventory with a CI
  ceiling that only ratchets down.
- **Guidance drift detection**: bundled agent skills are embedded in
  the binary, byte-compared on `status`, and drift is *reported*, never
  auto-overwritten.

**Lesson:** oparroy's agent-facing surface is CLIs + docs today; if it
ever grows an MCP/skill server, the starter-kit/on-demand split and the
kind-tagged error taxonomy are the mechanisms to copy. Two rules are
worth adopting into our engineering culture *now*, verbatim: response
fields derived from evidence, never echoed; and a negative-control test
for every guard.

## 6. Testing and releasing against real KiCad

- **Layered CI**: fast per-PR gates on mocks (a lifecycle-owned
  `inproc://` NNG double), plus an opt-in lane (`run:e2e-kicad` PR
  label, weekly cron) that installs a pinned KiCad 10.0.5 and runs the
  full loop — create→wire→ERC→Gerber→DRC — against real KiCad, plus
  demo-corpus conformance. Release runs the same gate pre-tag with a
  synthetic version before any tag build publishes.
- **Doc-drift guards**: doc claims (tool counts) are derived from the
  registry and CI-checked, with a `fix` task that regenerates — so the
  guard doesn't itself create merge conflicts.

**Lesson:** oparroy already has the golden-file discipline; the
transferable piece is the *opt-in pinned-KiCad lane* — feed emitted
netlists/boards back through real `kicad-cli`/KiCad in a weekly or
labeled CI job, keeping the per-PR gate cheap, and bump the pinned
KiCad version deliberately alongside the supported-version claim. The
derived-doc-count guard fits our single-source-of-truth culture.

## Transferable to oparroy — decision map

| Konnect mechanism                                                             | oparroy design area                                                                               |
| ----------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------- |
| KiCad IPC API (protobuf/NNG), vendored protos, no Python                      | **Tooling**: escape the pcbnew/SWIG Python pin; IPC client in any language for live-board tooling |
| Probe-don't-sniff capabilities (`AS_UNHANDLED` as evidence)                   | **Tooling**: any version-dependent KiCad integration; never gate on version strings               |
| Typed failure classification; uncertain-outcome = never blind-retry           | **DSL I/O**: back-annotation and any board-editing path in `kicad_pcb.py`/`pcb_merge.py`          |
| Guarded file fallback (lock-file veto, revision-checked CAS)                  | **DSL I/O**: policy for editing files KiCad might hold open                                       |
| Hash-bound manifest + rejection-before-mutation + byte-exact rollback         | **DSL I/O**: DSL↔KiCad round-trips; any external-tool handoff                                     |
| Locked-routing inventory survives autorouter round-trip                       | **CI board**: route-one-tile-stamp-rest, if a router ever enters the loop                         |
| Targeted text edits + deny-list preservation + atomic-write recipe            | **DSL I/O**: `pcb_merge.py` formatting fidelity and corruption safety                             |
| KiCad demo corpus as conformance oracle; "no hand-authored fixtures"          | **Tests**: round-trip oparroy's parser/emitter against shipped KiCad files                        |
| kicad-jlcpcb-tools feed (no auth, bulk) + overlay cache + proposed-edit diffs | **Parts DB**: settles the stock-refresh tooling's open questions                                  |
| Basic > Preferred > Extended ranking; snapshot-date provenance                | **Parts DB**: `check_stock` staleness + Basic-substitute suggestion                               |
| Starter-kit/on-demand toolsets; kind-tagged errors; observability             | **Agent surface**: only if oparroy grows an MCP/skill server                                      |
| Evidence-derived response fields; negative-control tests; debt ratchet        | **Engineering culture**: adopt as rules now (AGENTS.md/pre-commit)                                |
| Opt-in pinned-KiCad e2e lane; pre-tag release rehearsal                       | **CI**: weekly/labeled real-KiCad job for netlist emitter + DRC                                   |
| Lock/group refusal + bounded explicit moves + per-item readback               | **Interactive cleanup**: required guards for any LLM-driven geometry experiment                   |
| Saved-artifact phase gates; explicit waivers carried into manufacturing audit | **Engineering checks**: recompute gate evidence and report every unchecked override               |
| `kicad-cli api-server` headless KiCad 11                                      | **Tooling**: evaluate separately from file fallback when oparroy moves to KiCad 11                |

**Not transferable:** schematic capture and AI-driven design (the DSL
is the source of truth — Konnect's capture path targets hand/LLM-drawn
KiCad schematics), PCM plugin packaging (oparroy isn't a KiCad plugin),
and anything code-shaped. The original AGPL-3.0 tree permits study but
not reuse under oparroy's license; the successor is closed source.

## Evidence limits

- **KiCad 11 has upstream acceptance evidence, not independent mileage.**
  v0.26.0-rc.1 records the tested nightly and live/headless scenarios,
  resolving the original question of whether a KiCad 11 path exists. Its
  closed implementation, Windows-only RC testing and remaining API
  workarounds leave Linux behavior and broader interoperability
  unverified here. No Konnect binary or KiCad session was run for this
  refresh.
- **Linux support is version-specific.** v0.25.0 documents automated
  tests, glibc 2.35 binaries and Flatpak discovery, but no per-platform
  QA; v0.26.0-rc.1 explicitly calls its Linux and macOS builds untested.
  The original "Windows is their tested platform" limitation therefore
  remains an evaluation constraint, though Linux packaging and CI
  support have improved.
- **The guided RC's public docs disagree.** Its release notes say 21
  guided tools; the tagged generated directory says 20 and still
  describes KiCad 10 engine operations. The directory links
  `docs/TOOL_SYSTEM.md`, but that file is absent from the public tag.
  Exact guided schemas and the implementation build commit are not
  publicly auditable.
- **The parts-feed question is unchanged.** The successor still converts
  the third-party kicad-jlcpcb-tools feed into its own SQLite format.
  Its update cadence and long-term stability remain unverified.
