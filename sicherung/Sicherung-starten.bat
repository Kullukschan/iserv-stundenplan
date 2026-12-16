@echo off
rem Startet die Klassenbuch-Sicherung einmal (wird von der Aufgabenplanung täglich aufgerufen).
cd /d "%~dp0"
python klassenbuch_sicherung.py %*
