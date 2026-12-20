"""
Import and validate user-supplied measured-data CSV rows, mirroring the
browser prototype's ``pbParseImport`` / ``pbConvertRow`` validation rules
(percentage handling, T+S consistency, quality normalisation, nuclide-name
recognition in the kV column, duplicate detection).

Imported rows are the *only* measured-data rows this server will ever
return to a client (export/preview endpoints operate solely on them) --
the encrypted core dataset never appears in a CSV export or API response.
"""
from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from typing import Optional

from ..models.lead_equivalent import jjg_energy
from ..models.pb_consts import NUCLIDES, nuclide_effective_energy

QUALITIES = ("医用宽谱", "ISO窄谱", "放射性核素")
COLUMNS = [
    "test_report", "sample", "layers", "areal_density_gm2", "thickness_mm",
    "T", "S", "Pb_mm", "kV", "keV_eff", "quality", "use_in_fit", "note",
]

_ALIASES = {
    "test_report": {"test_report", "test", "报告编号", "检测报告", "报告", "报告号"},
    "sample": {"sample", "样品", "样品名称", "样品编号", "名称"},
    "layers": {"layers", "层结构", "涂层结构", "结构"},
    "areal_density_gm2": {"areal_density_gm2", "arealdensity", "g", "面密度"},
    "thickness_mm": {"thickness_mm", "thickness", "thick", "厚度"},
    "T": {"t", "透过率", "transmittance"},
    "S": {"s", "屏蔽率"},
    "Pb_mm": {"pb_mm", "pb", "铅当量", "mmpb"},
    "kV": {"kv", "cond", "管电压", "条件"},
    "keV_eff": {"kev_eff", "kevv", "等效能量", "能量"},
    "quality": {"quality", "辐射质", "射线质"},
    "use_in_fit": {"use_in_fit", "use", "参与拟合", "参与校正"},
    "note": {"note", "备注", "说明"},
}


def _norm(s: str) -> str:
    return re.sub(r"[\s_（）()\[\]/·\-.]", "", s.strip().lower())


@dataclass
class ParsedRow:
    row_number: int
    status: str  # "ok" | "warn" | "err"
    messages: list[str] = field(default_factory=list)
    record: dict = field(default_factory=dict)
    duplicate_of: Optional[str] = None


def _num(s) -> Optional[tuple[float, bool]]:
    if s is None:
        return None
    s = str(s).strip()
    if not s:
        return None
    m = re.search(r"-?\d*\.?\d+(?:[eE][-+]?\d+)?", s.replace(",", ""))
    if not m:
        return None
    return float(m.group(0)), s.rstrip().endswith("%")


def _normalize_quality(raw: str, is_nuclide_kv: bool) -> tuple[Optional[str], bool]:
    s = (raw or "").strip()
    if not s:
        return ("放射性核素" if is_nuclide_kv else "医用宽谱"), not is_nuclide_kv
    if "宽" in s:
        return "医用宽谱", False
    if re.search(r"窄|iso|n-?\d", s, re.I):
        return "ISO窄谱", False
    if re.search(r"核素|单能|同位素|am|cs|co|mono", s, re.I):
        return "放射性核素", False
    return None, False


def _nuclide_from_token(token: str) -> Optional[str]:
    lk = token.lower()
    alt = re.sub(r"^([a-z]+)-?(\d+)$", r"\2\1", lk)
    for n in NUCLIDES:
        nl = n.lower()
        if nl in lk or alt == nl:
            return n
    return None


