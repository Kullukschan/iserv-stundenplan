@echo off
rem Startet den Stundenplan-Solver als lokalen Dienst (nur auf diesem PC erreichbar).
cd /d "%~dp0"
set PY=python
where py >nul 2>nul && set PY=py -3
%PY% -c "import ortools" 2>nul
if errorlevel 1 (
  echo OR-Tools wird einmalig installiert ...
  %PY% -m pip install --user -r requirements.txt
)
%PY% stundenplan_solver.py --server
pause
