"""
Advanced solvers: target-shielding back-calculation, single-energy
thickness optimisation, and multi-energy constrained optimisation.

All three operate on a *fixed* ordered list of layers (coating per layer
position; a coating may repeat across positions, e.g. a A+B+A sandwich) --
the decision variables are each layer's thickness in mm. Layer order does
not affect the Beer-Lambert result (see ``shielding.py``), so the solver
is indifferent to it too; order is only kept so results can be reported
against the scheme the user actually built.

Exact LP via vertex enumeration
--------------------------------
Rather than add a heavyweight LP dependency (e.g. SciPy), this ports the
original browser prototype's approach: for a small number of layers (in
practice 1-6) and a small number of linear constraints (box bounds plus a
handful of energy/thickness/areal-density limits), the optimum of a linear
objective over a bounded polyhedron is attained at a vertex, and the
vertices can be found exactly by solving every n-constraint-subset's
linear system and keeping the feasible ones. This is `O(C(m, n))` where m
is the total constraint count (`2n` box constraints + extra constraints)
-- trivially fast for the sizes this tool deals with, and it gives an
*exact* answer (no solver tolerance/convergence concerns), unlike a
generic numeric LP solver. Verified against brute-force grid search in
``tests/test_optimize.py``.
"""
from __future__ import annotations

import itertools
import math
from dataclasses import dataclass, field
from typing import Literal, Optional

import numpy as np

from .shielding import Coating, Layer, layer_mu


def _vertex_lp(
    n: int,
    bounds: list[tuple[Optional[float], Optional[float]]],
    constraints: list[tuple[list[float], float, str]],
    obj_coef: list[float],
    maximize: bool = False,
    tol: float = 1e-7,
) -> tuple[Optional[np.ndarray], Optional[float]]:
    """Exact bounded-LP optimum via vertex enumeration.

    ``constraints``: list of (coefficients, rhs, sense) with sense in
    ``{"<=", ">="}``. ``bounds[i] = (lo, hi)``, either may be ``None``.
    Returns ``(x*, objective*)`` or ``(None, None)`` if infeasible.
    """
    pool: list[tuple[list[float], float]] = []
    for i in range(n):
        lo, hi = bounds[i]
        if lo is not None:
            e = [0.0] * n
            e[i] = 1.0
            pool.append((e, lo))
        if hi is not None:
            e = [0.0] * n
            e[i] = 1.0
            pool.append((e, hi))
    for coef, rhs, _sense in constraints:
        pool.append((list(coef), rhs))

    def feasible(x: np.ndarray) -> bool:
        for i in range(n):
            lo, hi = bounds[i]
            if lo is not None and x[i] < lo - 1e-6:
                return False
            if hi is not None and x[i] > hi + 1e-6:
                return False
        for coef, rhs, sense in constraints:
            v = float(np.dot(coef, x))
            if sense == "<=" and v > rhs + 1e-6 * max(1.0, abs(rhs)):
                return False
            if sense == ">=" and v < rhs - 1e-6 * max(1.0, abs(rhs)):
                return False
        return True

    best_x, best_obj = None, None
    m = len(pool)
    if m < n:
        return None, None
    for combo in itertools.combinations(range(m), n):
        A = np.array([pool[i][0] for i in combo], dtype=float)
        b = np.array([pool[i][1] for i in combo], dtype=float)
        if abs(np.linalg.det(A)) < 1e-10:
            continue
        x = np.linalg.solve(A, b)
        if not feasible(x):
            continue
        obj = float(np.dot(obj_coef, x))
        if best_obj is None or (maximize and obj > best_obj + tol) or (not maximize and obj < best_obj - tol):
            best_x, best_obj = x, obj
    return best_x, best_obj


def _A_target(target_pct: float) -> float:
    """-ln(1 - target/100): the total Beer-Lambert attenuation (sum mu*x
    in cm) needed to reach a given shielding percentage."""
    if not (0 <= target_pct < 100):
        raise ValueError("target shielding % must be in [0, 100)")
    return -math.log(1 - target_pct / 100.0)


# ------------------------------------------------------------- back-calc
@dataclass
class BackCalcResult:
    scale: float
    thicknesses_mm: list[float]
    achieved_pct: float
    ok: bool
    message: str = ""


