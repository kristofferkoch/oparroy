"""Local GW output replay. Supply the separate model per docs/x035-ac-ibis.md."""

import hashlib
import math
import shutil
import subprocess
import sys
from bisect import bisect_right
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from design.x035_ac import capture
from design.x035_ac_screen import Trial, cable_load
from oparroy.dsl import KiCadLibraries

_DIGEST = "2db3849d1003204bb3a845b3c04f923af9c7ba81a5dd63f52e695336d3facbcc"
type Curve = tuple[list[float], list[float]]


def _at(curve: Curve, t: float) -> float:
    axis, y = curve
    i = min(len(axis) - 1, max(1, bisect_right(axis, t)))
    return y[i - 1] + (t - axis[i - 1]) * (y[i] - y[i - 1]) / (axis[i] - axis[i - 1])


def pwl(curve: Curve) -> str:
    """Serialize ngspice piecewise linear arguments."""
    return ",".join(f"{x:.12g},{y:.12g}" for x, y in zip(*curve, strict=True))


def read_model(path: Path) -> str:
    """Only accept the exact file whose selectors, units and fixtures we use."""
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != _DIGEST:
        raise ValueError("expected original NXP lvc2g17.ibs rev 1.2")
    return data.decode("ascii")


@dataclass(frozen=True)
class TableModel:
    """One selected IBIS column with the supported SI table layout."""

    text: str
    column: int
    model_name: str = "LVC_XGOUTN_33"

    @property
    def supply(self) -> float:
        """Voltage for the 3.3 V model column."""
        return (3.3, 3.0, 3.6)[self.column - 1]

    @property
    def capacitance(self) -> float:
        """Die capacitance in farads."""
        row = self.text.split(f"[Model]          {self.model_name}")[1].split("C_comp")[
            1
        ]
        return float(row.split()[self.column - 1].removesuffix("pF")) * 1e-12

    def curve(self, name: str, fixture: int = 1) -> Curve:
        """Read a V/I or time/voltage pair in SI units."""
        model = self.text.split(f"[Model]          {self.model_name}")[1].split(
            "[Model]"
        )[0]
        section = model.split(f"[{name}]")[fixture].split("[")[0]
        pairs = [
            line.split()
            for line in section.splitlines()
            if line.strip() and line.strip()[0] in "0123456789-"
        ]
        return (
            [
                float(p[0].replace("ns", "e-9").replace("ps", "e-12").removesuffix("s"))
                for p in pairs
            ],
            [float(p[self.column]) for p in pairs],
        )

    def sources(self, edge: str) -> str:
        """Solve die KCL in the two 50 ohm fixtures at every V/T knot."""
        pullup = self.curve("Pullup")
        pulldown = self.curve("Pulldown")
        t, low = self.curve(edge)
        other, high = self.curve(edge, 2)
        if t != other:
            raise ValueError("unaligned IBIS fixture times")
        cap = self.capacitance

        def equation(v: list[float], i: int, ref: float) -> tuple[float, float, float]:
            left, right = max(0, i - 1), min(i + 1, len(t) - 1)
            slope = (v[right] - v[left]) / (t[right] - t[left])
            return (
                _at(pullup, self.supply - v[i]),
                _at(pulldown, v[i]),
                (ref - v[i]) / 50 - cap * slope,
            )

        up, down = [], []
        for i in range(len(t)):
            a, b, c = equation(low, i, 0)
            d, e, f = equation(high, i, self.supply)
            up.append((c * e - b * f) / (a * e - b * d))
            down.append((a * f - c * d) / (a * e - b * d))
        return f"Vu ku 0 pwl({pwl((t, up))})\nVd kd 0 pwl({pwl((t, down))})"

    def driver(self, tag: str, pin: int | None = None) -> str:
        """Add the GW pin network only for external loads."""
        die = f"die{tag}"
        up, down = pwl(self.curve("Pullup")), pwl(self.curve("Pulldown"))
        block = f"""Bu{tag} {die} 0 I=v(ku)*pwl(v(vdd,{die}),{up})
Bd{tag} {die} 0 I=v(kd)*pwl(v({die}),{down})
Ccomp{tag} {die} 0 {self.capacitance}"""
        if pin is None:
            return block
        gw = self.text.split("[Component]      74LVC2G17_GW")[1].split("[Component]")[0]
        r, inductance, c = next(
            line.split()[-3:]
            for line in gw.splitlines()
            if line.split()[:1] == [str(pin)]
        )
        return (
            block
            + f"""
Rpin{tag} {die} p{tag} {r}
Lpin{tag} p{tag} q{tag} {inductance}
Cpin{tag} q{tag} 0 {c}
Vsense{tag} q{tag} drive_{tag} 0"""
        )


