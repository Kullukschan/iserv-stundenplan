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

1. `unterricht.html` im Browser öffnen, den gemeinsamen Klassenbuch-Ordner verbinden (siehe unten) oder die Plandatei öffnen, und oben rechts auswählen, wer man ist.
2. **Mein Plan:** eigene Woche mit echten Daten (KW, vor/zurück, Heute). Auf dem Handy erscheint ein Tag mit Tagesreitern. ✏️ = noch offen, ✅ = dokumentiert, ◐ = teilweise.
3. **Pläne ansehen:** Plan jeder Lehrkraft, jeder Klasse und jeder Schülerin / jedes Schülers. 📖 auf einer Stunde = Eintrag im gemeinsamen Klassenbuch, antippen zum Ansehen (nur lesen).
4. **Stunde antippen → Dokumentation:**
   - Thema / Inhalt, Hausaufgaben, eigene Notiz; „Thema übernehmen“ vom letzten Mal.
   - **Doppelstunden** (gleicher Kurs direkt hintereinander) haben standardmäßig *eine* Doku, mit „Jede Stunde einzeln“ je Stunde einen eigenen Eintrag.
   - **Anwesenheits-Matrix:** erst Knopf wählen (z. B. „Fehlt“), dann Namen antippen oder mit dem Finger darüberziehen; oder erst Namen markieren, dann den Knopf drücken. Knöpfe: Anwesend, Fehlt, Verspätet und Früher gegangen (mit Minuten), Entschuldigt, Auffälligkeiten (anpassbar unter **Daten**) und „Einzeln bearbeiten“ (z. B. bei einer Doppelstunde nur in der 1. Stunde gefehlt).
5. **Prüfen und speichern:** Alle Eingaben sind zuerst ein Entwurf. Vor dem Speichern erscheint eine Zusammenfassung mit allen Einträgen; neue und geänderte sind markiert, entfernte werden mit dem alten Wert angezeigt. Jeder Eintrag lässt sich dort anklicken und einzeln korrigieren. Erst „Bestätigen und speichern“ speichert; „Änderungen verwerfen“ lässt den alten Stand unverändert. Die letzten 5 Fassungen jedes Eintrags werden aufgehoben.
6. **Auswertung (Berichte):** für eine Schülerin / einen Schüler, eine Klasse, einen Jahrgang oder einen Kurs, mit frei wählbarem Zeitraum (Schnellwahl: Woche, Monat, 30 Tage, Halbjahre, Schuljahr). Per Klick auswählbar: Fehlstunden unentschuldigt, entschuldigt, Verspätungen, früher gegangen, jede Auffälligkeit, Notizen, beim Kurs das Kursheft. Der Bericht zeigt Kennzahlen, eine Rangliste mit Balken (Name anklicken → Einzelübersicht) bzw. für ein Kind den Verlauf je Woche und eine Tabelle nach Fach, dazu alle Einzeleinträge mit Datum, Fach und Lehrkraft. „Als PDF speichern“ erzeugt ein druckfertiges A4-Layout, „CSV“ eine Tabelle für Excel.
7. **Konflikte:** Sitzt ein Kind laut Kurslisten zur selben Zeit in zwei Kursen, erscheint es hier (und als Hinweis im Plan und in der Stunde). Eine der beteiligten Lehrkräfte ordnet es verbindlich einem Kurs zu oder ergänzt eine Erklärung; die Entscheidung steht mit Name und Zeit für alle sichtbar da und lässt sich ändern. Kurse in Schienen ohne eigene Kursliste werden extra gemeldet.

## Gemeinsames Klassenbuch im IServ-Ordner

