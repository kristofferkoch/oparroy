"""Exercise the protected power allocations independently of the saved PCB."""

import pytest

pytest.importorskip("pcbnew")

from boards.ci import scan_delay, scan_paths, x035_rails
from design import x035_delay
from oparroy.dsl import KiCadLibraries


def _nets() -> dict[str, scan_delay.Network]:
    # A single 6.5 mm trace contributes 0.6 pF at 6 ps/mm and 65 ohms.
    tree = scan_paths.Tree({}, [((0, 0, 0), (6_500_000, 0, 0))])
    route = scan_paths.Route("out", {}, [], tree)
    nets = {
        name: scan_delay.Network(route, ["in"], cap="C")
        for name in (*x035_delay.STAGES, "OBS1")
    }
    for name in (
        "srclk",
        "commit",
        "rclr_n",
        "north",
        "south",
        "middle",
        "a0",
        "a1",
        "a2",
    ):
        nets[name] = scan_delay.Network(route, ["in"])
    return nets


def test_charging() -> None:
    nets = _nets()
    charges = x035_rails.scan_loads(nets)
    assert charges["srclk"]["ma"] == pytest.approx(10.6 * 3.4 / 1000)
    assert charges["T0"]["ma"] == pytest.approx((10.6 + 86.1) * 3.4 / 2000)
    assert charges["north"]["ma"] == pytest.approx((10.6 + 16.3) * 3.4 / 208000)
    del nets["middle"]
    with pytest.raises(ValueError, match="coverage"):
        x035_rails.scan_loads(nets)


def test_allocations(kicad_libs: KiCadLibraries) -> None:
    board = x035_delay.capture(kicad_libs)
    nets = _nets()
    budget = x035_rails.report(board, nets)
    states = budget["states"]
    assert states["recovery_write"]["host_margin_ma"] > 0
    assert states["scan_100_adverse"]["host_margin_ma"] < 0
    assert states["scan_500"]["host_margin_ma"] > 0
    assert states["program_one"]["fused_ma"] - states["scan_500"][
        "fused_ma"
    ] == pytest.approx(25 + 2.04 - 0.321)
    assert budget["raw_screen_ma"] == pytest.approx(2.09171615)
    assert min(budget["tile_margin_ma"]) > 0
    assert budget["shared_margin_ma"] > 0
    for i in range(8):
        row = states[f"start_{i}"]
        assert row["fused_ma"] == pytest.approx(150 + 25 * (i + 1) + 68.04)
        assert row["headroom_mv"] > 0
    assert states["start_7"]["fuse_margin_ma"] == pytest.approx(6.96)
    assert states["start_7"]["headroom_mv"] == pytest.approx(107.8372)
    assert min(budget["running_floor_v"]) == pytest.approx(3.2080784)
    assert budget["running_floor_v"][6] < budget["running_floor_v"][7]
    assert states["simultaneous_adverse"]["headroom_mv"] < 0
    assert states["one_shunt_adverse"]["fuse_margin_ma"] < 0
    board.parts["T6/FI1/RSH"].value = "R100"
    with pytest.raises(ValueError, match="rail attachments"):
        x035_rails.report(board, nets)
