"""Trace GPIO12 to PD1 in the captured board, then stress that ideal path.

Assumptions and missing physical limits: docs/scan-plane.md#swio-power-sweep.
"""

from dataclasses import dataclass
from itertools import permutations

import pytest

from design.ci_board import capture
from oparroy.dsl import Circuit, KiCadLibraries, Net, parse_value

_TILES = range(8)
_RAIL = 3.3


@dataclass(frozen=True)
class _Path:
    tile: int
    root_ohms: float
    leaf_ohms: float

    def cut_current(self, powered: int, *, stuck_high: bool) -> float:
        """Estimate current into a cut rail held at zero, ignoring the PD1 clamp."""
        if powered & (1 << self.tile):
            return 0.0
        source = 0.0 if stuck_high else self.root_ohms
        return _RAIL / (source + self.leaf_ohms)

    def tau_ns(self, extra_pf: float) -> float:
        """Powered leaf, both drivers released, TI typical switch proxy."""
        parallel = 1 / (1 / self.root_ohms + 1 / self.leaf_ohms)
        return parallel * (3 * 17.3 + extra_pf) / 1000


def _pull(board: Circuit, ref: str, signal: Net, rail: Net) -> float:
    pull = board.parts[ref]
    assert pull.pin(1).net is signal
    assert pull.pin(2).net is rail
    assert isinstance(pull.value, str)
    return parse_value(pull.value, family="resistor")


def _trace(board: Circuit, address: int) -> _Path:
    """Follow each actual common pin and its address-selected throw."""
    signal = board.nets["swio"]
    assert board.parts["SUP/U1"].pin(15).net is signal
    root = _pull(board, "SWIO/RUR", signal, board.nets["3V3"])
    selects = {board.nets[f"swio_a{i}"]: 1 << i for i in range(3)}
    for level in range(3):
        (switch,) = (
            pin.part
            for pin in signal.pins
            if pin.number == "4" and pin.part.value == "74LVC1G3157"
        )
        assert len(signal.pins) == (3 if level == 0 else 2)
        assert switch.pin(5).net is board.nets["3V3"]
        assert switch.pin(2).net is board.nets["GND"]
        select = switch.pin(6).net
        assert select is not None
        throw = 1 if address & selects[select] else 3
        branch = switch.pin(throw).net
        assert branch is not None
        signal = branch
    (tile,) = (i for i in _TILES if board.parts[f"T{i}/U1"].pin(18).net is signal)
    assert board.parts[f"T{tile}/TP1"].pin(1).net is signal
    assert len(signal.pins) == 4  # noqa: PLR2004 — throw, test pad, PD1 and pull
    rail = board.nets[f"T{tile}/3V3N"]
    assert board.parts[f"T{tile}/U1"].pin(9).net is rail
    return _Path(tile, root, _pull(board, f"SWIO/RU{tile}", signal, rail))


@pytest.fixture(scope="module")
def paths(kicad_libs: KiCadLibraries) -> list[_Path]:
    board = capture(kicad_libs).flatten()
    return [_trace(board, address) for address in _TILES]


def test_selected_pull_survives_every_power_cut(paths: list[_Path]) -> None:
    for address, path in enumerate(paths):
        assert path.tile == address
        for powered in range(256):
            cut = not powered & (1 << address)
            assert path.cut_current(powered, stuck_high=False) == pytest.approx(
                3.3 / 14700 if cut else 0.0
            )
            assert path.cut_current(powered, stuck_high=True) == pytest.approx(
                3.3 / 10000 if cut else 0.0
            )


def test_added_load_slows_passive_turnaround(paths: list[_Path]) -> None:
    for path in paths:
        assert path.tau_ns(0) == pytest.approx(165.94, abs=0.01)
        assert path.tau_ns(50) == pytest.approx(325.80, abs=0.01)


def test_select_skew_reaches_unpowered_intermediate_leaves(paths: list[_Path]) -> None:
    # Power only the old and new endpoints. Each changing bit moves once.
    orders = hazardous = 0
    for old in _TILES:
        for new in _TILES:
            if old == new:
                continue
            powered = (1 << old) | (1 << new)
            changes = [mask for mask in (1, 2, 4) if (old ^ new) & mask]
            for order in permutations(changes):
                orders += 1
                address = old
                reached = []
                for bit in order:
                    address ^= bit
                    path = paths[address]
                    if path.cut_current(powered, stuck_high=False) > 0:
                        reached.append(path.tile)
                assert address == new
                assert len(reached) == len(changes) - 1
                hazardous += bool(reached)
    # 24 one-bit moves, two orders per two-bit move, six per three-bit move.
    assert (orders, hazardous) == (120, 96)
