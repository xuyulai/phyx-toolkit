"""Scheme parsing helpers: quick-input strings like 'S1(0.6)+S2(0.5)+S1(0.4)'."""
from __future__ import annotations

import re

from .shielding import Layer

_TOKEN = re.compile(r"^([A-Za-z0-9_]+)\s*(?:[\(（:]\s*([\d.]+)\s*(?:mm)?\s*[\)）]?)?$")


def parse_scheme_text(text: str, known_coatings: set[str], default_thickness_mm: float = 0.5) -> list[Layer]:
    """Parse order-sensitive layer text; unspecified thicknesses default to
    ``default_thickness_mm`` (matching the original tool's quick-input
    behaviour: missing thickness -> 0.5 mm, adjustable afterwards)."""
    layers = []
    for tok in text.split("+"):
        tok = tok.strip()
        if not tok:
            continue
        m = _TOKEN.match(tok)
        if not m:
            raise ValueError(f"cannot parse layer token: {tok!r}")
        name = m.group(1)
        match = next((c for c in known_coatings if c.lower() == name.lower()), None)
        if not match:
            raise ValueError(f"unknown coating: {name!r}")
        d = float(m.group(2)) if m.group(2) else default_thickness_mm
        layers.append(Layer(coating=match, thickness_mm=d))
    if not layers:
        raise ValueError("empty scheme")
    return layers


def scheme_label(layers: list[Layer]) -> str:
    return "+".join(f"{l.coating}({l.thickness_mm:g}mm)" for l in layers)
