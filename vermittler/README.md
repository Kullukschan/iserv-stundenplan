# Klassenbuch-Vermittler: Anleitung für die IT

Der Vermittler ist ein kleines Programm (nur Python, keine Installation weiterer Pakete nötig), das auf einem
Schul-PC läuft. Die Lehrkräfte öffnen darüber das Klassenbuch im Browser und melden sich mit Kürzel und eigenem
Passwort an. Nur der Vermittler kennt die Zugangsdaten des IServ-Dienstkontos und greift per WebDAV auf den
geschützten Klassenbuch-Ordner zu. Die Lehrkräfte sehen diesen Ordner nie.

Ein zweiter PC (Reserve-PC) läuft mit demselben Programm und hält immer eine vollständige Kopie. Fällt ein PC aus,
leitet die Startseite automatisch auf den anderen um.

## Was der Vermittler durchsetzt

- Jede Lehrkraft schreibt nur ihre eigene Datei. Fremde Dateien, falsche Besitzer, Löschen und interne Dateien
  werden vom Programm abgelehnt, egal was ein Browser schickt.
- Noten bleiben in der App verschlüsselt. Der Vermittler sieht sie nur verschlüsselt.
- Zugänge liegen im IServ-Ordner (`_vermittler/zugaenge/KÜRZEL.json`, Passwörter nur als PBKDF2-Hash),
  deshalb kann man sich an beiden PCs mit demselben Passwort anmelden.
- Fünf falsche Passwörter hintereinander sperren das Kürzel für eine Minute.

## Einmalige Vorbereitung im IServ

1. Ein eigenes Benutzerkonto anlegen, z. B. `klassenbuch.dienst` (sicheres Passwort, nur für diesen Zweck).
2. Eine Gruppe mit Gruppenordner anlegen, in der **nur** dieses Konto Mitglied ist. Das ist der Klassenbuch-Ordner.
3. Falls die Stundenplanung ihre Dateien (Plan und Vertretung) in einem anderen Ordner ablegt: das Dienstkonto
   dort mit Leserecht aufnehmen.
4. Die WebDAV-Adresse des Gruppenordners notieren (steht im IServ bei den Dateien bzw. in der IServ-Hilfe zu WebDAV).
5. In der IServ-Rechnerverwaltung die Zeiten zum Ausschalten der beiden PCs setzen, am besten ein paar Minuten
   **nach** Beginn der Ruhezeit (z. B. 22:10, wenn die Ruhezeit um 22:00 beginnt). So läuft vorher noch der letzte Abgleich.

## Einrichtung auf jedem der beiden PCs (Windows)

1. Python 3 von python.org installieren, dabei **„Install for all users“** und **„Add python.exe to PATH“** ankreuzen.
2. Den Ordner `vermittler` nach `C:\Klassenbuch-Vermittler` kopieren und `unterricht.html` dazulegen.
3. `vermittler-vorlage.ini` kopieren, in `vermittler.ini` umbenennen und ausfüllen
   (Dienstkonto, WebDAV-Adresse, Einladungscode, Adressen beider PCs, auf dem Reserve-PC `rolle = reserve`).
4. HTTPS-Zertifikat erzeugen (einmalig, braucht dafür kurz `pip install cryptography`):
   `python klassenbuch_vermittler.py --zertifikat`
   Die Datei `vermittler.crt` auf den Lehrkräfte-Geräten als vertrauenswürdig verteilen (z. B. per IServ-Gerätegruppe
   oder GPO). Ohne HTTPS kann der Browser nicht verschlüsseln und die App bleibt gesperrt.
5. **Doppelklick auf `windows\Vermittler-einrichten.bat`** (fragt nach Administratorrechten). Das Skript
   - prüft Python und die Verbindung zum IServ-Ordner,
   - macht `vermittler.ini` nur für Administratoren und SYSTEM lesbar,
   - legt die Aufgabe „Klassenbuch-Vermittler“ an: Start **30 Sekunden nach dem Hochfahren als SYSTEM, ohne dass
     sich jemand anmelden muss**, ohne Zeitlimit, Neustart nach einem Absturz und Kontrolle alle 5 Minuten,
   - gibt den Port in der Windows-Firewall frei (nur Domäne/Privat),
   - schaltet den Windows-Schnellstart aus (sonst ist „Herunterfahren“ nur ein Ruhezustand und die Aufgabe beim
     Hochfahren würde nicht ausgelöst),
   - startet den Vermittler sofort.
6. Startseite erzeugen: `python klassenbuch_vermittler.py --startseite` und die Datei `Klassenbuch-oeffnen.html`
   den Lehrkräften geben (z. B. als Link im IServ). Sie prüft beide PCs und öffnet den erreichbaren.

Kontrolle: `windows\Vermittler-status.bat` zeigt, ob die Aufgabe läuft, und die letzten Zeilen des Protokolls
(`protokoll\vermittler-JJJJ-MM.log`). Entfernen: `windows\Vermittler-entfernen.bat` (Daten bleiben).

