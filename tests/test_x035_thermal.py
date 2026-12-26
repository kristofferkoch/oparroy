"""Thermal network controls on a small synthetic four-layer coupon."""

import numpy as np
import pytest

from boards.ci import x035_thermal as thermal
from boards.ci.x035_power import Corner, temperature
from design.x035_operating import Budget, Load


def test_copper_and_cooling(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(thermal, "_WIDTH", 8)
    monkeypatch.setattr(thermal, "_HEIGHT", 8)
    pad = ((4.0, 4.0), (1.0, 1.0))
    masks = [np.full((160, 160), 255, dtype=np.uint8) for _ in range(4)]
    geo = thermal.Geometry(masks, [(4.0, 4.0, 0.3)], [pad] * 4)
    config = thermal.Cooling(pixels=5)
    response = thermal.solve(geo, config)
    assert np.isfinite(response.rise).all()
    assert response.at((4.0, 4.0)) > response.at((0.0, 0.0))
    assert (
        thermal.solve(geo, thermal.Cooling(h_w_m2k=6, pixels=5)).board_k_w
        > response.board_k_w
    )
    assert (
        thermal.solve(geo, thermal.Cooling(plating_um=0, pixels=5)).board_k_w
        > response.board_k_w
    )
    for mask in masks:
        mask.fill(0)
    assert thermal.solve(geo, config).board_k_w > response.board_k_w
    with pytest.raises(ValueError, match="positive"):
        thermal.solve(geo, thermal.Cooling(pixels=0))


def test_junction_budget() -> None:
    load = Budget([Load("SUP/U1", "combined", 300)])
    corner = Corner(40, 5.25, 3.2)
    influence = {"SUP/U1": 2.0, "Uin": 0.0}
    trial = temperature(load, corner, 42, influence)
    assert trial["loss_w"] == pytest.approx(0.3 * 2.05 + 0.011 * 5.25)
    assert trial["junction_c"] == pytest.approx(40 + 54 * trial["loss_w"] + 1.92)
    assert temperature(load, corner, 120, influence)["margin_k"] < 0
