#!/bin/sh
set -eu
cmd=${1:-}
if [ "$cmd" = sync ]; then
    exit 0
fi
if [ "$cmd" != run ]; then
    exit 2
fi
shift
if [ "${1:-}" = --no-sync ]; then
    shift
fi
tool=${1:-}
shift
if [ "$tool" = python ] && [ "${1:-}" = -c ]; then
    printf 'footprint\n' >> "$STUB_STATE/calls"
    exit "${FAKE_FOOTPRINT_RC:-0}"
fi
if [ "$tool" = pytest ]; then
    printf '%s\n' "$*" > "$STUB_STATE/pytest-args"
    mkdir -p build
    case "${STUB_XML_MODE:-valid}" in
        valid)
            cp "$STUB_FIXTURES/valid.xml" build/pytest-results.xml
            ;;
        single)
            cp "$STUB_FIXTURES/single.xml" build/pytest-results.xml
            ;;
        raw)
            printf '%s' "$STUB_RAW_XML" > build/pytest-results.xml
            ;;
        missing)
            rm -f build/pytest-results.xml
            ;;
        corrupt)
            printf '<testsuites><testsuite tests="' > build/pytest-results.xml
            ;;
    esac
    exit "${STUB_PYTEST_RC:-0}"
fi
if [ "$tool" = python ] && [ "${1:-}" = scripts/pytest_workers.py ]; then
    echo 3
    exit 0
fi
if [ "$tool" = python ] && [ "${1##*/}" = pytest_metrics.py ]; then
    exec python3 "$@"
fi
exit 2