## Einrichtung unter Linux (Alternative)

```
sudo apt install python3
cp vermittler-vorlage.ini vermittler.ini   # ausfüllen
sudo sh linux/einrichten.sh
```

Das Skript legt den Benutzer `klassenbuch` an, kopiert alles nach `/opt/klassenbuch-vermittler` und richtet den
systemd-Dienst ein (startet beim Hochfahren nach dem Netz, ohne Anmeldung, Neustart bei Absturz).
Protokoll: `journalctl -u klassenbuch-vermittler -f`.

## BIOS / UEFI (beide PCs)

- **Zeitgesteuertes Einschalten** („RTC Alarm“, „Power On by RTC“, „Auto Power On“): täglich, auch am Wochenende,
  z. B. 5:00 Uhr (Ende der Ruhezeit).
- **Nach Stromausfall einschalten** („AC Power Recovery“ / „Restore on AC Power Loss“ = Power On).
- **Wake-on-LAN** einschalten (zusätzlich in Windows beim Netzwerkadapter „Wake on Magic Packet“).
  Wer zuerst hochfährt, weckt den anderen, wenn in `[netz]` die MAC-Adressen eingetragen sind.
- Netzwerkkabel statt WLAN, feste IP-Adresse oder fester DNS-Name.

## Ablauf eines Tages

1. 5:00 BIOS schaltet den PC ein. Windows startet, nach 30 Sekunden startet der Vermittler, ohne Anmeldung.
   Ist das Netz noch nicht bereit, arbeitet er mit der lokalen Kopie und versucht den Abgleich alle 30 Sekunden erneut.
2. Tagsüber: Änderungen gehen sofort an IServ, der andere PC holt sie sich alle 2 Minuten.
   Ist IServ kurz weg, merkt sich der Vermittler die Änderungen (`ausstehend.json`) und reicht sie nach.
3. 30 Minuten vor der Ruhezeit erscheint in der App ein Hinweis. Mit Beginn der Ruhezeit macht der Vermittler einen
   letzten Abgleich und nimmt keine Anmeldungen mehr an.
4. IServ schaltet den PC aus. Ein hartes Ausschalten schadet nicht: jede Datei wird erst vollständig geschrieben und
   dann ersetzt, offene Änderungen werden beim nächsten Start nachgereicht. Wird der Vermittler regulär beendet
   (Windows-Herunterfahren mit Signal, systemd), macht er vorher noch einen letzten Abgleich.

## Wartung und Updates

- Admins planen in der App unter **Daten → Wartung** einen Neustart eines PCs (z. B. für Windows-Updates).
  Haupt- und Reserve-PC müssen mindestens 45 Minuten auseinanderliegen, damit immer einer erreichbar ist.
  In der App sehen alle 24 Stunden vorher einen Hinweis mit Link zum anderen PC.
- Damit Windows-Updates nicht zu einer beliebigen Zeit neu starten: in den Windows-Update-Einstellungen
  „Nutzungszeit“ auf 6–22 Uhr setzen, oder Updates per GPO/WSUS steuern und den Neustart in der App planen.
- Programm-Update: neue `klassenbuch_vermittler.py` und `unterricht.html` in den Ordner kopieren und einen Neustart
  planen (oder die Aufgabe in der Aufgabenplanung beenden und wieder starten).

## Häufige Aufgaben

| Aufgabe | Befehl (im Ordner des Vermittlers) |
|---|---|
| Verbindung prüfen | `python klassenbuch_vermittler.py --pruefen` |
| Personen mit Zugang | `python klassenbuch_vermittler.py --liste` |
| Passwort vergessen | `python klassenbuch_vermittler.py --zuruecksetzen KÜRZEL` (Person meldet sich mit Einladungscode neu an) |
| Anderen PC wecken | `python klassenbuch_vermittler.py --wecken` |
| Startseite neu erzeugen | `python klassenbuch_vermittler.py --startseite` |

## Sicherungen

- `spiegel\`: vollständige, aktuelle Kopie auf jedem PC.
- `sicherungen\klassenbuch-JJJJ-MM-TT.zip`: tägliche ZIP-Sicherung, 90 Tage aufbewahrt.
- Das E-Mail-Sicherungsskript (`sicherung/`) kann auf den Ordner `spiegel\klassenbuch` zeigen.

## Grenzen

- Die Lehrkräfte-Geräte müssen dem Zertifikat vertrauen (siehe oben), sonst funktioniert die Verschlüsselung nicht.
- Von zu Hause geht es nur, wenn das Schulnetz den PC von außen erreichbar macht (z. B. über VPN). Das ist bewusst
  nicht eingebaut.
- Zwei Lehrkräfte können nie dieselbe Datei überschreiben, weil jede nur ihre eigene schreibt.
