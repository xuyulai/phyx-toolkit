#!/usr/bin/env python3
"""
Encrypt your own measured-data CSV into the server-side core dataset file
(``instance/core_data.enc`` by default). This file -- and the key used to
encrypt it -- must NEVER be committed to git (see .gitignore); it is meant
to be generated locally on the machine that runs the server, or deployed
out-of-band by whoever operates it.

Usage:
    python scripts/encrypt_core_data.py path/to/your_measurements.csv
    python scripts/encrypt_core_data.py path/to/your_measurements.csv --out /secure/path/core_data.enc

The CSV must use the same columns as the blank import template (see
``GET /api/lead/import/template`` or ``phyx_shield.io.csv_import.COLUMNS``).
"""
from __future__ import annotations

import argparse
import csv
import io
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))  # noqa: E402

from phyx_shield import security  # noqa: E402
from phyx_shield.io.csv_import import COLUMNS  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("csv_path", help="Path to your measured-data CSV")
    ap.add_argument("--out", default=None, help="Output path (default: instance/core_data.enc)")
    args = ap.parse_args()

    text = Path(args.csv_path).read_text(encoding="utf-8-sig")
    lines = [l for l in text.splitlines() if not l.strip().startswith("#")]
    reader = csv.DictReader(io.StringIO("\n".join(lines)))
    rows = []
    for i, row in enumerate(reader, start=1):
        rows.append({
            "id": i,
            "test_report": row.get("test_report", "") or "",
            "sample": row.get("sample", "") or "",
            "layers_text": row.get("layers", "") or "",
            "areal_density_gm2": float(row["areal_density_gm2"]) if row.get("areal_density_gm2") else None,
            "thickness_mm": float(row["thickness_mm"]) if row.get("thickness_mm") else None,
            "T": float(row["T"]) if row.get("T") not in (None, "") else None,
            "S": float(row["S"]) if row.get("S") not in (None, "") else None,
            "Pb_mm": float(row["Pb_mm"]) if row.get("Pb_mm") not in (None, "") else None,
            "kV": float(row["kV"]) if row.get("kV") not in (None, "") else None,
            "keV_eff": float(row["keV_eff"]) if row.get("keV_eff") not in (None, "") else None,
            "quality": row.get("quality", "医用宽谱") or "医用宽谱",
            "use_in_fit": str(row.get("use_in_fit", "1")).strip() not in ("0", "false", "False"),
            "note": row.get("note", "") or "",
        })

    out_path = Path(args.out) if args.out else (Path(__file__).resolve().parents[1] / "instance" / "core_data.enc")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    blob = security.encrypt_bytes(__import__("json").dumps(rows, ensure_ascii=False).encode("utf-8"))
    out_path.write_bytes(blob)
    print(f"Encrypted {len(rows)} rows -> {out_path}")
    print("Reminder: this file (and instance/secret.key) must stay out of git.")


if __name__ == "__main__":
    main()