def target_backcalc(coatings: dict[str, Coating], layers: list[Layer], energy_kev: float, target_pct: float) -> BackCalcResult:
    """Scale every layer's thickness by the same factor so the scheme
    reaches ``target_pct`` shielding at ``energy_kev``, keeping the
    layer-thickness *ratio* fixed. Beer-Lambert attenuation is linear in a
    uniform thickness scale (A(t) = t * A(1)), so this has a closed form
    -- no search needed, unlike per-layer optimisation below."""
    mus = [layer_mu(coatings, l.coating, energy_kev) for l in layers]
    a1 = sum(mu * l.thickness_mm / 10.0 for mu, l in zip(mus, layers))
    if a1 <= 0:
        return BackCalcResult(scale=float("nan"), thicknesses_mm=[l.thickness_mm for l in layers],
                               achieved_pct=0.0, ok=False, message="current scheme has zero attenuation at this energy")
    a_target = _A_target(target_pct)
    t = a_target / a1
    new_thk = [round(l.thickness_mm * t, 6) for l in layers]
    achieved = (1 - math.exp(-a_target)) * 100
    return BackCalcResult(scale=t, thicknesses_mm=new_thk, achieved_pct=achieved, ok=True)


# ------------------------------------------------------- single-energy opt
@dataclass
class LayerBound:
    min_mm: float = 0.0
    max_mm: Optional[float] = None


@dataclass
class OptimizeResult:
    ok: bool
    thicknesses_mm: Optional[list[float]] = None
    achieved_shielding_pct: dict | None = None  # {energy_kev: pct}
    raw_material_cost_per_m2: Optional[float] = None
    binding_constraints: list[str] = field(default_factory=list)
    message: str = ""


def _unit_cost_per_mm(coating: Coating, composition_prices: dict[str, float]) -> Optional[float]:
    """元/m² per mm of thickness, raw material only (see cost.py's module
    docstring on scope: fixed/overhead fees are constants and do not
    affect *where* the optimum lies, only its absolute cost, so they are
    intentionally excluded from the optimisation objective and added back
    only when reporting a full quotation via models/cost.py)."""
    if coating.density_g_cm3 is None:
        return None
    from .cost import parse_composition

    items = parse_composition(coating.composition_label)
    if not items:
        return None
    price = 0.0
    for it in items:
        p = composition_prices.get(it.formula)
        if p is None:
            return None
        price += it.weight_fraction * p
    return coating.density_g_cm3 * price  # (g/cm3 * mm * 1000 g/m2/mm)/1000 kg/m2 * price = rho*price per mm


def optimize_single_energy(
    coatings: dict[str, Coating],
    layer_coating_names: list[str],
    energy_kev: float,
    mode: Literal["minCostForTarget", "maxShieldWithinBudget", "maxShieldWithinThicknessCap"],
    composition_prices: dict[str, float],
    target_pct: Optional[float] = None,
    budget_per_m2: Optional[float] = None,
    max_total_thickness_mm: Optional[float] = None,
    max_sigma_g_m2: Optional[float] = None,
    bounds: Optional[list[LayerBound]] = None,
) -> OptimizeResult:
    n = len(layer_coating_names)
    bounds = bounds or [LayerBound() for _ in range(n)]
    mus = []
    for name in layer_coating_names:
        try:
            mus.append(layer_mu(coatings, name, energy_kev))
        except Exception:
            return OptimizeResult(ok=False, message=f"no LAC data for coating {name} at {energy_kev} keV")
    unit_costs = [_unit_cost_per_mm(coatings[name], composition_prices) for name in layer_coating_names]
    densities = [coatings[name].density_g_cm3 for name in layer_coating_names]

    box_bounds = [(b.min_mm, b.max_mm) for b in bounds]
    extra: list[tuple[list[float], float, str]] = []
    if max_total_thickness_mm is not None:
        extra.append(([1.0] * n, max_total_thickness_mm, "<="))
    if max_sigma_g_m2 is not None and all(d is not None for d in densities):
        extra.append(([d for d in densities], max_sigma_g_m2 / 1000.0, "<="))  # sigma(g/m2)=rho*d*1000 -> rho*d <= cap/1000

    mu_coef = [mu / 10.0 for mu in mus]  # per-mm attenuation contribution (cm^-1 * mm/10 = cm^-1*cm)

    if mode == "minCostForTarget":
        if target_pct is None:
            return OptimizeResult(ok=False, message="target_pct is required for minCostForTarget")
        if any(c is None for c in unit_costs):
            return OptimizeResult(ok=False, message="missing price for one or more layers' composition")
        cons = extra + [(mu_coef, _A_target(target_pct), ">=")]
        x, obj = _vertex_lp(n, box_bounds, cons, unit_costs, maximize=False)
        if x is None:
            return OptimizeResult(ok=False, message="infeasible: cannot reach target within the given bounds")
        achieved_A = float(np.dot(mu_coef, x))
        return OptimizeResult(ok=True, thicknesses_mm=[round(v, 6) for v in x],
                               achieved_shielding_pct={energy_kev: round((1 - math.exp(-achieved_A)) * 100, 4)},
                               raw_material_cost_per_m2=round(obj, 6))

    if mode == "maxShieldWithinBudget":
        if budget_per_m2 is None:
            return OptimizeResult(ok=False, message="budget_per_m2 is required for maxShieldWithinBudget")
        if any(c is None for c in unit_costs):
            return OptimizeResult(ok=False, message="missing price for one or more layers' composition")
        cons = extra + [(unit_costs, budget_per_m2, "<=")]
        x, obj = _vertex_lp(n, box_bounds, cons, mu_coef, maximize=True)
        if x is None:
            return OptimizeResult(ok=False, message="infeasible within the given budget/bounds")
        cost = float(np.dot(unit_costs, x))
        return OptimizeResult(ok=True, thicknesses_mm=[round(v, 6) for v in x],
                               achieved_shielding_pct={energy_kev: round((1 - math.exp(-obj)) * 100, 4)},
                               raw_material_cost_per_m2=round(cost, 6))

    if mode == "maxShieldWithinThicknessCap":
        if max_total_thickness_mm is None:
            return OptimizeResult(ok=False, message="max_total_thickness_mm is required for this mode")
        x, obj = _vertex_lp(n, box_bounds, extra, mu_coef, maximize=True)
        if x is None:
            return OptimizeResult(ok=False, message="infeasible within the given bounds")
        cost = None if any(c is None for c in unit_costs) else float(np.dot(unit_costs, x))
        return OptimizeResult(ok=True, thicknesses_mm=[round(v, 6) for v in x],
                               achieved_shielding_pct={energy_kev: round((1 - math.exp(-obj)) * 100, 4)},
                               raw_material_cost_per_m2=(round(cost, 6) if cost is not None else None))

    return OptimizeResult(ok=False, message=f"unknown mode: {mode}")


