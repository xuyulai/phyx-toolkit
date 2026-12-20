"""
Build the Excel analysis report using openpyxl (native charts), covering
the same information as the browser prototype's hand-rolled xlsx writer:
summary, coating parameters, scheme comparison with native line/bar
charts, areal efficiency, lead equivalent predictions, cost analysis, an
auto-generated narrative "analysis conclusions" sheet, and the user's own
newly-added measured data. The encrypted core dataset is excluded by
construction -- the caller passes only rows the current user added.
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

import openpyxl
from openpyxl.chart import LineChart, Reference
from openpyxl.styles import Alignment, Font

from ..i18n import t
from ..models.narrative import ArealRow, CostRow, LeadRow, SchemeRow, narrative_lines
from ..models.shielding import Coating, Layer


def _style_header(ws, row=1):
    for cell in ws[row]:
        cell.font = Font(bold=True)


def _autosize(ws, min_width=8, max_width=48):
    for col_cells in ws.columns:
        length = max((len(str(c.value)) for c in col_cells if c.value is not None), default=0)
        letter = col_cells[0].column_letter
        ws.column_dimensions[letter].width = max(min_width, min(max_width, length + 2))


def build_report(
    *,
    lang: str,
    title: str,
    kev_list: list[float],
    scheme_rows: list[dict],       # [{label, total_thickness_mm, sigma_g_m2, shielding: {kev: pct}, layers:[{coating,thickness_mm}]}]
    areal_rows: list[dict],        # [{label, sigma_g_m2, by_energy: {kev: {...}}}]
    lead_predictions: list[dict],  # [{case, label, energy_kev, Pb_mm, u, cv, grade, flags}]
    cost_rows: list[dict],         # [{label, ok, per_m2, per_batch, missing_coatings}]
    new_measured_rows: list[dict], # only rows the user added this session
    model_status: list[dict],      # per-kV-group fit summary (aggregated, no raw rows)
    coatings: Optional[dict[str, Coating]] = None,
) -> bytes:
    coatings = coatings or {}
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Summary"
    ws.append([title])
    ws.append(["Generated", datetime.now().isoformat(timespec="seconds")])
    ws.append(["Energy points (keV)", ", ".join(str(k) for k in kev_list)])
    ws.append(["Schemes", len(scheme_rows)])
    ws.append([])
    ws.append(["Method", "Beer-Lambert multilayer: shielding% = (1 - exp(-sum(mu_i * x_i))) * 100"])
    _style_header(ws, 1)
    _autosize(ws)

    # ---------------------------------------------------- ⑤ comparison + charts
    ws2 = wb.create_sheet("Shielding comparison")
    ws2.append(["Scheme", "Total thickness (mm)", "Total areal density (g/m^2)"] + [f"{k} keV shielding (%)" for k in kev_list])
    for r in scheme_rows:
        ws2.append([r["label"], r["total_thickness_mm"], r.get("sigma_g_m2")] + [r["shielding"].get(k) for k in kev_list])
    _style_header(ws2)
    n_schemes = len(scheme_rows)

    # A second small table (areal-density efficiency, %/(kg/m^2), per scheme
    # per energy) feeds the second chart -- laid out identically to the
    # comparison table above so a LineChart can reference it the same way.
    eff_header_row = n_schemes + 4
    ws2.append([])
    ws2.append(["Scheme (areal efficiency)"] + [f"{k} keV eff %/(kg/m2)" for k in kev_list])
    areal_by_label = {r["label"]: r for r in areal_rows}
    for r in scheme_rows:
        ar = areal_by_label.get(r["label"])
        row_vals = []
        for k in kev_list:
            d = (ar["by_energy"].get(k) if ar else None) or {}
            row_vals.append(d.get("efficiency_pct_per_kg_m2"))
        ws2.append([r["label"]] + row_vals)
    _style_header(ws2, eff_header_row)

    if n_schemes and kev_list:
        line = LineChart()
        line.title = "Shielding % vs. energy (per scheme)"
        line.y_axis.title = "Shielding (%)"
        line.x_axis.title = "Energy (keV)"
        line.height, line.width = 9, 17
        data = Reference(ws2, min_col=4, max_col=3 + len(kev_list), min_row=1, max_row=1 + n_schemes)
        line.add_data(data, titles_from_data=True, from_rows=True)
        cats = Reference(ws2, min_col=4, max_col=3 + len(kev_list), min_row=1, max_row=1)
        line.set_categories(cats)
        ws2.add_chart(line, f"A{eff_header_row + n_schemes + 3}")

        eff_line = LineChart()
        eff_line.type = "line"
        eff_line.title = "Areal-density efficiency (%/(kg/m^2)) vs. energy, per scheme"
        eff_line.y_axis.title = "Efficiency %/(kg/m^2)"
        eff_line.x_axis.title = "Energy (keV)"
        eff_line.height, eff_line.width = 9, 17
        eff_data = Reference(ws2, min_col=2, max_col=1 + len(kev_list), min_row=eff_header_row, max_row=eff_header_row + n_schemes)
        eff_line.add_data(eff_data, titles_from_data=True, from_rows=True)
        eff_cats = Reference(ws2, min_col=2, max_col=1 + len(kev_list), min_row=eff_header_row, max_row=eff_header_row)
        eff_line.set_categories(eff_cats)
        ws2.add_chart(eff_line, f"A{eff_header_row + n_schemes + 23}")
    _autosize(ws2)

    # ---------------------------------------------------------- areal efficiency
    ws3 = wb.create_sheet("Areal efficiency")
    header = ["Scheme", "sigma (g/m^2)"]
    for k in kev_list:
        header += [f"{k}keV efficiency %/(kg/m2)", f"{k}keV (mu/rho)eff cm2/g", f"{k}keV sigma@90% g/m2"]
    ws3.append(header)
    for r in areal_rows:
        row = [r["label"], r.get("sigma_g_m2")]
        for k in kev_list:
            d = r["by_energy"].get(k, {})
            row += [d.get("efficiency_pct_per_kg_m2"), d.get("mu_rho_eff_cm2_g"), d.get("sigma_for_90pct_g_m2")]
        ws3.append(row)
    _style_header(ws3)
    _autosize(ws3)

    # ------------------------------------------------------- lead equivalent
    ws4 = wb.create_sheet("Lead equivalent")
    ws4.append(["Case", "Scheme/layer", "Energy (keV)", "Pb (mm)", "u (1 sigma)", "CV (%)", "Confidence", "Flags"])
    for r in lead_predictions:
        ws4.append([r["case"], r["label"], r["energy_kev"], r["Pb_mm"], r["u"], (r["cv"] or 0) * 100, r["grade"], "; ".join(r.get("flags", []))])
    _style_header(ws4)
    _autosize(ws4)

    # ---------------------------------------------------------- new measured data
    ws5 = wb.create_sheet("New measured data")
    cols = ["test_report", "sample", "layers", "areal_density_gm2", "thickness_mm", "T", "S", "Pb_mm", "kV", "keV_eff", "quality", "use_in_fit", "note"]
    col_to_key = {"layers": "layers_text"}  # internal records key their layer text as layers_text
    ws5.append(cols)
    for r in new_measured_rows:
        ws5.append([r.get(col_to_key.get(c, c), "") for c in cols])
    if not new_measured_rows:
        ws5.append(["(no new measured data was added this session; the server-side core dataset is never exported)"])
    _style_header(ws5)
    _autosize(ws5)

    # ---------------------------------------------------------------------- cost
    ws6 = wb.create_sheet("Cost")
    ws6.append(["Scheme", "OK", "Cost per m^2", "Cost per batch", "Missing coatings"])
    for r in cost_rows:
        ws6.append([r["label"], r.get("ok", True), r.get("per_m2"), r.get("per_batch"), ", ".join(r.get("missing_coatings", []) or [])])
    _style_header(ws6)
    _autosize(ws6)

    # ----------------------------------------------------------- model status
    ws7 = wb.create_sheet("Model status")
    ws7.append(["Group", "N", "Model", "R2", "RMSE (mmPb)", "LOO RMSE", "Effective energy (keV)"])
    for r in model_status:
        ws7.append([r["group"], r["N"], r["kind"], r.get("r2"), r.get("rmse"), r.get("loo"), r.get("E_eff")])
    _style_header(ws7)
    _autosize(ws7)

    # ------------------------------------------- auto-generated narrative sheet
    ws8 = wb.create_sheet("Analysis conclusions" if lang != "zh" else "分析结论")
    ws8.append(["#", "Conclusion"])
    _style_header(ws8)

    scheme_objs = [
        SchemeRow(label=r["label"], layers=[Layer(l["coating"], l["thickness_mm"]) for l in r.get("layers", [])],
                  total_thickness_mm=r["total_thickness_mm"], sigma_g_m2=r.get("sigma_g_m2"),
                  shielding={k: v for k, v in r["shielding"].items()})
        for r in scheme_rows
    ]
    areal_objs = [ArealRow(label=r["label"], sigma_g_m2=r.get("sigma_g_m2"), by_energy=r["by_energy"]) for r in areal_rows]
    cost_objs = [CostRow(label=r["label"], ok=r.get("ok", True), per_m2=r.get("per_m2"), per_batch=r.get("per_batch"),
                          missing_coatings=r.get("missing_coatings")) for r in cost_rows]
    lead_objs = [LeadRow(case_label=r["case"], scheme_label=r["label"], energy_kev=r["energy_kev"], Pb_mm=r["Pb_mm"],
                          u=r["u"], cv=r.get("cv"), grade=r["grade"], flags=r.get("flags", [])) for r in lead_predictions
                 if r.get("Pb_mm") is not None]
    model_text = None
    if model_status:
        parts = [f"{m['group']} (N={m['N']}" + (f", R2={m['r2']}" if m.get("r2") is not None else "") + ")" for m in model_status]
        model_text = ("铅当量模型状态：" if lang == "zh" else "Lead-equivalent model status: ") + "; ".join(parts)

    lines = narrative_lines(lang=lang, coatings=coatings, kev_list=kev_list, schemes=scheme_objs,
                             areal_rows=areal_objs, cost_rows=cost_objs, lead_rows=lead_objs, model_status_text=model_text)
    for i, line in enumerate(lines, start=1):
        cell_row = [i, line.replace("**", "")]
        ws8.append(cell_row)
        ws8.cell(row=i + 1, column=2).alignment = Alignment(wrap_text=True, vertical="top")
    ws8.column_dimensions["A"].width = 6
    ws8.column_dimensions["B"].width = 120

    wb.move_sheet(ws8.title, offset=-(len(wb.sheetnames) - 2))  # put conclusions right after Summary

    from io import BytesIO
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()
