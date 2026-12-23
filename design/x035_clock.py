"""Place the X035 clock tree and both debug root disconnects in the CI band.

The two low throws end on isolated pads. An external interlock still
has to drive sdi_enable from reset, request and selected power-good.
The pull-down alone cannot disconnect an actively driven stale enable.
"""

from __future__ import annotations

from design.bins import C0603, R0603
from design.node import TestPoint
from design.phy_frontend import Sn74lvc1g3157
from design.scan_plane import DebugTree
from design.x035_tile import Pose
from oparroy.dsl import Circuit, Subcircuit, SymbolTable


class _Gates(Subcircuit):
    """Connect the two roots to their probe contacts only on high select."""

    def capture(self, circuit: Circuit) -> None:
        """Give each common its own floating low throw."""
        supply = circuit.port("3V3")
        ground = circuit.port("GND")
        enable = circuit.port("sdi_enable")
        clock = circuit.port("sdi_clock")
        data = circuit.port("swio")
        for key, probe, tree in (
            ("D", data, circuit.port("sdi_data_tree")),
            ("C", clock, circuit.port("sdi_clock_tree")),
        ):
            circuit.part(
                f"SW{key}",
                Sn74lvc1g3157(
                    a=probe,
                    b1=circuit.net(f"open_{key}"),
                    b2=tree,
                    s=enable,
                    vcc=supply,
                    gnd=ground,
                ),
            )
        circuit.part("Rdisable", R0603("10k", a=enable, b=ground))
        circuit.part("TPdata", TestPoint("swio", p=data))
        circuit.part("TPclk", TestPoint("sdi_clock", p=clock))
        circuit.part("TPenable", TestPoint("sdi_enable", p=enable))
        for index in range(1, 10):
            circuit.part(f"C{index}", C0603("100n", a=supply, b=ground))


def capture(libs: SymbolTable) -> Circuit:
    """Reuse the bare selector without adding a pull-up to any clock leaf."""
    board = Circuit("x035-clock", libs)
    rails = {name: board.port(name) for name in ("3V3", "GND")}
    root = board.net("sdi_clock_tree")
    board.instance(
        "CLK",
        DebugTree(),
        root=root,
        **rails,
        **{f"swio_a{i}": board.port(f"swio_a{i}") for i in range(3)},
        **{f"leaf{i}": board.port(f"T{i}_sdi_clock") for i in range(8)},
    )
    board.instance(
        "CLK_GATE",
        _Gates(),
        sdi_clock_tree=root,
        **rails,
        **{
            name: board.port(name)
            for name in ("swio", "sdi_clock", "sdi_enable", "sdi_data_tree")
        },
    )
    return board


def placement() -> dict[str, Pose]:
    """Place clock switches alongside the three levels of the data tree."""
    switches = {
        "CLK/SW1": (101.0, 90.0, 0.0),
        "CLK/SW2": (104.0, 84.0, 180.0),
        "CLK/SW3": (104.0, 96.0, 180.0),
        "CLK/SW4": (111.0, 70.0, 180.0),
        "CLK/SW5": (111.0, 83.0, 180.0),
        "CLK/SW6": (111.0, 97.0, 180.0),
        "CLK/SW7": (111.0, 110.0, 180.0),
        "CLK_GATE/SWD": (94.5, 94.0, 180.0),
        "CLK_GATE/SWC": (94.5, 86.0, 180.0),
    }
    positions: dict[str, Pose] = {
        **switches,
        "CLK_GATE/Rdisable": (91.0, 90.0, 90.0),
        "CLK_GATE/TPdata": (88.75, 91.9, 0.0),
        "CLK_GATE/TPclk": (91.0, 81.0, 0.0),
        "CLK_GATE/TPenable": (91.0, 99.0, 0.0),
    }
    for index, (x, y, angle) in enumerate(switches.values(), start=1):
        positions[f"CLK_GATE/C{index}"] = (x + (-3.5 if angle else 3.5), y, 90.0)
    return positions
