"""
FastAPI backend. All physics/cost computation happens here; the browser
only ever receives: coating data the *user themselves* uploaded, scheme
comparison numbers, lead-equivalent predictions (aggregated statistics,
never raw core-dataset rows), cost totals, and CSV/xlsx exports built
exclusively from rows the user added in their own session.

Security boundary (read this before adding a new route): any route that
touches ``core_data.load_core_points()`` must only return values derived
from ``build_wide_fit`` / ``build_narrow_model`` (fit coefficients, R^2,
predicted Pb at a given input) -- never the point list itself and never
anything indexed by the core dataset's row ids.
"""
from __future__ import annotations

import io
import math
import tempfile
import uuid
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel

from .. import core_data, i18n
from ..io import csv_import, phyx_excel, report_xlsx
from ..models import cost as cost_models
from ..models import schemes as scheme_models
from ..models import shielding
from ..models.lead_equivalent import (
    Condition, PredictionParams, build_narrow_model, build_wide_fit,
    derive_effective_energy, predict,
)
from ..models.optimize import (
    EnergyRequirement, LayerBound, optimize_multi_energy, optimize_single_energy, target_backcalc,
)

app = FastAPI(title="Phy-X Shielding Toolkit API")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

# --------------------------------------------------------------- app state
class Session:
    """Minimal in-process session store. This toolkit is designed for a
    single trusted user running the server locally or on a private
    intranet (matching the original single-session browser tool). For a
    genuinely multi-tenant public deployment, replace this with a
    per-authenticated-user store (e.g. Redis) -- see docs/roadmap.md."""

    def __init__(self):
        self.coatings: dict[str, shielding.Coating] = {}
        self.compositions: dict[str, list[cost_models.CompositionItem]] = {}
        self.kev_list: list[float] = [33, 48, 65, 83, 100, 118, 130, 164]
        self.schemes: list[dict] = []  # [{id, label, layers: [Layer]}]
        self.new_measured_rows: list[dict] = []
        self.prices: dict[str, float] = {}
        self.aux: list[cost_models.AuxMaterial] = []
        self.prod = cost_models.ProductionParams()
        self.last_conditions: list[ConditionIn] = []


SESSIONS: dict[str, Session] = {}
_CORE_POINTS, _CORE_STATUS = core_data.load_core_points()
_CORE_KEYS = {
    "|".join(str(getattr(p, k)) for k in ("test_report", "sample", "kV", "keV_eff", "T", "Pb_mm"))
    for p in _CORE_POINTS
}


def get_session(session_id: str) -> Session:
    if session_id not in SESSIONS:
        SESSIONS[session_id] = Session()
    return SESSIONS[session_id]


def _lang_for(request: Request) -> str:
    return i18n.pick_language(request.headers.get("accept-language"))


# -------------------------------------------------------------------- misc
@app.get("/api/new-session")
def new_session():
    sid = str(uuid.uuid4())
    SESSIONS[sid] = Session()
    return {"session_id": sid}


@app.get("/api/i18n")
def get_i18n(request: Request, lang: Optional[str] = None):
    use_lang = i18n.pick_language(request.headers.get("accept-language"), fallback=lang)
    return {"lang": use_lang, "strings": i18n.translations(use_lang)}


@app.get("/")
def root():
    return {
        "service": "phyx-shielding-toolkit backend",
        "docs": "/docs",
        "web_ui": "http://localhost:3000 (run `apps/web`, or use scripts/start.py to launch both at once)",
    }


@app.get("/api/status")
def status():
    """Deliberately does not return the core dataset's row count or any
    content -- only whether an encrypted dataset is configured, so the
    admin can confirm their deployment without leaking anything useful
    to an untrusted caller."""
    return {"core_dataset_configured": _CORE_STATUS.get("source") == "encrypted"}


# -------------------------------------------------------- data source (①)
@app.post("/api/data-source/upload")
async def upload_phyx(session_id: str = Form(...), file: UploadFile = File(...)):
    sess = get_session(session_id)
    with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as tmp:
        tmp.write(await file.read())
        tmp_path = tmp.name
    try:
        coatings = phyx_excel.load_coatings_from_workbook(tmp_path)
    except Exception as e:
        raise HTTPException(400, f"failed to parse workbook: {e}") from e
    finally:
        Path(tmp_path).unlink(missing_ok=True)
    sess.coatings = coatings
    sess.compositions = {
        name: cost_models.parse_composition(c.composition_label) for name, c in coatings.items()
    }
    return {
        "coatings": [
            {"name": n, "density_g_cm3": c.density_g_cm3, "composition_label": c.composition_label,
             "energies_kev": sorted(c.lac.keys())}
            for n, c in coatings.items()
        ]
    }