- Einen IServ-Gruppenordner anlegen (z. B. „Klassenbuch“), auf den alle Lehrkräfte Schreibrechte haben, und dort `unterricht.html` und die Plandatei ablegen.
- In der App **📁 Ordner verbinden** und diesen Ordner wählen (am Schul-PC als Netzlaufwerk, zu Hause über das IServ-WebDAV-Laufwerk). Das geht in **Chrome und Edge**; der Browser fragt nach jedem Neustart einmal nach der Erlaubnis.
- Die App legt den Unterordner `klassenbuch` an. **Jede Lehrkraft schreibt nur ihre eigene Datei** `KÜRZEL.json` und liest die Dateien aller anderen. Niemand kann über die App fremde Einträge überschreiben.
- Abgleich sofort nach jedem Bestätigen und zusätzlich alle 5, 15, 30 oder 60 Minuten (einstellbar). Mehrere Geräte derselben Lehrkraft werden je Eintrag zusammengeführt; der neueste Stand gewinnt.
- Vor dem Überschreiben der eigenen Datei wird einmal am Tag eine Kopie in `klassenbuch/sicherung` abgelegt.
- Liegt im Ordner eine Plandatei `stundenplan-daten-….json`, nimmt die App automatisch die neueste. So aktualisieren sich die Pläne aller, sobald die Stundenplanung eine neue Datei ablegt.
- Ohne Ordner (z. B. iPad, Safari, Firefox) bleiben die Einträge auf dem Gerät; dann unter **Daten** als Datei sichern.

**Grenzen:** Wer Schreibrechte auf den Ordner hat, kann die Dateien außerhalb der App (z. B. im IServ-Dateimodul) löschen oder ändern; dagegen helfen die Sicherungskopien und die IServ-Ordnerrechte. Echte Rechte je Person (z. B. „nur Klassenleitung sieht alles“) gibt es erst mit einer Server-Version. Es handelt sich um personenbezogene Schülerdaten: nur auf dienstlich zugelassenen Geräten nutzen.


## Rollen, Schlüssel und Noten

