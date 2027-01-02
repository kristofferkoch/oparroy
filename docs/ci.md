# Redball CI

[Redball](../redball.toml) posts the `redball` commit status.
[The merge queue](../.mergify.yml) requires it on the original PR and
on the rebased result. Configure GitHub branch protection to require
`redball` and allow Mergify to test temporary PRs. Watch those PRs in
Redball too. A missing status blocks the queue.

## Rehearse a gate

Run `redball lint --check --print-diff redball.toml` to check the pipeline.
[check-sparse](../scripts/check-sparse) reads the working-tree
`redball.toml` with Python 3.11 or newer and exports files from a commit
(`--commit REV`, default `HEAD`) to a fresh directory without Git
metadata. `--commit` accepts any commit, but uncommitted working-tree
files never enter the source pack. `source` globs follow Redball's
globset semantics: `*` and `?` cross `/`, `**` handles recursive segments
(including zero directories in `a/**/b` and leading `**/`), `{a,b}`
alternation and `[...]` classes work, and `!` is literal. `foreach`
expands over all commit files (not just `source` matches) with
segment-local `*` only, substitutes every `{}` in the raw command and
runs it via `bash -c`. A `--` command override substitutes `{}` per
argument. Stage `inputs` tokens other than `"source"` rehearse their
`outputs` token producer first and unpack matching output files before
the consumer's source pack overlays them. Local rehearsal does not
support stage-name or group inputs.

A `source` list matching zero files produces an empty pack as on the
server, but a rehearsal where zero instances run (or a `sim` bench filter
matches nothing) exits non-zero. `--keep` keeps and prints producer and
consumer directories for inspection. Local rehearsal runs unsandboxed
on the host. Put global options before the gate name, for example
`scripts/check-sparse --commit HEAD~1 hooks`.

```sh
scripts/check-sparse --list laws
scripts/check-sparse laws
scripts/check-sparse pytest
scripts/check-sparse pytest-route-program
scripts/check-sparse hooks
scripts/check-sparse firmware
scripts/check-sparse supervisor
scripts/check-sparse sim watchdog-chargepump-tb_glitch
scripts/check-sparse --commit HEAD~1 hooks
scripts/check-sparse --keep rv32ec
```

Run `scripts/check-sparse sim` for all Meson benches. Each family has
its own foreach pattern because Redball names instances by basename.
With `jobs = "auto"`, Redball runs independent benches from the same
family together on one executor when CPU load and available memory
allow. Each bench gets its own `build/host` and writable `.venv` for
[DSL netlist generation](../scripts/spice-emit). The local rehearsal
runs benches serially.

The status LED deck runs in [pytest](../tests/test_status_leds.py).
The hooks gate indexes a full source pack in a disposable Git repository
so pre-commit sees the same tracked files as on a laptop.

## Executors and cache

Use Linux executors with Nix flakes enabled. Warm the locked dev shell
on each architecture. Configure the oparroy Cachix substituter on the
host to reuse KLEE on x86-64 and KiCad on aarch64. The full hooks gate
also needs Git and access to the pinned pre-commit hooks or a warm hook
cache.

The uncached `firmware` stage runs host tests, KLEE proofs and randomized
fuzzing on `nix && x86_64`. Only one executor matches, so Redball cannot
compare host objects or bitcode across nodes. The hooks gate also needs
x86-64 for clang-tidy. Both cross builds, Python checks and simulations
can run on either Nix architecture.

Keep at least two matching executors for every stage marked
`reproducible`. Redball compares results on different nodes and caches
matching outcomes. It can report success before background verification
finishes. A late disagreement can turn a run red. Check
`redball status RUN` and `redball repro rv32ec` when investigating a
mismatch. Both firmware producers track `redball.toml` in `source` so
changes to output declarations invalidate cached results.

- `supervisor` requires nonempty BIN, HEX and UF2 images for both
  `supervisor` and `supervisor-tps22919` and publishes all six as
  `supervisor-images`. Pico SDK debug files and maps embed build paths.
