@echo off
rem Planungsauftrag (JSON) auf diese Datei ziehen. Das Ergebnis landet als ergebnis.json daneben.
set PY=python
where py >nul 2>nul && set PY=py -3
if "%~1"=="" (
  echo Bitte die Datei planungsauftrag.json auf dieses Symbol ziehen.
  pause
  exit /b
)
%PY% "%~dp0stundenplan_solver.py" "%~1"
pause
