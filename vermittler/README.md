# Klassenbuch-Vermittler: Anleitung für die IT

Der Vermittler ist ein kleines Python-Programm, das auf einem Schul-PC läuft. Die Lehrkräfte öffnen darüber das
Klassenbuch im Browser ihres **Dienstgeräts** und melden sich mit Kürzel, Passwort und einem Code aus einer
Authenticator-App an. Nur der Vermittler kennt die Zugangsdaten des IServ-Dienstkontos und greift per WebDAV auf den
geschützten Klassenbuch-Ordner zu. Die Lehrkräfte sehen diesen Ordner nie.

Ein zweiter PC (Reserve-PC) läuft mit demselben Programm und hält immer eine vollständige Kopie. Fällt ein PC aus,
leitet die Startseite automatisch auf den anderen um.

Die Regeln folgen der **Berliner Schuldatenverordnung (2023)**. Keine dieser Schutzfunktionen lässt sich abschalten.

## Was fest eingebaut ist

| Vorgabe | Umsetzung |
|---|---|
| Zugang nur mit Dienstgerät (§ 8 Abs. 5) | HTTPS mit Gerätezertifikat: Geräte ohne Zertifikat der Schule kommen nicht durch. Zusätzlich nur Adressen aus dem Schulnetz. |
| Zwei-Faktor-Anmeldung | Passwort (mindestens 10 Zeichen) und 6-stelliger Code aus einer Authenticator-App (TOTP). Ein Code gilt nur einmal. |
| Neue Zugänge | nur mit persönlichem Einladungscode: gilt für genau ein Kürzel, 7 Tage, einmal. |
| Fehlversuche | ab dem 5. Fehlversuch Sperre von 1, 2, 4 … bis 60 Minuten, je Kürzel und je Gerät; Meldung an die Administration. |
| Einsicht nur bei eigenen Schüler:innen (§ 8 Abs. 7) | Der Vermittler liefert fremde Einträge nur für Kurse, die man unterrichtet, Klassen, die man leitet, und Stunden, die man laut Vertretungsplan vertritt. Schulleitung sieht alles, Verwaltung die Krankmeldungen. Fremde Tagessicherungen sind gesperrt. |
| Echtheit | Jede Datei ist von ihrer Lehrkraft unterschrieben. Der Vermittler prüft die Unterschrift, bevor er zuschneidet, und meldet das Ergebnis an die App. Die Rollenliste wird ebenfalls geprüft; nur die Administration darf sie ändern. |
| Zwischennoten nur auf dem Dienstgerät (§ 10 Abs. 4) | Noten verlassen das Gerät nicht. Der Vermittler nimmt keine Noten an, auch nicht in Sicherungen. Die Lehrkraft sichert ihre Noten verschlüsselt als Datei auf dem Dienstgerät. |
| Löschfristen (§ 16) | Klassenbuch 2 Jahre nach Ende des Schuljahres, Begründungen für Fehlzeiten (Krankmeldungen) bis Ende des folgenden Schuljahres, Zwischennoten bis Ende des folgenden Schuljahres. Die App räumt bei jedem Speichern auf, der Vermittler täglich (auch Dateien ausgeschiedener Lehrkräfte). Tagessicherungen, ZIP-Sicherungen und Protokolle höchstens 30 Tage. |
| Automatische Abmeldung | nach 30 Minuten ohne Eingabe (einstellbar 5 bis 60) und spätestens nach 10 Stunden. Beim Abmelden werden Daten anderer Personen vom Gerät entfernt und der Schlüssel gesperrt. |
| Gesundheitsdaten nur verschlüsselt (§ 18 Abs. 4) | Die E-Mail-Sicherung verschickt nur noch eine AES-256-verschlüsselte ZIP-Datei ohne Noten. |
| Server-PC | Einrichtung nur auf einer verschlüsselten Festplatte (BitLocker bzw. LUKS). Programmordner nur für Administratoren und SYSTEM. |
| Netz | Internet-Adressen in `erlaubte_netze` werden abgelehnt. Firewall-Regel nur für die erlaubten Netze. Ohne HTTPS startet der Vermittler nur auf 127.0.0.1. |

## Einmalige Vorbereitung im IServ

1. Ein eigenes Benutzerkonto anlegen, z. B. `klassenbuch.dienst` (sicheres Passwort, nur für diesen Zweck).
2. Eine Gruppe mit Gruppenordner anlegen, in der **nur** dieses Konto Mitglied ist. Das ist der Klassenbuch-Ordner.
3. Falls die Stundenplanung ihre Dateien (Plan und Vertretung) in einem anderen Ordner ablegt: das Dienstkonto
   dort mit Leserecht aufnehmen.
