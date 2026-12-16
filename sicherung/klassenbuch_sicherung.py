#!/usr/bin/env python3
"""Tägliche Sicherung des gemeinsamen Klassenbuchs per E-Mail.

Läuft auf einem Schul-PC, auf dem der IServ-Klassenbuch-Ordner als Laufwerk eingebunden ist.
Packt alle Klassenbuch-Dateien (Einträge, Rollen, öffentliche Schlüssel, verschlüsselte Noten) und die
neueste Plandatei in eine AES-256-verschlüsselte ZIP-Datei und schickt sie per E-Mail, aber nur, wenn sich
seit der letzten Sicherung etwas geändert hat. Ohne Verschlüsselung wird nichts verschickt: Die Sicherung enthält
Krankmeldungen, also Gesundheitsdaten (§ 18 Abs. 4 SchulDatenV Berlin: nur Ende-zu-Ende-verschlüsselt).
Das ZIP-Passwort steht nur in sicherung.ini und bei den Empfängern, nie in der Mail.
Zwischennoten sind nicht enthalten: sie bleiben auf den Dienstgeräten (§ 10 Abs. 4).
Öffnen: mit 7-Zip (oder: python klassenbuch_sicherung.py --entpacken DATEI.zip ZIELORDNER).

Braucht einmalig:  python -m pip install pyzipper

Aufruf:
  python klassenbuch_sicherung.py            Sicherung, falls sich etwas geändert hat
  python klassenbuch_sicherung.py --immer    Sicherung auf jeden Fall
  python klassenbuch_sicherung.py --test     Testmail ohne Anhang an die Empfänger
  python klassenbuch_sicherung.py --trocken  nichts senden, ZIP und Mail als Dateien neben das Programm legen
  python klassenbuch_sicherung.py --entpacken DATEI.zip ZIEL   verschlüsselte Sicherung entpacken
Einstellungen: sicherung.ini im selben Ordner wie dieses Programm (Vorlage: sicherung-vorlage.ini).
"""
import configparser, datetime, email.message, getpass, hashlib, io, json, os, smtplib, ssl, sys, zipfile
from pathlib import Path

HIER = Path(__file__).resolve().parent
INI = HIER / "sicherung.ini"
STAND = HIER / ".letzte-sicherung.json"


def einstellungen():
    if not INI.exists():
        sys.exit(f"Bitte zuerst {INI.name} anlegen (Vorlage: sicherung-vorlage.ini).")
    c = configparser.ConfigParser(interpolation=None)
    c.read(INI, encoding="utf-8")
    return c


def dateien(ordner: Path):
    """Alle zu sichernden Dateien: klassenbuch/*.json, klassenbuch/schluessel/*.json, neueste Plandatei."""
    kb = ordner / "klassenbuch"
    if not kb.is_dir():
        sys.exit(f"Ordner {kb} nicht gefunden. Ist das IServ-Laufwerk verbunden und der Pfad in {INI.name} richtig?")
    liste = sorted(kb.glob("*.json")) + sorted((kb / "schluessel").glob("*.json"))
    plaene = sorted(ordner.glob("stundenplan-daten*.json"), key=lambda p: p.stat().st_mtime)
    if plaene:
        liste.append(plaene[-1])
    for html in ("unterricht.html", "stundenplan.html"):
        if (ordner / html).exists():
            liste.append(ordner / html)
    return liste


def pruefsumme(liste, ordner):
    h = hashlib.sha256()
    for p in liste:
        h.update(str(p.relative_to(ordner)).encode())
        h.update(p.read_bytes())
    return h.hexdigest()


def zusammenfassung(liste, ordner):
    zeilen, heute = [], datetime.date.today().isoformat()
    for p in liste:
        rel = p.relative_to(ordner)
        info = ""
        if p.parent.name == "klassenbuch" and p.name != "rollen.json":
            try:
                d = json.loads(p.read_text(encoding="utf-8"))
                docs = [x for x in d.get("docs", {}).values() if not x.get("deleted")]
                neu = sum(1 for x in docs if x.get("date") == heute)
                info = f"{len(docs)} Einträge, heute {neu}"
            except Exception as e:  # beschädigte Datei trotzdem sichern
                info = f"nicht lesbar: {e}"
        stand = datetime.datetime.fromtimestamp(p.stat().st_mtime).strftime("%d.%m.%Y %H:%M")
        zeilen.append(f"- {rel}  (Stand {stand}) {info}")
    return "\n".join(zeilen)


def zip_passwort(c):
    pw = (c["sicherung"].get("zip_passwort", "") if c.has_section("sicherung") else "") or os.environ.get("KLASSENBUCH_ZIP_PASSWORT", "")
    if len(pw) < 20:
        sys.exit("Im Abschnitt [sicherung] fehlt zip_passwort (mindestens 20 Zeichen). Ohne Verschlüsselung wird nichts verschickt.\n"
                 "Das Passwort den Empfängern persönlich oder auf Papier geben, nie per Mail.")
    return pw


def _pyzipper():
    try:
        import pyzipper
        return pyzipper
    except ImportError:
        sys.exit("Für die verschlüsselte Sicherung wird pyzipper gebraucht:  python -m pip install pyzipper")


