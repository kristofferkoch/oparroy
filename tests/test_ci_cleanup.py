"""Exercise shortcuts on the original X035 detours and blocked variants."""

import math
import uuid

import pytest

pcbnew = pytest.importorskip("pcbnew")

from boards.ci.cleanup import cleanup  # noqa: E402
from boards.ci.replay import add_copper  # noqa: E402

# R77 on SEG8_A and the SUP/ring_txa crossing beside the RP2040.
_R77 = (
    "F 150000 54700000 70800000 48600000 70800000",
    "F 150000 55900000 69600000 54700000 70800000",
    "F 150000 56300000 69600000 55900000 69600000",
    "F 150000 57200000 70500000 56300000 69600000",
    "F 150000 57200000 72000000 57200000 70500000",
)
_BRIDGE = (
    "B 150000 62900000 89700000 68100000 89700000",
    "F 150000 68100000 89700000 68800000 89000000",
    "F 150000 68800000 89000000 68800000 88300000",
    "B 150000 68800000 88300000 57300000 76800000",
    "V 450000 200000 68100000 89700000",
    "V 450000 200000 68800000 88300000",
)


def _board(rows: tuple[str, ...], name: str) -> tuple[pcbnew.BOARD, set[str]]:
    board = pcbnew.BOARD()
    board.Add(pcbnew.NETINFO_ITEM(board, name))
    for row in rows:
        add_copper(board, board.FindNet(name), f"{row} {uuid.uuid4()}")
    return board, {t.m_Uuid.AsString() for t in board.GetTracks()}


def test_r77() -> None:
    board, signals = _board(_R77, "SEG8_A")
    assert cleanup(board, signals) == {"SEG8_A": 1}
    tracks = list(board.GetTracks())
    assert len(tracks) == 2  # noqa: PLR2004 — one bend
    assert sum(t.GetLength() for t in tracks) / 1e6 == pytest.approx(
        7.4 + math.sqrt(2) * 1.2
    )
    assert all(t.GetWidth() == pcbnew.FromMM(0.15) for t in tracks)


def test_ring_bridge() -> None:
    board, signals = _board(_BRIDGE, "SUP/ring_txa")
    assert cleanup(board, signals)
    assert all(
        t.GetLayer() == pcbnew.B_Cu and not isinstance(t, pcbnew.PCB_VIA)
        for t in board.GetTracks()
    )


@pytest.mark.parametrize(
    "block", ["obstacle", "tap", "branch", "locked", "fixed", "timing", "keepout"]
)
def test_skip_bridge(block: str) -> None:
    net = "srclk" if block == "timing" else "tx"
    board, signals = _board(_BRIDGE, net)
    if block == "obstacle":
        board.Add(pcbnew.NETINFO_ITEM(board, "other"))
        add_copper(
            board,
            board.FindNet("other"),
            f"B 150000 60000000 89000000 72000000 89000000 {uuid.uuid4()}",
        )
    if block in {"tap", "branch"}:
        pt = "68450000 89350000" if block == "tap" else "68800000 89000000"
        add_copper(
            board, board.FindNet(net), f"F 150000 {pt} 70900000 89000000 {uuid.uuid4()}"
        )
    if block in {"locked", "fixed"}:
        for t in board.GetTracks():
            if isinstance(t, pcbnew.PCB_VIA):
                if block == "locked":
                    t.SetLocked(True)  # noqa: FBT003
                else:
                    signals.remove(t.m_Uuid.AsString())
    if block == "keepout":
        zone = pcbnew.ZONE(board)
        zone.SetIsRuleArea(True)  # noqa: FBT003
        zone.SetDoNotAllowTracks(True)  # noqa: FBT003
        zone.SetLayer(pcbnew.B_Cu)
        for x, y in ((60, 88.8), (71, 88.8), (71, 89.2), (60, 89.2)):
            zone.AppendCorner(pcbnew.VECTOR2I_MM(x, y), -1)
        board.Add(zone)
    cleanup(board, signals)
    assert sum(isinstance(t, pcbnew.PCB_VIA) for t in board.GetTracks()) == 2  # noqa: PLR2004 — both vias


def test_keep_intermediate_pad() -> None:
    board, signals = _board(_BRIDGE, "tx")
    part = pcbnew.FOOTPRINT(board)
    pad = pcbnew.PAD(part)
    pad.SetAttribute(pcbnew.PAD_ATTRIB_SMD)
    layers = pcbnew.LSET()
    layers.addLayer(pcbnew.F_Cu)
    pad.SetLayerSet(layers)
    pad.SetSize(pcbnew.VECTOR2I_MM(0.4, 0.4))
    pad.SetPosition(pcbnew.VECTOR2I_MM(68.8, 89))
    pad.SetNet(board.FindNet("tx"))
    part.Add(pad)
    board.Add(part)
    cleanup(board, signals)
    assert any(
        t.GetLayer() == pcbnew.F_Cu and t.HitTest(pad.GetPosition())
        for t in board.GetTracks()
    )
