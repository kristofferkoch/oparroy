"""Trace the RP2040 programmer through the fitted throws on the saved PCB."""

import json
import re
import shutil
import subprocess
from functools import partial
from pathlib import Path

import pytest

pcbnew = pytest.importorskip("pcbnew")
from boards.ci import (  # noqa: E402
    bypass,
    coupling,
    emc,
    score,
    x035_jig,
    x035_local_route,
    x035_program_route,
    x035_reset_route,
)

Pads = dict[str, dict[int, str]]


def _boot(pads: Pads) -> None:
    assert pads["SW9"] == {1: "usb_boot", 2: "GND"}
    assert pads["TP96"][1] == pads["SW9"][1]
    assert pads["TP97"][1] == pads["SW9"][2]
    assert pads["R80"] == {1: pads["U39"][56], 2: "usb_boot"}
    assert pads["R81"] == {1: "SUP/qspi_ss", 2: "3V3"}
    assert pads["U39"][56] == pads["R81"][1]


def _paths(pads: Pads, targets: list[str]) -> None:
    assert [pads["U39"][i] for i in (13, 14, 15)] == [
        "prog_request",
        "prog_clock",
        "prog_data",
    ]
    assert pads["U128"][2] == "GND"
    assert pads["U128"][5] == "3V3"
    assert pads["R334"] == {1: pads["U39"][13], 2: "GND"}
    assert pads["R333"] == {1: pads["U128"][4], 2: pads["TP3"][1]}
    assert pads["R1"] == {1: pads["TP3"][1], 2: "GND"}
    assert pads["C171"] == {1: "3V3", 2: "GND"}
    for address in range(8):
        for oe, request in ((0, 0), (1, 0), (1, 1), (0, 1)):
            levels = {"GND": 0, "oe_n": oe, pads["U39"][13]: request}
            for i in range(3):
                levels[pads[f"TP{103 + i}"][1]] = (address >> i) & 1
            gate = pads["U128"]
            levels[pads["TP3"][1]] = levels[gate[1 if levels[gate[6]] else 3]]
            edges = []
            for ref in [*range(1, 10), *range(41, 48)]:
                switch = pads[f"U{ref}"]
                edges.append((switch[4], switch[1 if levels[switch[6]] else 3]))
            for i, pin in enumerate((1, 28)):
                link = pads[f"R{331 + i}"]
                assert link == {1: pads["U39"][14 + i], 2: pads[f"TP{i + 1}"][1]}
                reached = {link[2]}
                for _ in range(len(edges)):
                    for a, b in edges:
                        if a in reached or b in reached:
                            reached.update((a, b))
                found = [j for j, t in enumerate(targets) if pads[t][pin] in reached]
                assert found == ([address] if request and not oe else []), (
                    address,
                    pin,
                    oe,
                    request,
                )


def _reset_masks(pads: Pads, targets: list[str], indices: list[int]) -> None:
    """Shift a complete frame through the actual 595 chain, then sink PC3."""
    if "U129" in pads:
        driver = pads["U129"]
        assert driver[9] == "GND"
        assert not driver[10]
        switches = [(driver[p], driver[19 - p]) for p in range(1, 9)]
    else:
        switches = []
        for i in range(8):
            fet = pads[f"Q{17 + i}"]
            assert fet[2] == "GND"
            assert pads[f"R{335 + i}"] == {1: fet[1], 2: "GND"}
            switches.append((fet[1], fet[3]))
    net = "sdo"
    parallel = []
    stages = [f"U{i}" for i in (17, 18, 19, *range(22, 30))]
    for _ in stages:
        (stage,) = [pads[k] for k in stages if pads[k][14] == net]
        assert stage[13] == "oe_n"
        parallel.extend(stage[p] for p in (15, 1, 2, 3, 4, 5, 6, 7))
        net = stage[9]
    for i, t in enumerate(targets):
        assert pads[t][8] == pads[f"TP{12 + i * 11}"][1] == f"T{i}_reset"
    for mask in range(256):
        frame = [False] * 104
        for i, index in enumerate(indices):
            frame[index] = bool(mask & (1 << i))
        values = dict(zip(parallel, frame[::-1][: len(parallel)], strict=True))
        for disabled in (False, True):
            sinks = {drain for gate, drain in switches if not disabled and values[gate]}
            expected = {pads[t][8] for i, t in enumerate(targets) if mask & (1 << i)}
            assert sinks == (set() if disabled else expected), mask


