# Solver-Programm für den Stundenplaner

Das Programm `stundenplan_solver.py` berechnet Stundenpläne mit mathematischer Optimierung (Google OR-Tools, Verfahren CP-SAT). Das Webtool schickt ihm einen Planungsauftrag und übernimmt das Ergebnis.

## Was das Programm rechnet

Jede offene Stunde (bei Schienen: jede gemeinsame Schienenstunde) bekommt für jedes passende Feld im Zeitraster ihrer Abteilung eine Ja/Nein-Variable. Daraus entsteht ein Modell mit Nebenbedingungen:

**Muss-Bedingungen** (werden nie verletzt):
- keine Lehrkraft, keine Klasse, kein Wunschraum doppelt belegt, geprüft über echte Uhrzeiten auch zwischen Abteilungen mit verschiedenen Zeitrastern
- alle Kurse einer Schiene liegen gleichzeitig
- Muss-Sperrzeiten, eingetragene Veranstaltungen und fixierte Stunden
- alle Regeln, die im Reiter Regeln auf „Muss“ stehen
- gleichzeitig nie mehr Kurse als Räume

**Soll-Bedingungen**: Soll-Sperrzeiten und Soll-Regeln gehen mit ihrem Gewicht als Strafpunkte in die Zielfunktion ein. Der Solver sucht den Plan mit den wenigsten Strafpunkten.

Lässt sich eine Stunde ohne Muss-Verstoß nicht stecken, bleibt sie offen und steht im Bericht. So gibt es immer ein Ergebnis.

Der Bericht im Webtool nennt den Status:
- **optimal**: Es gibt nachweislich keinen Plan mit weniger Strafpunkten.
- **zulässig**: Alle Muss-Bedingungen sind erfüllt, die Rechenzeit war aber zu kurz für den Beweis. Mehr Rechenzeit kann noch verbessern.

## Einrichtung (einmalig)

1. **Python installieren** (Version 3.9 oder neuer) von [python.org/downloads](https://www.python.org/downloads/). Unter Windows im Installer „Add python.exe to PATH“ ankreuzen.
2. Den Ordner `solver` auf den PC kopieren, zum Beispiel nach `Dokumente\\Stundenplan-Solver`.
3. **OR-Tools** installiert das Startskript beim ersten Start selbst. Von Hand geht es mit
   `python -m pip install ortools`
   (am Mac `python3 -m pip install ortools`).

Python und OR-Tools brauchen etwa 200 MB. Eine Internetverbindung ist nur für die Installation nötig.

## Variante A: Dienst starten, dann im Webtool auf Start klicken

1. **Windows**: Doppelklick auf `Solver-starten.bat`. **Mac**: Doppelklick auf `Solver-starten.command` (beim ersten Mal Rechtsklick → Öffnen).
   Es öffnet sich ein Fenster mit „Stundenplan-Solver … läuft auf http://127.0.0.1:8765“. Das Fenster offen lassen.
2. Im Webtool **auf demselben PC**: Planen → Automatisch planen → Verfahren „Mathematische Optimierung“. Neben der Auswahl erscheint „● Solver bereit“.
3. Rechenzeit wählen und **Start** klicken. Das Ergebnis erscheint im Plan; „Rückgängig“ macht es rückgängig.
4. Danach das Fenster schließen (oder Strg+C).

Der Dienst ist nur auf diesem PC erreichbar (Adresse 127.0.0.1), nicht im Schulnetz.
Neuere Chrome- und Edge-Versionen fragen beim ersten Mal, ob die Seite auf „Apps und Dienste auf diesem Gerät“ zugreifen darf. Dort **Zulassen** wählen.

## Variante B: über Dateien (wenn der Dienst nicht erreichbar ist)

1. Im Webtool unter „Ohne laufenden Dienst: über Dateien rechnen“ auf **Planungsauftrag speichern** klicken.
2. Die Datei `planungsauftrag.json` unter Windows auf `Datei-Solver.bat` ziehen, oder in der Eingabeaufforderung
   `python stundenplan_solver.py planungsauftrag.json`
   ausführen. Neben dem Auftrag entsteht `ergebnis.json`.
3. Im Webtool **Ergebnis einlesen** klicken und `ergebnis.json` wählen.

Der Auftrag enthält die Plandaten zum Zeitpunkt des Speicherns. Wurde der Plan danach geändert, meldet das Webtool, welche Stunden es nicht übernehmen konnte.

## Rechenzeit

Als Richtwert: 20 Klassen mit rund 550 Stunden und einigen Regeln rechnen 30 bis 90 Sekunden auf einem üblichen Büro-PC. Viele Muss-Regeln, Doppelstunden-Regeln und Freistunden-Regeln machen das Modell größer. Dann lohnt „3 min“ Rechenzeit. Bei sehr großen Schulen hilft es, zuerst Schienen und schwierige Kurse zu planen, sie zu fixieren (🔒) und den Rest danach rechnen zu lassen.

## Grenzen

- Räume verteilt das Webtool nach dem Rechnen. Der Solver achtet nur darauf, dass gleichzeitig genug Räume frei sind und Wunschräume nicht doppelt belegt werden. Die Regel „nur in Raum …“ beachtet er noch nicht.
- Freistunden von Lehrkräften, die in beiden Abteilungen unterrichten, zählen im Zeitraster der Abteilung, in der sie die meisten Stunden haben.