# ----------------------------------------------------------- keV list (②)
@app.post("/api/kev-list")
def set_kev_list(session_id: str = Form(...), kevs: str = Form(...)):
    sess = get_session(session_id)
    try:
        values = sorted({float(x.strip()) for x in kevs.split(",") if x.strip()})
    except ValueError as e:
        raise HTTPException(400, f"invalid energy list: {e}") from e
    sess.kev_list = values
    return {"kev_list": values}


# -------------------------------------------------------- scheme builder (③④)
class SchemeIn(BaseModel):
    session_id: str
    text: str
    label: Optional[str] = None


@app.post("/api/schemes/parse-preview")
def parse_scheme_preview(body: SchemeIn):
    sess = get_session(body.session_id)
    try:
        layers = scheme_models.parse_scheme_text(body.text, set(sess.coatings.keys()))
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    return {"layers": [{"coating": l.coating, "thickness_mm": l.thickness_mm} for l in layers]}


@app.post("/api/schemes/add")
def add_scheme(body: SchemeIn):
    sess = get_session(body.session_id)
    try:
        layers = scheme_models.parse_scheme_text(body.text, set(sess.coatings.keys()))
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    label = body.label or scheme_models.scheme_label(layers)
    scheme = {"id": str(uuid.uuid4()), "label": label, "layers": layers}
    sess.schemes.append(scheme)
    return {"id": scheme["id"], "label": label}


@app.post("/api/schemes/remove")
def remove_scheme(session_id: str = Form(...), scheme_id: str = Form(...)):
    sess = get_session(session_id)
    sess.schemes = [s for s in sess.schemes if s["id"] != scheme_id]
    return {"ok": True}


# -------------------------------------------------- shielding comparison (⑤)
@app.get("/api/shielding/compare")
def compare(session_id: str):
    sess = get_session(session_id)
    kevs = sess.kev_list
    scheme_rows = []
    areal_rows = []
    for sc in sess.schemes:
        shielding_by_kev = {}
        for k in kevs:
            r = shielding.compute_shielding_percent(sess.coatings, sc["layers"], k)
            shielding_by_kev[k] = round(r.shielding_pct, 4)
        sigma = shielding.scheme_areal_density(sess.coatings, sc["layers"])
        scheme_rows.append({
            "id": sc["id"], "label": sc["label"],
            "total_thickness_mm": shielding.scheme_total_thickness(sc["layers"]),
            "sigma_g_m2": sigma, "shielding": shielding_by_kev,
            "layers": [{"coating": l.coating, "thickness_mm": l.thickness_mm} for l in sc["layers"]],
        })
    tuples = [(sc["label"], sc["layers"]) for sc in sess.schemes]
    for row in shielding.areal_efficiency_table(sess.coatings, tuples, kevs):
        areal_rows.append({"label": row.scheme_label, "sigma_g_m2": row.sigma_g_m2, "by_energy": {
            k: {kk: (None if (isinstance(vv, float) and math.isnan(vv)) else round(vv, 6)) for kk, vv in v.items()}
            for k, v in row.by_energy.items()
        }})
    return {"kev_list": kevs, "schemes": scheme_rows, "areal_efficiency": areal_rows}


# ----------------------------------------------- lead-equivalent model (⑥)
def _build_models(sess: Session):
    """Combine the server-side encrypted core dataset with this session's
    newly imported rows (never the other way around -- the core dataset
    is read-only from the session's point of view)."""
    from ..models.lead_equivalent import MeasuredPoint

    new_points = [MeasuredPoint(**{**r, "id": -1000 - i}) for i, r in enumerate(sess.new_measured_rows)]
    all_points = _CORE_POINTS + new_points

    by_kv: dict[float, list] = {}
    for p in all_points:
        if p.family == "wide" and p.use_in_fit and p.T and 0 < p.T < 1 and p.Pb_mm:
            by_kv.setdefault(p.kV, []).append(p)
    fits = {}
    for kv, pts in by_kv.items():
        f = build_wide_fit(kv, pts)
        if f:
            derive_effective_energy(f)
            fits[kv] = f
    narrow = build_narrow_model([p for p in all_points if p.family == "narrow" and p.use_in_fit])
    return fits, narrow, len(all_points)


