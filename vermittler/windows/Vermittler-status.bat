@echo off
rem Zeigt, ob der Vermittler laeuft, und die letzten Zeilen des Protokolls.
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$t = Get-ScheduledTask -TaskName 'Klassenbuch-Vermittler' -ErrorAction SilentlyContinue;" ^
  "if (-not $t) { Write-Host 'Autostart ist nicht eingerichtet (Vermittler-einrichten.bat ausfuehren).'; exit }" ^
  "$i = $t | Get-ScheduledTaskInfo;" ^
  "Write-Host ('Status: ' + $t.State + '   letzter Start: ' + $i.LastRunTime + '   Ergebnis: ' + $i.LastTaskResult);" ^
  "$l = Get-ChildItem '%~dp0..\protokoll' -Filter 'vermittler-*.log' -ErrorAction SilentlyContinue | Sort-Object LastWriteTime | Select-Object -Last 1;" ^
  "if ($l) { Write-Host ''; Get-Content $l.FullName -Tail 25 }"
echo.
pause
