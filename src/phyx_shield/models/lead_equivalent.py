"""
Lead-equivalent prediction model, ported from the browser prototype's
``pbBuildWide`` / ``pbNarrowRatio`` / ``pbEvaluate`` / ``pbEvalNuclide``
JavaScript functions. See the project's design note
(``docs/lead_equivalent_model.md``) for the physical derivation.

Three regimes:
  * "narrow"  -- monoenergetic beams and ISO 4037 narrow-spectrum X-rays:
                 Pb = r * A / mu_Pb(E), where A = -ln(T) and r is the
                 measured/theoretical ratio averaged (kernel-weighted) from
                 real measurements.
  * "wide"    -- medical broad-spectrum X-ray tubes at a fixed kV: a
                 per-kV polynomial beam-hardening fit Pb = f(A), chosen
                 adaptively by sample size (poly2 / linear / origin) with
                 leave-one-out cross-validation guarding against
                 overfitting on small groups.
  * "nuclide" -- radionuclide gamma sources with (possibly multiple)
                 lines, weighted by emission probability.

This module performs no I/O and knows nothing about encryption; it is
driven by plain Python data (see ``MeasuredPoint``) regardless of whether
those points came from the encrypted core dataset or from newly imported
CSV rows -- the caller (``core_data.py`` / ``server/app.py``) is
responsible for keeping the core dataset's raw rows out of any API
response.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Literal, Optional

import numpy as np

from .pb_consts import JJG393, NUCLIDES, PB_HIGH, PB_LOW, PB_RHO, nuclide_effective_energy
from .shielding import Coating, Layer, layer_mu


# ---------------------------------------------------------------- lead data
def _loglog(table, E):
    pts = sorted(table)
    if E < pts[0][0] or E > pts[-1][0]:
        return float("nan")
    for (e1, m1), (e2, m2) in zip(pts, pts[1:]):
        if e1 <= E <= e2:
            if e1 == e2:
                return m1
            return math.exp(math.log(m1) + (math.log(E) - math.log(e1)) / (math.log(e2) - math.log(e1)) * (math.log(m2) - math.log(m1)))
    return float("nan")


def pb_mac(E_kev: float) -> float:
    return _loglog(PB_LOW, E_kev) if E_kev < 88 else _loglog(PB_HIGH, E_kev)


def pb_mu(E_kev: float) -> float:
    """Linear attenuation coefficient of pure lead, mm^-1."""
    m = pb_mac(E_kev)
    return float("nan") if math.isnan(m) else m * PB_RHO / 10.0


def jjg_energy(kV: float) -> tuple[float, str, bool]:
    """Average energy (keV) for a given tube voltage, per JJG 393-2003
    Annex B Table B1 (log-log interpolated / extrapolated)."""
    for k, e, note in JJG393:
        if abs(k - kV) < 1e-9:
            return e, note, False
    lo = [t for t in JJG393 if t[0] < kV]
    hi = [t for t in JJG393 if t[0] > kV]
    if lo and hi:
        k1, e1, _ = lo[-1]
        k2, e2, _ = hi[0]
        note, extrap = "interpolated", False
    elif not hi:
        k1, e1, _ = JJG393[-2]
        k2, e2, _ = JJG393[-1]
        note, extrap = "extrapolated (above table)", True
    else:
        k1, e1, _ = JJG393[0]
        k2, e2, _ = JJG393[1]
        note, extrap = "extrapolated (below table)", True
    E = math.exp(math.log(e1) + (math.log(kV) - math.log(k1)) / (math.log(k2) - math.log(k1)) * (math.log(e2) - math.log(e1)))
    return E, note, extrap


def match_energy_for_mu(mu_target: float, e_prior: float) -> Optional[float]:
    """Find the lead energy whose mu_Pb(E) equals mu_target, closest to
    e_prior (used to translate a wide-spectrum effective attenuation back
    into an 'equivalent monoenergetic energy' for diagnostics)."""
    roots = []
    for table in (PB_LOW, PB_HIGH):
        e0, e1 = table[0][0], table[-1][0]
        prev_e, prev_g = None, None
        E = e0
        while E <= e1 + 1e-9:
            Ec = min(E, e1)
            g = math.log(_loglog(table, Ec) * PB_RHO / 10.0) - math.log(mu_target)
            if prev_g is not None and (prev_g == 0 or prev_g * g < 0):
                roots.append(prev_e + 0.25 * abs(prev_g) / (abs(prev_g) + abs(g)))
            prev_e, prev_g = E, g
            E += 0.25
    if not roots:
        return None
    roots.sort(key=lambda r: abs(math.log(r / e_prior)))
    return roots[0]


# ------------------------------------------------------------- measured data
@dataclass
class MeasuredPoint:
    id: int
    test_report: str
    sample: str
    layers_text: str  # e.g. "S1(0.6)+S2(0.5)", may be empty
    areal_density_gm2: Optional[float]
    thickness_mm: Optional[float]
    T: float
    S: Optional[float]
    Pb_mm: Optional[float]
    kV: Optional[float]
    keV_eff: Optional[float]
    quality: Literal["医用宽谱", "ISO窄谱", "放射性核素", "wide", "narrow", "nuclide"]
    use_in_fit: bool
    note: str = ""

    @property
    def family(self) -> str:
        q = self.quality
        if q in ("医用宽谱", "wide"):
            return "wide"
        if q in ("放射性核素", "nuclide"):
            return "nuclide"
        return "narrow"


# ----------------------------------------------------------------- fits
def _fit_poly(xs: np.ndarray, ys: np.ndarray, kind: str) -> Optional[np.ndarray]:
    """Return coefficients [c0, c1, (c2)] low-to-high order, like the JS
    pbFit. kind in {"origin", "linear", "poly2"}."""
    if kind == "origin":
        sxx = float(np.dot(xs, xs))
        if sxx <= 0:
            return None
        return np.array([0.0, float(np.dot(xs, ys)) / sxx])
    deg = 1 if kind == "linear" else 2
    try:
        c = np.polyfit(xs, ys, deg)  # highest degree first
    except Exception:
        return None
    return c[::-1]  # low-to-high


def _eval_poly(coef: np.ndarray, x) -> np.ndarray | float:
    y = 0.0
    for c in coef[::-1]:
        y = y * x + c
    return y


def _monotone_ok(coef: np.ndarray, Amin: float, Amax: float) -> bool:
    lo, hi = Amin * 0.8, max(Amax * 1.2, 0.5)
    for i in range(41):
        x = lo + (hi - lo) * i / 40
        slope = (coef[1] if len(coef) > 1 else 0) + 2 * (coef[2] if len(coef) > 2 else 0) * x
        if slope <= 1e-6:
            return False
    return _eval_poly(coef, Amin) > -0.02


def _stats(xs, ys, kind, coef, p, loo_max_n=400):
    n = len(xs)
    pred = _eval_poly(coef, xs)
    res = ys - pred
    rr = res / np.maximum(ys, 0.03)
    rmse = float(np.sqrt(np.mean(res ** 2)))
    mae = float(np.mean(np.abs(res)))
    sst = float(np.sum((ys - ys.mean()) ** 2))
    r2 = 1 - float(np.sum(res ** 2)) / sst if (n > 2 and sst > 0) else float("nan")
    loo = float("nan")
    if n >= p + 2 and n <= loo_max_n:
        errs = []
        for i in range(n):
            mask = np.ones(n, dtype=bool)
            mask[i] = False
            c = _fit_poly(xs[mask], ys[mask], kind)
            if c is None:
                continue
            errs.append(ys[i] - _eval_poly(c, xs[i]))
        if errs:
            loo = float(np.sqrt(np.mean(np.square(errs))))
    msglob = float(np.mean(rr ** 2))
    return {"rmse": rmse, "mae": mae, "r2": r2, "loo": loo, "ms_global": msglob, "residuals": res}


@dataclass
class WideFit:
    kV: float
    kind: str
    coef: np.ndarray
    N: int
    p: int
    Amin: float
    Amax: float
    rmse: float
    mae: float
    r2: float
    loo: float
    ms_global: float
    why: str = ""
    E_eff: float = 0.0
    E_eff_src: str = ""
    calibrated: bool = False


def build_wide_fit(kV: float, points: list[MeasuredPoint]) -> Optional[WideFit]:
    """Fit Pb = f(A), A = -ln(T), for one tube-voltage group. Model order
    is chosen by sample size: N>=10 poly2 (reproduces the beam-hardening
    quadratic from first-principles derivation), 5-9 default poly2 but
    fall back to linear if its leave-one-out error is >=40% smaller
    (guards against over-fitting a 2nd-order curve on few points), 3-4
    linear, 1-2 through-origin linear. A fit that is non-monotonic or
    negative over the measured range is downgraded."""
    if not points:
        return None
    xs = np.array([-math.log(p.T) for p in points])
    ys = np.array([p.Pb_mm for p in points])
    N = len(points)
    Amin, Amax = float(xs.min()), float(xs.max())
    p_of = {"poly2": 3, "linear": 2, "origin": 1}
    kinds = ["poly2", "linear", "origin"] if N >= 5 else (["linear", "origin"] if N >= 3 else ["origin"])
    candidates = []
    why = ""
    for kind in kinds:
        c = _fit_poly(xs, ys, kind)
        if c is None:
            continue
        if not _monotone_ok(c, Amin, Amax):
            why += ("; " if why else "") + (
                "poly2 non-monotonic/negative over measured range, downgraded" if kind == "poly2"
                else "intercept-linear non-positive over measured range, switched to through-origin"
            )
            continue
        st = _stats(xs, ys, kind, c, p_of[kind])
        candidates.append((kind, c, st))
    if not candidates:
        c = _fit_poly(xs, ys, "origin")
        st = _stats(xs, ys, "origin", c, 1)
        candidates = [("origin", c, st)]
    kind, coef, st = candidates[0]
    if 5 <= N < 10 and len(candidates) > 1:
        lin = next((cand for cand in candidates if cand[0] == "linear"), None)
        if kind == "poly2" and lin is not None and not math.isnan(lin[2]["loo"]) and lin[2]["loo"] < 0.6 * st["loo"]:
            kind, coef, st = lin
            why += ("; " if why else "") + f"small sample (N={N}): linear LOO error notably smaller, using linear"
    return WideFit(kV=kV, kind=kind, coef=coef, N=N, p=p_of[kind], Amin=Amin, Amax=Amax,
                   rmse=st["rmse"], mae=st["mae"], r2=st["r2"], loo=st["loo"], ms_global=st["ms_global"], why=why)


def curve_value(fit: WideFit, A: float) -> float:
    """Evaluate the fitted curve with monotone, non-negative extrapolation
    guards outside the measured A range."""
    if A < fit.Amin:
        v = _eval_poly(fit.coef, fit.Amin)
        return max(0.0, v) * max(A, 0.0) / fit.Amin if v > 0 else 0.0
    if A > fit.Amax:
        v = _eval_poly(fit.coef, fit.Amax)
        h = 1e-3
        slope = (float(_eval_poly(fit.coef, fit.Amax)) - float(_eval_poly(fit.coef, fit.Amax - h))) / h
        return float(v) + max(slope, 0.0) * (A - fit.Amax)
    return max(0.0, float(_eval_poly(fit.coef, A)))


def derive_effective_energy(fit: WideFit) -> None:
    """Populate fit.E_eff / fit.E_eff_src: the 'equivalent monoenergetic
    energy' whose mu_Pb matches this kV group's mid-range attenuation --
    used to report a physically interpretable number, and as a sensible
    starting point before any coating-level calibration (see
    ``calibrate_wide_effective_energy``)."""
    A_ref = min(max((fit.Amin + fit.Amax) / 2, 0.5), 6.0)
    pb = curve_value(fit, A_ref)
    if pb > 0.02:
        mu = A_ref / pb
        E = match_energy_for_mu(mu, 0.45 * fit.kV)
    else:
        E = None
    fit.E_eff = E if E else 0.45 * fit.kV
    fit.calibrated = False
    fit.E_eff_src = (
        f"derived from this kV group's T-Pb curve (mu_Pb,eff={mu:.2f} mm^-1)" if E else "fallback heuristic 0.45*kV (insufficient data)"
    )


# --------------------------------------------------------- narrow / nuclide
@dataclass
class NarrowModel:
    points: list  # [{E, r, Pb, T, id}]
    N: int
    r_bar: float
    ms_global: float


def build_narrow_model(points: list[MeasuredPoint]) -> NarrowModel:
    pts = []
    for p in points:
        if not (0.005 <= p.T < 1) or not (p.Pb_mm and p.Pb_mm > 0) or not p.keV_eff:
            continue
        mu = pb_mu(p.keV_eff)
        if not (mu > 0):
            continue
        theory = -math.log(p.T) / mu
        pts.append({"id": p.id, "E": p.keV_eff, "r": p.Pb_mm / theory, "Pb": p.Pb_mm, "T": p.T})
    if pts:
        r_bar = sum(x["r"] for x in pts) / len(pts)
        if len(pts) > 1:
            ms = sum(((x["r"] - r_bar) / r_bar) ** 2 for x in pts) / (len(pts) - 1)
        else:
            ms = 0.0009
    else:
        r_bar, ms = 1.0, 0.0009
    return NarrowModel(points=pts, N=len(pts), r_bar=r_bar, ms_global=ms)


def narrow_ratio_at(model: NarrowModel, E: float) -> dict:
    """Kernel-weighted (log-energy Gaussian, h=0.25) local ratio estimate
    with shrinkage toward the global mean -- mirrors pbNarrowRatio."""
    pts = model.points
    if not pts:
        return {"r": 1.0, "cv": 0.03, "n_eff": 0.0, "extrap": False}
    h = 0.25
    ws = [math.exp(-0.5 * (math.log(E / p["E"]) / h) ** 2) for p in pts]
    sw = sum(ws)
    swr = sum(w * p["r"] for w, p in zip(ws, pts))
    r = (swr + 1) / (sw + 1)
    sw2 = sum(w * w for w in ws)
    sv = sum(w * ((p["r"] - r) / r) ** 2 for w, p in zip(ws, pts))
    n_eff = sw * sw / max(sw2, 1e-12)
    m_loc = sv / sw if sw > 1e-9 else 0.0
    n0, prior = 3, 0.03 ** 2
    m = (n_eff * m_loc + n0 * max(model.ms_global, prior)) / (n_eff + n0)
    cv = max(math.sqrt(m), 0.01)
    es = [p["E"] for p in pts]
    extrap = E < min(es) / 1.15 or E > max(es) * 1.15
    if extrap:
        cv *= 1.5 + abs(math.log(min(es) / E if E < min(es) else E / max(es)))
    return {"r": r, "cv": cv, "n_eff": n_eff, "extrap": extrap}


# ------------------------------------------------------------------ CV model
@dataclass
class PredictionParams:
    thickness_tol_pct: float = 3.0
    phyx_data_u_pct: float = 1.5
    wide_spectrum_prior_pct: float = 10.0
    uncalibrated_energy_u_pct: float = 8.0
    abs_floor_mm: float = 0.005


@dataclass
class Prediction:
    family: str
    energy_kev: float
    energy_source: str
    A: float
    T: float
    Pb_mm: float
    u: float
    ci_low: float
    ci_high: float
    cv: float
    grade: str
    flags: list[str] = field(default_factory=list)
    components: dict = field(default_factory=dict)
    note: str = ""


def _grade(cv):
    if not (cv > 0):
        return "na"
    if cv <= 0.05:
        return "high"
    if cv <= 0.10:
        return "mid"
    if cv <= 0.20:
        return "low"
    return "ref"


def _energy_sensitivity(coatings: dict[str, Coating], layers: list[Layer], E: float, sig: float) -> float:
    """How much the coating-relative lead equivalent (A/mu_Pb) shifts for a
    +-sig, +-sig/2 relative change in E -- used to size c_E and to flag
    'near an absorption edge'."""
    m0 = pb_mu(E)
    a0 = _area(coatings, layers, E)
    if not (m0 > 0 and a0 > 0):
        return 0.0
    base = math.log(a0 / m0)
    out = 0.0
    for k in (-1, -0.5, 0.5, 1):
        e2 = E * (1 + k * sig)
        m = pb_mu(e2)
        a = _area(coatings, layers, e2)
        if m > 0 and a > 0:
            out = max(out, abs(math.log(a / m) - base) / abs(k))
    return min(out, 1.0)


def _area(coatings: dict[str, Coating], layers: list[Layer], E: float) -> float:
    total = 0.0
    for l in layers:
        mu = layer_mu(coatings, l.coating, E)
        if not (mu >= 0):
            return float("nan")
        total += mu * l.thickness_mm / 10.0
    return total


def _t_value(dof: int) -> float:
    table = [12.706, 4.303, 3.182, 2.776, 2.571, 2.447, 2.365, 2.306, 2.262, 2.228]
    if dof < 1:
        return table[0]
    if dof <= 10:
        return table[dof - 1]
    if dof <= 15:
        return 2.15
    if dof <= 30:
        return 2.04
    return 1.96


@dataclass
class Condition:
    mode: Literal["keV", "kV", "nuclide"]
    value: float | str
    quality: str = "医用宽谱"  # only meaningful for mode == "kV"
    energy_override: Optional[float] = None


def resolve_energy(cond: Condition) -> tuple[float, str, list[str]]:
    flags: list[str] = []
    if cond.mode == "nuclide":
        name = cond.value if cond.value in NUCLIDES else "241Am"
        return nuclide_effective_energy(name), "nuclide lines: " + "/".join(str(e) for e, _ in NUCLIDES[name]), flags
    if cond.energy_override:
        return float(cond.energy_override), "manual override", flags
    if cond.mode == "keV":
        return float(cond.value), "monoenergetic input", flags
    if cond.quality == "ISO窄谱":
        E, note, extrap = jjg_energy(float(cond.value))
        if extrap:
            flags.append("kV outside calibration table")
        return E, f"JJG 393 Table B1 ({note})" if note else "JJG 393 Table B1", flags
    return float("nan"), "", flags  # wide: resolved by caller with access to the wide fits


def predict(
    coatings: dict[str, Coating],
    layers: list[Layer],
    cond: Condition,
    wide_fits: dict[float, WideFit],
    narrow_model: NarrowModel,
    params: PredictionParams,
    spec_feedback: Optional[dict] = None,
) -> Prediction:
    """Faithful port of the browser prototype's ``pbEvaluate`` /
    ``pbEvalNuclide``. ``spec_feedback`` optionally carries, per kV group,
    the coating-measurement-calibrated spectral-bias CV (see
    ``calibration.py``)."""
    if cond.mode == "nuclide":
        return _predict_nuclide(coatings, layers, cond, narrow_model, params)

    flags: list[str] = []
    wide_kind = "exact"
    if cond.energy_override:
        E, esrc = float(cond.energy_override), "manual override"
    elif cond.mode == "keV":
        E, esrc = float(cond.value), "monoenergetic input"
    elif cond.quality == "ISO窄谱":
        E, note, extrap = jjg_energy(float(cond.value))
        esrc = f"JJG 393 Table B1 ({note})" if note else "JJG 393 Table B1"
        if extrap:
            flags.append("kV outside calibration table")
    else:
        kV = float(cond.value)
        lo_fit, hi_fit, w = _lookup_wide(wide_fits, kV)
        if lo_fit is None and hi_fit is None:
            # no wide data at all -> fall back to narrow algorithm below
            E, esrc, wide_kind = jjg_energy(kV)[0], "no wide data; falling back to monoenergetic algorithm", "none"
            flags.append("no wide-spectrum data; falling back to monoenergetic algorithm")
        elif hi_fit is None or lo_fit is hi_fit:
            fit = lo_fit or hi_fit
            E, esrc = fit.E_eff, fit.E_eff_src
            wide_kind = "exact" if abs(fit.kV - kV) < 1e-9 else "edge"
            if wide_kind == "edge":
                flags.append("no data at this kV; extrapolated")
        else:
            wlo = (math.log(hi_fit.kV) - math.log(kV)) / (math.log(hi_fit.kV) - math.log(lo_fit.kV))
            E = math.exp(wlo * math.log(lo_fit.E_eff) + (1 - wlo) * math.log(hi_fit.E_eff))
            esrc = f"interpolated between {lo_fit.kV} and {hi_fit.kV} kV groups"
            wide_kind = "interp"
            flags.append("no data at this kV; interpolated")

    if not (E == E):  # nan check without importing math again
        return Prediction("error", 0, "", 0, 0, 0, 0, 0, 0, float("nan"), "na", ["invalid energy"])

    A = _area(coatings, layers, E)
    if not (A >= 0):
        return Prediction("error", E, esrc, 0, 0, 0, 0, 0, 0, float("nan"), "na", ["LAC data missing for this energy"])
    T = math.exp(-A)

    use_narrow_algo = (cond.mode != "kV") or (cond.quality == "ISO窄谱") or wide_kind == "none"
    if use_narrow_algo:
        mu = pb_mu(E)
        if not (mu > 0):
            return Prediction("error", E, esrc, A, T, 0, 0, 0, 0, float("nan"), "na", ["E outside lead data range (20-1000 keV)"])
        nr = narrow_ratio_at(narrow_model, E)
        Pb = nr["r"] * A / mu
        c_map = nr["cv"]
        if nr["extrap"]:
            flags.append("energy outside narrow-spectrum measurement range")
        if wide_kind == "none":
            c_map = max(c_map, 0.25)
        sig_e = 0.005 if (cond.mode == "keV" and not cond.energy_override) else 0.02
        c_e = _energy_sensitivity(coatings, layers, E, sig_e)
        note = f"Algorithm A: Pb = r*A/mu_Pb(E), r={nr['r']:.3f} (N={narrow_model.N} narrow/mono measurements)"
        family = "narrow"
        n_for_dof = narrow_model.N
        dof = max(1, round(nr["n_eff"]) - 1)
    else:
        fit = lo_fit if (hi_fit is None or lo_fit is hi_fit) else None
        if wide_kind == "interp":
            Pb_lo, Pb_hi = curve_value(lo_fit, A), curve_value(hi_fit, A)
            Pb = wlo * Pb_lo + (1 - wlo) * Pb_hi
            fits_for_cv = [(lo_fit, wlo), (hi_fit, 1 - wlo)]
        else:
            fit = lo_fit or hi_fit
            Pb = curve_value(fit, A)
            fits_for_cv = [(fit, 1.0)]
        c_map_sq = 0.0
        n_sum = 0.0
        extrap_any = False
        for f, w in fits_for_cv:
            cv_f, extrap_f = _wide_local_cv(f, A, spec_feedback)
            c_map_sq += w * cv_f ** 2
            n_sum += w * f.N
            extrap_any = extrap_any or extrap_f
        c_map = math.sqrt(c_map_sq) * (1.8 if wide_kind == "interp" else (2.5 if wide_kind == "edge" else 1.0))
        if extrap_any:
            flags.append("A outside this kV group's measured range")
        calibrated = wide_kind == "exact" and fit.calibrated
        sig_e = 0.03 if calibrated else params.uncalibrated_energy_u_pct / 100
        c_e = _energy_sensitivity(coatings, layers, E, sig_e)
        if not calibrated:
            flags.append("wide-spectrum result not calibrated against coating measurements")
        note = f"wide-spectrum fit, N~{n_sum:.0f}"
        family = "wide"
        n_for_dof = n_sum
        dof = max(1, round(n_sum - (fit.p if fit else 2))) if wide_kind == "exact" else 3

    spec = params.wide_spectrum_prior_pct / 100 if family == "wide" else 0.02
    if spec_feedback and family == "wide":
        sf = spec_feedback.get(round(float(cond.value), 6)) if cond.mode == "kV" else None
        if sf and sf.get("n", 0) > 0:
            prior = params.wide_spectrum_prior_pct / 100
            spec = max(math.sqrt((sf["n"] * sf["rms"] ** 2 + 3 * prior ** 2) / (sf["n"] + 3)), 0.02)

    c_data = params.phyx_data_u_pct / 100
    c_thk = params.thickness_tol_pct / 100
    c_a = math.sqrt(c_data ** 2 + c_thk ** 2 + spec ** 2 + c_e ** 2)
    cv0 = max(math.sqrt(c_map ** 2 + c_a ** 2), 0.01)
    Pb = max(Pb, 0.0)
    u = math.sqrt((cv0 * Pb) ** 2 + params.abs_floor_mm ** 2)
    t = max(1.96, _t_value(dof))
    cv_r = u / Pb if Pb > 1e-9 else float("nan")
    if c_e > 0.08:
        flags.append(f"near an absorption edge, sensitive to energy ({sig_e*100:.1f}% energy shift -> {c_e*100:.0f}%)")
    if Pb < 0.02:
        flags.append("lead equivalent very small; relative error not meaningful")

    return Prediction(
        family=family, energy_kev=E, energy_source=esrc, A=A, T=T, Pb_mm=Pb, u=u,
        ci_low=max(0.0, Pb - t * u), ci_high=Pb + t * u, cv=cv_r, grade=_grade(cv_r),
        flags=flags, note=note,
        components={"map": c_map, "data": c_data, "thickness": c_thk, "spectral": spec, "energy": c_e},
    )


def _lookup_wide(wide_fits: dict[float, WideFit], kV: float):
    if kV in wide_fits:
        f = wide_fits[kV]
        return f, f, 1.0
    good = {k: f for k, f in wide_fits.items() if f.N >= 3} or wide_fits
    if not good:
        return None, None, 0.0
    keys = sorted(good.keys())
    lo = max([k for k in keys if k < kV], default=None)
    hi = min([k for k in keys if k > kV], default=None)
    if lo is not None and hi is not None:
        return good[lo], good[hi], 0.0
    only = good[lo] if lo is not None else good[hi]
    return only, only, 0.0


def _wide_local_cv(fit: WideFit, A0: float, spec_feedback) -> tuple[float, bool]:
    if fit.N <= fit.p:
        return 0.12, False
    # approximate local residual kernel smoothing is folded into ms_global
    # at fit-build time for simplicity in this server port; see
    # build_wide_fit's ``rr`` computation inside _stats.
    cv = max(math.sqrt(fit.ms_global), 0.01)
    extrap = A0 < fit.Amin * 0.9 or A0 > fit.Amax * 1.1
    if extrap:
        d = (fit.Amin - A0) if A0 < fit.Amin else (A0 - fit.Amax)
        cv *= 1 + min(1.5, d / max(fit.Amax - fit.Amin, 0.5) * 2)
    return cv, extrap


def _predict_nuclide(coatings, layers, cond: Condition, narrow_model: NarrowModel, params: PredictionParams) -> Prediction:
    name = cond.value if cond.value in NUCLIDES else "241Am"
    lines = NUCLIDES[name]
    wsum = sum(i for _, i in lines)
    Ee = nuclide_effective_energy(name)
    flags: list[str] = []
    T = 0.0
    for e, i in lines:
        a = _area(coatings, layers, e)
        if not (a >= 0):
            return Prediction("error", Ee, name, 0, 0, 0, 0, 0, 0, float("nan"), "na", ["LAC data missing"])
        T += i / wsum * math.exp(-a)
    for e, _ in lines:
        if not (pb_mu(e) > 0):
            return Prediction("error", Ee, name, 0, 0, 0, 0, 0, 0, float("nan"), "na", ["gamma line outside lead data range"])

    def Tpb(d):
        return sum(i / wsum * math.exp(-pb_mu(e) * d) for e, i in lines)

    lo, hi = 0.0, 1.0
    while Tpb(hi) > T and hi < 1e4:
        hi *= 2
    for _ in range(80):
        mid = (lo + hi) / 2
        if Tpb(mid) > T:
            lo = mid
        else:
            hi = mid
    theory_thk = (lo + hi) / 2
    nr = narrow_ratio_at(narrow_model, Ee)
    Pb = max(0.0, nr["r"] * theory_thk)
    c_map = nr["cv"]
    if nr["extrap"]:
        flags.append("energy outside narrow/nuclide measurement range")
    spec = 0.05 if name == "109Cd" else (0.10 if Ee > 300 else (0.03 if len(lines) > 1 else 0.02))
    if name == "109Cd":
        flags.append("88.0 keV is immediately adjacent to the Pb K-edge; highly sensitive to spectral purity/filtration")
    if Ee > 300:
        flags.append("high-energy gamma: small attenuation, build-up factor and read-out error matter more")
    c_data, c_thk = params.phyx_data_u_pct / 100, params.thickness_tol_pct / 100
    c_a = math.sqrt(c_data ** 2 + c_thk ** 2 + spec ** 2)
    cv0 = max(math.sqrt(c_map ** 2 + c_a ** 2), 0.01)
    u = math.sqrt((cv0 * Pb) ** 2 + params.abs_floor_mm ** 2)
    dof = max(1, round(nr["n_eff"]) - 1)
    t = max(1.96, _t_value(dof))
    cv_r = u / Pb if Pb > 1e-9 else float("nan")
    if Pb < 0.02:
        flags.append("lead equivalent very small; relative error not meaningful")
    return Prediction(
        family="nuclide", energy_kev=Ee, energy_source=f"{name}: {len(lines)} line(s)", A=-math.log(T), T=T,
        Pb_mm=Pb, u=u, ci_low=max(0.0, Pb - t * u), ci_high=Pb + t * u, cv=cv_r, grade=_grade(cv_r), flags=flags,
        note=f"weighted gamma-line solve: r={nr['r']:.3f}",
        components={"map": c_map, "data": c_data, "thickness": c_thk, "spectral": spec, "energy": 0.0},
    )