- `rv32ec` publishes RISC-V objects and archives as `cross-objects` and
  the images in [Firmware handoff](#firmware-handoff).
- `lint`, `laws` and `sim-measurement-tile` declare no outputs. Redball
  compares pass/fail only for these stages.

## Pytest

Run `uv run pytest` for the full suite in the Nix shell. The `pytest`
gate runs `uv run pytest -m 'not heavy'`, including doctests and unmarked
tests. It publishes `build/pytest-results.xml` as the `pytest-report`
JUnit artifact on pass and fail.

Run `uv run pytest -m heavy` for all expensive cases. Redball runs the
[same command](../scripts/ci-pytest) in independent source packs. Each
pack contains only its own test modules. Redball compares pass/fail
across Nix executors. The XML stays local because timing, host names
and worker order vary between runs.

- `pytest-bench` runs the SPICE decks and scan walks.
- `pytest-sim` exercises power, signal and fault models.
- `pytest-capture` checks design capture, placement and KiCad integration.
- `pytest-layout` checks the committed CI board, routing and copper.
- `pytest-route-copper` checks X035 scan, flash, discrete and Kelvin routes.
- `pytest-route-program` checks the four programmer and reset populations.
- `pytest-route-integrated` checks the integrated board and cut paths.
- `pytest-route-efuse` checks both protected inlet routes and their firmware headers.

[efuse-boards](../scripts/efuse-boards) builds the standard and delayed
projects in fresh KiCad processes. Each CLI seeds KiCad’s UUID generator
before routing so Redball can compare the original bytes across x86-64
and aarch64. On aarch64, the [flake](../flake.nix) builds KiCad with
`-ffp-contract=off`. Fused multiply-add can change how Clipper2 rounds
intersections and make it treat collinear segments as a concave join.
Both change the saved copper fill. The CLI and pcbnew share the same build.

After a KiCad update, run `nix build .#kicad.base` on aarch64. Compare
both projects with the x86-64 output from the same commit before running
`cachix push oparroy ./result` on a cache writer with that store path.

Keep the legacy board’s `.kicad_pro` beside its `.kicad_pcb` in the source pack.
Loading that project consumes an extra UUID during placement. The
`efuse-projects` artifact carries both boards, project settings, reference
maps, generated headers and local footprint libraries. It excludes editor
state. Use `scripts/check-sparse --keep efuse-boards` to inspect the files.

`scripts/check-sparse pytest-route-efuse` builds the artifact and runs
the [checks](../tests/test_x035_efuse_route.py) in a separate source tree.
The verifier copies each project from `OPARROY_EFUSE_BOARDS` to a temporary
directory for DRC. Missing inputs fail verification. Leave the variable
unset for local pytest to build each board from source.

Mark expensive cases with `@pytest.mark.heavy` or use
`pytestmark = pytest.mark.heavy` for a whole module. Include the module
in exactly one [stage source list](../redball.toml) with its imports,
fixtures and subprocess inputs. [The partition test](../tests/test_check_sparse.py)
checks module ownership. Rehearse the stage with
`scripts/check-sparse STAGE` after committing. Use
`uv run pytest -m 'not heavy' --durations=20` to find slow cases.

Each gate caps xdist's `-n auto` at
one worker per 6 GiB after reserving 2 GiB for the controller and other
processes. The [budget calculation](../scripts/pytest_workers.py) uses
the smaller of Linux `MemAvailable` and the remaining space under each
visible cgroup v2 `memory.max`. It logs the cap and falls back to one
worker if the budget is unknown or too small. Concurrent jobs can see
the same free memory. Give each job its own cgroup limit on shared hosts.

Each gate derives `pytest_tests`, `pytest_failures`, `pytest_errors` and
`pytest_skipped` from its own XML for the Redball stage tile. Firmware,
hooks and pytest logs use collapsible log groups.

## Inspect cached results

Run `redball repro STAGE` to inspect a stage's trust ledger,
`redball breach RUN STAGE --out DIR` to fetch both sides of a mismatch
for local diffing (the CLI serves one blob per side on multi-blob
outputs), and `redball repro forgive STAGE` after investigating a
nondeterminism entry to drop ledger entries so the stage re-earns trust.
Declaring `source` implies the `"source"` input, so stages with `source`
list only other inputs such as artifact tokens.

## Firmware handoff

The `rv32ec` stage builds node, X035 smoke and X035 loopback ELF and
binary pairs. It rejects empty binaries, recreates each binary from
its ELF with objcopy and compares the bytes before writing the checksum
list. Redball compares both the original pairs (`riscv-images`) and
the checked binaries with their checksum list (`flash-bundle`) across
nodes. Run `scripts/check-sparse --keep rv32ec` to inspect both outputs.

Use `scripts/with-firmware RUN TARGET HARNESS [ARG ...]` for a passing
oparroy main run. Choose `node`, `x035-smoke` or `x035-loopback`.
The [wrapper](../scripts/with-firmware) verifies the unpacked bundle,
appends the selected image path to the harness arguments and propagates
the exit code. The harness owns device selection, flashing and measurement.
The merge gate makes no claim about physical hardware.

Store GC evicts cold `flash-bundle` blobs by LRU once caps are hit, which
breaks later `scripts/with-firmware RUN ...` downloads. Pin a bundle's
blob digest to exempt it (operator-gated on the cluster), and unpin it
once the bench work is done:

```sh
run=RUN_ID
digest=$(redball artifacts "$run" --raw | python3 -c 'import json, sys
entries = [a for a in json.load(sys.stdin) if a.get("token") == "flash-bundle"]
if len(entries) != 1:
    sys.exit(f"expected 1 flash-bundle artifact, got {len(entries)}")
print(entries[0]["digest"])')
redball artifact pin "$digest"
# Later, when the bundle is no longer pinned for bench use:
redball artifact unpin "$digest"
```

## Circuit reports

Before merge, find the run for the PR head commit and download its
`circuit-reports` artifact to a fresh directory. Open
`preview/build/review/index.html` locally. The node report includes
the watchdog schematic. The CI board report includes the supervisor
taps and both ring directions.

```sh
redball runs --repo kristofferkoch/oparroy --branch BRANCH
redball artifacts RUN --files circuit-reports --unpack preview
```

After merge, [GitHub Pages](https://kristofferkoch.github.io/oparroy/review/)
serves the [committed reports](review/index.html) with the PHY guide.
To refresh them, run `scripts/review-reports --update` in the dev shell,
review the diff and commit `docs/review/` with the DSL change.

The `review-reports` stage runs the [generator](../scripts/review-reports)
without access to the committed copies. It publishes the index, both
standalone HTML reports and the SVG. The separate `review-pages` stage
compares the unpacked artifact with the whole published directory.
Changed, missing and extra files fail that check. The artifact remains
available for inspecting a stale report. Run
`scripts/check-sparse --keep review-pages` to rehearse both stages.

## PHY guide

Set GitHub Pages to deploy from the `main` branch, folder `/docs`.
[The entry point](index.html) uses relative paths to the diagrams in
`phy/`. Pages publishes the entire docs directory as static files.
GitHub runs its own Pages deployment workflow for branch publishing.