4. Die WebDAV-Adresse des Gruppenordners notieren.
5. In der IServ-Rechnerverwaltung die Zeiten zum Ausschalten der beiden PCs setzen, ein paar Minuten **nach** Beginn
   der Ruhezeit (z. B. 22:10 bei Ruhezeit ab 22:00).

## Einrichtung auf jedem der beiden PCs (Windows)

1. **BitLocker** auf der Systemplatte einschalten. Ohne verschlüsselte Platte bricht die Einrichtung ab.
2. Python 3 von python.org installieren, dabei **„Install for all users“** und **„Add python.exe to PATH“** ankreuzen.
   Dann einmal `python -m pip install cryptography` (für Zertifikate).
3. Den Ordner `vermittler` nach `C:\Klassenbuch-Vermittler` kopieren und `unterricht.html` dazulegen.
4. `vermittler-vorlage.ini` als `vermittler.ini` kopieren und ausfüllen (Dienstkonto, WebDAV-Adresse, Adressen beider
   PCs, Schulnetze; auf dem Reserve-PC `rolle = reserve`).
5. **Nur auf dem Haupt-PC**, einmalig:
   - `python klassenbuch_vermittler.py --schluessel` und die ausgegebene Zeile `geheimschluessel = …` in die
     `vermittler.ini` **beider** PCs eintragen.
   - `python klassenbuch_vermittler.py --geraete-ca` erzeugt die Zertifizierungsstelle für Dienstgeräte.
     `geraete-ca.crt` auf den Reserve-PC kopieren. Den Schlüssel `geraete-ca.key` und sein Passwort getrennt
     aufbewahren (Stick im Tresor) und vom PC löschen, sobald die Geräte versorgt sind.
6. Auf jedem PC: `python klassenbuch_vermittler.py --zertifikat` (HTTPS-Zertifikat). Die Datei `vermittler.crt` auf den
   Dienstgeräten als vertrauenswürdig verteilen.
7. **Doppelklick auf `windows\Vermittler-einrichten.bat`**. Das Skript prüft BitLocker, Python und die Verbindung,
   schützt den Ordner, legt die Aufgabe „Klassenbuch-Vermittler“ an (Start 30 Sekunden nach dem Hochfahren als SYSTEM,
   **ohne Anmeldung**, Neustart nach Absturz, Kontrolle alle 5 Minuten), gibt den Port nur für die Schulnetze frei,
   schaltet den Windows-Schnellstart aus und startet den Vermittler.
8. Startseite erzeugen: `python klassenbuch_vermittler.py --startseite` und `Klassenbuch-oeffnen.html` den Lehrkräften
   geben. Sie prüft beide PCs und öffnet den erreichbaren.

Kontrolle: `windows\Vermittler-status.bat`. Entfernen: `windows\Vermittler-entfernen.bat` (Daten bleiben).

## Dienstgeräte und Lehrkräfte einrichten

Für jedes Dienstgerät (mit dem Stick der Gerätestelle):

```
python klassenbuch_vermittler.py --geraet Laptop-MUE
```

Das erzeugt `geraete\Laptop-MUE.p12` und ein Passwort zum Importieren. Auf dem Gerät importieren (Windows: Doppelklick,
„Aktueller Benutzer“), dann die `.p12`-Datei löschen. Ausgegebene Zertifikate stehen in `geraete\ausgegeben.csv`.
Zertifikate gelten 2 Jahre. Geht ein Gerät verloren: neue Gerätestelle erzeugen und alle Geräte neu versorgen,
oder bis dahin den Zugang der Person zurücksetzen.

Für jede Lehrkraft einen Einladungscode erzeugen, in der App (Daten → Zugänge, nur Administration) oder mit
`python klassenbuch_vermittler.py --einladung MÜL`. Den Code persönlich übergeben. Bei der ersten Anmeldung wählt die
Lehrkraft ihr Passwort und scannt den QR-Code mit einer Authenticator-App auf dem Dienst-Handy (z. B. FreeOTP, Aegis,
Microsoft oder Google Authenticator).

Den allerersten Admin-Zugang gibt es nur über die Kommandozeile (`--einladung KÜRZEL`, Kürzel in `admins` eintragen).

## Einrichtung unter Linux (Alternative)

```
sudo apt install python3 python3-cryptography
cp vermittler-vorlage.ini vermittler.ini   # ausfüllen, Schritte 5 und 6 wie oben
sudo sh linux/einrichten.sh
```