- **Persönlicher Schlüssel:** Unter **Daten** legt jede Person einmal einen Schlüssel mit eigenem Passwort an. Er unterschreibt die eigene Datei (niemand kann in fremdem Namen schreiben; veränderte Dateien werden erkannt und ignoriert) und verschlüsselt die Noten. Der private Teil liegt nur mit dem Passwort verschlüsselt im Ordner (`klassenbuch/schluessel`). „Angemeldet bleiben“ nur am eigenen Dienstgerät.
- **Rollen:** Wer die Rollenverwaltung einrichtet, wird Admin. Admins bestätigen die Schlüssel der Personen (Fingerabdruck mündlich abgleichen) und vergeben Rollen: Klassenleitung (mit Klassen), Schulsozialarbeit, Schulleitung, Verwaltung, Administration. Personen ohne Stundenplan (Verwaltung, Schulsozialarbeit) werden dort angelegt und erscheinen dann unter „Ich bin“. Die Rollenliste ist vom Admin unterschrieben; Fälschungen werden abgelehnt.
- **Klassenleitung** (Reiter „Klassenleitung“): Fehlzeiten der eigenen Klassen ändern und entschuldigen, einzeln oder für einen ganzen Tag; die Änderung hat Vorrang vor dem Eintrag der Fachlehrkraft und ist dort mit 🔒 markiert. **Schulleitung** und **Admin** dürfen das für alle Klassen.
- **Vertretung und Entfall durch die Vertretungsplanung:** Die Vertretungsplanung liegt in der Stundenplanung (siehe unten). Deren Export `vertretung-JJJJ-MM-TT.json` im gemeinsamen Ordner wird beim Abgleich übernommen (oder unter Daten → „Vertretungsplan einlesen“). Die vertretende Lehrkraft sieht die Stunde in „Mein Plan“ (blau gestrichelt, „Vertretung für …“) und dokumentiert sie dort; Entfall erscheint bei allen als durchgestrichene Stunde und zählt in keiner Statistik.
- **Krankmeldungen** (Verwaltung, Klassenleitung, Schulleitung): Kind und Zeitraum eintragen; in den Stunden erscheint 🤒 und das Kind ist schon als entschuldigt fehlend vorgemerkt.
- **Noten:** In jeder Stunde unter „Bewertung“ (Note wählen, über Namen wischen) oder im Reiter **Noten** (Übersicht mit Durchschnitt je Art und Gewichtung, CSV, PDF). Noten sind verschlüsselt und liegen **nur auf dem Dienstgerät** (§ 10 Abs. 4 SchulDatenV Berlin), nie im gemeinsamen Ordner und nicht in Sicherungen. Andere Lehrkräfte, Klassenleitung, Schulleitung und Admins sehen sie nicht. Bitte regelmäßig unter **Daten → Sicherung als Datei** sichern (die Noten bleiben darin verschlüsselt) und die Datei auf dem Dienstgerät behalten.
- **Noten nur bei Anwesenheit:** Wer die ganze Stunde gefehlt hat, kann für diese Stunde keine Note bekommen. Einzige Ausnahme ist unentschuldigtes Fehlen: dafür gibt es das eigene Symbol **⊘ 6** (bei Punkten ⊘ 0), das wie eine 6 zählt. Wird das Fehlen später entschuldigt (z. B. durch die Klassenleitung), zählt ⊘ nicht mehr und ist in der Übersicht durchgestrichen. Wird ein Kind nachträglich als fehlend eingetragen, zeigt die Zusammenfassung seine Note als „wird entfernt“.
- **Entfall:** In jeder Stunde gibt es den Knopf „🚫 Stunde entfällt“. Grund wählen (Klassenunterricht, Planänderung, Lehrkraft abwesend, Sonstiges) und frei begründen; bei „Sonstiges“ ist die Begründung Pflicht. Die Stunde ist damit dokumentiert, die Anwesenheit muss nicht erfasst werden und zählt in keiner Statistik. Im Plan ist die Karte durchgestrichen mit 🚫.
- **Sozialform und Leistungsnachweis:** Unter dem Thema lassen sich Sozialformen (Einzel-, Partner-, Gruppenarbeit, Unterrichtsgespräch, Lehrervortrag, Stationenlernen, Präsentation) und ein Leistungsnachweis (Klassenarbeit, Test, Lernkontrolle) antippen.
- **Reihenübersicht:** Unter Auswertung → „📘 Reihenübersicht“ einen Kurs (oder „Klasse · Fach (alle Kurse)“) und den Zeitraum der Reihe wählen. Das PDF zeigt auf höchstens zwei Seiten jede Stunde mit Thema, Sozialform, Hausaufgaben, Klassenarbeit/Test, Entfall und wer gefehlt hat, dazu die Verteilung der Sozialformen und die Fehlstunden je Kind.
- **Wer ist mündlich dran?** Der Knopf 🎲 in der Bewertung schlägt 5 anwesende Kinder für eine mündliche Note vor. Kinder mit wenigen oder lange zurückliegenden mündlichen Noten kommen deutlich häufiger dran, der Rest ist Zufall. Auf jeder Kachel steht, wie viele mündliche Noten das Kind im Kurs schon hat.
- **Arbeitsblatt-Ergebnisse:** Im Reiter Noten „Arbeitsblatt-Ergebnisse importieren“ und alle Ergebnis-PDFs auf einmal auswählen. Name und richtig/falsch/offen werden ausgelesen, die Note nach einem einstellbaren Prozentschlüssel vorgeschlagen; alles lässt sich vor dem Eintragen ändern.
- **Weitergeben:** Eine digitale Freigabe von Zwischennoten über den Ordner gibt es nicht mehr (§ 10 Abs. 4). Bei Lehrkraft- oder Klassenwechsel auf dem Dienstweg übergeben, z. B. als ausgedruckte Notenübersicht.
- **Passwort des Schlüssels vergessen:** Die Noten sind dann nicht mehr lesbar, auch nicht für die Administration, weil sie nirgends sonst liegen. Das Passwort deshalb sicher aufbewahren.
- **Löschfristen:** Die App entfernt automatisch Einträge, die älter als 2 Jahre nach Schuljahresende sind, Krankmeldungen nach Ende des folgenden Schuljahres und Zwischennoten nach Ende des folgenden Schuljahres (§ 16 SchulDatenV Berlin).

**Grenzen:** Die Verschlüsselung schützt das Lesen der Noten wirksam. Löschen oder Überschreiben von Dateien im IServ-Dateimodul kann die App nicht verhindern; dafür gibt es die täglichen Kopien in `klassenbuch/sicherung` und die Sicherung per E-Mail (Ordner `sicherung`). Die erste Rollenliste wird auf jedem Gerät beim ersten Abgleich als vertrauenswürdig gemerkt; deshalb den Admin-Fingerabdruck einmal vergleichen.

## Fachfarben

