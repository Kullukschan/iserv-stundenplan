@echo off
rem Richtet die tägliche Klassenbuch-Sicherung in der Windows-Aufgabenplanung ein (17:30 Uhr).
cd /d "%~dp0"
if not exist sicherung.ini (
  copy sicherung-vorlage.ini sicherung.ini >nul
  echo Bitte zuerst sicherung.ini ausfuellen. Sie wird jetzt geoeffnet.
  notepad sicherung.ini
)
python -m pip install --quiet pyzipper
echo Testmail wird gesendet ...
python klassenbuch_sicherung.py --test || (echo Testmail fehlgeschlagen. Bitte Einstellungen pruefen. & pause & exit /b 1)
schtasks /Create /SC DAILY /TN "Klassenbuch-Sicherung" /TR "\"%~dp0Sicherung-starten.bat\"" /ST 17:30 /F
echo Fertig: Die Sicherung laeuft jeden Tag um 17:30 Uhr, wenn sich etwas geaendert hat.
pause
