"""
Core Beer-Lambert shielding calculations and areal-density efficiency
analysis, ported from the original tool's ``computeShieldingPercent`` /
``schemeArealDensity`` / areal-efficiency-table logic.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class Layer:
    coating: str
    thickness_mm: float


@dataclass
class Coating:
    """A single coating's physical data, as read from a Phy-X/PSD export."""
    name: str
    density_g_cm3: Optional[float]
    composition_label: str = ""  # e.g. "0.85Bi2O3+0.15C2H3Cl"
    # LAC[E_keV] = linear attenuation coefficient, cm^-1
    lac: dict[float, float] = field(default_factory=dict)
    # Compton-scatter fraction of total attenuation at each energy (optional)
    compton_ratio: dict[float, float] = field(default_factory=dict)


def _loglog_interp(points: list[tuple[float, float]], x: float) -> float:
    """Log-log linear interpolation, matching NIST/XCOM convention and the
    original tool's handling of LAC values at energies not present in the
    source grid."""
    pts = sorted(points)
    if x <= pts[0][0]:
        return pts[0][1]
    if x >= pts[-1][0]:
        return pts[-1][1]
    for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
        if x1 <= x <= x2:
            if x1 == x2:
                return y1
            lx1, lx2, lx = math.log(x1), math.log(x2), math.log(x)
            ly1, ly2 = math.log(y1), math.log(y2)
            return math.exp(ly1 + (lx - lx1) / (lx2 - lx1) * (ly2 - ly1))
    return pts[-1][1]


def coating_lac(coating: Coating, energy_kev: float) -> float:
    if not coating.lac:
        raise ValueError(f"coating {coating.name} has no LAC data")
    if energy_kev in coating.lac:
        return coating.lac[energy_kev]
    return _loglog_interp(list(coating.lac.items()), energy_kev)


def layer_mu(coatings: dict[str, Coating], coating_name: str, energy_kev: float) -> float:
    return coating_lac(coatings[coating_name], energy_kev)


def compton_ratio_at(coatings: dict[str, Coating], coating_name: str, energy_kev: float) -> Optional[float]:
    c = coatings[coating_name]
    if not c.compton_ratio:
        return None
    return _loglog_interp(list(c.compton_ratio.items()), energy_kev)


def areal_density(coatings: dict[str, Coating], coating_name: str, thickness_mm: float) -> Optional[float]:
    """sigma = rho (g/cm^3) * d (mm) * 1000 -> g/m^2"""
    rho = coatings[coating_name].density_g_cm3
    if rho is None:
        return None
    return rho * thickness_mm * 1000


def scheme_areal_density(coatings: dict[str, Coating], layers: list[Layer]) -> Optional[float]:
    total = 0.0
    for l in layers:
        a = areal_density(coatings, l.coating, l.thickness_mm)
        if a is None:
            return None
        total += a
    return total


def scheme_total_thickness(layers: list[Layer]) -> float:
    return sum(l.thickness_mm for l in layers)


@dataclass
class ShieldingResult:
    shielding_pct: float   # 0-100
    transmittance: float   # 0-1
    mu_x: float            # sum(mu_i * x_i), in cm^-1 * cm = dimensionless (x in cm)


def compute_shielding_percent(coatings: dict[str, Coating], layers: list[Layer], energy_kev: float) -> ShieldingResult:
    """Beer-Lambert multi-layer attenuation: T = exp(-sum(mu_i * x_i)),
    shielding% = (1 - T) * 100. Layer order does not affect the result
    (multiplicative independence), matching the original tool's note that
    this single-pass model carries no build-up factor."""
    mux = 0.0
    for l in layers:
        mu = layer_mu(coatings, l.coating, energy_kev)  # cm^-1
        mux += mu * (l.thickness_mm / 10.0)  # mm -> cm
    t = math.exp(-mux)
    return ShieldingResult(shielding_pct=(1 - t) * 100, transmittance=t, mu_x=mux)


@dataclass
class ArealEfficiencyRow:
    scheme_label: str
    sigma_g_m2: Optional[float]
    by_energy: dict[float, dict] = field(default_factory=dict)  # kev -> {efficiency, mu_rho_eff, sigma_for_90pct}


def areal_efficiency_table(coatings: dict[str, Coating], schemes: list[tuple[str, list[Layer]]], energies_kev: list[float]) -> list[ArealEfficiencyRow]:
    rows = []
    for label, layers in schemes:
        sigma = scheme_areal_density(coatings, layers)
        row = ArealEfficiencyRow(scheme_label=label, sigma_g_m2=sigma)
        if sigma and sigma > 0:
            for k in energies_kev:
                r = compute_shielding_percent(coatings, layers, k)
                sigma_cm2 = sigma / 10000.0  # g/m^2 -> g/cm^2
                mu_rho_eff = r.mu_x / sigma_cm2 if sigma_cm2 > 0 else float("nan")  # cm^2/g
                need90 = (math.log(10) / mu_rho_eff * 10000.0) if mu_rho_eff > 0 else float("nan")  # g/m^2
                efficiency = r.shielding_pct / (sigma / 1000.0)  # %/(kg/m^2)
                row.by_energy[k] = {
                    "efficiency_pct_per_kg_m2": efficiency,
                    "mu_rho_eff_cm2_g": mu_rho_eff,
                    "sigma_for_90pct_g_m2": need90,
                }
        rows.append(row)
    return rows
