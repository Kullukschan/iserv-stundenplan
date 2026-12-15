@echo off
rem Autostart des Klassenbuch-Vermittlers wieder entfernen. Die Daten bleiben erhalten.
net session >nul 2>&1
if %errorlevel% neq 0 (
  powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
  exit /b
)
powershell -NoProfile -ExecutionPolicy Bypass -Command "Stop-ScheduledTask -TaskName 'Klassenbuch-Vermittler' -ErrorAction SilentlyContinue"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0einrichten.ps1" -Entfernen
echo.
pause
