"""Compare launch clamp placement and junctions. See docs/x035-ac-protection.md."""

import sys
from dataclasses import replace

from design.x035_ac import capture
from design.x035_ac_screen import (
    Protection,
    Trial,
    _simulate,
    cable_load,
    run,
    score,
    sensitivity,
)
from oparroy.dsl import Circuit, KiCadLibraries

PARTS = {
    "BAT54S": Protection(),
    "BAS70-04": Protection(pf=2, diode="is=1.71n n=1.1 rs=36.65"),
    "BAV99": Protection(pf=1.5, diode="is=1.16n n=2.03 rs=2.2"),
}


def edge(
    board: Circuit, tx: Protection, length: float, step_ps: int = 5, ramp_ps: int = 500
) -> float:
    """Return worst absolute output mA over both simultaneous edges."""
    lines = cable_load(
        board, Trial(length, length, supply=3.6, distributed=True, protection=tx)
    )
    lines.extend(
        (
            f"Vlogic logic 0 pulse(3.6 0 5n {ramp_ps}p {ramp_ps}p 100n 250n)",
            "Rdriver_a logic drive_a 5",
            "Rdriver_b logic drive_b 5",
            ".control",
            "set wr_singlescale",
            "set numdgt=10",
            f"tran {step_ps}p 210n 0 {step_ps}p",
            "wrdata trace v(logic,drive_a) v(logic,drive_b)",
            "quit",
            ".endc",
            ".end",
        )
    )
    rows = _simulate("\n".join(lines) + "\n", 3, 210)
    return max(abs(v) for row in rows for v in row[1:]) * 1000 / 5


def fault(board: Circuit, tx: Protection, *, positive: bool) -> tuple[float, float]:
    """Return D5 conduction mA and signed pin excursion V at the pulse plateau."""
    lines = cable_load(board, Trial(0.1, 0.1, protection=tx, supply=3.3))
    diode = "d5_1" if positive else "d5_0"
    rail = "vdd" if positive else "0"
    lines.extend(
        (
            (
                f"Vfault inj 0 pulse({3.3 if positive else 0} {5 if positive else -2} "
                "10n 5n 5n 500n 1u)"
            ),
            "Rfault inj send_b 100",
            f"Rdriver_b drive_b {rail} 22",
            "Rdriver_a drive_a 0 22",
            ".control",
            "set wr_singlescale",
            "set numdgt=10",
            f"save all @{diode}[id]",
            "tran .2n 400n",
            f"wrdata trace @{diode}[id] v(drive_b)",
            "quit",
            ".endc",
            ".end",
        )
    )
    _, amps, pin = _simulate("\n".join(lines) + "\n", 3, 400)[-1]
    return amps * 1000, pin - (3.3 if positive else 0)


def main() -> None:
    """Run every combination with the same loads and sources."""
    board = capture(KiCadLibraries.from_env())
    candidate = replace(PARTS["BAS70-04"], cable_side=True, pad_pf=2)
    for ramp in (250, 500, 1000):
        peak = edge(board, candidate, 0.1, step_ps=2, ramp_ps=ramp)
        sys.stdout.write(f"BAS70-04 moved, 2 pF, 10 cm, {ramp} ps: {peak:.2f} mA\n")
    for name, part in PARTS.items():
        for moved in (False, True):
            tx = replace(part, cable_side=moved, pad_pf=2)
            sys.stdout.write(
                f"{name} moved={moved} faults {fault(board, tx, positive=False)} "
                f"{fault(board, tx, positive=True)}\n"
            )
            for pad in (0, 2, 5):
                peaks = [
                    round(edge(board, replace(tx, pad_pf=pad), m), 2)
                    for m in (0.02, 0.1, 3)
                ]
                sys.stdout.write(f"{pad} pF: {peaks} mA\n")
            for case in (
                Trial(0.1, 0.1),
                Trial(3, 3),
                Trial(3, 3, probe_pf=20),
                *sensitivity(3),
            ):
                result = score(run(board, replace(case, protection=tx)))
                sys.stdout.write(
                    f"{case.a} m {case.probe_pf} pF {case.rise_ns} ns: "
                    f"{result.spread_ns:.2f} {result.calibration_ns:.2f} ns, "
                    f"{result.gate_min:.3f} to {result.gate_max:.3f} V\n"
                )


if __name__ == "__main__":
    main()
