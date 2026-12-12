@echo off
rem Serves the TeachReach site (this repository) at http://localhost:8080 and opens CS 483/583 Module 01 office hours.
rem Start run.bat first for the 3D head; without it the site works as on GitHub Pages (portrait + browser voice).
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  echo Run setup.bat first.
  pause & exit /b 1
)
start "" http://localhost:8080/courses/ml-foundations/module-01/office.html
.venv\Scripts\python -m http.server 8080 --bind 127.0.0.1 --directory ..
pause
