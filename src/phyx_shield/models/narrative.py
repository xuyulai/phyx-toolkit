"""
Auto-generated narrative conclusions for the analysis report, porting the
original browser prototype's ``renderReport()`` text-generation logic
(best/worst scheme per energy, unit-thickness and areal-density
efficiency rankings, layer-order independence note, absorption-edge
anomaly detection, cost/lead-equivalent/model-status summaries) into a
reusable, testable Python function.

This module is pure text generation from already-computed numbers; it
performs no I/O and never touches the encrypted core dataset directly
(the caller passes in already-aggregated ``model_status`` / prediction
rows -- see ``server/app.py``'s security-boundary docstring).
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional

from .shielding import Coating, Layer, layer_mu


@dataclass
class SchemeRow:
    label: str
    layers: list[Layer]
    total_thickness_mm: float
    sigma_g_m2: Optional[float]
    shielding: dict[float, float]  # kev -> pct


@dataclass
class ArealRow:
    label: str
    sigma_g_m2: Optional[float]
    by_energy: dict[float, dict]


@dataclass
class CostRow:
    label: str
    ok: bool
    per_m2: Optional[float] = None
    per_batch: Optional[float] = None
    missing_coatings: list[str] | None = None


@dataclass
class LeadRow:
    case_label: str
    scheme_label: str
    energy_kev: float
    Pb_mm: float
    u: float
    cv: Optional[float]
    grade: str
    flags: list[str]


def _fmt(v: float, nd: int = 2) -> str:
    return f"{v:.{nd}f}"


def narrative_lines(
    *,
    lang: str,
    coatings: dict[str, Coating],
    kev_list: list[float],
    schemes: list[SchemeRow],
    areal_rows: list[ArealRow],
    cost_rows: list[CostRow],
    lead_rows: list[LeadRow],
    model_status_text: Optional[str] = None,
) -> list[str]:
    zh = lang == "zh"
    lines: list[str] = []

    # ---- 1. best/worst scheme per energy -------------------------------
    for k in kev_list:
        ranked = sorted(schemes, key=lambda s: s.shielding.get(k, 0.0), reverse=True)
        if not ranked:
            continue
        best, worst = ranked[0], ranked[-1]
        if len(ranked) > 1:
            gap = best.shielding.get(k, 0) - worst.shielding.get(k, 0)
            if zh:
                lines.append(f"{k} keV：屏蔽率最高为 **{best.label}**（{_fmt(best.shielding.get(k,0))}%），"
                              f"最低为 **{worst.label}**（{_fmt(worst.shielding.get(k,0))}%），差距 {_fmt(gap)} 个百分点。")
            else:
                lines.append(f"At {k} keV, the best scheme is **{best.label}** ({_fmt(best.shielding.get(k,0))}%); "
                              f"the weakest is **{worst.label}** ({_fmt(worst.shielding.get(k,0))}%), a gap of {_fmt(gap)} points.")
        else:
            if zh:
                lines.append(f"{k} keV：**{best.label}** 屏蔽率为 {_fmt(best.shielding.get(k,0))}%。")
            else:
                lines.append(f"At {k} keV, **{best.label}** shields {_fmt(best.shielding.get(k,0))}%.")

    # ---- 2. unit-thickness efficiency at a reference (median) energy ---
    if len(schemes) > 1 and kev_list:
        ref_k = sorted(kev_list)[len(kev_list) // 2]
        eff = [(s, s.shielding.get(ref_k, 0.0) / s.total_thickness_mm if s.total_thickness_mm > 0 else 0.0) for s in schemes]
        eff.sort(key=lambda x: x[1], reverse=True)
        best, worst = eff[0], eff[-1]
        if zh:
            lines.append(f"以 {ref_k} keV 为参考：单位厚度屏蔽效率最高的是 **{best[0].label}**（约 {_fmt(best[1])} %/mm），"
                          f"最低的是 **{worst[0].label}**（约 {_fmt(worst[1])} %/mm）。总厚度更大的方案不一定更划算，"
                          f"需结合单位厚度效率综合判断。")
        else:
            lines.append(f"Using {ref_k} keV as reference: the most thickness-efficient scheme is **{best[0].label}** "
                          f"(~{_fmt(best[1])} %/mm); the least is **{worst[0].label}** (~{_fmt(worst[1])} %/mm). "
                          f"A thicker scheme is not automatically more cost-effective.")

    # ---- 3. areal-density ("lightness") efficiency per energy ----------
    valid_areal = [r for r in areal_rows if r.sigma_g_m2 and r.sigma_g_m2 > 0]
    if len(valid_areal) > 1:
        for k in kev_list:
            arr = []
            for r in valid_areal:
                d = r.by_energy.get(k, {})
                mm = d.get("mu_rho_eff_cm2_g")
                if mm is not None and mm == mm:
                    arr.append((r, mm))
            if len(arr) < 2:
                continue
            arr.sort(key=lambda x: x[1], reverse=True)
            best, worst = arr[0], arr[-1]
            save = (1 - worst[1] / best[1]) * 100 if best[1] else 0.0
            if zh:
                lines.append(f"{k} keV 减重视角：单位面密度衰减能力最强的是 **{best[0].label}**"
                              f"（(μ/ρ)eff={_fmt(best[1],3)} cm²/g），最弱的是 **{worst[0].label}**（{_fmt(worst[1],3)} cm²/g）。"
                              f"达到相同屏蔽率时，前者所需面密度比后者约低 **{_fmt(save,1)}%**（即同等防护下更轻）。")
            else:
                lines.append(f"At {k} keV (areal-density view): **{best[0].label}** has the strongest "
                              f"per-areal-density attenuation ((μ/ρ)eff={_fmt(best[1],3)} cm²/g); **{worst[0].label}** "
                              f"the weakest ({_fmt(worst[1],3)} cm²/g). For equal shielding, the former needs "
                              f"~{_fmt(save,1)}% less areal density (lighter for the same protection).")

    # ---- 4. layer-order independence note -------------------------------
    groups: dict[str, list[SchemeRow]] = {}
    for s in schemes:
        key = "|".join(sorted(f"{l.coating}:{l.thickness_mm:g}" for l in s.layers))
        groups.setdefault(key, []).append(s)
    for key, group in groups.items():
        if len(group) > 1:
            labels = "、".join(g.label for g in group) if zh else ", ".join(g.label for g in group)
            if zh:
                lines.append(f"方案 {labels} 使用相同涂层种类、厚度与总厚度：在当前的单次 Beer-Lambert 叠加模型下，"
                              f"涂层顺序不影响总屏蔽率（各层衰减按乘法独立叠加，与顺序无关），实际工程中层间界面、"
                              f"散射和建筑因子可能带来差异，仅靠本模型无法体现。")
            else:
                lines.append(f"Schemes {labels} use the same coatings, thicknesses, and total thickness: under this "
                              f"single-pass Beer-Lambert model, layer order does not affect total shielding (layers "
                              f"attenuate multiplicatively, independent of order); real interfaces/scattering/build-up "
                              f"effects could differ and are not captured by this model.")

    # ---- 5. absorption-edge anomaly detection ---------------------------
    sorted_kevs = sorted(kev_list)
    for name, c in coatings.items():
        for e1, e2 in zip(sorted_kevs, sorted_kevs[1:]):
            mu1, mu2 = layer_mu(coatings, name, e1), layer_mu(coatings, name, e2)
            if mu1 and mu2 and mu2 > mu1 * 1.3:
                if zh:
                    lines.append(f"⚠ 注意：涂层 **{name}** 的 LAC 从 {e1} keV（{_fmt(mu1,3)}）到 {e2} keV（{_fmt(mu2,3)}）"
                                  f"出现明显跃升，这很可能是材料中某重元素吸收边效应，并非数据错误——该涂层在此能区的"
                                  f"屏蔽能力会反常地随能量升高而增强，设计方案时应避开\"认为低能必然更难屏蔽\"的直觉假设。")
                else:
                    lines.append(f"⚠ Note: coating **{name}**'s LAC jumps from {e1} keV ({_fmt(mu1,3)}) to {e2} keV "
                                  f"({_fmt(mu2,3)}) -- likely a heavy-element absorption edge, not a data error. This "
                                  f"coating's shielding can counter-intuitively increase with energy in this band.")
                break  # one flag per coating is enough

    # ---- 6. cost conclusions ---------------------------------------------
    ok_costs = [r for r in cost_rows if r.ok and r.per_m2 is not None]
    if ok_costs:
        ranked = sorted(ok_costs, key=lambda r: r.per_m2)
        cheapest, priciest = ranked[0], ranked[-1]
        if zh:
            lines.append(f"成本角度：**{cheapest.label}** 每平方米成本最低（{_fmt(cheapest.per_m2)} 元/m²），"
                          f"**{priciest.label}** 最高（{_fmt(priciest.per_m2)} 元/m²）。")
        else:
            lines.append(f"Cost: **{cheapest.label}** is cheapest per m² ({_fmt(cheapest.per_m2)}); "
                          f"**{priciest.label}** is the most expensive ({_fmt(priciest.per_m2)}).")
    missing = [r.label for r in cost_rows if not r.ok]
    if missing:
        if zh:
            lines.append(f"以下方案因涂层缺少密度、组成或原材料单价，未纳入成本比较：{'、'.join(missing)}（见 ⑦ 成本计算）。")
        else:
            lines.append(f"Schemes excluded from cost comparison (missing density/composition/price): {', '.join(missing)}.")

    # ---- 7. lead-equivalent summary ---------------------------------------
    by_case: dict[str, list[LeadRow]] = {}
    for r in lead_rows:
        by_case.setdefault(r.case_label, []).append(r)
    for case, rows in by_case.items():
        rows_ok = [r for r in rows if r.Pb_mm == r.Pb_mm]
        if not rows_ok:
            continue
        rows_ok.sort(key=lambda r: r.Pb_mm, reverse=True)
        hi, lo = rows_ok[0], rows_ok[-1]
        if zh:
            tail = f"。提示：{ '、'.join(hi.flags) }" if hi.flags else ""
            lines.append(f"铅当量预测（{case}，E≈{_fmt(hi.energy_kev,1)} keV）：最高为 **{hi.scheme_label}**"
                          f"（{_fmt(hi.Pb_mm,3)} ± {_fmt(hi.u,3)} mmPb，置信度{hi.grade}）"
                          + (f"；最低为 **{lo.scheme_label}**（{_fmt(lo.Pb_mm,3)} ± {_fmt(lo.u,3)} mmPb）" if len(rows_ok) > 1 else "")
                          + tail + "。")
        else:
            tail = f". Note: {', '.join(hi.flags)}" if hi.flags else ""
            lines.append(f"Lead-equivalent prediction ({case}, E≈{_fmt(hi.energy_kev,1)} keV): highest is "
                          f"**{hi.scheme_label}** ({_fmt(hi.Pb_mm,3)} ± {_fmt(hi.u,3)} mmPb, confidence {hi.grade})"
                          + (f"; lowest is **{lo.scheme_label}** ({_fmt(lo.Pb_mm,3)} ± {_fmt(lo.u,3)} mmPb)" if len(rows_ok) > 1 else "")
                          + tail + ".")

    # ---- 8. model status ---------------------------------------------------
    if model_status_text:
        lines.append(model_status_text)

    return lines
