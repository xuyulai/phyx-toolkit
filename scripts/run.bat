@echo off
REM One-click launcher for Windows: sets up the Python venv, installs the
REM backend, and starts BOTH the FastAPI backend and the Next.js frontend
REM together (installing npm deps on first run). Ctrl+C stops both.
cd /d "%~dp0\.."
if not exist .venv (
  python -m venv .venv
)
call .venv\Scripts\activate.bat
pip install -q -e .
python scripts\start.py %*