class ConditionIn(BaseModel):
    mode: str
    value: float | str
    quality: str = "医用宽谱"
    energy_override: Optional[float] = None


class PredictIn(BaseModel):
    session_id: str
    conditions: list[ConditionIn]
    params: Optional[dict] = None


@app.post("/api/lead/predict")
def lead_predict(body: PredictIn):
    sess = get_session(body.session_id)
    sess.last_conditions = body.conditions
    fits, narrow, n_total = _build_models(sess)
    params = PredictionParams(**(body.params or {}))
    out = []
    for cond_in in body.conditions:
        cond = Condition(mode=cond_in.mode, value=cond_in.value, quality=cond_in.quality,
                          energy_override=cond_in.energy_override)
        for sc in sess.schemes:
            pred = predict(sess.coatings, sc["layers"], cond, fits, narrow, params)
            out.append({
                "condition": cond_in.model_dump(), "scheme_id": sc["id"], "scheme_label": sc["label"],
                "family": pred.family, "energy_kev": pred.energy_kev, "energy_source": pred.energy_source,
                "T": pred.T, "A": pred.A, "Pb_mm": pred.Pb_mm, "u": pred.u, "ci_low": pred.ci_low,
                "ci_high": pred.ci_high, "cv": (None if (pred.cv != pred.cv) else pred.cv),
                "grade": pred.grade, "flags": pred.flags, "note": pred.note, "components": pred.components,
            })
    return {"predictions": out, "model_sample_count": n_total}


@app.get("/api/lead/model-status")
def lead_model_status(session_id: str):
    sess = get_session(session_id)
    fits, narrow, n_total = _build_models(sess)
    groups = []
    for kv in sorted(fits):
        f = fits[kv]
        groups.append({"group": f"{kv} kV (wide)", "N": f.N, "kind": f.kind,
                        "r2": (None if f.r2 != f.r2 else round(f.r2, 4)),
                        "rmse": round(f.rmse, 5), "loo": (None if f.loo != f.loo else round(f.loo, 5)),
                        "E_eff": round(f.E_eff, 1), "why": f.why})
    groups.append({"group": "narrow/mono/nuclide", "N": narrow.N, "kind": "algorithm A",
                    "r2": None, "rmse": None, "loo": None, "E_eff": None,
                    "r_bar": round(narrow.r_bar, 4), "cv_pct": round(math.sqrt(narrow.ms_global) * 100, 2)})
    return {"groups": groups, "total_samples": n_total, "new_samples": len(sess.new_measured_rows),
            "core_dataset_status": _CORE_STATUS.get("source")}


# ------------------------------------------------------- data import (⑥.4)
@app.get("/api/lead/import/template")
def import_template(lang: str = "zh"):
    text = csv_import.blank_template(lang)
    return StreamingResponse(io.BytesIO(text.encode("utf-8")), media_type="text/csv",
                              headers={"Content-Disposition": "attachment; filename=lead_equivalent_template.csv"})


@app.post("/api/lead/import/preview")
async def import_preview(session_id: str = Form(...), file: UploadFile = File(...)):
    sess = get_session(session_id)
    text = (await file.read()).decode("utf-8-sig", errors="replace")
    existing = {
        "|".join(str(r.get(k)) for k in ("test_report", "sample", "kV", "keV_eff", "T", "Pb_mm"))
        for r in sess.new_measured_rows
    }
    try:
        rows = csv_import.parse_csv(text, existing, lambda k: k in _CORE_KEYS)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    sess.pending_preview = rows  # type: ignore[attr-defined]
    return {"rows": [
        {"row_number": r.row_number, "status": r.status, "messages": r.messages,
         "duplicate_of": r.duplicate_of, "record": r.record}
        for r in rows
    ]}


@app.post("/api/lead/import/confirm")
def import_confirm(session_id: str = Form(...), skip_duplicates: bool = Form(True)):
    sess = get_session(session_id)
    rows = getattr(sess, "pending_preview", [])
    added = 0
    for r in rows:
        if r.status == "err":
            continue
        if skip_duplicates and r.duplicate_of:
            continue
        sess.new_measured_rows.append(dict(r.record))
        added += 1
    sess.pending_preview = []  # type: ignore[attr-defined]
    return {"added": added, "total_new": len(sess.new_measured_rows)}


