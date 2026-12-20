"""Backend-only launcher (API + Swagger docs at /docs, no UI mounted here).

For the full app -- backend AND the Next.js frontend together, one
command -- use ``python scripts/start.py`` (or ``scripts/run.sh`` /
``scripts/run.bat``) instead. This entrypoint is for API-only use, e.g.
when something else serves the frontend, or during backend development.
"""
from __future__ import annotations

import argparse
import threading
import time
import webbrowser

import uvicorn

from . import i18n


def main() -> None:
    ap = argparse.ArgumentParser(description="Run the Phy-X Shielding Toolkit server.")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args()

    lang = i18n.detect_os_language()
    print(i18n.t("app.title", lang))
    url = f"http://{args.host}:{args.port}"
    print(f"API (backend only) -> {url}  (docs: {url}/docs)")
    print("For the full app with the Next.js UI, run `python scripts/start.py` instead.")

    if not args.no_browser:
        threading.Thread(target=lambda: (time.sleep(1.0), webbrowser.open(url)), daemon=True).start()

    uvicorn.run("phyx_shield.server.app:app", host=args.host, port=args.port, reload=False)


if __name__ == "__main__":
    main()
