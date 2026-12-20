import math

from phyx_shield.models.shielding import Coating, Layer, compute_shielding_percent, scheme_areal_density


def make_s1():
    return Coating(name="S1", density_g_cm3=4.8955, lac={80: 10.6621, 100: 24.0132, 130: 12.0, 164: 7.0})


def test_single_layer_beer_lambert():
    s1 = make_s1()
    r = compute_shielding_percent({"S1": s1}, [Layer("S1", 0.73)], 80)
    # T = exp(-mu * d_cm); mu=10.6621 cm^-1, d=0.073 cm
    expected_T = math.exp(-10.6621 * 0.073)
    assert math.isclose(r.transmittance, expected_T, rel_tol=1e-6)
    assert math.isclose(r.shielding_pct, (1 - expected_T) * 100, rel_tol=1e-6)


def test_layer_order_independence():
    s1, s2 = make_s1(), Coating(name="S2", density_g_cm3=4.7175, lac={80: 10.78, 100: 19.07})
    coatings = {"S1": s1, "S2": s2}
    a = compute_shielding_percent(coatings, [Layer("S1", 0.4), Layer("S2", 0.5)], 100)
    b = compute_shielding_percent(coatings, [Layer("S2", 0.5), Layer("S1", 0.4)], 100)
    assert math.isclose(a.shielding_pct, b.shielding_pct, rel_tol=1e-9)


def test_areal_density_requires_known_density():
    s1 = make_s1()
    s1.density_g_cm3 = None
    assert scheme_areal_density({"S1": s1}, [Layer("S1", 0.5)]) is None
