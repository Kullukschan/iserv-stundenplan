# Stundenplaner für IServ-Schulen

Ein Stundenplan-Werkzeug mit Drag & Drop, das als **einzelne HTML-Datei** läuft. Es braucht keinen eigenen Server und keine Installation: Die Datei und die Plandaten liegen im IServ-Dateibereich der Schule.

## Benutzung

1. `stundenplan.html` herunterladen und in einem aktuellen Browser öffnen (Chrome, Edge, Firefox).
2. Unter **Stammdaten** oder **Import** Lehrkräfte, Klassen, Schüler, Räume und Kurse eintragen und jede Klasse einer Abteilung zuordnen. Beispieldaten sind beim ersten Öffnen schon vorhanden.
3. Unter **Zeitraster** für jede Abteilung die Stunden und Pausen festlegen, für jeden Wochentag einzeln (z. B. Grundstufe montags 2. Stunde 08:55–09:40, dienstags 08:50–09:35). Raster verschiedener Abteilungen dürfen sich überschneiden.
4. Unter **Planen** Kurskarten aus „Offene Stunden“ auf eine Stunde ziehen. Die Planansicht zeigt eine echte Zeitachse.
   - Beim Ziehen erscheinen die Stunden aus dem Raster der Abteilung des Kurses: grün = frei, rot = Konflikt.
   - Konflikte werden über die echten Uhrzeiten geprüft, auch zwischen Abteilungen. Wer in beiden Abteilungen unterrichtet, kann also nicht doppelt verplant werden.
   - Raumkarten auf eine Stunde ziehen, um den Raum zu ändern.
   - Stunden zurück in „Offene Stunden“ ziehen, um sie zu entfernen. Strg+Z macht rückgängig.
   - **Eigener Eintrag** (links unten): freier Titel und freie Uhrzeit, z. B. „Klassenkonferenz“ 14:35–15:05, mit beteiligten Lehrkräften, Klassen und Raum. Der Eintrag blockiert diese Zeit und wird bei Konflikten berücksichtigt. Zum Ändern im Plan anklicken.
5. **Speichern** lädt eine Datei `stundenplan-daten-JJJJ-MM-TT.json` herunter. Diese Datei in IServ (Dateien, z. B. Gruppenordner der Stundenplaner) ablegen und beim nächsten Mal mit **Datei öffnen** laden.

Der Browser merkt sich den letzten Stand zusätzlich lokal. Die gespeicherte Datei ist aber der verbindliche Stand.

## CSV-Import

Erste Zeile = Spaltennamen, Trennzeichen Semikolon oder Komma.

| Art | Spalten | Beispiel |
| --- | --- | --- |
| Lehrkräfte | Kürzel; Name | `MÜL;Frau Müller` |
| Klassen | Name; Abteilung | `5a;Sekundarstufe` |
| Schüler | Name; Klasse | `Max Muster;5a` |
| Räume | Name; Plätze | `101;30` |
| Kurse | Fach; Lehrkraft (Kürzel); Klassen; Stunden | `Sport;KRA;5a/5b;3` |

## Grenzen

- Es kann immer nur eine Person gleichzeitig planen, weil die Daten in einer Datei liegen.
- Keine A/B-Wochen (geplant).
- Ein Kurs nutzt das Zeitraster der Abteilung seiner ersten Klasse.

## Entwicklung

`node tests/smoke-test.js` startet einen kurzen Browser-Test (Playwright).