Das Skript bricht ab, wenn die Platte nicht mit LUKS verschlüsselt ist. Es legt den Benutzer `klassenbuch` an, kopiert
alles nach `/opt/klassenbuch-vermittler`, sperrt den Ordner für andere und richtet den systemd-Dienst ein.

## BIOS / UEFI (beide PCs)

- **Zeitgesteuertes Einschalten** täglich, auch am Wochenende, z. B. 5:00 Uhr.
- **Nach Stromausfall einschalten** (AC Power Recovery = Power On).
- **Wake-on-LAN** einschalten. Wer zuerst hochfährt, weckt den anderen (MAC-Adressen in `[netz]`).
- **BIOS-Passwort** setzen und Start nur von der internen Platte erlauben.
- Netzwerkkabel statt WLAN, feste IP-Adresse oder fester DNS-Name.

## Ablauf eines Tages

1. 5:00 BIOS schaltet den PC ein, nach 30 Sekunden startet der Vermittler ohne Anmeldung. Ist das Netz noch nicht
   bereit, arbeitet er mit der lokalen Kopie und versucht den Abgleich alle 30 Sekunden.
2. Tagsüber gehen Änderungen sofort an IServ, der andere PC holt sie alle 2 Minuten. Täglich läuft der Löschlauf.
3. 30 Minuten vor der Ruhezeit erscheint in der App ein Hinweis. Mit Beginn der Ruhezeit macht der Vermittler einen
   letzten Abgleich und nimmt keine Anmeldungen mehr an.
4. IServ schaltet den PC aus. Ein hartes Ausschalten schadet nicht.

## Wartung, Zugänge, Sicherheitsereignisse

In der App unter **Daten** (nur Administration): Neustarts planen (beide PCs nie gleichzeitig), Einladungscodes
erzeugen, Zugänge zurücksetzen (Passwort oder Handy verloren), Sicherheitsereignisse der letzten 30 Tage
(Sperren, abgewiesene Adressen, neue Zugänge, Änderungen der Rollenliste).

| Aufgabe | Befehl (im Ordner des Vermittlers) |
|---|---|
| Verbindung und Einstellungen prüfen | `python klassenbuch_vermittler.py --pruefen` |
| Personen mit Zugang | `python klassenbuch_vermittler.py --liste` |
| Einladungscode | `python klassenbuch_vermittler.py --einladung KÜRZEL` |
| Zugang zurücksetzen | `python klassenbuch_vermittler.py --zuruecksetzen KÜRZEL` |
| Löschlauf sofort | `python klassenbuch_vermittler.py --loeschlauf` |
| Gerätezertifikat | `python klassenbuch_vermittler.py --geraet NAME` |
| Anderen PC wecken | `python klassenbuch_vermittler.py --wecken` |

## Sicherungen

- `spiegel\`: aktuelle Kopie auf jedem PC (auf der verschlüsselten Platte).
- `sicherungen\klassenbuch-JJJJ-MM-TT.zip`: tägliche ZIP-Sicherung, 30 Tage.
- E-Mail-Sicherung (`sicherung/`): AES-256-verschlüsselt, ohne Noten, Passwort nur in `sicherung.ini` und bei den
  Empfängern. Im Postfach eine Regel einrichten, die Sicherungsmails nach 30 Tagen löscht.
- Noten: jede Lehrkraft unter **Daten → Sicherung als Datei**; die Datei bleibt auf dem Dienstgerät.

## Was die Schule organisatorisch noch erledigen muss

Technik allein reicht nicht. Vor dem Echtbetrieb: Datenschutzbeauftragte einbinden, Verzeichnis der
Verarbeitungstätigkeiten, Datenschutz-Folgenabschätzung, Personalrat und Gesamtkonferenz, schriftliche Verpflichtung
der Admins und des IServ-Dienstkontos, Informationsschreiben an Eltern, Server-PCs in einem abgeschlossenen Raum,
und am besten ein externes Code-Review vor dem Pilot.

## Grenzen

- Die Lehrkräfte-Geräte brauchen das HTTPS-Zertifikat und ein Gerätezertifikat.
- Von zu Hause nur über ein VPN der Schule (Adressen aus dem Schulnetz).
- Zwischennoten lassen sich nicht digital an andere Lehrkräfte weitergeben; das verlangt § 10 Abs. 4.
- IServ-Admins mit Zugriff auf den Gruppenordner sehen die Klassenbuch-Einträge (nicht die Noten). Den Kreis klein
  halten und schriftlich verpflichten.
