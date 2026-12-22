"""CI board routing contracts and their command-line audit.

The placement map translates stable capture paths to annotated reference
designators. Geometry stays in ``boards/ci/oparroy-ci.kicad_pcb``; this module
only declares the properties that geometry must satisfy. Run inside the nix
shell with ``python -m design.ci_layout``.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import TYPE_CHECKING

from oparroy.dsl import (
    ConnectorKeepoutRule,
    CopperZoneRule,
    DecouplingRule,
    DifferentialPairRule,
    LayoutRules,
    ShortRouteRule,
    TerminalProtectionRule,
    check_layout,
    parse_board,
    parse_project,
)

if TYPE_CHECKING:
    from oparroy.dsl import Issue

_BOARD = Path(__file__).parent.parent / "boards" / "ci" / "oparroy-ci.kicad_pcb"
_ALL_COPPER = ("F.Cu", "In1.Cu", "In2.Cu", "B.Cu")
_SCAN_STAGES = (
    *(f"T{tile}" for tile in range(8)),
    "AUX0",
    "AUX1",
    "AUX2",
    "OBS0",
    "OBS1",
)
# Per-pin intent follows design/supervisor.py. A bypass to another pad
# on the same rail cannot satisfy the intended local current path.
_SUPERVISOR_CAPS = {
    "C_adc": "43",
    "C_dvdd23": "23",
    "C_dvdd50": "50",
    **{f"C_io{pin}": pin for pin in ("1", "10", "22", "33", "42", "49")},
    "C_usb": "48",
    "C_vreg_in": "44",
    "C_vreg_out": "45",
}


def ci_rules(mapping: dict[str, str]) -> LayoutRules:
    """Build the CI board contract from its reference-to-capture-path map."""
    refs = {path: ref for ref, path in mapping.items()}

    def short(
        name: str, net: str, source: str, target: str, limit: float
    ) -> ShortRouteRule:
        return ShortRouteRule(name, net, refs[source], refs[target], limit)

    decoupling = []
    for tile in range(8):
        for cap in ("C1", "C2"):
            path = f"T{tile}/{cap}"
            supply = f"T{tile}/3V3N"
            decoupling.append(
                DecouplingRule(
                    f"{path} local bypass",
                    refs[path],
                    refs[f"T{tile}/U1"],
                    supply,
                    max_supply_length_mm=24 if cap == "C2" else 16,
                )
            )
        for cap, target in (("CIM", "UIM"), ("CAD1", "UAD"), ("CAD2", "UAD")):
            path = f"T{tile}/FI1/{cap}"
            if path not in refs:
                continue
            decoupling.append(
                DecouplingRule(
                    f"{path} local bypass",
                    refs[path],
                    refs[f"T{tile}/FI1/{target}"],
                    "3V3",
                    max_supply_length_mm=16,
                )
            )
    for stage in _SCAN_STAGES:
        path = f"PLANE/{stage}/C1"
        decoupling.append(
            DecouplingRule(
                f"{path} local bypass",
                refs[path],
                refs[f"PLANE/{stage}/U1"],
                "3V3",
                max_supply_length_mm=15,
            )
        )
    # Placement and routing budgets for the supervisor. Allow a 3 mm
    # detour at the placement limit and one excursion to another layer.
    # 32 squares allows 8 mm at 0.25 mm or short fine-pitch escapes.
    for cap, pin in _SUPERVISOR_CAPS.items():
        path = f"SUP/{cap}"
        supply = "SUP/dvdd" if cap in {"C_dvdd23", "C_dvdd50", "C_vreg_out"} else "3V3"
        decoupling.append(
            DecouplingRule(
                f"{path} local bypass",
                refs[path],
                refs["SUP/U1"],
                supply,
                target_pin=pin,
                max_distance_mm=5,
                max_supply_length_mm=8,
                max_supply_squares=32,
                max_supply_vias=2,
                escape_width_mm=0.2 if supply == "3V3" else None,
                max_escape_mm=2.0,
            )
        )
    for cap in ("Cin", "Cout"):
        path = f"PWR/{cap}"
        supply = "5V" if cap == "Cin" else "3V3"
        decoupling.append(
            DecouplingRule(
                f"{path} regulator bypass",
                refs[path],
                refs["PWR/U1"],
                supply,
                max_supply_length_mm=15,
            )
        )

    return LayoutRules(
        copper_layers=4,
        thickness_mm=1.6,
        copper_zones=(
            CopperZoneRule("uninterrupted ground return", "GND", "In1.Cu", 40_000),
            CopperZoneRule("board power plane", "3V3", "In2.Cu", 40_000),
            CopperZoneRule("regulator thermal tab pour", "3V3", "F.Cu", 100),
        ),
        connector_keepouts=tuple(
            ConnectorKeepoutRule(f"{path} connector keepout", refs[path], _ALL_COPPER)
            for path in ("J0", "T0/J1", "PWR/J1")
        ),
        terminal_protection=tuple(
            TerminalProtectionRule(
                name=f"boundary {net} terminal protection",
                net=net,
                connector=refs["T0/J1"],
                tvs=refs[f"T0/PHY1/{tvs}"],
                series_r=refs[f"T0/PHY1/{resistor}"],
                max_tvs_connector_mm=10,
                max_r_protected_mm=15,
            )
            for net, tvs, resistor in (
                ("CABLE_A", "Dar", "Rar"),
                ("CABLE_B", "Dbt", "Rbt"),
            )
        ),
        short_routes=(
            short("boundary RX tap stub", "T0/opa_p", "T0/U1", "SUP/U1", 20),
            short("boundary TX tap stub", "SEG1_A", "T0/FI1/SWAB", "SUP/U1", 20),
            short("boundary comparator tap stub", "T0/opo", "T0/U1", "SUP/U1", 20),
            short("boundary LED tap stub", "T0/led_work", "T0/U1", "SUP/U1", 20),
            short("USB input capacitor", "5V", "PWR/J1", "PWR/Cin", 21),
            short("regulator input", "5V", "PWR/Cin", "PWR/U1", 15),
            short("regulator output", "3V3", "PWR/U1", "PWR/Cout", 15),
            short("CC1 sink pull-down", "PWR/cc1", "PWR/J1", "PWR/Rcc1", 20),
            short("CC2 sink pull-down", "PWR/cc2", "PWR/J1", "PWR/Rcc2", 22),
        ),
        decoupling=tuple(decoupling),
        differential_pairs=(
            DifferentialPairRule(
                "USB connector pair",
                "USB_DP",
                "USB_DM",
                "GND",
                "In1.Cu",
                0.15,
                max_skew_mm=7,
                max_uncoupled_mm=12,
                width_mm=0.2,
            ),
            DifferentialPairRule(
                "USB RP2040 pair",
                "SUP/usb_dp_r",
                "SUP/usb_dm_r",
                "GND",
                "In1.Cu",
                0.15,
                max_skew_mm=4,
                max_uncoupled_mm=12,
                width_mm=0.2,
            ),
        ),
    )


def audit(board_path: Path = _BOARD) -> list[Issue]:
    """Read a board, project, and placement map; return every layout issue."""
    mapping = json.loads(board_path.with_name("placement-map.json").read_text())
    board = parse_board(board_path.read_text(encoding="utf-8"))
    project = parse_project(board_path.with_suffix(".kicad_pro").read_text())
    return check_layout(board, ci_rules(mapping), project)


def main() -> None:
    """Report the CI layout contract; exit nonzero on any issue."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("board", nargs="?", type=Path, default=_BOARD)
    args = parser.parse_args()
    issues = audit(args.board)
    for issue in issues:
        sys.stdout.write(f"{issue.message}\n")
    sys.stdout.write(f"CI layout: {len(issues)} issues\n")
    if issues:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
