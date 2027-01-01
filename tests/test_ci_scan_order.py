"""Exercise placement comparisons without writing a KiCad board."""

import json
from itertools import permutations
from pathlib import Path

import pytest

pcbnew = pytest.importorskip("pcbnew")

from boards.ci.scan_order import (  # noqa: E402
    Chain,
    crosses,
    estimate,
    layout,
    length,
    tree,
    trial_positions,
)

_CI = Path(__file__).parents[1] / "boards/ci"
_MAP = json.loads((_CI / "placement-map.json").read_text())


def test_serial_optimum_preserves_observe_suffix() -> None:
    chain = Chain(
        (0, 0),
        (4, 0),
        {
            "A": ((20, 1), (18, 0)),
            "B": ((8, 1), (15, 0)),
            "X": ((1, 0), (2, 0)),
            "Y": ((13, 0), (5, 0)),
        },
        frozenset(("A", "B")),
    )

    def distance(order: tuple[str, ...]) -> float:
        return sum(map(length, chain.edges(order)))

    valid = [a + b for a in permutations("AB") for b in permutations("XY")]
    assert chain.shortest() == min(valid, key=distance)
    assert distance(chain.shortest()) > min(map(distance, permutations("ABXY")))


def test_multidrop_and_intersections() -> None:
    assert crosses(((0, 0), (2, 2)), ((0, 2), (2, 0)))
    assert not crosses(((0, 0), (2, 2)), ((2, 2), (3, 0)))
    assert not crosses(((0, 0), (1, 1)), ((2, 2), (3, 3)))
    assert tree([(0, 0), (3, 0), (1, 0), (3, 0)]) == [
        ((0, 0), (1, 0)),
        ((1, 0), (3, 0)),
    ]


@pytest.mark.heavy
def test_compare_scan_groups() -> None:
    board = pcbnew.LoadBoard(str(_CI / "oparroy-ci.kicad_pcb"))
    baseline = layout(board, _MAP)
    trial_positions(board, json.loads((_CI / "candidates/scan-moves.json").read_text()))
    trial = layout(board, _MAP)
    assert trial.chain.start == baseline.chain.start
    assert trial.chain.stages["AUX0"] != baseline.chain.stages["AUX0"]
    order = trial.chain.shortest()
    plain = estimate(trial, order)
    result = estimate(trial, order, steps=150)
    assert result == estimate(trial, order, steps=150)
    assert result.serial_mm < estimate(baseline, baseline.order).serial_mm
    assert result.crossings < plain.crossings
    for observe in (True, False):
        keys = [key for key in trial.slots if key.startswith("OBS") == observe]
        assert sorted(result.signals[k] for k in keys) == sorted(
            baseline.slots[k][0] for k in keys
        )


def test_reject_collision() -> None:
    board = pcbnew.LoadBoard(str(_CI / "oparroy-ci.kicad_pcb"))
    with pytest.raises(ValueError, match="overlaps"):
        trial_positions(board, {"U8": (192, 73, 0)})


def test_reject_edge() -> None:
    board = pcbnew.LoadBoard(str(_CI / "oparroy-ci.kicad_pcb"))
    with pytest.raises(ValueError, match="outside usable"):
        trial_positions(board, {"U8": (0, 0, 0)})


def test_reject_broken_link() -> None:
    board = pcbnew.LoadBoard(str(_CI / "oparroy-ci.kicad_pcb"))
    board.FindFootprintByReference("U13").FindPadByNumber("14").SetNet(
        board.FindNet("GND")
    )
    with pytest.raises(ValueError, match="incomplete"):
        layout(board, _MAP)
