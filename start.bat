@echo off
REM Starts Maitre from a source download (the "Source code (zip)" on GitHub, or a git clone).
REM Most people want Maitre-Setup.exe or Maitre-Portable.zip from the Releases page instead: no Python needed.
setlocal
cd /d "%~dp0"
if exist ".venv\installed.ok" goto run

echo Setting up Maitre for the first time (a few minutes)...
set "PY="
py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1 && set "PY=py -3"
if not defined PY python -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1 && set "PY=python"
if not defined PY (
  echo.
  echo Python 3.10 or newer was not found.
  echo Install it from https://www.python.org/downloads/ ^(tick "Add python.exe to PATH"^), then run this again.
  echo Or skip Python entirely: download Maitre-Portable.zip from https://github.com/Ennyw/maitre/releases/latest
  pause
  exit /b 1
)
if exist ".venv" rmdir /s /q ".venv"
%PY% -m venv .venv || goto failed
".venv\Scripts\python.exe" -m pip install -q --disable-pip-version-check -r requirements.txt || goto failed
echo ok> ".venv\installed.ok"

:run
".venv\Scripts\python.exe" run.py
pause
exit /b 0

:failed
echo.
echo Setup did not finish. If this is a work PC, a proxy may block Python downloads ^(pypi.org^).
echo Try another network, or use Maitre-Portable.zip from https://github.com/Ennyw/maitre/releases/latest
if exist ".venv" rmdir /s /q ".venv"
pause
exit /b 1