def _reset_trial(
    board: pcbnew.BOARD, pads: Pads, targets: list[str], scan: str
) -> None:
    if "U129" in pads:
        parts = {"U129": "TBD62083AFNG"}
        ref, pin = "U129", 18
    else:
        parts = {f"Q{i + 17}": "2N7002" for i in range(8)}
        parts.update({f"R{i + 335}": "47k" for i in range(8)})
        ref, pin = "Q17", 3
    for name, value in parts.items():
        chip = board.FindFootprintByReference(name)
        assert chip.GetValue() == value
        assert not chip.IsDNP()
    assert all(not pads["U39"][i] for i in (11, 12, *range(35, 42)))
    indices = [
        int(re.findall(rf"unsigned t{i}_reset_assert = (\d+)U;", scan)[0])
        for i in range(8)
    ]
    _reset_masks(pads, targets, indices)
    with pytest.raises(AssertionError):
        _reset_masks(
            {**pads, ref: {**pads[ref], pin: pads[targets[1]][8]}},
            targets,
            indices,
        )
    with pytest.raises(AssertionError):
        _reset_masks(pads, targets, indices[::-1])
    box = pcbnew.BOX2I(pcbnew.VECTOR2I_MM(45, 80), pcbnew.VECTOR2I_MM(27, 20))
    signals = {net for name in parts for net in pads[name].values()} - {"GND", ""}
    assert len(signals) == 16  # noqa: PLR2004
    for track in board.GetTracks():
        if track.GetNetname() in signals:
            assert not track.HitTest(box, False)  # noqa: FBT003


def _verify_resets(
    board: pcbnew.BOARD, pads: Pads, targets: list[str], scan: str, population: str
) -> None:
    _reset_trial(board, pads, targets, scan)
    if population in {"local", "returns"}:
        with pytest.raises(AssertionError):
            _reset_trial(
                board, {**pads, "R335": {1: pads["Q18"][1], 2: "GND"}}, targets, scan
            )
        with pytest.raises(AssertionError):
            _reset_trial(
                board,
                {**pads, "Q17": {**pads["Q17"], 2: pads["Q18"][1]}},
                targets,
                scan,
            )


@pytest.mark.heavy
@pytest.mark.parametrize("population", ["program", "reset", "local", "returns"])
def test_programmer(tmp_path: Path, population: str) -> None:
    generate = {
        "reset": x035_reset_route.generate,
        "local": x035_local_route.generate,
        "returns": partial(x035_local_route.generate, returns=True),
        "program": x035_program_route.generate,
    }[population]
    _check_programmer(generate(tmp_path), population)


