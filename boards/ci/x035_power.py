"""Run the eight-tile DC, switching and steady-state U30 screens on saved copper."""

from __future__ import annotations

import argparse
import hashlib
import json
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np

from boards.ci import x035_thermal as thermal
from design import x035_ac, x035_delay, x035_efuse
from design import x035_operating as op
from oparroy.dsl import KiCadLibraries

if TYPE_CHECKING:
    from oparroy.dsl import Circuit


@dataclass(frozen=True)
class Corner:
    """Local ambient and voltages at the regulator."""

    ambient_c: float
    vin: float
    vout: float


CORNERS = (
    Corner(25, 5, 3.3),
    Corner(40, 5.25, 3.2),
    Corner(40, 5.49, 3.2),
    Corner(55, 5.25, 3.2),
)
CASES = (thermal.Cooling(), thermal.Cooling(6, 15, 0.25, 3, tab_only=True))
EXTRA = (
    thermal.Cooling(pixels=5),
    thermal.Cooling(pixels=3),
    thermal.Cooling(14, 25, 0.4, 3),
    thermal.Cooling(4, 15, 0.25, 3, tab_only=True),
    thermal.Cooling(plating_um=0, pixels=3),
)
STARTS = (
    op.Start(),
    op.Start(slew_mv_us=5.4),
    op.Start(0),
    op.Start(0, 5.4),
    op.Start(0, 2.7, 575),
    op.Start(slew_mv_us=5.4, step_us=0.5),
    op.Start(slew_mv_us=10),
    op.Start(slew_mv_us=5.4, source_v=5.25),
)


def temperature(
    load: op.Budget, corner: Corner, board_k_w: float, influence: dict[str, float]
) -> dict[str, float]:
    """Apply the package approximation and reciprocal heating from nearby loads."""
    output = (load.fused_ma - op.GROUND_MA) / 1000
    loss = (corner.vin - corner.vout) * output + corner.vin * op.GROUND_MA / 1000
    other = sum(influence[r.site] * corner.vout * r.ma / 1000 for r in load.loads)
    other += influence["Uin"] * (
        0.045 * (load.fused_ma / 1000) ** 2 + 0.001 * corner.vin
    )
    junction = corner.ambient_c + (board_k_w + 12) * loss + other
    return {
        **asdict(corner),
        "loss_w": loss,
        "nearby_k": other,
        "junction_c": junction,
        "margin_k": 125 - junction,
    }


def electrical(board: Circuit, load: op.Budget) -> dict[str, object]:
    """Include simultaneous enable as the adverse control."""
    return {
        "loads": [asdict(r) for r in load.loads],
        "shared_ma": load.shared_ma,
        "tiles_ma": load.tiles_ma,
        "fused_ma": load.fused_ma,
        "headroom_ma": op.LIMIT_MA - load.fused_ma,
        "startup": [{**asdict(s), **op.startup(board, load, s)} for s in STARTS],
    }


def _layout(
    path: Path, board: Circuit
) -> tuple[thermal.Geometry, dict[str, thermal.Point]]:
    import pcbnew  # noqa: PLC0415

    from boards.ci.x035_ac_search import verify_pads  # noqa: PLC0415

    mapping = json.loads(path.with_suffix(".json").read_text())
    pcb = pcbnew.LoadBoard(str(path))
    verify_pads(pcb, mapping, board)
    parts = {mapping[f.GetReference()]: f for f in pcb.GetFootprints()}
    for ref, fp in parts.items():
        if fp.IsDNP() != board.parts[ref].dnp or fp.GetValue() != str(
            board.parts[ref].value
        ):
            raise ValueError(
                f"population mismatch at {ref}: {fp.GetValue()} "
                f"vs {board.parts[ref].value}"
            )
    centers = {k: pcbnew.ToMM(f.GetPosition()) for k, f in parts.items()}
    return thermal.extract(pcb, parts["PWR/U1"]), centers


def main() -> None:
    """Write the report and one normalized heat map per cooling trial."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("board", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--sweep", action="store_true", help="also vary mesh, airflow and via plating"
    )
    parser.add_argument(
        "--delay", action="store_true", help="use the protected 1 MHz delay capture"
    )
    args = parser.parse_args()
    path, folder = args.board, args.output
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    libs = KiCadLibraries.from_env()
    board = (x035_delay if args.delay else x035_efuse).capture(libs)
    geo, centers = _layout(path, board)
    folder.mkdir(parents=True, exist_ok=False)
    budgets = {
        "active": op.budget(board, heavy=False),
        "heavy": op.budget(board, heavy=True),
    }
    if args.delay:
        budgets["midrail"] = op.schmitt_stress(board)
    runs = {k: electrical(board, v) for k, v in budgets.items()}
    link = x035_ac.capture(libs)
    currents = {str(m): op.link_current(link, m) for m in (0.1, 3.0)}
    # At the onset of limiting, scale the active distribution for a thermal stress case.
    scale = (op.LIMIT_MA - op.GROUND_MA) / (budgets["active"].fused_ma - op.GROUND_MA)
    budgets["limit"] = op.Budget(
        [replace(r, ma=r.ma * scale) for r in budgets["active"].loads]
    )
    results = []
    for index, case in enumerate(CASES + (EXTRA if args.sweep else ())):
        response = thermal.solve(geo, case)
        sites = {r.site for b in budgets.values() for r in b.loads} | {"Uin"}
        influence = {k: response.at(centers[k]) for k in sites}
        name = f"thermal-{index}.npz"
        np.savez_compressed(
            folder / name, x_mm=response.x, y_mm=response.y, rise_k_w=response.rise
        )
        results.append(
            {
                "cooling": asdict(case),
                "board_k_w": response.board_k_w,
                "map": name,
                "temperatures": {
                    k: [
                        temperature(b, c, response.board_k_w, influence)
                        for c in CORNERS
                    ]
                    for k, b in budgets.items()
                },
            }
        )
    if digest != hashlib.sha256(path.read_bytes()).hexdigest():
        raise ValueError("board changed during simulation")
    report = {
        "board_sha256": digest,
        "vias": len(geo.vias),
        "ground_ma": op.GROUND_MA,
        "limit_ma": op.LIMIT_MA,
        "links_by_length_m": currents,
        "electrical": runs,
        "thermal": results,
    }
    (folder / "report.json").write_text(
        json.dumps(report, indent=2, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    main()
