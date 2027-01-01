"""Replay the 1 MHz scan candidate separately from the protected control."""

import argparse
import json
from pathlib import Path

import pcbnew

from boards.ci import x035_copper, x035_efuse_route, x035_integrated_route, x035_route
from design import x035_delay, x035_local, x035_program
from oparroy.dsl import KiCadLibraries

ROOT = Path(__file__).with_name("candidates")


def placed(directory: Path) -> Path:
    """Emit the delayed variant with the retained bank placements and power fanout."""
    libs = KiCadLibraries.from_env()
    _, sites = x035_efuse_route.placement(libs)
    sites.update(json.loads((ROOT / "x035-delay.json").read_text()))
    # Pad 1 faces the bottom edge even on the rotated lower row.
    for key in (
        "Dpower",
        "Dfault",
        *(f"T{i}/SL1/{d}" for i in range(8) for d in ("Dd", "Dp", "Du", "Dw")),
    ):
        x, y, _ = sites[key]
        sites[key] = (x, y, 90)
    path = x035_program.emit(
        directory, x035_delay.capture(libs), sites, "boards.ci.x035_delay_route"
    )
    refs = {v: k for k, v in json.loads(path.with_suffix(".json").read_text()).items()}
    x035_local.clear_label(path, refs["XidleSink7"])
    x035_route.route(
        path,
        led_returns=(("T6/SL1/Dp", -1), ("T6/SL1/Dw", -0.5), ("T7/SL1/Dw", -1)),
        extra_returns=x035_integrated_route.return_offsets()
        | {"Zref4": ((0, 1), (0, 1))},
    )
    return path


def signals() -> str:
    """Replace complete signal nets and add the new plane drops."""
    changes = (ROOT / "x035-delay.txt").read_text()
    names = {b.splitlines()[0] for b in changes.split("@ ")[1:]}
    return (
        "".join(
            "@ " + b
            for b in x035_efuse_route.signals().split("@ ")[1:]
            if b.splitlines()[0] not in names
        )
        + changes
    )


def finish(path: Path) -> Path:
    """Check both hashes and apply routed copper and legends."""
    snapshot = path.with_suffix(".routes")
    snapshot.write_text(signals())
    x035_copper.replay(
        path,
        snapshot,
        "df2a3211344bbb850af8292312cef15fe4f0aa44855bd95fdc0668b932ff6cb7",
        "7e14c0d15634a3aa06b702f485b1571eeb9094340083486fcbf83447f8593fc7",
        outer_ground=True,
    )
    x035_integrated_route.identify(path)
    x035_efuse_route.legend(path)
    return path


def generate(directory: Path) -> Path:
    """Generate the complete 1 MHz candidate."""
    return finish(placed(directory))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    # Seed only the standalone process. KiCad sorts items by UUID on save.
    pcbnew.KIID.SeedGenerator(35)
    generate(parser.parse_args().directory)
