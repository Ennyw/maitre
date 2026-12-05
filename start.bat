@echo off
REM Starts Maitre from a source checkout. First run installs everything it needs.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Setting up for the first time...
  python -m venv .venv || (echo Python 3.10+ is required. Install it from python.org and run this again. & pause & exit /b 1)
  ".venv\Scripts\python.exe" -m pip install -q -r requirements.txt
)
".venv\Scripts\python.exe" run.py
pause