def _check_programmer(path: Path, population: str) -> None:
    tmp_path = path.parent
    board = pcbnew.LoadBoard(str(path))
    gpio = (tmp_path / "x035_program.hpp").read_text()
    for pin, name in enumerate(("request", "clock", "data"), 10):
        assert f"unsigned {name} = {pin}U;" in gpio
    scan = (tmp_path / "x035_scan.hpp").read_text()
    for bit, index in enumerate((96, 101, 54)):
        assert f"unsigned swio_a{bit} = {index}U;" in scan
    assert "BOOTSEL" in {
        item.GetText()
        for item in board.GetDrawings()
        if isinstance(item, pcbnew.PCB_TEXT) and item.GetLayer() == pcbnew.F_SilkS
    }
    refs = {
        key: ref
        for ref, key in json.loads(path.with_suffix(".json").read_text()).items()
    }
    assert x035_jig.jig_clearance(board, refs) >= 1.25  # noqa: PLR2004
    pads = {
        fp.GetReference(): {
            int(p.GetNumber()): p.GetNetname()
            for p in fp.Pads()
            if p.GetNumber().isdigit()
        }
        for fp in board.GetFootprints()
    }
    targets = [refs[f"T{i}/CORE/U1"] for i in range(8)]
    for i, t in enumerate(targets):
        assert pads[f"R{323 + i}"] == {1: pads[t][1], 2: "GND"}
    for ref, value in {
        "R80": "1k",
        "R81": "10k",
        "R331": "27",
        "R332": "27",
        "R333": "1k",
        "R334": "10k",
        "R1": "10k",
        **{f"R{i}": "10k" for i in range(323, 331)},
    }.items():
        assert board.FindFootprintByReference(ref).GetValue() == value
    if population != "program":
        _verify_resets(board, pads, targets, scan, population)
    _boot(pads)
    _paths(pads, targets)
    for ref, pin, net in (
        ("U128", 1, "prog_request"),
        ("U47", 1, pads[targets[6]][28]),
    ):
        with pytest.raises(AssertionError):
            _paths({**pads, ref: {**pads[ref], pin: net}}, targets)
    with pytest.raises(AssertionError):
        _boot({**pads, "SW9": {1: pads["U39"][56], 2: "GND"}})
    cli = shutil.which("kicad-cli")
    assert cli
    report = tmp_path / "drc.json"
    subprocess.run(  # noqa: S603
        [cli, "pcb", "drc", "--format", "json", "-o", str(report), str(path)],
        check=True,
    )
    result = json.loads(report.read_text())
    assert not result["violations"]
    assert not result["unconnected_items"]
    x035_jig.check_jig_paths(board, refs)
    assert not score.via_land_conflicts(board)
    returns = emc.screen_x035(board)
    assert {"prog_clock", "prog_data", "prog_request", "prog_grant"} <= set(
        returns["nets"]
    )
    assert not returns["incomplete"]
    if population != "program":
        _reset_returns(returns)
        if population == "local":
            assert returns["violations"] <= 39  # noqa: PLR2004
        elif population == "returns":
            assert returns["violations"] <= 12  # noqa: PLR2004
            _unfit_returns(pcbnew.LoadBoard(str(path)), refs)
    else:
        assert not returns["violations"]

    assert not coupling.coupling_issues(board)
    osc = bypass.oscillator_screen(board, {ref: key for key, ref in refs.items()})
    assert not osc["nearby_pads"]
    hits = osc["intrusions"]
    assert isinstance(hits, list)
    assert not [hit for hit in hits if hit["near_pad_group_or_trace"]]


def _unfit_returns(board: pcbnew.BOARD, refs: dict[str, str]) -> None:
    """Reproduce all remote transfers with the trial capacitor sites empty."""
    for i in range(18):
        cap = board.FindFootprintByReference(refs[f"Zreturn{i:02}"])
        assert cap.GetLayer() == pcbnew.F_Cu
        assert cap.GetValue() == "100n"
        assert not cap.IsDNP()
        cap.SetDNP(True)  # noqa: FBT003
    assert emc.screen_x035(board)["violations"] == 39  # noqa: PLR2004


def _reset_returns(report: emc.ReturnReport) -> None:
    """Keep the control clean and cap the trial's unresolved transfer count."""
    nets = {name for i in range(8) for name in (f"T{i}/RESET_ASSERT", f"T{i}_reset")}
    assert nets <= set(report["nets"])
    assert not report["plane_crossings"]
    distant = [t for t in report["transfers"] if t["too_far"]]
    assert all(t["net"] in nets for t in distant)
    assert report["violations"] == len(distant)
    # Regression ceiling only. The CLI still fails on every distant transfer.
    assert len(distant) <= 92  # noqa: PLR2004


def test_reset_return_scope() -> None:
    """Reject a missing bank, a new control failure and more reset misses."""
    nets = [name for i in range(8) for name in (f"T{i}/RESET_ASSERT", f"T{i}_reset")]
    report: emc.ReturnReport = {
        "nets": nets,
        "incomplete": [],
        "stitched_bridges": [],
        "plane_crossings": [],
        "transfers": [{"net": "T0_reset", "too_far": True}],
        "transfer_limit_mm": 5.0,
        "violations": 1,
    }
    _reset_returns(report)
    with pytest.raises(AssertionError):
        _reset_returns({**report, "nets": nets[1:]})
    with pytest.raises(AssertionError):
        _reset_returns({**report, "transfers": [{"net": "commit", "too_far": True}]})
    with pytest.raises(AssertionError):
        _reset_returns(
            {**report, "transfers": report["transfers"] * 93, "violations": 93}
        )