def _simulate(lines: list[str], signals: str, step_ps: int) -> list[list[float]]:
    exe = shutil.which("ngspice")
    if not exe:
        raise FileNotFoundError("ngspice")
    deck = (
        "\n".join(lines)
        + f"""
.options method=gear reltol=1e-5
.control
set wr_singlescale
set numdgt=10
tran {step_ps}p 25n 0 {step_ps}p
wrdata data {signals}
quit
.endc
.end
"""
    )
    with TemporaryDirectory() as tmp:
        subprocess.run(  # noqa: S603 - local ngspice, digest-checked model
            [exe, "-b", "-n"],
            input=deck,
            text=True,
            cwd=tmp,
            check=True,
            stdout=subprocess.DEVNULL,
            timeout=45,
        )
        rows = [
            list(map(float, row.split()))
            for row in Path(tmp, "data").read_text().splitlines()
        ]
    end = 25e-9
    if rows[-1][0] < end or not all(math.isfinite(x) for row in rows for x in row):
        raise ValueError("invalid IBIS replay")
    return [list(column) for column in zip(*rows, strict=True)]


def verify_fixture(model: TableModel, edge: str) -> float:
    """Check reconstruction against both 50 ohm reference loads."""
    fixture = [
        "IBIS fixture",
        f"Vdd vdd 0 {model.supply}",
        model.sources(edge),
        model.driver("a"),
        model.driver("b"),
        "R0 diea 0 50",
        "R1 dieb vdd 50",
    ]
    t, a, b = _simulate(fixture, "v(diea) v(dieb)", 3)
    error = max(
        abs(v - _at((t, signal), time))
        for n, signal in enumerate((a, b), 1)
        for time, v in zip(*model.curve(edge, n), strict=True)
    )
    tolerance = 0.04
    if error > tolerance:
        raise ValueError(f"fixture error {error} V exceeds {tolerance} V")
    return error


def main(path: Path) -> None:
    """Report peak external current and time above 50 mA per isolated edge."""
    text = read_model(path)
    board = capture(KiCadLibraries.from_env())
    for col in (2, 1, 3):
        model = TableModel(text, col)
        for edge in ("Falling Waveform", "Rising Waveform"):
            error = verify_fixture(model, edge)
            sources = model.sources(edge)
            fixture = [
                "GW timing load",
                f"Vdd vdd 0 {model.supply}",
                sources,
                model.driver("a", 4),
                "R0 drive_a 0 500",
                "C0 drive_a 0 50p",
            ]
            _, current = _simulate(fixture, "i(Vsensea)", 3)
            sys.stdout.write(
                f"{model.supply} V {edge}, replay error {error * 1000:.2f} mV, "
                f"timing load {max(map(abs, current)) * 1000:.2f} mA\n"
            )
            for length, pf, step in (
                (0.02, 10, 3),
                (0.1, 10, 3),
                (3, 10, 3),
                (0.1, 10, 1),
                (0.1, 5, 3),
                (0.1, 2, 3),
            ):
                case = Trial(length, length, supply=model.supply, distributed=True)
                lines = cable_load(board, case, tx_pf=pf)
                lines.extend((sources, model.driver("a", 4), model.driver("b", 6)))
                t, a, b = _simulate(lines, "i(Vsensea) i(Vsenseb)", step)
                pulse = max(_duration(t, wave) for wave in (a, b))
                sys.stdout.write(
                    f"  {length} m {pf} pF {step} ps, "
                    f"Y2 {max(map(abs, a)) * 1000:.2f} "
                    f"Y1 {max(map(abs, b)) * 1000:.2f} mA, "
                    f"{pulse * 1e9:.3f} ns above limit\n"
                )


def _duration(t: list[float], wave: list[float]) -> float:
    limit = 0.05
    return sum(t[i] - t[i - 1] for i in range(1, len(t)) if abs(wave[i]) > limit)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
