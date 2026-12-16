# Tägliche Sicherung des Klassenbuchs per E-Mail

Schützt vor versehentlichem Löschen im IServ-Ordner: Ein Schul-PC schickt jeden Tag um 17:30 Uhr eine **AES-256-verschlüsselte** ZIP-Datei mit dem Klassenbuch (Einträge, Krankmeldungen, Rollen, Schlüssel, neueste Plandatei; ohne Zwischennoten, die bleiben auf den Dienstgeräten) per E-Mail, aber nur, wenn sich seit der letzten Sicherung etwas geändert hat.

## Einrichten (einmal, auf einem Windows-PC mit Python)

1. Diesen Ordner auf den PC kopieren (nicht in den gemeinsamen IServ-Ordner).
2. `Sicherung-einrichten.bat` doppelklicken. Beim ersten Mal öffnet sich `sicherung.ini`: Pfad zum Klassenbuch-Ordner, Mailserver (wie im Mailprogramm, bei IServ meist die Schuladresse mit Port 587), Benutzer, Passwort, Absender und Empfänger eintragen, speichern, schließen.
3. Das Programm schickt eine Testmail und richtet dann die tägliche Aufgabe in der Windows-Aufgabenplanung ein.

Für den automatischen Start muss das Mail-Passwort in `sicherung.ini` stehen (oder in der Umgebungsvariable `KLASSENBUCH_MAIL_PASSWORT`). Die Datei deshalb nur auf diesem PC lassen. Am besten ein eigenes IServ-Konto nur für die Sicherung verwenden.

## Wiederherstellen

Die ZIP-Datei aus der neuesten Mail mit 7-Zip und dem ZIP-Passwort entpacken (oder `python klassenbuch_sicherung.py --entpacken DATEI.zip ZIEL`) und den Inhalt in den Klassenbuch-Ordner kopieren.

**Verschlüsselung (Pflicht):** In `sicherung.ini` unter `[sicherung]` ein `zip_passwort` mit mindestens 20 Zeichen eintragen und den Empfängern persönlich oder auf Papier geben, nie per Mail. Ohne Passwort wird nichts verschickt, weil Krankmeldungen Gesundheitsdaten sind (§ 18 Abs. 4 SchulDatenV Berlin). Einmalig `python -m pip install pyzipper`. Im Postfach eine Regel einrichten, die Sicherungsmails nach 30 Tagen löscht.

`python klassenbuch_sicherung.py --trocken` schreibt ZIP und Mail nur als Dateien (zum Ausprobieren), `--immer` sendet auch ohne Änderung.
