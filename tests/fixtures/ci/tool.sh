#!/bin/sh
set -eu
printf '%s %s\n' "$(basename "$0")" "$*" >> "$STUB_STATE/calls"
tool=$(basename "$0")
if [ "$tool" = cmake ] && [ "${FAKE_FAIL_STEP:-}" = cmake ]; then
    if [ "${1:-}" = --build ]; then exit 7; fi
fi
if [ "$tool" = ninja ] && [ "${FAKE_FAIL_STEP:-}" = klee ]; then
    case "$*" in *klee-proofs*) exit 9 ;; esac
fi
if [ "$tool" = meson ] && [ "${FAKE_FAIL_STEP:-}" = meson_test ]; then
    if [ "${1:-}" = test ]; then exit 5; fi
fi
exit 0
