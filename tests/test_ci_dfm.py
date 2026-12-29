"""Check CI stencil release and plated-slot warnings against negative controls."""

from collections import Counter

import pytest

pytest.importorskip("pcbnew")

import pcbnew

from design.ci_dfm import (
    aperture,
    board_text_review,
    legend_review,
    patch_review,
    slot_review,
    stencil_review,
    via_pitch_review,
)
from design.ci_quote import BOARD

_PASTE = """%MOMM*%
%ADD10R,0.25X0.60*%
G04 APERTURE END LIST*
D10*
G04 #@! TO.C,U1*
X12Y-34D03*
G04 #@! TD*
M02*
"""


def test_rectangular_opening() -> None:
    # JLCPCB's worked example, docs/ci-quote.md#stencil-and-plated-slot-screen
    assert aperture("R,0.25X0.60").ratios(0.12) == pytest.approx((0.735294, 2.083333))
    review = stencil_review(_PASTE, Counter(U1=1))
    assert "Trial foil 120 um, 0 openings for review" in review
    # At 150 um the aspect ratio still clears, but the area ratio fails.
    assert "  CHECK U1 1 x 0.250 by 0.600 mm R0 area 0.588 aspect 1.667" in review
    # Long narrow opening fails the width check alone at 120 um.
    narrow = _PASTE.replace("0.25X0.60", "0.18X3.60")
    review = stencil_review(narrow, Counter(U1=1))
    assert "  CHECK U1 1 x 0.180 by 3.600 mm R0 area 0.714 aspect 1.500" in review


def test_rotated_roundrect() -> None:
    rotated = aperture("RoundRect,0.1X0X0X0.3X0.4X-0.5X1X-0.8X0.6X0")
    assert rotated.width == pytest.approx(0.7)
    assert rotated.length == pytest.approx(1.2)
    # Area ~0.831416 mm² and perimeter ~3.628319 mm
    assert rotated.ratios(0.1) == pytest.approx((2.29146, 7), abs=0.0001)


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("MOMM", "MOIN"),
        ("D03", "D01"),
        ("10R,", "10Custom,"),
        ("0.25X", "0X"),
        ("TO.C,U1", "TO.C,U2"),
        ("X12Y-34D03*\n", ""),
        ("D10*", "D12*"),
    ],
)
def test_reject_bad_paste(before: str, after: str) -> None:
    with pytest.raises(ValueError, match=r"[pP]aste"):
        stencil_review(_PASTE.replace(before, after), Counter(U1=1))


def test_slot_recommendations() -> None:
    board = pcbnew.LoadBoard(str(BOARD))
    report = slot_review(board)
    for i in range(1, 5):
        assert f"  CHECK RV{i} 2 x 1.80 by 2.10 mm" in report
    assert "  J2 2 x 0.60 by 1.20 mm" in report
    pad = next(
        p for p in board.FindFootprintByReference("J2").Pads() if p.GetNumber() == "SH"
    )
    pad.SetDrillSize(pcbnew.VECTOR2I(300000, 1200000))
    assert "  CHECK J2 1 x 0.30 by 1.20 mm" in slot_review(board)


def test_visible_legend_size() -> None:
    board = pcbnew.LoadBoard(str(BOARD))
    assert legend_review(board) == [
        "Visible silk fields on staged PCB, 603 total, 0 undersized before plotting."
    ]
    label = board.FindFootprintByReference("U28").Reference()
    label.SetTextThickness(pcbnew.FromMM(0.14))
    assert legend_review(board)[1:] == [
        "  CHECK U28 Reference height 1 mm stroke 0.14 mm"
    ]
    label.SetTextThickness(pcbnew.FromMM(0.15))
    label.SetTextHeight(pcbnew.FromMM(0.9))
    assert legend_review(board)[1:] == [
        "  CHECK U28 Reference height 0.9 mm stroke 0.15 mm"
    ]


def test_standalone_labels() -> None:
    board = pcbnew.BOARD()
    label = pcbnew.PCB_TEXT(board)
    board.Add(label)
    label.SetText("POWER")
    label.SetTextSize(pcbnew.VECTOR2I_MM(0.95, 0.95))
    label.SetTextThickness(pcbnew.FromMM(0.16))
    label.SetLayer(pcbnew.F_Cu)
    assert not board_text_review(board)
    label.SetLayer(pcbnew.F_SilkS)
    assert board_text_review(board) == [
        "  CHECK F.Silkscreen POWER height 0.95 mm stroke 0.16 mm"
    ]
    label.SetTextSize(pcbnew.VECTOR2I_MM(1, 1))
    assert not board_text_review(board)
    label.SetLayer(pcbnew.B_SilkS)
    label.SetTextThickness(pcbnew.FromMM(0.11))
    assert board_text_review(board) == [
        "  CHECK B.Silkscreen POWER height 1 mm stroke 0.11 mm"
    ]


def test_legend_patch_via() -> None:
    board = pcbnew.BOARD()
    patch = pcbnew.PCB_SHAPE(board)
    patch.SetLayer(pcbnew.F_SilkS)
    patch.SetShape(pcbnew.SHAPE_T_RECT)
    patch.SetStart(pcbnew.VECTOR2I_MM(178.5, 96.5))
    patch.SetEnd(pcbnew.VECTOR2I_MM(206.5, 102.5))
    patch.SetFilled(True)  # noqa: FBT003
    board.Add(patch)
    via = pcbnew.PCB_VIA(board)
    via.SetPosition(pcbnew.VECTOR2I_MM(188, 98.2))
    via.SetWidth(pcbnew.FromMM(0.6))
    board.Add(via)
    assert patch_review(board) == [
        "  CHECK front silk rectangle at (178.5, 96.5) mm near via (188.0, 98.2) mm"
    ]
    via.SetPosition(pcbnew.VECTOR2I_MM(188, 95))
    assert not patch_review(board)


def test_via_pitch_review() -> None:
    board = pcbnew.BOARD()
    net = pcbnew.NETINFO_ITEM(board, "T3/txb_drv")
    board.Add(net)
    for x, y in [(194.5, 41.9), (194.05, 41.7)]:
        via = pcbnew.PCB_VIA(board)
        via.SetNet(net)
        via.SetPosition(pcbnew.VECTOR2I_MM(x, y))
        board.Add(via)
    assert via_pitch_review(board) == [
        "Through-via pairs below 0.60 mm pitch: 1",
        (
            "  CHECK via pitch 0.4924 mm T3/txb_drv (194.05, 41.7) to "
            "T3/txb_drv (194.5, 41.9) mm"
        ),
    ]
    via.SetPosition(pcbnew.VECTOR2I_MM(194.5, 41.3))
    assert via_pitch_review(board) == ["Through-via pairs below 0.60 mm pitch: 0"]
