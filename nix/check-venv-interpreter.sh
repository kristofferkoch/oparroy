#!/usr/bin/env bash
set -euo pipefail

if [[ $# -ne 1 ]]; then
    echo "usage: $0 EXPECTED_PYTHON" >&2
    exit 2
fi

# No venv yet: uv will create one from this shell's PATH.
if [[ ! -e .venv/pyvenv.cfg ]]; then
    exit 0
fi

expected=$(readlink -f -- "$1")
actual=$(readlink -f -- .venv/bin/python || true)

if [[ "$actual" == "$expected" ]]; then
    exit 0
fi

cat >&2 <<EOF
error: .venv and the Nix shell use different Python interpreters.
  .venv: ${actual:-missing}
  shell: $expected

Recreate .venv with the pinned interpreter:
  rm -rf .venv
  nix develop -c uv sync --frozen

A stale Nix Python can load an incompatible glibc when pcbnew is imported.
EOF
exit 1