def ohne_noten(p):
    """Zwischennoten gehören nicht in die Sicherung (sie bleiben auf dem Dienstgerät)."""
    daten = p.read_bytes()
    if p.parent.name == "klassenbuch" and p.name != "rollen.json":
        try:
            d = json.loads(daten)
            if d.get("grades") or d.get("grants"):
                d["grades"], d["grants"] = {}, {}
                return json.dumps(d, ensure_ascii=False).encode()
        except Exception:
            pass
    return daten


def zip_bauen(liste, ordner, passwort):
    pz = _pyzipper()
    buf = io.BytesIO()
    with pz.AESZipFile(buf, "w", compression=pz.ZIP_DEFLATED, encryption=pz.WZ_AES) as z:
        z.setpassword(passwort.encode())
        z.setencryption(pz.WZ_AES, nbits=256)
        for p in liste:
            z.writestr(str(p.relative_to(ordner)).replace("\\", "/"), ohne_noten(p))
    return buf.getvalue()


def entpacken(datei, ziel, passwort):
    pz = _pyzipper()
    with pz.AESZipFile(datei) as z:
        z.setpassword(passwort.encode())
        z.extractall(ziel)
    print(f"Entpackt nach {ziel}")


def mail_bauen(c, betreff, text, anhang=None, name=None):
    m = email.message.EmailMessage()
    m["From"] = c["mail"]["absender"]
    m["To"] = ", ".join(x.strip() for x in c["mail"]["empfaenger"].split(",") if x.strip())
    m["Subject"] = betreff
    m.set_content(text)
    if anhang:
        m.add_attachment(anhang, maintype="application", subtype="zip", filename=name)
    return m


def senden(c, m):
    mc = c["mail"]
    pw = mc.get("passwort", "") or os.environ.get("KLASSENBUCH_MAIL_PASSWORT", "") or getpass.getpass("Mail-Passwort: ")
    port = mc.getint("port", 587)
    kontext = ssl.create_default_context()
    if port == 465:
        with smtplib.SMTP_SSL(mc["server"], port, context=kontext, timeout=60) as s:
            s.login(mc["benutzer"], pw); s.send_message(m)
    else:
        with smtplib.SMTP(mc["server"], port, timeout=60) as s:
            s.starttls(context=kontext); s.login(mc["benutzer"], pw); s.send_message(m)


def main(argv):
    c = einstellungen()
    if "--entpacken" in argv:
        i = argv.index("--entpacken")
        entpacken(argv[i + 1], argv[i + 2] if len(argv) > i + 2 else "entpackt", zip_passwort(c)); return 0
    pw = zip_passwort(c)
    ordner = Path(c["ordner"]["pfad"]).expanduser()
    heute = datetime.date.today().strftime("%d.%m.%Y")
    if "--test" in argv:
        senden(c, mail_bauen(c, "Klassenbuch-Sicherung: Testmail", f"Die Sicherung ist eingerichtet ({heute}).\nOrdner: {ordner}"))
        print("Testmail gesendet."); return 0
    liste = dateien(ordner)
    summe = pruefsumme(liste, ordner)
    alt = json.loads(STAND.read_text(encoding="utf-8")) if STAND.exists() else {}
    if alt.get("summe") == summe and "--immer" not in argv:
        print("Keine Änderungen seit der letzten Sicherung, nichts gesendet."); return 0
    name = f"klassenbuch-sicherung-{datetime.date.today().isoformat()}.zip"
    daten = zip_bauen(liste, ordner, pw)
    max_mb = c["mail"].getfloat("max_mb", 20)
    text = (f"Automatische Sicherung des gemeinsamen Klassenbuchs vom {heute}.\n\n"
            f"Enthaltene Dateien:\n{zusammenfassung(liste, ordner)}\n\n"
            "Die ZIP-Datei ist mit AES-256 verschlüsselt. Öffnen mit 7-Zip und dem vereinbarten Passwort\n"
            "(steht nicht in dieser Mail). Wiederherstellen: entpacken und in den Klassenbuch-Ordner kopieren.\n"
            "Zwischennoten sind nicht enthalten, sie bleiben auf den Dienstgeräten.")
    if len(daten) > max_mb * 1024 * 1024:
        text += f"\n\nACHTUNG: Die Sicherung ist {len(daten) / 1e6:.1f} MB groß und wurde nicht angehängt (Grenze {max_mb} MB)."
        daten = None
    m = mail_bauen(c, f"Klassenbuch-Sicherung {heute}", text, daten, name)
    if "--trocken" in argv:
        (HIER / name).write_bytes(daten or b"")
        (HIER / "sicherung-mail.eml").write_bytes(bytes(m))
        print(f"Trockenlauf: {name} und sicherung-mail.eml geschrieben ({len(liste)} Dateien)."); return 0
    senden(c, m)
    STAND.write_text(json.dumps({"summe": summe, "zeit": datetime.datetime.now().isoformat()}), encoding="utf-8")
    print(f"Sicherung gesendet: {len(liste)} Dateien.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
