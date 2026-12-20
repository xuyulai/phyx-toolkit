#!/usr/bin/env python3
"""
One-click launcher: starts the FastAPI backend AND the Next.js frontend
together, on Windows/macOS/Linux, and opens the browser once both are up.
Ctrl+C stops both cleanly.

Usage:
    python scripts/start.py                 # install web deps if missing, then run both
    python scripts/start.py --backend-only  # just the API (see also `python -m phyx_shield.cli`)
    python scripts/start.py --no-browser     # don't auto-open a browser tab
    python scripts/start.py --backend-port 8765 --web-port 3000
"""
from __future__ import annotations

import argparse
import os
import shutil
import signal
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "apps" / "web"


def _npm_cmd() -> str:
    # On Windows, npm is npm.cmd; shutil.which handles the PATHEXT lookup.
    return shutil.which("npm") or shutil.which("npm.cmd") or "npm"


def ensure_web_deps() -> None:
    if (WEB / "node_modules").exists():
        return
    print("[start] apps/web/node_modules not found -- running `npm install` (first run only)...")
    subprocess.run([_npm_cmd(), "install"], cwd=str(WEB), check=True)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--backend-only", action="store_true", help="Only start the FastAPI backend")
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--backend-host", default="127.0.0.1")
    ap.add_argument("--backend-port", type=int, default=8765)
    ap.add_argument("--web-port", type=int, default=3000)
    args = ap.parse_args()

    env = os.environ.copy()
    env["API_PROXY_TARGET"] = f"http://{args.backend_host}:{args.backend_port}"

    procs: list[subprocess.Popen] = []

    backend_cmd = [
        sys.executable, "-m", "uvicorn", "phyx_shield.server.app:app",
        "--host", args.backend_host, "--port", str(args.backend_port),
    ]
    print(f"[start] backend:  {' '.join(backend_cmd)}")
    backend = subprocess.Popen(backend_cmd, cwd=str(ROOT), env=env)
    procs.append(backend)

    web = None
    if not args.backend_only:
        if not (WEB / "package.json").exists():
            print("[start] apps/web not found; running backend-only.")
        else:
            try:
                ensure_web_deps()
                web_cmd = [_npm_cmd(), "run", "dev", "--", "--port", str(args.web_port)]
                print(f"[start] frontend: {' '.join(web_cmd)} (cwd={WEB})")
                web = subprocess.Popen(web_cmd, cwd=str(WEB), env=env)
                procs.append(web)
            except Exception as e:  # noqa: BLE001
                print(f"[start] could not start the frontend ({e}); continuing with backend only. "
                      f"See apps/web/README.md to run it manually.")

    url = f"http://localhost:{args.web_port}" if web else f"http://{args.backend_host}:{args.backend_port}"
    if not args.no_browser:
        def _open():
            time.sleep(2.5 if web else 1.0)
            webbrowser.open(url)
        import threading
        threading.Thread(target=_open, daemon=True).start()
    print(f"[start] ready -> {url}  (Ctrl+C to stop)")

    def _shutdown(*_a):
        print("\n[start] stopping...")
        for p in procs:
            if p.poll() is None:
                try:
                    p.terminate()
                except Exception:
                    pass
        for p in procs:
            try:
                p.wait(timeout=10)
            except Exception:
                p.kill()
        sys.exit(0)

    signal.signal(signal.SIGINT, _shutdown)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, _shutdown)

    # Wait on whichever process exits first; if one dies unexpectedly, bring the other down too.
    while True:
        for p in procs:
            if p.poll() is not None:
                print(f"[start] a process exited (code {p.returncode}); shutting down the rest.")
                _shutdown()
        time.sleep(1)


if __name__ == "__main__":
    main()
