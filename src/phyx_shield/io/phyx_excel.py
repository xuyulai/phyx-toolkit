"""
Parse a Phy-X/PSD exported Excel workbook into ``Coating`` objects.

The original browser prototype had to hand-roll a ZIP/XML parser because
browsers cannot rely on a styled-sheet-tolerant Excel library; on the
server we just use ``openpyxl`` directly, which is both simpler and more
robust (it also tolerates the malformed style sheet that defeated
``pandas.read_excel`` in earlier investigation of these files).
"""
from __future__ import annotations

from typing import Optional

import openpyxl

from ..models.shielding import Coating

MEV_TO_KEV = 1000.0


def _sheet_names(wb) -> list[str]:
    return wb.sheetnames


def load_coatings_from_workbook(path: str) -> dict[str, Coating]:
    wb = openpyxl.load_workbook(path, data_only=True)
    names = _sheet_names(wb)
    if "LAC" not in names:
        raise ValueError("workbook has no 'LAC' sheet -- is this a Phy-X/PSD export?")
    lac_ws = wb["LAC"]
    r_ws = wb["R"] if "R" in names else None

    # Header row: column 1 = Energy (MeV), column 2 usually blank/unit,
    # columns 3.. = S1, S2, ... (same layout the JS parser relied on).
    header = [c.value for c in next(lac_ws.iter_rows(min_row=1, max_row=1))]
    coating_cols = {}
    for idx, h in enumerate(header):
        if isinstance(h, str) and h.strip().upper().startswith("S") and h.strip()[1:].isdigit():
            coating_cols[h.strip()] = idx

    coatings: dict[str, Coating] = {
        name: Coating(name=name, density_g_cm3=None) for name in coating_cols
    }

    for row in lac_ws.iter_rows(min_row=2, values_only=True):
        e_mev = row[0]
        if e_mev is None:
            continue
        e_kev = float(e_mev) * MEV_TO_KEV
        for name, col in coating_cols.items():
            v = row[col] if col < len(row) else None
            if v is not None:
                coatings[name].lac[round(e_kev, 4)] = float(v)

    if r_ws is not None:
        r_header = [c.value for c in next(r_ws.iter_rows(min_row=1, max_row=1))]
        r_cols = {}
        for idx, h in enumerate(r_header):
            if isinstance(h, str) and h.strip() in coating_cols:
                r_cols[h.strip()] = idx
        for row in r_ws.iter_rows(min_row=2, values_only=True):
            e_mev = row[0]
            if e_mev is None:
                continue
            e_kev = round(float(e_mev) * MEV_TO_KEV, 4)
            for name, col in r_cols.items():
                v = row[col] if col < len(row) else None
                if v is not None:
                    coatings[name].compton_ratio[e_kev] = float(v)

    # density + composition from each coating's own sheet (B4 = density,
    # per the layout documented for the original tool).
    for name in coating_cols:
        if name in names:
            ws = wb[name]
            density = ws["B4"].value
            if isinstance(density, (int, float)):
                coatings[name].density_g_cm3 = float(density)
            label = _find_composition_label(wb, name)
            if label:
                coatings[name].composition_label = label
    return coatings


def _find_composition_label(wb, coating_name: str) -> Optional[str]:
    """The MAIN sheet carries rows like 'S1 ->' followed by the
    composition string, per the original tool's parsing notes."""
    if "MAIN" not in wb.sheetnames:
        return None
    ws = wb["MAIN"]
    for row in ws.iter_rows(values_only=True):
        for i, cell in enumerate(row):
            if isinstance(cell, str) and cell.strip().rstrip(":") == f"{coating_name} ->":
                for nxt in row[i + 1:]:
                    if isinstance(nxt, str) and nxt.strip():
                        return nxt.strip()
    return None
