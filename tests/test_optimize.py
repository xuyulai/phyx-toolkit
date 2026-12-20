import itertools
import math

import numpy as np

from phyx_shield.models.optimize import (
    EnergyRequirement, LayerBound, optimize_multi_energy, optimize_single_energy, target_backcalc,
)
from phyx_shield.models.shielding import Coating, Layer, compute_shielding_percent


def _coatings():
    s1 = Coating(name="S1", density_g_cm3=4.8955, composition_label="0.85Bi2O3+0.15C2H3Cl",
                 lac={80: 10.6621, 100: 24.0132, 130: 12.0, 150: 7.46})
    s3 = Coating(name="S3", density_g_cm3=2.16, composition_label="0.45La2O3+0.55C2H3Cl",
                 lac={80: 3.5, 100: 5.0, 130: 2.8, 150: 2.0})
    return {"S1": s1, "S3": s3}


PRICES = {"Bi2O3": 120.0, "C2H3Cl": 8.0, "La2O3": 45.0}


def test_backcalc_hits_target_exactly():
    coatings = _coatings()
    layers = [Layer("S1", 0.6), Layer("S3", 0.5)]
    r = target_backcalc(coatings, layers, 130, 85.0)
    assert r.ok
    new_layers = [Layer(l.coating, d) for l, d in zip(layers, r.thicknesses_mm)]
    shielded = compute_shielding_percent(coatings, new_layers, 130).shielding_pct
    assert math.isclose(shielded, 85.0, abs_tol=1e-6)


def test_single_energy_min_cost_matches_grid_search():
    coatings = _coatings()
    r = optimize_single_energy(coatings, ["S1", "S3"], 130, "minCostForTarget", PRICES,
                                target_pct=90.0, bounds=[LayerBound(0, 10), LayerBound(0, 10)])
    assert r.ok
    grid = np.linspace(0, 10, 101)
    best = None
    mu1, mu3 = coatings["S1"].lac[130] / 10, coatings["S3"].lac[130] / 10
    for d1, d3 in itertools.product(grid, grid):
        if mu1 * d1 + mu3 * d3 >= -math.log(1 - 0.90) - 1e-6:
            cost = d1 * coatings["S1"].density_g_cm3 * 0.85 * PRICES["Bi2O3"] + d1 * coatings["S1"].density_g_cm3 * 0.15 * PRICES["C2H3Cl"] \
                 + d3 * coatings["S3"].density_g_cm3 * 0.45 * PRICES["La2O3"] + d3 * coatings["S3"].density_g_cm3 * 0.55 * PRICES["C2H3Cl"]
            if best is None or cost < best:
                best = cost
    assert r.raw_material_cost_per_m2 <= best + 1e-3  # exact LP optimum must not exceed the coarse grid's best


def test_multi_energy_reports_binding_constraint():
    coatings = _coatings()
    r = optimize_multi_energy(coatings, ["S1", "S3"], [EnergyRequirement(80, 90.0), EnergyRequirement(130, 85.0)],
                               PRICES, bounds=[LayerBound(0, 10), LayerBound(0, 10)])
    assert r.ok
    assert "130 keV" in r.binding_constraints
    assert r.achieved_shielding_pct[130] >= 85.0 - 1e-6
    assert r.achieved_shielding_pct[80] >= 90.0 - 1e-6
