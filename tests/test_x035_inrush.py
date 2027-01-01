"""Check the cold-plug and discharge model against independent limits."""

import math
import shutil
from dataclasses import replace

import pytest

from design.ci_board import capture
from oparroy.dsl import KiCadLibraries

pytest.importorskip("pcbnew")
from design.x035_full import capture as x035_capture
from design.x035_inrush import Cycle, Rails, margins, rails, simulate

pytestmark = [
    pytest.mark.heavy,
    pytest.mark.skipif(shutil.which("ngspice") is None, reason="ngspice missing"),
]


@pytest.fixture(scope="module")
def banks(kicad_libs: KiCadLibraries) -> Rails:
    return rails(x035_capture(kicad_libs), capture(kicad_libs, tlv1117lv=True))


def test_discharge(banks: Rails) -> None:
    assert banks.inlet_f == pytest.approx(10e-6)
    assert banks.bulk_f == pytest.approx(31e-6)
    floating = simulate(banks, Cycle())
    # No cut load, bleed or injection. The isolated bank should retain its charge.
    assert floating["residual_v"] == pytest.approx(floating["plug_tile_v"], abs=1e-4)
    assert margins(banks, floating)[1] < 0
    case = Cycle(injected_a=321e-6, bleed_siemens=1 / 250)
    result = simulate(banks, case)
    # Independent RC prediction with a constant injected current.
    asymptote = case.injected_a / case.bleed_siemens
    tau = banks.tiles[0].farads / case.bleed_siemens
    expected = asymptote + (result["plug_tile_v"] - asymptote) * math.exp(
        -case.cut_s / tau
    )
    assert result["residual_v"] == pytest.approx(expected, abs=1e-4)
    rail, discharge = margins(banks, result)
    assert rail < 0 < discharge
    assert result["rail_2ms_v"] > banks.floor_v
    assert result["restart_peak_a"] == pytest.approx(case.source_a, abs=1e-5)


def test_source_and_gate_limits(banks: Rails) -> None:
    case = Cycle(bleed_siemens=1 / 250, injected_a=321e-6, ramp_s=0.01, limit_a=0.05)
    one = simulate(banks, case)
    assert min(margins(banks, one)) > 0
    assert one["plug_peak_a"] < case.source_a
    assert one["restart_peak_a"] < case.source_a
    together = simulate(banks, replace(case, simultaneous=True))
    assert margins(banks, together)[0] < 0
    weak = simulate(banks, replace(case, source_a=0.1))
    assert weak["plug_rail_v"] < banks.floor_v