@app.get("/api/lead/import/export")
def import_export(session_id: str):
    sess = get_session(session_id)
    text = csv_import.rows_to_csv(sess.new_measured_rows)
    return StreamingResponse(io.BytesIO(text.encode("utf-8")), media_type="text/csv",
                              headers={"Content-Disposition": "attachment; filename=newly_added_measurements.csv"})


@app.post("/api/lead/import/clear")
def import_clear(session_id: str = Form(...)):
    sess = get_session(session_id)
    sess.new_measured_rows = []
    return {"ok": True}


# ---------------------------------------------------------- cost calc (⑦)
class CostIn(BaseModel):
    session_id: str
    prices: Optional[dict[str, float]] = None
    aux: Optional[list[dict]] = None
    production: Optional[dict] = None


def _apply_cost_state(sess: Session, body: "CostIn"):
    """Persist any provided price/aux/production fields on the session so
    a later report export reflects the same inputs the user last computed
    with, without requiring the client to resend everything every time."""
    if body.prices is not None:
        sess.prices = body.prices
    if body.aux is not None:
        sess.aux = [cost_models.AuxMaterial(**a) for a in body.aux]
    if body.production is not None:
        sess.prod = cost_models.ProductionParams(**body.production)


@app.get("/api/cost/materials")
def cost_materials(session_id: str):
    """Unique raw-material formulas across every uploaded coating (e.g.
    "S1 = 0.87Bi + 0.13C2H3Cl" contributes "Bi" and "C2H3Cl") -- the
    price table's name column auto-fills from this; only the price is
    something the user types."""
    sess = get_session(session_id)
    return {"materials": cost_models.unique_materials(sess.compositions)}


def _layer_cost_dict(lc: cost_models.LayerCost) -> dict:
    return {
        "coating": lc.coating, "thickness_mm": lc.thickness_mm, "sigma_kg_m2": lc.sigma_kg_m2,
        "weight_kg": lc.weight_kg, "raw_cost": lc.raw_cost,
        "materials": [vars(m) for m in lc.materials],
    }


@app.post("/api/cost/compute")
def cost_compute(body: CostIn):
    sess = get_session(body.session_id)
    _apply_cost_state(sess, body)
    prod, aux, prices = sess.prod, sess.aux, sess.prices
    out = []
    for sc in sess.schemes:
        sc_cost = cost_models.scheme_cost(sess.coatings, sess.compositions, sc["layers"], prices, aux, prod)
        out.append({
            "scheme_id": sc["id"], "label": sc["label"], "ok": sc_cost.ok,
            "missing_coatings": sc_cost.missing_coatings,
            "total_weight_kg": sc_cost.total_weight_kg,
            "raw_material_cost": sc_cost.raw_material_cost,
            "processing_cost": sc_cost.processing_cost,
            "aux_cost": sc_cost.aux_cost,
            "shipping_cost": sc_cost.shipping_cost,
            "labor_cost": sc_cost.labor_cost,
            "fixed_fee": sc_cost.fixed_fee,
            "total_cost": sc_cost.total_cost,
            "cost_per_m2": sc_cost.cost_per_m2,
            "cost_per_kg": sc_cost.cost_per_kg,
            "layers": [_layer_cost_dict(lc) for lc in sc_cost.layers],
        })
    return {"schemes": out, "production": vars(prod)}



# -------------------------------------------------------- advanced solvers
class BackcalcIn(BaseModel):
    session_id: str
    scheme_id: str
    energy_kev: float
    target_pct: float


@app.post("/api/optimize/backcalc")
def api_backcalc(body: BackcalcIn):
    sess = get_session(body.session_id)
    sc = next((s for s in sess.schemes if s["id"] == body.scheme_id), None)
    if not sc:
        raise HTTPException(404, "scheme not found")
    r = target_backcalc(sess.coatings, sc["layers"], body.energy_kev, body.target_pct)
    return {"ok": r.ok, "message": r.message, "scale": (None if r.scale != r.scale else r.scale),
            "thicknesses_mm": r.thicknesses_mm, "achieved_pct": r.achieved_pct,
            "layer_coatings": [l.coating for l in sc["layers"]]}


class BoundIn(BaseModel):
    min_mm: float = 0.0
    max_mm: Optional[float] = None


class SingleOptIn(BaseModel):
    session_id: str
    scheme_id: str
    energy_kev: float
    mode: str
    target_pct: Optional[float] = None
    budget_per_m2: Optional[float] = None
    max_total_thickness_mm: Optional[float] = None
    max_sigma_g_m2: Optional[float] = None
    bounds: Optional[list[BoundIn]] = None


