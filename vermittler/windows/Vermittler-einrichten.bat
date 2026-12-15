@echo off
rem Klassenbuch-Vermittler beim Hochfahren starten (ohne Anmeldung). Per Doppelklick ausfuehren.
rem Fragt nach Administratorrechten.
net session >nul 2>&1
if %errorlevel% neq 0 (
  powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
  exit /b
)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0einrichten.ps1"
echo.
pause