def parse_csv(text: str, existing_keys: set[str], core_has_key) -> list[ParsedRow]:
    """``core_has_key`` is a callable(key) -> bool used to flag duplicates
    against the encrypted core dataset WITHOUT ever exposing its rows."""
    lines = [l for l in text.splitlines() if not l.strip().startswith("#")]
    reader = csv.reader(io.StringIO("\n".join(lines)))
    rows = list(reader)
    if not rows:
        return []
    header = [_norm(h) for h in rows[0]]
    norm_aliases = {key: {_norm(a) for a in aliases} for key, aliases in _ALIASES.items()}
    col_idx = {}
    for i, h in enumerate(header):
        for key, aliases in norm_aliases.items():
            if h in aliases and key not in col_idx:
                col_idx[key] = i
    missing = []
    if "T" not in col_idx and "S" not in col_idx:
        missing.append("T")
    if "Pb_mm" not in col_idx:
        missing.append("Pb_mm")
    if "kV" not in col_idx and "keV_eff" not in col_idx:
        missing.append("kV/keV_eff")
    if missing:
        raise ValueError(f"missing required column(s): {', '.join(missing)}")

    out: list[ParsedRow] = []
    seen: dict[str, int] = {}
    for i, raw_row in enumerate(rows[1:], start=2):
        get = lambda k: raw_row[col_idx[k]] if k in col_idx and col_idx[k] < len(raw_row) else ""
        pr = ParsedRow(row_number=i, status="ok")
        rec = pr.record
        rec["test_report"] = get("test_report").strip()
        rec["sample"] = re.sub(r"\s+", " ", get("sample")).strip()
        rec["layers_text"] = get("layers").strip()
        rec["note"] = re.sub(r"\s+", " ", get("note")).strip()
        gN, thkN = _num(get("areal_density_gm2")), _num(get("thickness_mm"))
        rec["areal_density_gm2"] = gN[0] if gN else None
        rec["thickness_mm"] = thkN[0] if thkN else None

        tN, sN = _num(get("T")), _num(get("S"))
        T = S = None
        if tN:
            T = tN[0] / 100 if (tN[1] or tN[0] > 1) and tN[0] <= 100 else tN[0]
            if tN[1] or tN[0] > 1:
                pr.messages.append(f"T={tN[0]} treated as a percentage -> {T:.4f}")
        if sN:
            S = sN[0] / 100 if (sN[1] or sN[0] > 1) and sN[0] <= 100 else sN[0]
        if T is None and S is not None:
            T = 1 - S
            pr.messages.append("T missing, filled from T = 1 - S")
        if T is None:
            pr.status = "err"
            pr.messages.append("missing transmittance T")
        elif not (0 < T <= 1):
            pr.status = "err"
            pr.messages.append(f"T must be in (0, 1] (got {T})")
        rec["T"] = T
        rec["S"] = S if S is not None else (round(1 - T, 6) if T is not None else None)

        ks = get("kV").strip().replace(" ", "")
        kV, nuc = None, None
        if ks:
            m = re.match(r"^(\d+(?:\.\d+)?)(kv)?$", ks, re.I)
            if m:
                kV = float(m.group(1))
            else:
                nuc = _nuclide_from_token(ks)
        rec["kV"] = kV

        e_val = _num(get("keV_eff"))
        E = e_val[0] if e_val else None
        if E is None and nuc:
            E = round(nuclide_effective_energy(nuc), 1)
            pr.messages.append(f"energy filled from nuclide line(s) -> {E} keV")
        if E is None and kV is not None:
            e2, note, extrap = jjg_energy(kV)
            E = round(e2, 1)
            pr.messages.append(f"effective energy filled from JJG 393 Table B1 -> {E} keV")
        if E is None and kV is None:
            pr.status = "err"
            pr.messages.append("missing kV or keV_eff")
        rec["keV_eff"] = E

        q, guessed = _normalize_quality(get("quality"), is_nuclide_kv=bool(nuc) or ks == "")
        if q is None:
            pr.status = "err"
            pr.messages.append("quality must be one of 医用宽谱/ISO窄谱/放射性核素")
            q = "医用宽谱"
        elif guessed:
            pr.messages.append("quality blank, assumed 医用宽谱 -- please confirm")
        rec["quality"] = q
        if q == "医用宽谱" and kV is None and pr.status != "err":
            pr.status = "err"
            pr.messages.append("医用宽谱 rows must specify kV")

        pN = _num(get("Pb_mm"))
        rec["Pb_mm"] = pN[0] if pN else None

        use_raw = get("use_in_fit").strip().lower()
        use = not re.match(r"^(0|false|否|n|no)$", use_raw) if use_raw else True
        if rec["Pb_mm"] is None:
            use = False
            pr.messages.append("no Pb_mm value; recorded but excluded from fitting")
        if T is not None and T < 0.005:
            use = False
            pr.messages.append("T<0.005 is below reliable resolution; excluded from fitting")
        rec["use_in_fit"] = use

        key = "|".join(str(rec.get(k)) for k in ("test_report", "sample", "kV", "keV_eff", "T", "Pb_mm"))
        if pr.status != "err":
            if core_has_key(key):
                pr.duplicate_of = "matches the server's core dataset"
            elif key in seen:
                pr.duplicate_of = f"duplicate of row {seen[key]}"
            else:
                seen[key] = i
        if pr.status == "ok" and pr.messages:
            pr.status = "warn"
        out.append(pr)
    return out


# Internal records use `layers_text` (matching MeasuredPoint's field name);
# the user-facing CSV column is called `layers` (matching the template).
_COLUMN_TO_RECORD_KEY = {"layers": "layers_text"}


def rows_to_csv(records: list[dict]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(COLUMNS)
    for r in records:
        w.writerow([r.get(_COLUMN_TO_RECORD_KEY.get(c, c), "") for c in COLUMNS])
    return "\ufeff" + buf.getvalue()


def blank_template(lang: str = "zh") -> str:
    if lang == "en":
        header = [
            "# Measured-data import template. Lines starting with # are comments and are ignored on import.",
            "# Required: T (transmittance, 0-1, e.g. 0.112), Pb_mm (reported lead equivalent), kV or keV_eff, quality (医用宽谱/ISO窄谱/放射性核素).",
            "# quality: 医用宽谱 = medical broad spectrum, ISO窄谱 = ISO 4037 narrow spectrum, 放射性核素 = radionuclide.",
            "# layers (recommended): e.g. S1(0.6)+S2(0.5); enables coating-measurement calibration of the model.",
        ]
    else:
        header = [
            "# 铅当量实测数据导入模板。以 # 开头的行为说明，导入时自动忽略。",
            "# 必填：T（透过率 0~1，如 0.112）、Pb_mm（检测报告给出的铅当量）、kV 或 keV_eff、quality（医用宽谱/ISO窄谱/放射性核素）。",
            "# layers（建议填写）：如 S1(0.6)+S2(0.5)，填写后可用于校准模型。",
        ]
    return "\ufeff" + "\n".join(header) + "\n" + ",".join(COLUMNS) + "\n"
