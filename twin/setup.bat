@echo off
rem Installs the teacher twin server on Windows (Python environment in twin\.venv) and builds the TeachReach
rem passages the brain answers from. The GPU voice service is installed separately in WSL (docs\SETUP_WINDOWS.md).
cd /d "%~dp0"
py -3 --version >nul 2>&1
if errorlevel 1 (
  echo Python 3.10 or newer was not found. Install it from python.org, tick "Add python.exe to PATH", then rerun.
  pause & exit /b 1
)
if not exist .venv py -3 -m venv .venv
.venv\Scripts\python -m pip install --upgrade pip
.venv\Scripts\python -m pip install -r requirements.txt
if errorlevel 1 ( echo Installing the Python packages failed. & pause & exit /b 1 )
echo.
echo Building the TeachReach passages (tutor-worker\generated\sources.json)...
pushd ..
set PYTHONUTF8=1
twin\.venv\Scripts\python scripts\build_tutor_index.py
if errorlevel 1 ( popd & echo Building the passages failed. & pause & exit /b 1 )
rem the build rewrites the committed answer banks with Windows line endings: undo that
git checkout -- assets/tutor/answers 2>nul
popd
echo.
echo Setup finished. Next: install the voice service and the brain (docs\SETUP_WINDOWS.md), then run run.bat.
echo Check what is ready at any time with:  .venv\Scripts\python tools\check_setup.py
pause
