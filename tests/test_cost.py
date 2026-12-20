import math

from phyx_shield.models.cost import AuxMaterial, ProductionParams, parse_composition, scheme_cost, unique_materials
from phyx_shield.models.shielding import Coating, Layer


def _coatings():
    s1 = Coating(name="S1", density_g_cm3=4.8955, composition_label="0.87Bi+0.13C2H3Cl")
    return {"S1": s1}


def _compositions(coatings):
    return {name: parse_composition(c.composition_label) for name, c in coatings.items()}


def test_double_layer_costs_exactly_twice_single_layer():
    coatings = _coatings()
    compositions = _compositions(coatings)
    prices = {"Bi": 300.0, "C2H3Cl": 8.0}
    prod = ProductionParams(width_m=1.2, length_m=100, loss_pct=3, processing_fee_per_kg=5,
                             shipping_fee_per_kg=2, labor_fee_per_batch=800, fixed_fee_per_batch=600)
    aux = [AuxMaterial(name="DOTP", price=10, unit="kg")]

    single = scheme_cost(coatings, compositions, [Layer("S1", 0.65)], prices, aux, prod)
    double = scheme_cost(coatings, compositions, [Layer("S1", 0.65), Layer("S1", 0.65)], prices, aux, prod)

    assert math.isclose(double.total_weight_kg, 2 * single.total_weight_kg)
    assert math.isclose(double.raw_material_cost, 2 * single.raw_material_cost)
    assert math.isclose(double.shipping_cost, 2 * single.shipping_cost)  # shipping scales with weight too
    # Fixed fee and labor are flat per-batch amounts -- they do NOT double
    assert double.fixed_fee == single.fixed_fee == 600
    assert double.labor_cost == single.labor_cost == 800


def test_total_cost_equals_sum_of_components():
    coatings = _coatings()
    compositions = _compositions(coatings)
    prices = {"Bi": 300.0, "C2H3Cl": 8.0}
    prod = ProductionParams(width_m=1.0, length_m=50, loss_pct=0, processing_fee_per_kg=3,
                             shipping_fee_per_kg=1.5, labor_fee_per_batch=400, fixed_fee_per_batch=200)
    r = scheme_cost(coatings, compositions, [Layer("S1", 0.5)], prices, [AuxMaterial("x", 5, "kg")], prod)
    assert math.isclose(r.total_cost, r.raw_material_cost + r.processing_cost + r.aux_cost + r.shipping_cost + r.labor_cost + r.fixed_fee)


def test_weight_matches_areal_density_times_area():
    coatings = _coatings()
    compositions = _compositions(coatings)
    prod = ProductionParams(width_m=1.0, length_m=100, loss_pct=0, processing_fee_per_kg=0, fixed_fee_per_batch=0)
    r = scheme_cost(coatings, compositions, [Layer("S1", 0.65)], {"Bi": 1.0, "C2H3Cl": 1.0}, [], prod)
    expected_sigma_kg_m2 = 4.8955 * 0.65  # density(g/cm3) * thickness(mm) = kg/m^2, see cost.py docstring
    assert math.isclose(r.layers[0].sigma_kg_m2, expected_sigma_kg_m2, rel_tol=1e-9)
    assert math.isclose(r.total_weight_kg, expected_sigma_kg_m2 * prod.area_m2, rel_tol=1e-9)


def test_missing_price_marks_scheme_not_ok():
    coatings = _coatings()
    compositions = _compositions(coatings)
    prod = ProductionParams()
    r = scheme_cost(coatings, compositions, [Layer("S1", 0.6)], {"Bi": 300.0}, [], prod)  # C2H3Cl price missing
    assert not r.ok
    assert "S1" in r.missing_coatings


def test_unique_materials_preserves_first_seen_order():
    compositions = {"S1": parse_composition("0.87Bi+0.13C2H3Cl"), "S2": parse_composition("0.45Gd2O3+0.55C2H3Cl")}
    assert unique_materials(compositions) == ["Bi", "C2H3Cl", "Gd2O3"]


def test_aux_unit_modes():
    coatings = _coatings()
    compositions = _compositions(coatings)
    prod = ProductionParams(width_m=1.0, length_m=10, loss_pct=0, processing_fee_per_kg=0, fixed_fee_per_batch=0)
    prices = {"Bi": 1.0, "C2H3Cl": 1.0}
    base = scheme_cost(coatings, compositions, [Layer("S1", 0.5)], prices, [], prod)

    by_kg = scheme_cost(coatings, compositions, [Layer("S1", 0.5)], prices, [AuxMaterial("x", 2.0, "kg")], prod)
    assert math.isclose(by_kg.aux_cost, 2.0 * base.total_weight_kg)

    by_m2 = scheme_cost(coatings, compositions, [Layer("S1", 0.5)], prices, [AuxMaterial("x", 2.0, "m2")], prod)
    assert math.isclose(by_m2.aux_cost, 2.0 * prod.area_m2)

    by_batch = scheme_cost(coatings, compositions, [Layer("S1", 0.5)], prices, [AuxMaterial("x", 50.0, "batch")], prod)
    assert math.isclose(by_batch.aux_cost, 50.0)
