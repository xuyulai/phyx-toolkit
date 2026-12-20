"""
Cost calculation, rewritten around automatic, single-source-of-truth
inputs (per the 2026-12-19 refactor request):

- Core production parameters are now just: width (m), length (m),
  material-loss rate (%), a single processing fee (per kg of finished
  product), and a fixed per-batch fee. The old per-m^2 "layer fee" /
  "overall fee" pair is gone.
- Each scheme's total weight (kg) is *derived*, not entered: from every
  layer's own areal density (coating density x its own thickness -- the
  exact same thickness/areal-density numbers shown in the shielding
  comparison's Shielding table, see ``shielding.py``) times the
  production width x length.
- Material composition and ratios (e.g. "S1 = 0.87Bi + 0.13C2H3Cl") are
  parsed once from each coating's Phy-X composition label
  (``parse_composition``) and reused everywhere -- the raw-material price
  table only needs a formula -> price mapping, never re-entered ratios.
- A multi-layer scheme's cost is the SUM of each layer computed
  separately (``layer_cost``) -- so e.g. S1(0.65mm)+S1(0.65mm) costs
  exactly twice what a single 0.65mm S1 layer costs, even though it's
  the "same" coating twice.
- Auxiliary materials are now exactly 3 fields: name, price, and a unit
  that says what the price is *per* -- per kg of the scheme's total
  weight, per m^2 of production area, or a flat per-batch amount.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Literal, Optional

from .shielding import Coating, Layer


@dataclass
class CompositionItem:
    formula: str
    weight_fraction: float  # 0-1


def parse_composition(label: str) -> list[CompositionItem]:
    """Parse a composition label like '0.85Bi2O3+0.15C2H3Cl' (or, per the
    refactor's example, '0.87Bi+0.13C2H3Cl') into weight fractions per
    chemical formula/element."""
    items = []
    for tok in (label or "").split("+"):
        tok = tok.strip()
        if not tok:
            continue
        m = re.match(r"^([\d.]+)\s*([A-Za-z0-9()]+)$", tok)
        if not m:
            continue
        items.append(CompositionItem(formula=m.group(2), weight_fraction=float(m.group(1))))
    return items


def unique_materials(compositions: dict[str, list[CompositionItem]]) -> list[str]:
    """Unique material formulas across every uploaded coating, in
    first-seen order -- feeds the raw-material price table's auto-filled
    name column (see server/app.py's /api/cost/materials)."""
    seen: list[str] = []
    for items in compositions.values():
        for it in items:
            if it.formula not in seen:
                seen.append(it.formula)
    return seen


@dataclass
class AuxMaterial:
    name: str
    price: float
    unit: Literal["kg", "m2", "batch"] = "kg"  # price is per kg of scheme weight / per m^2 of area / flat per batch


@dataclass
class ProductionParams:
    width_m: float = 1.0
    length_m: float = 100.0
    loss_pct: float = 0.0
    processing_fee_per_kg: float = 0.0
    shipping_fee_per_kg: float = 0.0      # 运费：freight, charged per kg of the scheme's total weight
    labor_fee_per_batch: float = 0.0      # 人工费：labor, a flat amount per production batch (not per kg)
    fixed_fee_per_batch: float = 0.0

    @property
    def area_m2(self) -> float:
        return self.width_m * self.length_m


@dataclass
class MaterialCost:
    formula: str
    weight_fraction: float
    kg: float
    cost: float


@dataclass
class LayerCost:
    coating: str
    thickness_mm: float
    sigma_kg_m2: float  # = density(g/cm3) x thickness(mm); same areal-density number shown in ⑤'s Shielding table (just kg instead of g)
    weight_kg: float    # sigma_kg_m2 x production area x (1 + loss%) -- this layer's share of the scheme's total weight
    raw_cost: float      # sum of this layer's material costs
    materials: list[MaterialCost] = field(default_factory=list)


def layer_cost(
    coating: Coating,
    composition: list[CompositionItem],
    thickness_mm: float,
    prod: ProductionParams,
    prices: dict[str, float],
) -> Optional[LayerCost]:
    if coating.density_g_cm3 is None or not composition:
        return None
    sigma_kg_m2 = coating.density_g_cm3 * thickness_mm  # g/m^2 = rho*d_mm*1000; kg/m^2 = rho*d_mm
    weight_kg = sigma_kg_m2 * prod.area_m2 * (1 + prod.loss_pct / 100.0)
    materials: list[MaterialCost] = []
    raw_cost = 0.0
    for item in composition:
        price = prices.get(item.formula)
        if price is None:
            return None  # missing price for a material this layer actually uses
        kg = weight_kg * item.weight_fraction
        cost = kg * price
        materials.append(MaterialCost(formula=item.formula, weight_fraction=item.weight_fraction, kg=kg, cost=cost))
        raw_cost += cost
    return LayerCost(coating=coating.name, thickness_mm=thickness_mm, sigma_kg_m2=sigma_kg_m2,
                      weight_kg=weight_kg, raw_cost=raw_cost, materials=materials)


@dataclass
class SchemeCost:
    layers: list[LayerCost]
    total_weight_kg: float
    raw_material_cost: float
    processing_cost: float
    aux_cost: float
    shipping_cost: float
    labor_cost: float
    fixed_fee: float
    total_cost: float      # per production batch (the whole width x length run)
    cost_per_m2: float
    cost_per_kg: float
    ok: bool
    missing_coatings: list[str] = field(default_factory=list)


def scheme_cost(
    coatings: dict[str, Coating],
    compositions: dict[str, list[CompositionItem]],
    layers: list[Layer],
    prices: dict[str, float],
    aux: list[AuxMaterial],
    prod: ProductionParams,
) -> SchemeCost:
    """Cost for one scheme, computed layer-by-layer (each layer instance
    priced independently, then summed -- see module docstring point 4) and
    using exactly the layer thicknesses the scheme was built with in ③④
    (no separate re-entry)."""
    layer_costs: list[LayerCost] = []
    missing: list[str] = []
    for l in layers:
        c = coatings.get(l.coating)
        comp = compositions.get(l.coating, [])
        lc = layer_cost(c, comp, l.thickness_mm, prod, prices) if c else None
        if lc is None:
            missing.append(l.coating)
            continue
        layer_costs.append(lc)

    total_weight = sum(lc.weight_kg for lc in layer_costs)
    raw_cost = sum(lc.raw_cost for lc in layer_costs)
    processing_cost = total_weight * prod.processing_fee_per_kg
    aux_cost = 0.0
    for a in aux:
        if a.unit == "kg":
            aux_cost += a.price * total_weight
        elif a.unit == "m2":
            aux_cost += a.price * prod.area_m2
        else:  # "batch": a flat amount, independent of scale
            aux_cost += a.price
    shipping_cost = total_weight * prod.shipping_fee_per_kg
    labor_cost = prod.labor_fee_per_batch
    fixed = prod.fixed_fee_per_batch
    total = raw_cost + processing_cost + aux_cost + shipping_cost + labor_cost + fixed
    area = prod.area_m2
    return SchemeCost(
        layers=layer_costs, total_weight_kg=total_weight, raw_material_cost=raw_cost,
        processing_cost=processing_cost, aux_cost=aux_cost, shipping_cost=shipping_cost,
        labor_cost=labor_cost, fixed_fee=fixed, total_cost=total,
        cost_per_m2=(total / area if area > 0 else float("nan")),
        cost_per_kg=(total / total_weight if total_weight > 0 else float("nan")),
        ok=not missing, missing_coatings=missing,
    )
