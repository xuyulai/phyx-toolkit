from phyx_shield.models.narrative import ArealRow, CostRow, LeadRow, SchemeRow, narrative_lines
from phyx_shield.models.shielding import Coating, Layer, compute_shielding_percent


def _coatings():
    return {
        "S1": Coating(name="S1", density_g_cm3=4.8955, lac={80: 10.66, 100: 24.01, 130: 12.0, 150: 7.46}),
        "S3": Coating(name="S3", density_g_cm3=2.16, lac={80: 3.5, 100: 5.0, 130: 2.8, 150: 2.0}),
    }


def test_narrative_flags_order_independence_and_absorption_edge():
    coatings = _coatings()
    kevs = [80, 100, 130, 150]
    layers_a = [Layer("S1", 0.6), Layer("S3", 0.5)]
    layers_b = [Layer("S3", 0.5), Layer("S1", 0.6)]  # same multiset, reversed order

    def mk(label, layers):
        sh = {k: compute_shielding_percent(coatings, layers, k).shielding_pct for k in kevs}
        return SchemeRow(label=label, layers=layers, total_thickness_mm=sum(l.thickness_mm for l in layers),
                          sigma_g_m2=None, shielding=sh)

    s1, s2 = mk("A", layers_a), mk("B", layers_b)
    lines = narrative_lines(lang="en", coatings=coatings, kev_list=kevs, schemes=[s1, s2],
                             areal_rows=[], cost_rows=[], lead_rows=[])
    assert any("layer order does not affect" in l for l in lines)
    assert any("absorption edge" in l or "K-edge" in l or "Note: coating" in l for l in lines)


def test_narrative_handles_empty_inputs_gracefully():
    lines = narrative_lines(lang="zh", coatings={}, kev_list=[], schemes=[], areal_rows=[], cost_rows=[], lead_rows=[])
    assert lines == []