# ------------------------------------------------------- multi-energy opt
@dataclass
class EnergyRequirement:
    energy_kev: float
    target_pct: float


def optimize_multi_energy(
    coatings: dict[str, Coating],
    layer_coating_names: list[str],
    requirements: list[EnergyRequirement],
    composition_prices: dict[str, float],
    max_total_thickness_mm: Optional[float] = None,
    max_sigma_g_m2: Optional[float] = None,
    bounds: Optional[list[LayerBound]] = None,
) -> OptimizeResult:
    """Minimise raw-material cost subject to *all* energy requirements
    simultaneously ('energy >= target%' for each). Reports which
    constraints are binding (active, i.e. met with ~0 slack) at the
    optimum -- the original prototype highlighted these as the
    "bottleneck" energy(ies)."""
    n = len(layer_coating_names)
    bounds = bounds or [LayerBound() for _ in range(n)]
    unit_costs = [_unit_cost_per_mm(coatings[name], composition_prices) for name in layer_coating_names]
    if any(c is None for c in unit_costs):
        return OptimizeResult(ok=False, message="missing price for one or more layers' composition")
    densities = [coatings[name].density_g_cm3 for name in layer_coating_names]

    box_bounds = [(b.min_mm, b.max_mm) for b in bounds]
    cons: list[tuple[list[float], float, str]] = []
    req_coefs = []
    for req in requirements:
        mu_coef = [layer_mu(coatings, name, req.energy_kev) / 10.0 for name in layer_coating_names]
        req_coefs.append(mu_coef)
        cons.append((mu_coef, _A_target(req.target_pct), ">="))
    if max_total_thickness_mm is not None:
        cons.append(([1.0] * n, max_total_thickness_mm, "<="))
    if max_sigma_g_m2 is not None and all(d is not None for d in densities):
        cons.append((densities, max_sigma_g_m2 / 1000.0, "<="))

    x, obj = _vertex_lp(n, box_bounds, cons, unit_costs, maximize=False)
    if x is None:
        return OptimizeResult(ok=False, message="infeasible: cannot satisfy all energy requirements within the given bounds")

    achieved = {}
    binding = []
    for req, mu_coef in zip(requirements, req_coefs):
        A = float(np.dot(mu_coef, x))
        achieved[req.energy_kev] = round((1 - math.exp(-A)) * 100, 4)
        if abs(A - _A_target(req.target_pct)) < 1e-4 * max(1.0, _A_target(req.target_pct)):
            binding.append(req.energy_kev)
    return OptimizeResult(ok=True, thicknesses_mm=[round(v, 6) for v in x], achieved_shielding_pct=achieved,
                           raw_material_cost_per_m2=round(obj, 6), binding_constraints=[f"{e} keV" for e in binding])
