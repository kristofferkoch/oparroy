"""Check the bare-board Kelvin pickups and ADC reservoir on the CI candidate."""

from __future__ import annotations

import pcbnew


def _pads(items: list[pcbnew.BOARD_ITEM]) -> list[tuple[str, str]]:
    return sorted(
        (item.GetParentFootprint().GetReference(), item.GetNumber())
        for item in items
        if isinstance(item, pcbnew.PAD)
    )


def _kelvin(board: pcbnew.BOARD) -> list[str]:
    shunt = board.FindFootprintByReference("R234")
    if not shunt or not shunt.GetDuplicatePadNumbersAreJumpers():
        return ["R234 requires split lands joined by the fitted resistor"]
    # Suppress the component's internal bridges only in a fresh connectivity
    # graph. DRC sees both lands of each termination as electrically common.
    bare = pcbnew.CONNECTIVITY_DATA()
    shunt.SetDuplicatePadNumbersAreJumpers(False)  # noqa: FBT003 — SWIG flag
    try:
        if not bare.Build(board):
            return ["KiCad could not establish bare-board connectivity"]
        return _pickups(shunt, bare)
    finally:
        shunt.SetDuplicatePadNumbersAreJumpers(True)  # noqa: FBT003 — restore jumper model


def _pickups(shunt: pcbnew.FOOTPRINT, bare: pcbnew.CONNECTIVITY_DATA) -> list[str]:
    issues = []
    for number, pin, load in (("1", "8", ("Q13", "3")), ("2", "1", ("U105", "9"))):
        lands = sorted(
            (p for p in shunt.Pads() if p.GetNumber() == number),
            key=lambda pad: pad.GetPosition().y,
        )
        if len(lands) != 2:  # noqa: PLR2004 — force and sense
            issues.append(f"R234.{number} needs two lands")
            continue
        force, sense = lands
        pickup = bare.GetConnectedItems(sense)
        if _pads(pickup) != [("R234", number), ("U102", pin)]:
            issues.append(f"R234.{number} needs an isolated pickup to U102.{pin}")
        if load not in _pads(bare.GetConnectedItems(force)):
            issues.append(
                f"R234.{number} force land does not reach {load[0]}.{load[1]}"
            )
        if any(
            isinstance(t, pcbnew.PCB_VIA) or t.GetLayer() != pcbnew.F_Cu for t in pickup
        ):
            issues.append(f"R234.{number} pickup must stay on F.Cu")
    return issues


def _reservoir(board: pcbnew.BOARD) -> list[str]:
    # Require a direct, short track. A nearby capacitor reached through a
    # pair of vias does not provide the same local charge reservoir.
    capacitor = board.FindFootprintByReference("C61")
    adc = board.FindFootprintByReference("U101")
    if not capacitor or not adc:
        return ["missing C61 or U101"]
    a = capacitor.FindPadByNumber("1")
    b = adc.FindPadByNumber("3")
    if not a or not b:
        return ["missing C61.1 or U101.3"]
    net = "T6/F8_adc_in"
    tracks = [t for t in board.GetTracks() if t.GetNetname() == net]
    if any(
        isinstance(t, pcbnew.PCB_VIA) or t.GetLayer() != pcbnew.F_Cu for t in tracks
    ):
        return [f"{net} must stay on F.Cu"]
    ends = {tuple(p.GetPosition()) for p in (a, b)}
    if a.GetNetname() == b.GetNetname() == net and any(
        t.GetLength() <= pcbnew.FromMM(2)
        and {tuple(t.GetStart()), tuple(t.GetEnd())} == ends
        for t in tracks
    ):
        return []
    return ["C61.1 needs a direct track ≤2 mm to U101.3"]


def measurement_issues(board: pcbnew.BOARD) -> list[str]:
    """Report force/sense shorts, opens and ADC filter placement errors."""
    return _kelvin(board) + _reservoir(board)
