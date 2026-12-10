# Stundenplaner für IServ-Schulen

Ein Stundenplan-Werkzeug mit Drag & Drop, das als **einzelne HTML-Datei** läuft. Es braucht keinen eigenen Server und keine Installation: Die Datei und die Plandaten liegen im IServ-Dateibereich der Schule.

## Benutzung

1. `stundenplan.html` herunterladen und in einem aktuellen Browser öffnen (Chrome, Edge, Firefox).
2. Unter **Stammdaten** oder **Import** Lehrkräfte, Klassen, Schüler, Räume und Kurse eintragen. Beispieldaten sind beim ersten Öffnen schon vorhanden.
3. Unter **Planen** Kurskarten aus „Offene Stunden“ ins Wochenraster ziehen.
   - Grüne Felder sind frei, rote Felder haben einen Konflikt (Lehrkraft, Klasse oder Raum schon belegt).
   - Raumkarten auf eine Stunde ziehen, um den Raum zu ändern.
   - Stunden zurück in „Offene Stunden“ ziehen, um sie zu entfernen. Strg+Z macht rückgängig.
4. **Speichern** lädt eine Datei `stundenplan-daten-JJJJ-MM-TT.json` herunter. Diese Datei in IServ (Dateien, z. B. Gruppenordner der Stundenplaner) ablegen und beim nächsten Mal mit **Datei öffnen** laden.

Der Browser merkt sich den letzten Stand zusätzlich lokal. Die gespeicherte Datei ist aber der verbindliche Stand.

## CSV-Import

Erste Zeile = Spaltennamen, Trennzeichen Semikolon oder Komma.

| Art | Spalten | Beispiel |
| --- | --- | --- |
| Lehrkräfte | Kürzel; Name | `MÜL;Frau Müller` |
| Klassen | Name | `5a` |
| Schüler | Name; Klasse | `Max Muster;5a` |
| Räume | Name; Plätze | `101;30` |
| Kurse | Fach; Lehrkraft (Kürzel); Klassen; Stunden | `Sport;KRA;5a/5b;3` |

## Grenzen

- Es kann immer nur eine Person gleichzeitig planen, weil die Daten in einer Datei liegen.
- Keine A/B-Wochen und keine Kopplungen über Klassen hinaus außer gemeinsamen Kursen (geplant).

## Entwicklung

`node tests/smoke-test.js` startet einen kurzen Browser-Test (Playwright).
