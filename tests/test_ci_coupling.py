"""Check close parallel runs against examples from the routed CI board."""

import pytest

pcbnew = pytest.importorskip("pcbnew")

from boards.ci.coupling import coupling_issues  # noqa: E402


def _track(
    board: pcbnew.BOARD, net: str, start: tuple[float, float], end: tuple[float, float]
) -> pcbnew.PCB_TRACK:
    if board.FindNet(net) is None:
        board.Add(pcbnew.NETINFO_ITEM(board, net))
    track = pcbnew.PCB_TRACK(board)
    track.SetStart(pcbnew.VECTOR2I_MM(*start))
    track.SetEnd(pcbnew.VECTOR2I_MM(*end))
    track.SetLayer(pcbnew.F_Cu)
    track.SetNet(board.FindNet(net))
    track.SetWidth(pcbnew.FromMM(0.2))
    board.Add(track)
    return track


@pytest.mark.parametrize(
    ("first", "second", "length", "gap"),
    [
        ("srclk", "commit", 42.8502, 0.1517),
        ("srclk", "commit", 42.5416, 0.1517),
        ("sdo", "SUP/SHV_B", 50.4089, 0.1679),
        ("sdo", "T7/BTN_B", 47.7845, 0.1518),
        ("commit", "T0/WD_DEFEAT", 46.4559, 0.1517),
        ("T6/F8_sclk", "srclk", 25, 0.25),
        ("SUP/qspi_sd0", "other", 25, 0.19),
    ],
)
def test_parallel_exposure(first: str, second: str, length: float, gap: float) -> None:
    board = pcbnew.BOARD()
    _track(board, first, (0, 0), (14, 0))
    _track(board, first, (length, 0), (14, 0))
    other = _track(board, second, (length + 3, gap + 0.2), (0, gap + 0.2))
    (issue,) = coupling_issues(board)
    assert first in issue
    assert second in issue
    assert f"{length:.3f} mm" in issue
    assert f"{gap:.4f} mm" in issue
    other.SetLayer(pcbnew.B_Cu)
    assert not coupling_issues(board)


def test_diagonal_projection_and_track_width() -> None:
    board = pcbnew.BOARD()
    _track(board, "sdi", (0, 0), (30, -30))
    victim = _track(board, "new_net", (30, -29.4), (0, 0.6))
    assert not coupling_issues(board)
    victim.SetWidth(pcbnew.FromMM(0.3))
    (issue,) = coupling_issues(board)
    assert "edge gap 0.1743 mm" in issue
    victim.SetStart(pcbnew.VECTOR2I_MM(10, -9.4))
    assert not coupling_issues(board)
