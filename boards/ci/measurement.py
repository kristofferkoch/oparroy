"""Check the bare-board Kelvin pickups and ADC reservoir on the CI candidate."""

from __future__ import annotations

from dataclasses import dataclass

import pcbnew


@dataclass(frozen=True)
class _Targets:
    shunt: str
    amplifier: str
    switch: tuple[str, str]
    supply: tuple[str, str]
    reservoir: str
    adc: str


_LEGACY = _Targets("R234", "U102", ("Q13", "3"), ("U105", "9"), "C61", "U101")


def _pads(items: list[pcbnew.BOARD_ITEM]) -> list[tuple[str, str]]:
    return sorted(
        (item.GetParentFootprint().GetReference(), item.GetNumber())
        for item in items
        if isinstance(item, pcbnew.PAD)
    )


def _kelvin(board: pcbnew.BOARD, targets: _Targets) -> list[str]:
    shunt = board.FindFootprintByReference(targets.shunt)
    if not shunt or not shunt.GetDuplicatePadNumbersAreJumpers():
        return [f"{targets.shunt} requires split lands joined by the fitted resistor"]
    # Suppress the component's internal bridges only in a fresh connectivity
    # graph. DRC sees both lands of each termination as electrically common.
    bare = pcbnew.CONNECTIVITY_DATA()
    shunt.SetDuplicatePadNumbersAreJumpers(False)  # noqa: FBT003 — SWIG flag
    try:
        if not bare.Build(board):
            return ["KiCad could not establish bare-board connectivity"]
        return _pickups(shunt, bare, targets)
    finally:
        shunt.SetDuplicatePadNumbersAreJumpers(True)  # noqa: FBT003 — restore jumper model


def _pickups(
    shunt: pcbnew.FOOTPRINT, bare: pcbnew.CONNECTIVITY_DATA, targets: _Targets
) -> list[str]:
    issues = []
    for number, pin, load in (
        ("1", "8", targets.switch),
        ("2", "1", targets.supply),
    ):
        lands = sorted(
            (p for p in shunt.Pads() if p.GetNumber() == number),
            key=lambda pad: pad.GetPosition().y,
        )
        if len(lands) != 2:  # noqa: PLR2004 — force and sense
            issues.append(f"{targets.shunt}.{number} needs two lands")
            continue
        force, sense = lands
        pickup = bare.GetConnectedItems(sense)
        if _pads(pickup) != sorted([(targets.shunt, number), (targets.amplifier, pin)]):
            issues.append(
                f"{targets.shunt}.{number} needs an isolated pickup "
                f"to {targets.amplifier}.{pin}"
            )
        if load not in _pads(bare.GetConnectedItems(force)):
            issues.append(
                f"{targets.shunt}.{number} force land does not reach "
                f"{load[0]}.{load[1]}"
            )
        if any(
            isinstance(t, pcbnew.PCB_VIA) or t.GetLayer() != pcbnew.F_Cu for t in pickup
        ):
            issues.append(f"{targets.shunt}.{number} pickup must stay on F.Cu")
    return issues


def _reservoir(board: pcbnew.BOARD, targets: _Targets) -> list[str]:
    # Require a direct, short track. A nearby capacitor reached through a
    # pair of vias does not provide the same local charge reservoir.
    capacitor = board.FindFootprintByReference(targets.reservoir)
    adc = board.FindFootprintByReference(targets.adc)
    if not capacitor or not adc:
        return [f"missing {targets.reservoir} or {targets.adc}"]
    a = capacitor.FindPadByNumber("1")
    b = adc.FindPadByNumber("3")
    if not a or not b:
        return [f"missing {targets.reservoir}.1 or {targets.adc}.3"]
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
    return [f"{targets.reservoir}.1 needs a direct track ≤2 mm to {targets.adc}.3"]


def measurement_issues(
    board: pcbnew.BOARD, refs: dict[str, str] | None = None
) -> list[str]:
    """Read X035 capture paths from refs, or check the archived V003 layout."""
    targets = _LEGACY
    if refs is not None:
        targets = _Targets(
            refs["T6/FI1/RSH"],
            refs["T6/FI1/UIM"],
            (refs["Xswitch6"], "5")
            if "Xswitch6" in refs
            else (refs["T6/FI1/QPW"], "3"),
            (refs["T6/CORE/U1"], "6"),
            refs["T6/FI1/CFC"],
            refs["T6/FI1/UAD"],
        )
    return _kelvin(board, targets) + _reservoir(board, targets)
