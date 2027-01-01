"""Read the X035 measurement routes back without the shunt's internal bridges."""

import json
from pathlib import Path

import pytest

pcbnew = pytest.importorskip("pcbnew")

from boards.ci import x035_local  # noqa: E402
from boards.ci.measurement import measurement_issues  # noqa: E402
from design import x035_full  # noqa: E402


@pytest.mark.heavy
def test_kelvin_pickup_requires_intact_copper(tmp_path: Path) -> None:
    path = x035_full.generate(tmp_path)
    refs = {
        key: ref
        for ref, key in json.loads(path.with_suffix(".json").read_text()).items()
    }
    placement = pcbnew.LoadBoard(str(path))
    x035_local.route(placement, refs)
    assert pcbnew.SaveBoard(str(path), placement, aSkipSettings=True)
    board = pcbnew.LoadBoard(str(path))
    assert not measurement_issues(board, refs)

    amplifier = board.FindFootprintByReference(refs["T6/FI1/UIM"])
    pickup = amplifier.FindPadByNumber("8").GetPosition()
    (trace,) = (
        item for item in board.GetTracks() if pickup in (item.GetStart(), item.GetEnd())
    )
    # RemoveNative avoids Remove's thisown=1 capsule drain:
    # https://github.com/swig/swig/issues/3600
    board.RemoveNative(trace)
    shunt = refs["T6/FI1/RSH"]
    assert any(
        f"{shunt}.1 needs an isolated pickup" in issue
        for issue in measurement_issues(board, refs)
    )
    assert board.FindFootprintByReference(shunt).GetDuplicatePadNumbersAreJumpers()
