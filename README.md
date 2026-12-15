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

## Stundentafel

Im Reiter **Stundentafel** stehen je Abteilung die Fächer untereinander und die Klassen nebeneinander, gruppiert nach Jahrgang. Zahlen lassen sich eintragen oder mit − und + ändern; die Spalte „alle“ setzt den Wert für den ganzen Jahrgang. Aus jeder Zelle mit Stunden entsteht automatisch ein Kurs.

- **Vorlagen nach Berliner Stundentafel:** Grundschule 1–6 nach Anlage 1 der Grundschulverordnung in der Fassung vom 23.01.2025 ([Verordnung](https://www.parlament-berlin.de/ados/19/IIIPlen/vorgang/verordnungen/vo19-243.pdf)); Integrierte Sekundarschule / Gemeinschaftsschule 7–10 nach der Stundentafel der Senatsverwaltung, Stand 02/2010 ([PDF](https://www.berlin.de/sen/bildung/schule/bildungswege/integrierte-sekundarschule/fachinfo/stundentafel_02_2010.pdf)). Die Sek-I-Werte bitte mit der aktuellen Sek I-VO abgleichen.
- **„über Schienen“:** Fächer wie WPU erzeugen keine Klassenkurse; ihre Stunden kommen über Schienen.
- **Schiene aus Zellen:** Zellen anklicken (blau), dann „Schiene erstellen“. Mit „zusätzliche Mischgruppe“ entsteht ein weiterer, klassenübergreifender Kurs („aus zwei mach drei“, z. B. Bio 7/1, Bio 7/3 und eine gemischte Gruppe gleichzeitig).
- **WPU-Schienen erzeugen:** Jahrgang, Schülerzahl, Kursgröße (z. B. 17), Stunden je Kurs und WPUs je Schüler angeben. Beispiel fünfzügig, 130 Schüler: Jahrgang 7/8 eine Schiene mit 8 Kursen à 3 Stunden; Jahrgang 9/10 zwei Schienen mit je 8 Kursen à 2 Stunden.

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

Im Reiter Planen öffnet **Automatisch planen** die Planung. Es gibt zwei Verfahren:

1. **Mathematische Optimierung (Solver-Programm)**, empfohlen. Das Programm im Ordner `solver/` läuft auf einem PC der Schule und rechnet mit Google OR-Tools CP-SAT. Muss-Bedingungen werden garantiert eingehalten. Meldet der Bericht „optimal“, gibt es nachweislich keinen Plan mit weniger Strafpunkten. Einrichtung: siehe [solver/README.md](solver/README.md).
2. **Schnelle Näherung im Browser**: läuft ohne Zusatzprogramm, findet aber nur gute, nicht beste Pläne und kann bei vielen Muss-Regeln Verstöße übrig lassen.

Für beide gilt:

- Muss: Doppelbelegungen, Muss-Sperrzeiten und Muss-Regeln. Stunden ohne passenden Platz bleiben offen und stehen im Bericht.
- Soll: Soll-Sperrzeiten und Soll-Regeln kosten Strafpunkte je nach Gewicht.
- „Nur offene Stunden stecken“ lässt den bisherigen Plan stehen. „Alles neu planen“ plant alle Stunden außer den fixierten neu.
- Ein Klick auf eine gesteckte Stunde fixiert sie (🔒); die Planung lässt sie unverändert.
- „Rückgängig“ stellt den Stand vor der Planung wieder her.
- Räume verteilt das Webtool nach der Planung (Wunschraum des Kurses, sonst ein freier Raum). Die Regel „nur in Raum …“ beachtet der Solver noch nicht.

Vergleich mit 22 Klassen in zwei Abteilungen, 554 Stunden, Schiene, Sperrzeiten und acht Regeln (davon vier Muss-Regeln), je 60 bis 90 Sekunden: Solver ohne Muss-Verstoß und mit 22 Soll-Verstößen, Näherung im Browser mit 2 Muss-Verstößen und 73 Soll-Verstößen. Ohne die verschärften Regeln fand der Solver in 46 Sekunden einen beweisbar optimalen Plan ohne jeden Verstoß.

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

# Mein Unterricht (App für Lehrkräfte)

`unterricht.html` ist das Gegenstück für Lehrkräfte: Es liest die Plandatei der Stundenplanung (`stundenplan-daten-….json`) und verändert sie nie. Auch diese App ist eine einzelne HTML-Datei ohne Server und läuft am PC, Tablet und Handy.

## Benutzung

1. `unterricht.html` im Browser öffnen, **Plandatei öffnen** (oder hineinziehen) und oben rechts auswählen, wer man ist.
2. **Mein Plan:** eigene Woche mit echten Daten (KW, vor/zurück, Heute). Auf dem Handy erscheint ein Tag mit Tagesreitern. ✏️ = noch offen, ✅ = dokumentiert, ◐ = teilweise.
3. **Pläne ansehen:** Plan jeder Lehrkraft, jeder Klasse und jeder Schülerin / jedes Schülers. Schnellwahl „Meine Klassen“ bzw. „Meine Kurse“ → Namen antippen.
4. **Stunde antippen → Dokumentation:**
   - Thema / Inhalt, Hausaufgaben, eigene Notiz; „Thema übernehmen“ vom letzten Mal.
   - **Doppelstunden** (gleicher Kurs direkt hintereinander, höchstens 20 Minuten Pause) haben standardmäßig *eine* Doku. Mit „Jede Stunde einzeln“ gibt es je Stunde einen eigenen Eintrag (der bisherige Inhalt wird in jede Stunde übernommen).
   - **Anwesenheits-Matrix:** Kacheln mit allen Schüler:innen. Zwei Wege, beide mit Wischen über mehrere Namen:
     - erst Knopf wählen (z. B. „Fehlt“), dann Namen antippen oder mit dem Finger darüberziehen; nochmal antippen nimmt es weg;
     - oder erst Namen markieren (antippen/ziehen), dann den Knopf drücken.
   - Knöpfe: Anwesend, Fehlt, Verspätet und Früher gegangen (mit Minuten), Entschuldigt, Stört, Regelverstoß, Mütze/Kappe, Handy, Material fehlt, HA fehlt, Positiv, Notiz. Die Auffälligkeiten lassen sich unter **Daten** anpassen und ergänzen.
   - „Alle anderen anwesend“ hält fest, dass die Anwesenheit geprüft wurde.
   - Alles wird sofort gespeichert.
5. **Auswertung:** je Kurs Fehlstunden (Doppelstunde = 2), davon entschuldigt, Verspätungen mit Minuten, früher gegangen und jede Auffälligkeit; Klick auf eine Zeile zeigt die einzelnen Tage. Darunter das Kursheft mit allen Themen. Export als CSV für Excel.
6. **Kursliste:** Für WPU- und Teilungskurse, in denen nicht die ganze Klasse sitzt, lässt sich die Liste anpassen (auch mit Schüler:innen anderer Klassen).

## Wo liegen die Daten?

- Die Dokumentation liegt im Browser des Geräts. **Daten → Sicherung speichern** erzeugt `unterricht-doku-KÜRZEL-JJJJ-MM-TT.json`; diese Datei in den eigenen IServ-Ordner legen. Auf einem anderen Gerät mit **Sicherung einlesen** übernehmen. Nach 7 Tagen ohne Sicherung erinnert die App daran.
- Es handelt sich um personenbezogene Schülerdaten. Nur auf dienstlich zugelassenen Geräten nutzen und die Sicherungen nur im eigenen IServ-Bereich ablegen.
- Grenze dieser Version: Jede Lehrkraft hat ihre eigene Dokumentation. Ein gemeinsames Klassenbuch (z. B. Klassenleitung sieht alle Fehlzeiten) braucht eine Server-Version mit IServ-Anmeldung.

`node tests/unterricht-test.js` prüft die App im Browser (Playwright) mit `tests/fixtures/plan-beispiel.json`.