@app.post("/api/optimize/single-energy")
def api_optimize_single(body: SingleOptIn):
    sess = get_session(body.session_id)
    sc = next((s for s in sess.schemes if s["id"] == body.scheme_id), None)
    if not sc:
        raise HTTPException(404, "scheme not found")
    names = [l.coating for l in sc["layers"]]
    bounds = [LayerBound(**b.model_dump()) for b in body.bounds] if body.bounds else None
    r = optimize_single_energy(
        sess.coatings, names, body.energy_kev, body.mode, sess.prices,
        target_pct=body.target_pct, budget_per_m2=body.budget_per_m2,
        max_total_thickness_mm=body.max_total_thickness_mm, max_sigma_g_m2=body.max_sigma_g_m2, bounds=bounds,
    )
    return {"ok": r.ok, "message": r.message, "thicknesses_mm": r.thicknesses_mm,
            "achieved_shielding_pct": r.achieved_shielding_pct, "raw_material_cost_per_m2": r.raw_material_cost_per_m2,
            "layer_coatings": names}


class RequirementIn(BaseModel):
    energy_kev: float
    target_pct: float


class MultiOptIn(BaseModel):
    session_id: str
    scheme_id: str
    requirements: list[RequirementIn]
    max_total_thickness_mm: Optional[float] = None
    max_sigma_g_m2: Optional[float] = None
    bounds: Optional[list[BoundIn]] = None


@app.post("/api/optimize/multi-energy")
def api_optimize_multi(body: MultiOptIn):
    sess = get_session(body.session_id)
    sc = next((s for s in sess.schemes if s["id"] == body.scheme_id), None)
    if not sc:
        raise HTTPException(404, "scheme not found")
    names = [l.coating for l in sc["layers"]]
    bounds = [LayerBound(**b.model_dump()) for b in body.bounds] if body.bounds else None
    reqs = [EnergyRequirement(r.energy_kev, r.target_pct) for r in body.requirements]
    r = optimize_multi_energy(sess.coatings, names, reqs, sess.prices,
                               max_total_thickness_mm=body.max_total_thickness_mm,
                               max_sigma_g_m2=body.max_sigma_g_m2, bounds=bounds)
    return {"ok": r.ok, "message": r.message, "thicknesses_mm": r.thicknesses_mm,
            "achieved_shielding_pct": r.achieved_shielding_pct, "raw_material_cost_per_m2": r.raw_material_cost_per_m2,
            "binding_constraints": r.binding_constraints, "layer_coatings": names}


# -------------------------------------------------------------- export (⑧)
@app.get("/api/report/export")
def export_report(session_id: str, lang: str = "zh", title: str = "Shielding analysis report"):
    sess = get_session(session_id)
    compare_resp = compare(session_id)
    model_status = lead_model_status(session_id)["groups"]
    conditions = sess.last_conditions or [ConditionIn(mode="keV", value=v) for v in (sess.kev_list[:1] or [100.0])]
    lead_resp = lead_predict(PredictIn(session_id=session_id, conditions=conditions))
    lead_rows = [
        {"case": f"{p['condition']['mode']}:{p['condition']['value']}", "label": p["scheme_label"],
         "energy_kev": p["energy_kev"], "Pb_mm": p["Pb_mm"], "u": p["u"], "cv": p["cv"], "grade": p["grade"],
         "flags": p["flags"]}
        for p in lead_resp["predictions"]
    ]
    cost_rows = cost_compute(CostIn(session_id=session_id))["schemes"]
    xlsx_bytes = report_xlsx.build_report(
        lang=lang, title=title, kev_list=sess.kev_list,
        scheme_rows=compare_resp["schemes"], areal_rows=compare_resp["areal_efficiency"],
        lead_predictions=lead_rows,
        cost_rows=[{"label": c["label"], "ok": c["ok"], "per_m2": c["cost_per_m2"], "per_batch": c["total_cost"],
                    "missing_coatings": c.get("missing_coatings")} for c in cost_rows],
        new_measured_rows=sess.new_measured_rows, model_status=model_status, coatings=sess.coatings,
    )
    return StreamingResponse(io.BytesIO(xlsx_bytes),
                              media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                              headers={"Content-Disposition": "attachment; filename=shielding_report.xlsx"})

