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
   - **Schienen** (Stammdaten → Schienen): Kurse, die gleichzeitig stattfinden, z. B. alle WPU-Kurse eines Jahrgangs. Die Schiene hat eine eigene Stundenzahl; jeder Kurs gibt so viele Stunden ab. Hat ein Kurs mehr Stunden (WPU Französisch 4 statt 3), bleibt der Rest als einzelne Karte. Im Plan erscheint eine gemeinsame Karte mit dem Symbol ≡.
   - **Sperrzeiten** (Stammdaten → Sperrzeiten): für Lehrkräfte, Räume und Klassen, mit Tag und Uhrzeit. „Muss“ sperrt die Zeit (rot), „Soll“ heißt möglichst frei halten (gelb). Sperrzeiten erscheinen schraffiert im Plan der Person, des Raums oder der Klasse.
   - **Sonstige Veranstaltung** (links unten): Kategorie wählen (z. B. Klassenkonferenz, Ausflug, Workshop), optional einen Titel, freie Uhrzeit, beteiligte Lehrkräfte, Klassen und Raum. Die Veranstaltung blockiert diese Zeit und wird bei Konflikten berücksichtigt. Zum Ändern im Plan anklicken.
5. **Speichern** lädt eine Datei `stundenplan-daten-JJJJ-MM-TT.json` herunter. Diese Datei in IServ (Dateien, z. B. Gruppenordner der Stundenplaner) ablegen und beim nächsten Mal mit **Datei öffnen** laden.

Der Browser merkt sich den letzten Stand zusätzlich lokal. Die gespeicherte Datei ist aber der verbindliche Stand.

## Regeln für die Planung

Im Reiter **Regeln** lassen sich pädagogische Vorgaben eintragen. Jede Regel besteht aus **Wer** (Fach, Kurs, Schiene, Klasse, Jahrgang, Abteilung, Lehrkraft oder Raum, auch kombiniert), **Was** und **Wie stark** (Muss oder Soll mit Gewicht 1–10).

| Regeltyp | Beispiel |
| --- | --- |
| Zeitfenster | Deutsch nie ab der 5. Stunde |
| Stunden pro Tag | Mathe höchstens 1 Stunde pro Tag |
| Doppelstunde | Kunst immer als Doppelstunde |
| Verteilung über die Woche | Englisch auf mindestens 4 Tage |
| Reihenfolge | Sport nicht direkt vor Mathe |
| Tageslast Klasse | Grundstufe höchstens 5 Stunden, ohne Freistunden |
| Tageslast Lehrkraft | höchstens 3 Freistunden pro Woche, ein freier Tag |
| Raumbindung | Chemie nur im Chemie- oder Bio-Raum |
| Nie gleichzeitig mit | Chor nie gleichzeitig mit Band |

Verstöße werden beim Stecken angezeigt (rot = Muss, gelb = Soll) und im Reiter Regeln je Regel gezählt.

## Automatisch planen

Im Reiter Planen öffnet **Automatisch planen** die Planung. Sie steckt zuerst die schwierigsten Stunden (Schienen, Lehrkräfte mit vielen Sperrzeiten) auf den jeweils günstigsten Platz und verschiebt oder tauscht danach Stunden, solange die Strafpunkte sinken.

- Muss: Doppelbelegungen und Muss-Sperrzeiten werden nie erzeugt; Stunden ohne passenden Platz bleiben offen und stehen im Bericht. Muss-Regeln haben sehr hohes Gewicht.
- Soll: Soll-Sperrzeiten und Soll-Regeln kosten Strafpunkte je nach Gewicht.
- Ein Klick auf eine gesteckte Stunde fixiert sie (🔒); die Planung lässt sie unverändert.
- „Rückgängig“ stellt den Stand vor der Planung wieder her.

Das Verfahren findet gute, aber nicht garantiert die bestmöglichen Pläne. Test: 20 Klassen mit 560 Stunden in etwa 30 Sekunden.

## Rollen: Admin und normaler Modus

- **Admin** pflegt alle Listen (Räume, Lehrkräfte, Schüler, Fächer, Kurse, Kategorien), die Zeitraster und plant die Stunden.
- **Normaler Modus** kann nur sonstige Veranstaltungen eintragen und einer vorgegebenen Kategorie zuordnen. Veranstaltungen anderer kann nur ein Admin ändern.
- Unter Stammdaten → Admin-Passwort ein Passwort festlegen und die Datei speichern. Wer die Datei danach öffnet, ist im normalen Modus und kann sich oben rechts als Admin anmelden.

**Wichtig:** Das Passwort ist ein Bedienschutz, kein echter Zugriffsschutz. Die Datendatei ist eine lesbare Textdatei, und wer sie bearbeiten kann, kann darin alles ändern. Echten Schutz bieten die Ordnerrechte in IServ: Die Datendatei sollte in einem Ordner liegen, in den nur die Stundenplaner schreiben dürfen. Wenn normale Nutzer selbst speichern sollen, brauchen sie Schreibrechte auf die Datei, und dann ist der Schutz nur so gut wie das Passwort in der Oberfläche. Für echte, serverseitige Rollen wäre eine Server-Version mit IServ-Anmeldung nötig.

## Listen-Import (CSV oder Excel)

Unter **Import** eine CSV- oder Excel-Datei (.xlsx, erstes Tabellenblatt) wählen oder Daten einfügen.

Erste Zeile = Spaltennamen, bei CSV Trennzeichen Semikolon oder Komma.

| Art | Spalten | Beispiel |
| --- | --- | --- |
| Lehrkräfte | Kürzel; Name | `MÜL;Frau Müller` |
| Fächer | Kürzel; Name | `M;Mathe` |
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
