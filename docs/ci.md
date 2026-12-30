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
the consumer's source pack overlays them, so
`scripts/check-sparse verify-images` runs `rv32ec` first and works
directly; stage-name and group inputs are unsupported locally.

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
scripts/check-sparse hooks
scripts/check-sparse firmware
scripts/check-sparse reproducibility
scripts/check-sparse verify-images
scripts/check-sparse sim watchdog-chargepump-tb_glitch
scripts/check-sparse --commit HEAD~1 hooks
scripts/check-sparse --keep rv32ec
```

Run `scripts/check-sparse sim` for all Meson benches. Each family has
its own foreach pattern because Redball names instances by basename.
The status LED deck runs in [pytest](../tests/test_status_leds.py).
The hooks gate indexes a full source pack in a disposable Git repository
so pre-commit sees the same tracked files as on a laptop.

## Executors and cache

Use Linux executors with Nix flakes enabled. Warm the locked dev shell
on each architecture. Configure the oparroy Cachix substituter on the
host to avoid compiling KLEE locally. The full hooks gate also needs Git
and access to the pinned pre-commit hooks or a warm hook cache.

Host tests, KLEE, fuzzing, the two-directory reproducibility check and
clang-tidy configuration require `nix && x86_64`. Simulation configures
only the circuit targets. The RISC-V cross builds, Python checks and
simulations can run on either Nix architecture.

Keep at least two matching executors for every stage marked
`reproducible`. Redball compares results on different nodes and caches
matching outcomes. It can report success before background verification
finishes. A late disagreement can turn a run red. Check
`redball status RUN` and `redball repro rv32ec` when investigating a
mismatch. The independent [two-directory check](../scripts/check-reproducible)
runs synchronously on every build and also compares RP2040 supervisor
`.bin`, `.hex` and `.uf2` images built in two CMake directories at
different paths.

Stages without `outputs` (`lint`, `laws`, `sim-measurement-tile`) verify
pass/fail outcome only; stages with `outputs` (`rv32ec`, `verify-images`)
verify output bytes. `sim-measurement-tile` pilots `reproducible` for a
simulation family: redball checks pass/fail on a second node and caches
passes keyed by `source` identity, command and labels, without
byte-comparing sim outputs.

At startup, [the pytest gate](../scripts/ci) caps xdist's `-n auto` at
one worker per 6 GiB after reserving 2 GiB for the controller and other
processes. The [budget calculation](../scripts/pytest_workers.py) uses
the smaller of Linux `MemAvailable` and the remaining space under each
visible cgroup v2 `memory.max`. It logs the cap and falls back to one
worker if the budget is unknown or too small. Concurrent jobs can see
the same free memory. Give each job its own cgroup limit on shared hosts.

`pytest` writes `build/pytest-results.xml` and uploads it as the
`pytest-report` JUnit XML artifact on both pass and fail. It reports
`pytest_tests`, `pytest_failures`, `pytest_errors` and `pytest_skipped`
metrics derived from that XML to redball stage tiles, and firmware,
hooks and pytest logs use collapsible log groups.

Run `redball repro STAGE` to inspect a stage's trust ledger,
`redball breach RUN STAGE --out DIR` to fetch both sides of a mismatch
for local diffing (the CLI serves one blob per side on multi-blob
outputs), and `redball repro forgive STAGE` after investigating a
nondeterminism entry to drop ledger entries so the stage re-earns trust.
Declaring `source` implies the `"source"` input, so stages with `source`
list only other inputs such as artifact tokens.

## Firmware handoff

The `rv32ec` stage exports node, X035 smoke and X035 loopback ELF and
binary pairs as `riscv-images`. The `reproducible` `verify-images` stage
recreates each binary with objcopy, compares bytes and exports
`flash-bundle` with a checksum list. Redball compares `flash-bundle`
bytes across nodes and caches matching bundles keyed by `riscv-images`
digests and `source`. Both `rv32ec` and `verify-images` track
`redball.toml` in `source` because `outputs` edits do not change the
input digest on their own and must re-key the cache. Rehearse the consumer
directly with `scripts/check-sparse verify-images` (see
[Rehearse a gate](#rehearse-a-gate)).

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

## PHY guide

Set GitHub Pages to deploy from the `main` branch, folder `/docs`.
[The entry point](index.html) uses relative paths to the diagrams in
`phy/`. Pages publishes the entire docs directory as static files.
GitHub runs its own Pages deployment workflow for branch publishing.
