"""Stress two AC receivers sharing an unpowered guard. See docs/x035-ac-cut.md."""

import sys
from dataclasses import dataclass, replace

from design.x035_ac import capture
from design.x035_ac_protection import PARTS
from design.x035_ac_screen import Trial, _simulate, cable_load
from oparroy.dsl import Circuit, KiCadLibraries


@dataclass(frozen=True)
class Cut:
    """Two driven inputs, silent reverse transmitters, one local supply."""

    qod: float = 24
    hot: bool = False
    short: bool = False
    return_ohm: float | None = None
    probe_pf: int = 0
    leakage_ua: float = 0
    quiet: bool = False
    single: bool = False


def _endpoint(board: Circuit, case: Cut) -> list[str]:
    # Expose the far ends of both outbound spans to the other receiver.
    tx = replace(PARTS["BAS70-04"], cable_side=True, pad_pf=2)
    trial = Trial(0.1, 0.1, protection=tx, probe_pf=case.probe_pf)
    lines = [
        (
            ".subckt port vdd ref drive_a drive_b receive_a receive_b "
            "out_a out_b guard gate_a"
        )
    ]
    for item in cable_load(board, trial)[1:]:
        line = item
        if line.startswith(("Vdd ", ".temp", ".options")):
            continue
        if line.startswith("Rfar_"):
            line = line.replace("receive_", "out_")
        # Refer all shunts and the guard zener to this endpoint's ground.
        if line.startswith("B11 "):
            line = line.replace("guard,0", "guard,ref")
        lines.append(line.replace(" 0 ", " ref "))
    lines.append(".ends port")
    return lines


def simulate(board: Circuit, case: Cut, *, stop_us: int = 600) -> dict[str, float]:
    """Measure gate and rail relative to the victim's own return."""
    lines = [
        "AC guard backfeed",
        ".options method=gear",
        *_endpoint(board, case),
        "Vlive live 0 3.4",
        "Xlive live 0 da db ra rb a b gl gate_live port",
        "Xvictim rail g za zb a b ra rb guard gate port",
        "Rza za g 1G",
        "Rzb zb g 1G",
        "Rda logic da 22",
        "Rdb live db 22" if case.single else "Rdb logic db 22",
        "Vlogic logic 0 3.4"
        if case.quiet
        else "Vlogic logic 0 pulse(3.4 0 1u 5n 5n 995n 2u)",
        # The interface itself contributes another 200 nF.
        "Ctile rail g 10.1u",
        f"Ileak guard rail pwl(0 0 1u 0 1.1u {case.leakage_ua}u)",
    ]
    if case.return_ohm is None:
        lines.append("Vref g 0 0")
        if case.hot:
            lines.extend(
                (
                    "Vctl ctl 0 pwl(0 1 2u 1 2.01u 0)",
                    "Sfeed live rail ctl 0 feed",
                    "Sdis rail dump 0 ctl discharge",
                    ".model discharge sw(ron=0.01 roff=1e12 vt=-0.5)",
                    f"Rqod dump g {case.qod}",
                    ".model feed sw(ron=0.01 roff=1e12 vt=0.5)",
                )
            )
        else:
            lines.append(f"Rqod rail g {case.qod}")
    else:
        lines.extend(
            (
                "Rfeed live rail 0.642",
                "Rload rail g 330",
                f"Rreturn g 0 {case.return_ohm}",
            )
        )
    if case.short:
        lines.append("Rshort guard rail 0.01")
    lines.extend(
        (
            ".control",
            "set wr_singlescale",
            f"tran 10n {stop_us}u 0 10n",
            "wrdata trace v(rail,g) v(guard,g) v(gate,g) v(g) v(za,g)",
            "quit",
            ".endc",
            ".end",
        )
    )
    rows = _simulate("\n".join(lines) + "\n", 6, stop_us * 1000)
    return {
        "rail_initial_v": rows[0][1],
        "rail_end_v": rows[-1][1],
        "guard_end_v": rows[-1][2],
        "gate_min_v": min(r[3] for r in rows),
        "gate_max_v": max(r[3] for r in rows),
        "ground_end_v": rows[-1][4],
        "tx_min_v": min(r[5] for r in rows),
    }


if __name__ == "__main__":
    interface = capture(KiCadLibraries.from_env())
    cases = {
        "idle": Cut(quiet=True),
        "traffic": Cut(),
        "one active": Cut(single=True),
        "probe": Cut(probe_pf=20),
        "leak": Cut(leakage_ua=0.5, qod=250),
        "short D10": Cut(short=True),
        "short weak": Cut(short=True, qod=250),
        "floating": Cut(qod=1e9, leakage_ua=0.5),
        "hot": Cut(hot=True),
        **{f"return {r}": Cut(return_ohm=r) for r in (0.642, 100, 1e9)},
    }
    for name, fault in cases.items():
        duration = 1000 if name == "short weak" else 600
        sys.stdout.write(f"{name} {simulate(interface, fault, stop_us=duration)}\n")
