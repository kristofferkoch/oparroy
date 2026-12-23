"""Run named DSL laws against the same pytest cases as the full suite."""

from __future__ import annotations

import sys

import pytest

LAWS = {
    "reset.equivalent": "equivalence::test_reset_state_equivalent",
    "reset.part-bijection": "equivalence::test_base_part_deleted_fails_the_bijection",
    "reset.pin-connectivity": "equivalence::test_base_pin_reconnected_fails",
    "reset.known-control": "equivalence::test_control_without_reset_level_errors",
    "validation.single-driver": "check::test_multiple_power_outputs_error",
    "validation.voltage": "ranges::test_sink_must_cover_source_voltage",
    "validation.current": "ranges::test_sink_must_cover_source_current",
    "flatten.port-binding": "subcircuit::test_flatten_merges_ports_into_bound_nets",
    "flatten.namespace": "subcircuit::test_flatten_prefixes_refs_and_internal_nets",
    "annotation.identity": "annotate::test_apply_renames_and_keeps_identity",
    "annotation.timestamp": "annotate::test_tstamps_survive_reannotation",
}


class Evidence:
    """Require a passing call for every registered case, including skipped tests."""

    def __init__(self) -> None:
        self.passed: set[str] = set()

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        """Count only calls that execute their assertions."""
        if report.when == "call" and report.passed and not hasattr(report, "wasxfail"):
            self.passed.add(report.nodeid)


def main() -> int:
    cases = {
        law: "tests/test_dsl_" + target.replace("::", ".py::")
        for law, target in LAWS.items()
    }
    if not cases:
        return pytest.ExitCode.NO_TESTS_COLLECTED
    evidence = Evidence()
    status = pytest.main(["-q", *cases.values()], plugins=[evidence])
    missing = [law for law, case in cases.items() if case not in evidence.passed]
    if missing:
        sys.stderr.write(f"DSL laws without a passing test: {', '.join(missing)}\n")
        return pytest.ExitCode.TESTS_FAILED
    return status


if __name__ == "__main__":
    sys.exit(main())
