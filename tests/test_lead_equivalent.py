import math

from phyx_shield.models.lead_equivalent import (
    MeasuredPoint, build_narrow_model, build_wide_fit, derive_effective_energy,
    jjg_energy, narrow_ratio_at, pb_mu,
)


def test_pb_mu_matches_nist_reference_values():
    # NIST XCOM pure-Pb mass attenuation x density/10 -> mm^-1
    assert math.isclose(pb_mu(100), 5.549 * 11.34 / 10, rel_tol=1e-6)
    assert math.isclose(pb_mu(80), 2.419 * 11.34 / 10, rel_tol=1e-6)


def test_jjg393_table_lookup_exact():
    E, note, extrap = jjg_energy(120)
    assert E == 100
    assert not extrap


def test_wide_fit_small_sample_prefers_origin():
    pts = [MeasuredPoint(id=i, test_report="x", sample="", layers_text="", areal_density_gm2=None,
                          thickness_mm=None, T=t, S=1 - t, Pb_mm=pb, kV=120, keV_eff=100,
                          quality="医用宽谱", use_in_fit=True)
           for i, (t, pb) in enumerate([(0.5, 0.1), (0.2, 0.2)])]
    fit = build_wide_fit(120, pts)
    assert fit.kind == "origin"
    derive_effective_energy(fit)
    assert fit.E_eff > 0


def test_narrow_ratio_shrinks_toward_one_with_no_data():
    model = build_narrow_model([])
    r = narrow_ratio_at(model, 100)
    assert math.isclose(r["r"], 1.0, rel_tol=1e-9)
    assert r["cv"] >= 0.01