Stundenplaner und Lehrkräfte-App nutzen dieselben Farben: Deutsch rot, Mathe blau, Englisch und Fremdsprachen orange, Biologie grün, Physik gelbgrün, Chemie dunkelgrün, NaWi hellgrün, WAT grau, Sport weiß, Kunst lila, Sachunterricht türkis, Musik rosa, Gesellschaftswissenschaften braun. Wahlpflichtfächer (Name beginnt mit „WPU“) erscheinen schwarz mit der Farbe ihres Fachbereichs als Streifen. Im Stundenplaner unter Stammdaten → Fächer lässt sich jede Farbe ändern; sie wird mit der Plandatei gespeichert und gilt dann auch in der Lehrkräfte-App.

`node tests/unterricht-test.js` prüft die App im Browser (Playwright) mit `tests/fixtures/plan-beispiel.json`, einschließlich zweier Lehrkräfte an einem gemeinsamen Ordner. `node tests/sicherheit-test.js` prüft Schlüssel, Rollen, verschlüsselte Noten, Freigaben, Klassenleitung, Krankmeldungen, Arbeitsblatt-Import und das Erkennen veränderter Dateien. `node tests/vertretung-test.js` prüft den Weg Vertretungsplanung → Exportdatei → Klassenbuch.

## Vertretungsplanung (in der Stundenplanung)

Reiter **Vertretung** in `stundenplan.html`, nur im Admin-Modus (Admin-Passwort).

1. Tag wählen, unter „Wer fehlt?“ die abwesenden Lehrkräfte (oder andere Personen, z. B. Schulsozialarbeit) mit Zeitraum eintragen.
2. Alle betroffenen Stunden erscheinen. Je Stunde „Vertretung durch …“ (zuerst Lehrkräfte, die zu der Zeit frei sind, sortiert nach Zahl der Vertretungen an dem Tag) oder „🚫 Entfall“, dazu ein Hinweis.
3. „Drucken“ für den Aushang, **„Für das Klassenbuch exportieren“** speichert `vertretung-JJJJ-MM-TT.json`. Diese Datei in den gemeinsamen Ordner neben die Plandatei legen.

Abwesenheiten und Gründe bleiben nur in diesem Browser; sie stehen weder in der Plandatei noch in der Exportdatei. Wird der Plan eines Tages nach dem Export geändert, weist die Seite darauf hin, neu zu exportieren; das Klassenbuch übernimmt immer die neueste Datei eines Tages.

## Klassenbuch über einen Schul-PC (Vermittler)

Statt dass jede Lehrkraft den IServ-Ordner selbst verbindet, kann ein Schul-PC das Klassenbuch bereitstellen
(Ordner `vermittler/`, Anleitung für die IT in `vermittler/README.md`):

- Die Lehrkräfte öffnen `Klassenbuch-oeffnen.html` auf ihrem Dienstgerät (Gerätezertifikat der Schule) und melden sich
  mit Kürzel, Passwort und Code aus einer Authenticator-App an (beim ersten Mal mit einem persönlichen Einladungscode).
  Den IServ-Ordner sehen sie nie.
- Jede Lehrkraft sieht nur Einträge ihrer Kurse, ihrer Klassen (Klassenleitung) und ihrer Vertretungsstunden.
- Zwischennoten bleiben auf dem Dienstgerät, Löschfristen werden automatisch angewandt (Berliner Schuldatenverordnung).
- Nur der Vermittler kennt das IServ-Dienstkonto und setzt die Regeln durch: jede Person schreibt nur ihre eigene Datei.
- Ein Reserve-PC hält immer eine Kopie; die Startseite nimmt automatisch den erreichbaren PC.
- Start beim Hochfahren **ohne Anmeldung** (Windows-Aufgabe als SYSTEM über `windows\Vermittler-einrichten.bat`,
  unter Linux als systemd-Dienst). Einschalten per BIOS-Zeitschaltung oder Wake-on-LAN, Ausschalten durch IServ.
- Ruhezeit (Standard 22–5 Uhr), in der App geplante Neustarts für Updates, tägliche ZIP-Sicherungen.

Tests: `node tests/vermittler-test.js` und `python3 tests/vermittler-geraete-test.py` (brauchen `pip install wsgidav cheroot cryptography`).
