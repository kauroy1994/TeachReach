@echo off
rem Starts the teacher twin on Windows: the voice service (WSL, GPU) and the server, then opens http://127.0.0.1:8000.
rem First-time setup: docs\SETUP_WINDOWS.md. Ollama must be running too (tray icon) unless config.yaml uses an API.
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  echo The server is not installed yet. Run setup.bat first.
  pause & exit /b 1
)
rem WSL distro that holds the voice service. Set WSL_DISTRO (setx WSL_DISTRO name) if yours has another name;
rem set WSL_USER only if the voice service was installed for a Linux user other than the distro's default user.
if "%WSL_DISTRO%"=="" set WSL_DISTRO=Ubuntu-24.04
set WSL_U=
if not "%WSL_USER%"=="" set WSL_U=-u %WSL_USER%
set TWIN_WSL=
for /f "delims=" %%p in ('wsl -d %WSL_DISTRO% wslpath -a "%CD%" 2^>nul') do set TWIN_WSL=%%p
if "%TWIN_WSL%"=="" (
  echo WSL distro "%WSL_DISTRO%" not found: starting without the voice service ^(browser voice instead^).
) else (
  rem Takes 15-30 s to warm up; until then the pages use the browser voice.
  start "teacher voice (WSL)" wsl -d %WSL_DISTRO% %WSL_U% -- bash "%TWIN_WSL%/tools/voice/run_voice.sh"
)
start "" http://127.0.0.1:8000
.venv\Scripts\python -m uvicorn server.app:app --host 127.0.0.1 --port 8000
pause
