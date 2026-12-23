"""Challenge the open-drain model independently of the push-pull sweep."""

import shutil

import pytest

pcbnew = pytest.importorskip("pcbnew")
from boards.ci import oe_release as oe  # noqa: E402
from boards.ci.scan_paths import measure  # noqa: E402


def test_supply_and_population() -> None:
    board = pcbnew.BOARD()
    part = pcbnew.FOOTPRINT(board)
    part.SetReference("R2")
    part.SetValue("1k")
    board.Add(part)
    pad = pcbnew.PAD(part)
    pad.SetNumber("2")
    part.Add(pad)
    board.Add(pcbnew.NETINFO_ITEM(board, "3V3"))
    pad.SetNet(board.FindNet("3V3"))
    oe.check_pull(board, "R2")
    part.SetDNP(True)  # noqa: FBT003
    with pytest.raises(ValueError, match="fitted"):
        oe.check_pull(board, "R2")
    part.SetDNP(False)  # noqa: FBT003
    part.SetValue("10k")
    with pytest.raises(ValueError, match="1k"):
        oe.check_pull(board, "R2")
    part.SetValue("1k")
    pad.SetNetCode(0)
    with pytest.raises(ValueError, match="3V3"):
        oe.check_pull(board, "R2")


@pytest.mark.skipif(not shutil.which("ngspice"), reason="ngspice not provisioned")
def test_remote_pull_and_probe_loading() -> None:
    nodes = [(pcbnew.FromMM(i * 50), 0, pcbnew.F_Cu) for i in range(4)]
    route = measure(
        "CPU",
        dict(zip(["CPU", "pull", "probe", "reg.13"], nodes, strict=True)),
        [(nodes[0], nodes[-1])],
        [],
    )
    light = oe.simulate(route, "pull", "probe", oe.Case(50, 5, 8, 1))
    heavy = oe.simulate(route, "pull", "probe", oe.Case(50, 5, 8, 20))
    # Extra capacitance changes passive release far more than active sinking.
    assert heavy["last_high_ns"] - light["last_high_ns"] > 15  # noqa: PLR2004
    assert light["last_high_ns"] > 3 * light["last_low_ns"]
    with pytest.raises(ValueError, match="595 OE"):
        oe.simulate(route, "pull", "reg.13", oe.Case(50, 5, 8, 1))
