"""
Loads the server-side (never exported, never shipped to the browser) core
measured-data file, decrypting it in memory. If no encrypted dataset is
configured, falls back to a small, clearly-labelled synthetic example
dataset so the open-source code is runnable and testable out of the box
without anyone's proprietary measurements.

Guarantee enforced here: ``load_core_points()`` returns a list of
``MeasuredPoint``; callers (``server/app.py``) must only ever derive
*aggregate* model objects (fits, ratios) from it for API responses --
never echo a raw point back to the client. See ``server/app.py``'s route
docstrings for where that boundary is enforced.
"""
from __future__ import annotations

import os
from pathlib import Path

from . import security
from .models.lead_equivalent import MeasuredPoint

DEFAULT_DATA_PATH = Path(__file__).resolve().parents[2] / "instance" / "core_data.enc"


def _data_path() -> Path:
    override = os.environ.get("PHYX_SHIELD_DATA")
    return Path(override) if override else DEFAULT_DATA_PATH


def _example_points() -> list[MeasuredPoint]:
    """A tiny, obviously-synthetic dataset (NOT real measurements) so the
    repository is runnable without anyone's proprietary data. Replace by
    encrypting your own CSV with ``scripts/encrypt_core_data.py``."""
    raw = [
        dict(id=1, test_report="EXAMPLE-01", sample="demo", layers_text="", areal_density_gm2=None,
             thickness_mm=None, T=0.25, S=0.75, Pb_mm=0.22, kV=120, keV_eff=100, quality="医用宽谱", use_in_fit=True),
        dict(id=2, test_report="EXAMPLE-02", sample="demo", layers_text="", areal_density_gm2=None,
             thickness_mm=None, T=0.12, S=0.88, Pb_mm=0.27, kV=120, keV_eff=100, quality="医用宽谱", use_in_fit=True),
        dict(id=3, test_report="EXAMPLE-03", sample="demo", layers_text="", areal_density_gm2=None,
             thickness_mm=None, T=0.58, S=0.42, Pb_mm=0.20, kV=None, keV_eff=80, quality="放射性核素", use_in_fit=True),
    ]
    return [MeasuredPoint(**r) for r in raw]


def load_core_points() -> tuple[list[MeasuredPoint], dict]:
    """Returns (points, status) where status describes whether a real
    encrypted dataset was loaded or the example fallback is in use."""
    path = _data_path()
    if not path.exists():
        return _example_points(), {
            "source": "example",
            "message": (
                f"No encrypted core dataset found at {path}. Using a small synthetic "
                "example so the server is runnable. Run scripts/encrypt_core_data.py "
                "to install your own measurement data."
            ),
        }
    try:
        blob = path.read_bytes()
        rows = security.decrypt_json(blob)
        points = [MeasuredPoint(**r) for r in rows]
        return points, {"source": "encrypted", "count": len(points)}
    except Exception as e:  # noqa: BLE001 - surfaced to admin via /api/status, not to raw clients
        return _example_points(), {"source": "example", "message": f"failed to decrypt core dataset: {e}"}
