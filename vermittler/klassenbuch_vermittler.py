#!/usr/bin/env python3
"""Klassenbuch-Vermittler: läuft auf einem Schul-PC (Haupt-PC) und auf einem Reserve-PC.

Die Lehrkräfte öffnen das Klassenbuch über die Startseite "Klassenbuch-oeffnen.html" (sie wählt automatisch
einen erreichbaren PC) und melden sich mit Kürzel und eigenem Passwort an. Nur dieses Programm kennt die
Zugangsdaten des Dienstkontos und greift per WebDAV (oder auf einen Ordner) auf den geschützten Datenordner
zu. Die Lehrkräfte sehen den Ordner nie.

Regeln, die hier durchgesetzt werden (unabhängig davon, was ein Browser schickt):
  * Lesen dürfen alle Angemeldeten alles im Klassenbuch-Ordner (Noten darin sind verschlüsselt).
  * Schreiben darf jede Person nur ihre eigene Datei klassenbuch/KÜRZEL.json (mit passendem "owner"),
    ihren eigenen öffentlichen Schlüssel und ihre eigene Tagessicherung (nur neu anlegen).
  * Die Rollenliste klassenbuch/rollen.json darf nur angelegt werden, solange es keine gibt, danach nur
    von Personen, die darin Administration sind.
  * Löschen gibt es nicht.
  * Plan- und Vertretungsdateien (stundenplan-daten-*.json, vertretung-*.json) werden aus dem Ordner der
    Stundenplanung nur gelesen.

Zuverlässigkeit:
  * Jeder PC hält eine vollständige Kopie auf der eigenen Platte (Ordner "spiegel") und liest daraus. Änderungen
    gehen sofort an IServ; ist IServ kurz nicht erreichbar, werden sie gemerkt und nachgereicht.
  * Beide PCs holen sich alle paar Minuten die Änderungen des jeweils anderen aus dem IServ-Ordner.
  * Jeden Tag entsteht auf jedem PC eine ZIP-Sicherung.
  * Admins planen in der App Neustarts für Updates; Haupt- und Reserve-PC starten nie gleichzeitig neu.
  * Ruhezeit (z. B. 22–5 Uhr): vorher letzter Abgleich, danach keine Anmeldungen mehr. Das Ausschalten übernimmt
    normalerweise IServ (oder auf Wunsch dieses Programm). Morgens startet der PC per BIOS-Zeitschaltung oder
    Wake-on-LAN; der erste PC, der läuft, weckt den anderen.
  * Start beim Hochfahren ohne Anmeldung: Windows-Aufgabe als SYSTEM (windows/Vermittler-einrichten.bat) oder
    systemd-Dienst (linux/einrichten.sh). Ein hartes Ausschalten schadet nicht: Dateien werden erst vollständig
    geschrieben und dann ersetzt, offene Änderungen stehen in ausstehend.json und werden beim nächsten Start nachgereicht.

Aufruf:
  python klassenbuch_vermittler.py                        starten
  python klassenbuch_vermittler.py --pruefen              Verbindung zu den Ordnern testen
  python klassenbuch_vermittler.py --zertifikat           HTTPS-Zertifikat für diesen PC erzeugen (braucht: pip install cryptography)
  python klassenbuch_vermittler.py --startseite           Startseite Klassenbuch-oeffnen.html erzeugen
  python klassenbuch_vermittler.py --zuruecksetzen KÜRZEL Zugang einer Person löschen (Neuanmeldung mit Einladungscode)
  python klassenbuch_vermittler.py --liste                Personen mit Zugang anzeigen
  python klassenbuch_vermittler.py --wecken               den anderen PC per Wake-on-LAN starten
Einstellungen: vermittler.ini im selben Ordner (Vorlage: vermittler-vorlage.ini).
"""
import base64, configparser, datetime, hashlib, hmac, http.server, json, os, platform, re, secrets, socket, ssl, subprocess, sys
import threading, time, urllib.error, urllib.parse, urllib.request, zipfile
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from pathlib import Path

VERSION = "1.0"
HIER = Path(__file__).resolve().parent
INI = Path(os.environ.get("VERMITTLER_INI", HIER / "vermittler.ini"))
BASIS = INI.parent
PLAN_DATEI = re.compile(r"^(stundenplan-daten.*|vertretung-\d{4}-\d{2}-\d{2}.*)\.json$", re.I)
KUERZEL = re.compile(r"^[\wÄÖÜäöüß-]{1,20}$")
INTERN = "klassenbuch/_vermittler"          # Zugänge, Wartungsplan, Status beider PCs (für Lehrkräfte unsichtbar)
ERLAUBTE_ORDNER = {"", "klassenbuch", "klassenbuch/schluessel", "klassenbuch/sicherung"}
SPIEGEL_ORDNER = ["", "klassenbuch", "klassenbuch/schluessel", "klassenbuch/sicherung", INTERN]
ABSTAND_MIN = 45  # Mindestabstand zwischen Neustarts von Haupt- und Reserve-PC


LOG_LOCK = threading.Lock()


def log(*a):
    """Ausgabe im Fenster (falls vorhanden) und in protokoll/vermittler-JJJJ-MM.log.
    Als Dienst ohne Anmeldung gibt es kein Fenster: dann zählt nur die Datei."""
    jetzt = datetime.datetime.now()
    zeile = jetzt.strftime("%d.%m. %H:%M:%S") + " " + " ".join(str(x) for x in a)
    with LOG_LOCK:
        try:
            if sys.stdout:
                print(zeile, flush=True)
        except Exception:
            pass
        try:
            ordner = BASIS / "protokoll"
            ordner.mkdir(exist_ok=True)
            with open(ordner / f"vermittler-{jetzt:%Y-%m}.log", "a", encoding="utf-8") as f:
                f.write(zeile + "\n")
        except Exception:
            pass


def jetzt_ms():
    return int(time.time() * 1000)


def json_laden(p, standard):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:
        return standard


def json_speichern(p, obj):
    tmp = Path(str(p) + ".neu")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, p)


def einstellungen():
    if not INI.exists():
        sys.exit(f"Bitte zuerst {INI.name} anlegen (Vorlage: vermittler-vorlage.ini).")
    c = configparser.ConfigParser(interpolation=None)
    c.read(INI, encoding="utf-8")
    return c


def ja(v):
    return str(v).strip().lower() in ("1", "ja", "yes", "true", "an")


# ---------------------------------------------------------------- Entfernter Speicher: WebDAV oder Ordner
class Ordner:
    """Lokaler Ordner oder Netzlaufwerk."""

    def __init__(self, pfad):
        self.basis = Path(pfad)
        self.name = str(pfad)

    def _p(self, rel):
        return self.basis / rel if rel else self.basis

    def liste(self, rel):
        p = self._p(rel)
        if not p.is_dir():
            return None
        out = []
        for e in p.iterdir():
            if e.name.endswith(".neu"):
                continue
            st = e.stat()
            out.append({"name": e.name, "kind": "directory" if e.is_dir() else "file", "mtime": int(st.st_mtime * 1000), "size": st.st_size})
        return out

    def lesen(self, rel):
        p = self._p(rel)
        if not p.is_file():
            return None
        return p.read_bytes(), int(p.stat().st_mtime * 1000)

    def schreiben(self, rel, daten):
        p = self._p(rel)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + ".neu")
        tmp.write_bytes(daten)
        os.replace(tmp, p)

    def ordner_anlegen(self, rel):
        self._p(rel).mkdir(parents=True, exist_ok=True)


class WebDAV:
    """Einfacher WebDAV-Zugriff (PROPFIND, GET, PUT, MKCOL) mit Benutzername und Passwort."""

    def __init__(self, url, benutzer, passwort, pruefen=True):
        self.url = url if url.endswith("/") else url + "/"
        self.name = self.url
        self.auth = "Basic " + base64.b64encode(f"{benutzer}:{passwort}".encode()).decode()
        ctx = ssl.create_default_context() if pruefen else ssl._create_unverified_context()
        self.opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=ctx), urllib.request.ProxyHandler({}))

    def _url(self, rel, ordner=False):
        teile = [urllib.parse.quote(t) for t in rel.split("/") if t]
        u = self.url + "/".join(teile)
        return u + "/" if ordner and teile else u

    def _req(self, methode, rel, daten=None, kopf=None, ordner=False):
        r = urllib.request.Request(self._url(rel, ordner), data=daten, method=methode)
        r.add_header("Authorization", self.auth)
        for k, v in (kopf or {}).items():
            r.add_header(k, v)
        try:
            with self.opener.open(r, timeout=30) as res:
                return res.status, res.read(), res.headers
        except urllib.error.HTTPError as e:
            return e.code, e.read(), e.headers

    def liste(self, rel):
        body = b'<?xml version="1.0"?><d:propfind xmlns:d="DAV:"><d:prop><d:resourcetype/><d:getlastmodified/><d:getcontentlength/></d:prop></d:propfind>'
        st, data, _ = self._req("PROPFIND", rel, body, {"Depth": "1", "Content-Type": "application/xml"}, ordner=True)
        if st == 404:
            return None
        if st not in (200, 207):
            raise IOError(f"WebDAV PROPFIND {rel or '/'}: {st}")
        ns = {"d": "DAV:"}
        eigen = urllib.parse.unquote(urllib.parse.urlparse(self._url(rel, True)).path).rstrip("/")
        out = []
        for resp in ET.fromstring(data).findall("d:response", ns):
            href = urllib.parse.unquote(urllib.parse.urlparse(resp.findtext("d:href", "", ns)).path).rstrip("/")
            if href == eigen:
                continue
            prop = resp.find(".//d:prop", ns)
            ist_ordner = prop is not None and prop.find("d:resourcetype/d:collection", ns) is not None
            lm = prop.findtext("d:getlastmodified", "", ns) if prop is not None else ""
            try:
                mtime = int(parsedate_to_datetime(lm).timestamp() * 1000) if lm else 0
            except Exception:
                mtime = 0
            groesse = prop.findtext("d:getcontentlength", "0", ns) if prop is not None else "0"
            out.append({"name": href.split("/")[-1], "kind": "directory" if ist_ordner else "file", "mtime": mtime, "size": int(groesse or 0)})
        return out

    def lesen(self, rel):
        st, data, kopf = self._req("GET", rel)
        if st == 404:
            return None
        if st != 200:
            raise IOError(f"WebDAV GET {rel}: {st}")
        lm = kopf.get("Last-Modified")
        try:
            mtime = int(parsedate_to_datetime(lm).timestamp() * 1000) if lm else jetzt_ms()
        except Exception:
            mtime = jetzt_ms()
        return data, mtime

    def schreiben(self, rel, daten):
        st, _, _ = self._req("PUT", rel, daten, {"Content-Type": "application/json"})
        if st in (409, 404, 500):  # übergeordneter Ordner fehlt (je nach Server 409, 404 oder 500)
            teile = rel.split("/")[:-1]
            for i in range(1, len(teile) + 1):
                self.ordner_anlegen("/".join(teile[:i]))
            st, _, _ = self._req("PUT", rel, daten, {"Content-Type": "application/json"})
        if st not in (200, 201, 204):
            raise IOError(f"WebDAV PUT {rel}: {st}")

    def ordner_anlegen(self, rel):
        st, _, _ = self._req("MKCOL", rel, ordner=True)
        if st in (201, 405, 301):  # 405 = gibt es schon
            return
        # Manche Server melden 409/500, wenn der Ordner gerade parallel angelegt wurde: nachsehen.
        try:
            if self.liste(rel) is not None:
                return
        except IOError:
            pass
        raise IOError(f"WebDAV MKCOL {rel}: {st}")


def speicher_aus(c, abschnitt):
    if not c.has_section(abschnitt):
        return None
    s = c[abschnitt]
    if s.get("art", "webdav").strip().lower() == "ordner":
        return Ordner(s.get("pfad")) if s.get("pfad", "").strip() else None
    if not s.get("url", "").strip():
        return None
    d = c["daten"] if c.has_section("daten") else {}
    benutzer = s.get("benutzer", "").strip() or d.get("benutzer", "")
    passwort = s.get("passwort", "") or d.get("passwort", "") or os.environ.get("VERMITTLER_PASSWORT", "")
    return WebDAV(s.get("url").strip(), benutzer, passwort, ja(s.get("zertifikat_pruefen", "ja")))


# ---------------------------------------------------------------- Datenbestand: lokale Kopie + IServ
class Bestand:
    """Liest aus der lokalen Kopie (schnell, auch wenn IServ hakt) und schreibt sofort an IServ durch."""

    def __init__(self, entfernt, spiegel_ordner, plan=None):
        self.entfernt = entfernt
        self.plan = plan
        self.sp = Path(spiegel_ordner)
        self.sp.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.stand_datei = self.sp.parent / (self.sp.name + "-stand.json")
        self.ausstehend_datei = self.sp.parent / "ausstehend.json"
        self.stand = json_laden(self.stand_datei, {})            # rel → mtime im IServ-Ordner beim letzten Holen
        self.ausstehend = json_laden(self.ausstehend_datei, {})  # rel → Zeitpunkt (noch nicht bei IServ)
        self.plan_cache = {"zeit": 0, "liste": [], "dateien": {}}
        self.fehler = ""

    def _lokal(self, rel):
        return self.sp / rel

    def _merken(self):
        json_speichern(self.stand_datei, self.stand)
        json_speichern(self.ausstehend_datei, self.ausstehend)

    def liste(self, rel):
        p = self._lokal(rel)
        if not p.is_dir():
            return None
        out = []
        for e in p.iterdir():
            if e.name.endswith(".neu"):
                continue
            st = e.stat()
            out.append({"name": e.name, "kind": "directory" if e.is_dir() else "file", "mtime": int(st.st_mtime * 1000), "size": st.st_size})
        return out

    def lesen(self, rel):
        p = self._lokal(rel)
        if not p.is_file():
            return None
        return p.read_bytes(), int(p.stat().st_mtime * 1000)

    def frisch(self, rel):
        """Liest direkt aus dem IServ-Ordner (für Zugänge und Wartungspläne, die beide PCs ändern)
        und aktualisiert die lokale Kopie. Ohne IServ gilt die lokale Kopie."""
        if rel not in self.ausstehend:
            try:
                r = self.entfernt.lesen(rel)
                if r is not None:
                    with self.lock:
                        self._lokal_schreiben(rel, r[0], r[1])
                        self.stand[rel] = r[1]
                    return r
            except Exception:
                pass
        return self.lesen(rel)

    def _lokal_schreiben(self, rel, daten, mtime=None):
        p = self._lokal(rel)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + ".neu")
        tmp.write_bytes(daten)
        os.replace(tmp, p)
        if mtime:
            os.utime(p, (mtime / 1000, mtime / 1000))

    def schreiben(self, rel, daten):
        with self.lock:
            self._lokal_schreiben(rel, daten)
            try:
                self.entfernt.schreiben(rel, daten)
                self.ausstehend.pop(rel, None)
                self.fehler = ""
            except Exception as e:
                self.ausstehend[rel] = jetzt_ms()
                self.fehler = str(e)
                log("IServ nicht erreichbar, Änderung wird nachgereicht:", rel, e)
            self.stand[rel] = None  # beim nächsten Abgleich frisch einlesen
            self._merken()

    def ordner_anlegen(self, rel):
        self._lokal(rel).mkdir(parents=True, exist_ok=True)
        try:
            teile = rel.split("/")
            for i in range(1, len(teile) + 1):
                if self.entfernt.liste("/".join(teile[:i])) is None:
                    self.entfernt.ordner_anlegen("/".join(teile[:i]))
        except Exception as e:
            log("Ordner bei IServ nicht angelegt:", rel, e)

    def nachreichen(self):
        with self.lock:
            for rel in list(self.ausstehend):
                p = self._lokal(rel)
                if not p.is_file():
                    self.ausstehend.pop(rel, None)
                    continue
                self.entfernt.schreiben(rel, p.read_bytes())
                self.ausstehend.pop(rel, None)
                log("nachgereicht:", rel)
            self._merken()

    def abgleichen(self):
        """Ausstehendes an IServ nachreichen, dann Änderungen (z. B. vom anderen PC) holen."""
        with self.lock:
            try:
                self.nachreichen()
            except Exception as e:
                self.fehler = str(e)
                raise
            n = 0
            for ordner in SPIEGEL_ORDNER:
                eintraege = self.entfernt.liste(ordner)
                if eintraege is None:
                    continue
                for e in eintraege:
                    if e["kind"] != "file" or not e["name"].endswith(".json"):
                        continue
                    if ordner == "" and not PLAN_DATEI.match(e["name"]):
                        continue
                    rel = f"{ordner}/{e['name']}".strip("/")
                    if rel in self.ausstehend or (self.stand.get(rel) == e["mtime"] and self._lokal(rel).is_file()):
                        continue
                    r = self.entfernt.lesen(rel)
                    if r is None:
                        continue
                    self._lokal_schreiben(rel, r[0], e["mtime"] or r[1])
                    self.stand[rel] = e["mtime"]
                    n += 1
            self._merken()
            self.fehler = ""
            return n

    def plan_liste(self):
        if self.plan is None:
            return []
        if time.time() - self.plan_cache["zeit"] > 60:
            try:
                self.plan_cache["liste"] = [e for e in self.plan.liste("") or [] if e["kind"] == "file" and PLAN_DATEI.match(e["name"])]
                self.plan_cache["zeit"] = time.time()
            except Exception as e:
                log("Planungsordner nicht erreichbar:", e)
        return self.plan_cache["liste"]

    def plan_lesen(self, name):
        if self.plan is None:
            return None
        meta = next((e for e in self.plan_liste() if e["name"] == name), None)
        c = self.plan_cache["dateien"].get(name)
        if c and meta and c[1] == meta["mtime"]:
            return c
        try:
            r = self.plan.lesen(name)
        except Exception as e:
            log("Planungsdatei nicht lesbar:", name, e)
            return c
        if r:
            r = (r[0], meta["mtime"] if meta else r[1])
            self.plan_cache["dateien"][name] = r
            try:
                self._lokal_schreiben(name, r[0], r[1])  # landet so auch in der Sicherung
            except Exception:
                pass
        return r


# ---------------------------------------------------------------- Zugänge (im IServ-Ordner, für beide PCs gleich), Sitzungen (je PC)
def pw_hash(pw, salt=None):
    salt = salt or secrets.token_bytes(16)
    return base64.b64encode(salt).decode(), base64.b64encode(hashlib.pbkdf2_hmac("sha256", pw.encode(), salt, 200_000)).decode()


def pw_ok(eintrag, pw):
    _, h = pw_hash(pw, base64.b64decode(eintrag["salt"]))
    return hmac.compare_digest(h, eintrag["hash"])


class Konten:
    """Ein Zugang pro Datei (_vermittler/zugaenge/KÜRZEL.json), damit sich beide PCs nichts überschreiben."""
    ORDNER = INTERN + "/zugaenge"

    def __init__(self, bestand, tage):
        self.b = bestand
        self.lock = threading.Lock()
        self.sitzungen_datei = BASIS / "sitzungen.json"
        self.sitzungen = json_laden(self.sitzungen_datei, {})
        self.tage = tage
        self.fehl = {}
        self.cache = {}  # k → (zeit, zugang) für schnelle Prüfung der Sitzungen

    def _rel(self, k):
        return f"{self.ORDNER}/{k}.json"

    def zugang(self, k, frisch=True):
        r = self.b.frisch(self._rel(k)) if frisch else self.b.lesen(self._rel(k))
        try:
            z = json.loads(r[0]) if r else None
        except Exception:
            z = None
        if z and z.get("geloescht"):
            z = None
        self.cache[k] = (time.time(), z)
        return z

    def zugaenge(self):
        out = {}
        for e in self.b.liste(self.ORDNER) or []:
            if e["kind"] == "file" and e["name"].endswith(".json"):
                k = e["name"][:-5]
                z = self.zugang(k, frisch=False)
                if z:
                    out[k] = z
        return out

    def _speichern(self, k, z):
        self.b.schreiben(self._rel(k), json.dumps(z, ensure_ascii=False, indent=1).encode())
        self.cache[k] = (time.time(), None if z.get("geloescht") else z)

    def _sitzungen_speichern(self):
        self.sitzungen = {k: v for k, v in self.sitzungen.items() if v["bis"] > time.time()}
        json_speichern(self.sitzungen_datei, self.sitzungen)

    def gesperrt(self, schl):
        return self.fehl.get(schl, (0, 0))[1] > time.time()

    def fehler(self, schl):
        n = self.fehl.get(schl, (0, 0))[0] + 1
        self.fehl[schl] = (n, time.time() + (60 if n >= 5 else 0))

    def anmelden(self, k, pw, code, einladung):
        with self.lock:
            zk = self.zugang(k)
            if not zk:
                if not einladung or not code or not hmac.compare_digest(code, einladung):
                    return None, "Erstanmeldung: bitte den Einladungscode der Schule eingeben."
                if len(pw) < 8:
                    return None, "Das Passwort muss mindestens 8 Zeichen haben."
                salt, h = pw_hash(pw)
                self._speichern(k, {"salt": salt, "hash": h, "seit": datetime.datetime.now().isoformat(timespec="seconds")})
                log("Neuer Zugang:", k)
            elif not pw_ok(zk, pw):
                return None, "Kürzel oder Passwort falsch."
            token = secrets.token_urlsafe(32)
            self.sitzungen[hashlib.sha256(token.encode()).hexdigest()] = {"k": k, "bis": time.time() + self.tage * 86400}
            self._sitzungen_speichern()
            return token, None

    def wer(self, token):
        if not token:
            return None
        s = self.sitzungen.get(hashlib.sha256(token.encode()).hexdigest())
        if not s or s["bis"] < time.time():
            return None
        zeit, z = self.cache.get(s["k"], (0, None))
        if time.time() - zeit > 60:
            z = self.zugang(s["k"], frisch=False)
        return s["k"] if z else None

    def abmelden(self, token):
        with self.lock:
            self.sitzungen.pop(hashlib.sha256(token.encode()).hexdigest(), None)
            self._sitzungen_speichern()

    def passwort_aendern(self, k, alt, neu):
        with self.lock:
            z = self.zugang(k)
            if not z or not pw_ok(z, alt):
                return "Bisheriges Passwort falsch."
            if len(neu) < 8:
                return "Das neue Passwort muss mindestens 8 Zeichen haben."
            z["salt"], z["hash"] = pw_hash(neu)
            self._speichern(k, z)
            return None

    def zuruecksetzen(self, k):
        with self.lock:
            if not self.zugang(k):
                return False
            # Löschen ist über WebDAV nicht vorgesehen: der Zugang wird als gelöscht markiert.
            self._speichern(k, {"geloescht": datetime.datetime.now().isoformat(timespec="seconds")})
            self.sitzungen = {t: v for t, v in self.sitzungen.items() if v["k"] != k}
            self._sitzungen_speichern()
            return True


# ---------------------------------------------------------------- Ruhezeit
def hm(s):
    h, m = s.strip().split(":")
    return int(h) * 60 + int(m)


class Ruhezeit:
    """z. B. "22:00-05:00": In dieser Zeit ist der PC aus (oder nimmt keine Anmeldungen an)."""

    def __init__(self, text):
        self.text = (text or "").strip()
        self.von = self.bis = None
        if self.text:
            a, b = self.text.replace("–", "-").split("-")
            self.von, self.bis = hm(a), hm(b)

    def aktiv(self, t=None):
        if self.von is None:
            return False
        t = t or datetime.datetime.now()
        m = t.hour * 60 + t.minute
        return (self.von <= m < self.bis) if self.von < self.bis else (m >= self.von or m < self.bis)

    def info(self):
        if self.von is None:
            return None
        f = lambda x: f"{x // 60:02d}:{x % 60:02d}"
        return {"von": f(self.von), "bis": f(self.bis)}


# ---------------------------------------------------------------- Wartung: geplante Neustarts, Status beider PCs
class Wartung:
    REL = INTERN + "/wartung.json"

    def __init__(self, bestand, rolle, adresse, befehl, erlaubt):
        self.b, self.rolle, self.adresse, self.befehl, self.erlaubt = bestand, rolle, adresse, befehl, erlaubt
        self.start = jetzt_ms()

    def plaene(self, frisch=False):
        r = self.b.frisch(self.REL) if frisch else self.b.lesen(self.REL)
        try:
            return json.loads(r[0]).get("plaene", []) if r else []
        except Exception:
            return []

    def _speichern(self, plaene):
        grenze = jetzt_ms() - 30 * 86400 * 1000
        self.b.schreiben(self.REL, json.dumps({"plaene": [p for p in plaene if p["zeit"] > grenze]}, ensure_ascii=False, indent=1).encode())

    def planen(self, pc, zeit, hinweis, von):
        if pc not in ("haupt", "reserve"):
            return "Unbekannter PC"
        if zeit < jetzt_ms() + 5 * 60000:
            return "Der Neustart muss mindestens 5 Minuten in der Zukunft liegen."
        pl = self.plaene(frisch=True)
        for p in pl:
            if p.get("erledigt") or p.get("abgesagt"):
                continue
            if p["pc"] != pc and abs(p["zeit"] - zeit) < ABSTAND_MIN * 60000:
                return f"Der andere PC startet am {datetime.datetime.fromtimestamp(p['zeit'] / 1000):%d.%m. um %H:%M} neu. Bitte mindestens {ABSTAND_MIN} Minuten Abstand halten, damit immer ein PC erreichbar ist."
        pl.append({"id": secrets.token_hex(4), "pc": pc, "zeit": zeit, "hinweis": hinweis[:200], "von": von, "erstellt": jetzt_ms()})
        self._speichern(pl)
        log(f"Neustart geplant von {von}: {pc} am {datetime.datetime.fromtimestamp(zeit / 1000):%d.%m. %H:%M}")
        return None

    def absagen(self, pid, von):
        pl = self.plaene(frisch=True)
        for p in pl:
            if p["id"] == pid and not p.get("erledigt"):
                p["abgesagt"] = von
        self._speichern(pl)

    def status_schreiben(self, extra=None):
        st = {"rolle": self.rolle, "adresse": self.adresse, "gesehen": jetzt_ms(), "seit": self.start, "version": VERSION,
              "rechner": socket.gethostname(), "iserv_fehler": self.b.fehler, "ausstehend": len(self.b.ausstehend)}
        st.update(extra or {})
        self.b.schreiben(f"{INTERN}/status-{self.rolle}.json", json.dumps(st, ensure_ascii=False).encode())

    def status_beider(self):
        out = {}
        for r in ("haupt", "reserve"):
            d = self.b.lesen(f"{INTERN}/status-{r}.json")
            try:
                out[r] = json.loads(d[0]) if d else None
            except Exception:
                out[r] = None
        return out

    def faellig(self):
        """Gibt den fälligen Neustart dieses PCs zurück (und vermerkt ihn als erledigt)."""
        pl = self.plaene(frisch=True)
        for p in pl:
            if p["pc"] == self.rolle and not p.get("erledigt") and not p.get("abgesagt") and p["zeit"] <= jetzt_ms():
                p["erledigt"] = jetzt_ms()
                self._speichern(pl)
                if p["zeit"] >= self.start:
                    return p
        return None


def befehl_ausfuehren(befehl, was):
    if not befehl:
        log(f"{was}: kein Befehl eingestellt, nur vermerkt.")
        return
    log(f"{was}: {befehl}")
    try:
        subprocess.Popen(befehl, shell=True)
    except Exception as e:
        log(f"{was} fehlgeschlagen:", e)


def wecken(mac, broadcast="255.255.255.255"):
    """Wake-on-LAN: Magic Packet an die MAC-Adresse senden."""
    m = re.sub(r"[^0-9a-fA-F]", "", mac or "")
    if len(m) != 12:
        return False
    paket = b"\xff" * 6 + bytes.fromhex(m) * 16
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        for port in (9, 7):
            s.sendto(paket, (broadcast, port))
    return True


# ---------------------------------------------------------------- Regeln
def normpfad(p):
    p = urllib.parse.unquote(p or "").replace("\\", "/").strip("/")
    teile = [t for t in p.split("/") if t]
    if any(t in (".", "..") or t.startswith(".") or t.startswith("_") for t in teile):
        raise ValueError("Pfad nicht erlaubt")
    return "/".join(teile)


def datei_von(kuerzel):
    return re.sub(r"[^\wÄÖÜäöüß-]", "_", kuerzel) + ".json"


def admins_der_rollenliste(daten):
    try:
        payload = json.loads(json.loads(daten)["payload"])
        return {k for k, p in payload.get("people", {}).items() if "admin" in (p.get("roles") or [])}
    except Exception:
        return set()


def zip_heute(spiegel, zip_ordner, tage):
    zip_ordner.mkdir(parents=True, exist_ok=True)
    ziel = zip_ordner / f"klassenbuch-{datetime.date.today().isoformat()}.zip"
    if ziel.exists():
        return None
    with zipfile.ZipFile(ziel, "w", zipfile.ZIP_DEFLATED) as z:
        for p in sorted(spiegel.rglob("*.json")):
            z.write(p, p.relative_to(spiegel).as_posix())
    grenze = time.time() - tage * 86400
    for alt in zip_ordner.glob("klassenbuch-*.zip"):
        if alt.stat().st_mtime < grenze:
            alt.unlink()
    return ziel


# ---------------------------------------------------------------- HTTP
class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 64


def handler_fuer(app):
    class H(http.server.BaseHTTPRequestHandler):
        server_version = "Klassenbuch-Vermittler"

        def log_message(self, fmt, *args):
            if app["laut"]:
                log(self.address_string(), fmt % args)

        def antwort(self, code, daten=b"", typ="application/json; charset=utf-8", kopf=None):
            if isinstance(daten, (dict, list)):
                daten = json.dumps(daten, ensure_ascii=False).encode()
            elif isinstance(daten, str):
                daten = daten.encode()
            self.send_response(code)
            self.send_header("Content-Type", typ)
            self.send_header("Content-Length", str(len(daten)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            for k, v in (kopf or {}).items():
                self.send_header(k, v)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(daten)

        def fehler(self, code, text):
            self.antwort(code, {"fehler": text})

        def token(self):
            for teil in (self.headers.get("Cookie") or "").split(";"):
                k, _, v = teil.strip().partition("=")
                if k == "kb_sitzung":
                    return v
            return None

        def nutzer(self):
            return app["konten"].wer(self.token())

        def body(self, grenze=20 * 1024 * 1024):
            n = int(self.headers.get("Content-Length") or 0)
            if n > grenze:
                raise ValueError("Datei zu groß")
            return self.rfile.read(n) if n else b""

        def gleicher_ursprung(self):
            o = self.headers.get("Origin")
            return not o or urllib.parse.urlparse(o).netloc == self.headers.get("Host")

        def query(self):
            return urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)

        def ist_admin(self, k):
            r = app["bestand"].lesen("klassenbuch/rollen.json")
            return k in app["admins"] or (r is not None and k in admins_der_rollenliste(r[0]))

        def info(self, k=None):
            w = app["wartung"]
            kommend = [p for p in w.plaene() if not p.get("erledigt") and not p.get("abgesagt") and p["zeit"] > jetzt_ms() - 15 * 60000]
            return {"server": app["name"], "rolle": w.rolle, "andere": app["andere"], "ruhezeit": app["ruhe"].info(),
                    "wartung": sorted(kommend, key=lambda p: p["zeit"])}

        def ruhe_sperre(self):
            if app["ruhe"].aktiv():
                r = app["ruhe"].info()
                self.fehler(503, f"Ruhezeit von {r['von']} bis {r['bis']} Uhr: Das Klassenbuch ist gerade nicht verfügbar. Ihre Eingaben bleiben in diesem Browser und werden danach abgeglichen.")
                return True
            return False

        # ---- GET
        def do_HEAD(self):
            self.do_GET()

        def do_GET(self):
            pfad = urllib.parse.urlparse(self.path).path
            if pfad in ("/", "/index.html", "/unterricht.html"):
                datei = app["app_datei"]
                if not datei.exists():
                    return self.fehler(500, f"{datei.name} fehlt neben dem Vermittler")
                return self.antwort(200, datei.read_bytes(), "text/html; charset=utf-8", {"X-Frame-Options": "DENY"})
            if pfad == "/api/lebt":  # für die Startseite, ohne Anmeldung
                ok = not app["ruhe"].aktiv()
                return self.antwort(200 if ok else 503, {"ok": ok, "rolle": app["wartung"].rolle}, kopf={"Access-Control-Allow-Origin": "*"})
            k = self.nutzer()
            if pfad == "/api/ich":
                return self.antwort(200, dict(self.info(), kuerzel=k)) if k else self.antwort(401, dict(self.info(), fehler="nicht angemeldet"))
            if not k:
                return self.fehler(401, "nicht angemeldet")
            if pfad == "/api/wartung":
                return self.antwort(200, dict(self.info(), pcs=app["wartung"].status_beider(), darf=self.ist_admin(k), abstand=ABSTAND_MIN))
            if self.ruhe_sperre():
                return
            if pfad in ("/api/liste", "/api/datei"):
                try:
                    rel = normpfad(self.query().get("pfad", [""])[0])
                except ValueError as e:
                    return self.fehler(400, str(e))
                try:
                    return self.liste(rel) if pfad == "/api/liste" else self.datei(rel)
                except Exception as e:
                    log("Fehler beim Lesen", rel, e)
                    return self.fehler(500, "Lesefehler: " + str(e))
            self.fehler(404, "nicht gefunden")

        def liste(self, rel):
            if rel not in ERLAUBTE_ORDNER:
                return self.fehler(404, "nicht gefunden")
            b = app["bestand"]
            eintraege = b.liste(rel)
            if eintraege is None:
                return self.fehler(404, "nicht gefunden")
            if rel == "":
                eintraege = [e for e in eintraege if (e["kind"] == "directory" and e["name"] == "klassenbuch") or (e["kind"] == "file" and PLAN_DATEI.match(e["name"]))]
                namen = {e["name"]: e for e in eintraege}
                for e in b.plan_liste():
                    if e["name"] not in namen or namen[e["name"]]["mtime"] < e["mtime"]:
                        namen[e["name"]] = dict(e)
                eintraege = list(namen.values())
            else:
                eintraege = [e for e in eintraege if (e["kind"] == "file" and e["name"].endswith(".json")) or (e["kind"] == "directory" and f"{rel}/{e['name']}" in ERLAUBTE_ORDNER)]
            self.antwort(200, eintraege)

        def datei(self, rel):
            ordner, _, name = rel.rpartition("/")
            if ordner not in ERLAUBTE_ORDNER or not name.endswith(".json"):
                return self.fehler(404, "nicht gefunden")
            b = app["bestand"]
            r = b.plan_lesen(name) if ordner == "" and PLAN_DATEI.match(name) else None
            if r is None:
                r = b.lesen(rel)
            if r is None:
                return self.fehler(404, "nicht gefunden")
            self.antwort(200, r[0], kopf={"X-Mtime": str(r[1])})

        # ---- POST
        def do_POST(self):
            pfad = urllib.parse.urlparse(self.path).path
            if not self.gleicher_ursprung():
                return self.fehler(403, "fremde Seite")
            try:
                d = json.loads(self.body(64 * 1024) or b"{}")
            except Exception:
                return self.fehler(400, "ungültige Anfrage")
            konten = app["konten"]
            if pfad == "/api/anmelden":
                if self.ruhe_sperre():
                    return
                k = str(d.get("kuerzel", "")).strip().upper()
                schl = f"{k}|{self.client_address[0]}"
                if not KUERZEL.match(k):
                    return self.fehler(400, "Kürzel ungültig")
                if konten.gesperrt(schl):
                    return self.fehler(429, "Zu viele Fehlversuche. Bitte eine Minute warten.")
                token, msg = konten.anmelden(k, str(d.get("passwort", "")), str(d.get("code", "")).strip(), app["einladung"])
                if not token:
                    konten.fehler(schl)
                    log("Anmeldung abgelehnt:", k, self.client_address[0])
                    return self.fehler(401, msg)
                ck = f"kb_sitzung={token}; Path=/; HttpOnly; SameSite=Strict; Max-Age={konten.tage * 86400}" + ("; Secure" if app["https"] else "")
                return self.antwort(200, {"kuerzel": k}, kopf={"Set-Cookie": ck})
            if pfad == "/api/abmelden":
                t = self.token()
                if t:
                    konten.abmelden(t)
                return self.antwort(200, {"ok": True}, kopf={"Set-Cookie": "kb_sitzung=; Path=/; Max-Age=0"})
            k = self.nutzer()
            if not k:
                return self.fehler(401, "nicht angemeldet")
            if pfad in ("/api/wartung", "/api/wartung/absagen"):
                if not self.ist_admin(k):
                    return self.fehler(403, "Nur die Administration plant Neustarts")
                if pfad == "/api/wartung/absagen":
                    app["wartung"].absagen(str(d.get("id", "")), k)
                else:
                    try:
                        zeit = int(d.get("zeit"))
                    except Exception:
                        return self.fehler(400, "Zeitpunkt fehlt")
                    msg = app["wartung"].planen(str(d.get("pc", "")), zeit, str(d.get("hinweis", "")), k)
                    if msg:
                        return self.fehler(400, msg)
                return self.antwort(200, dict(self.info(), pcs=app["wartung"].status_beider(), darf=True, abstand=ABSTAND_MIN))
            if self.ruhe_sperre():
                return
            if pfad == "/api/passwort":
                msg = konten.passwort_aendern(k, str(d.get("alt", "")), str(d.get("neu", "")))
                return self.fehler(400, msg) if msg else self.antwort(200, {"ok": True})
            if pfad == "/api/ordner":
                try:
                    rel = normpfad(d.get("pfad", ""))
                except ValueError as e:
                    return self.fehler(400, str(e))
                if rel not in ERLAUBTE_ORDNER:
                    return self.fehler(403, "Dieser Ordner ist nicht vorgesehen")
                if rel:
                    app["bestand"].ordner_anlegen(rel)
                return self.antwort(200, {"ok": True})
            self.fehler(404, "nicht gefunden")

        # ---- PUT: Dateien schreiben (nur die eigenen)
        def do_PUT(self):
            pfad = urllib.parse.urlparse(self.path).path
            if pfad != "/api/datei":
                return self.fehler(404, "nicht gefunden")
            if not self.gleicher_ursprung():
                return self.fehler(403, "fremde Seite")
            k = self.nutzer()
            if not k:
                return self.fehler(401, "nicht angemeldet")
            if self.ruhe_sperre():
                return
            try:
                rel = normpfad(self.query().get("pfad", [""])[0])
                daten = self.body()
                obj = json.loads(daten)
            except ValueError as e:
                return self.fehler(400, "ungültig: " + str(e))
            ordner, _, name = rel.rpartition("/")
            eigen = datei_von(k)
            b = app["bestand"]
            with b.lock:
                if ordner == "klassenbuch" and name == eigen:
                    if obj.get("owner") != k:
                        return self.fehler(403, "Die Datei gehört nicht zu Ihrem Kürzel")
                elif ordner == "klassenbuch/schluessel" and name == eigen:
                    if obj.get("owner") != k:
                        return self.fehler(403, "Der Schlüssel gehört nicht zu Ihrem Kürzel")
                elif ordner == "klassenbuch/sicherung" and name.startswith(eigen[:-5] + "-") and re.match(r".*-\d{4}-\d{2}-\d{2}\.json$", name):
                    if b.lesen(rel) is not None:
                        return self.fehler(409, "Die Tagessicherung gibt es schon")
                elif ordner == "klassenbuch" and name == "rollen.json":
                    alt = b.lesen(rel)
                    if alt is not None and k not in admins_der_rollenliste(alt[0]):
                        return self.fehler(403, "Nur die Administration darf die Rollenliste ändern")
                else:
                    log("Schreiben abgelehnt:", k, rel)
                    return self.fehler(403, "Sie dürfen nur Ihre eigene Datei schreiben")
                b.schreiben(rel, daten)
            self.antwort(200, {"ok": True, "mtime": jetzt_ms(), "iserv": rel not in b.ausstehend})

        def do_DELETE(self):
            self.fehler(405, "Löschen ist nicht vorgesehen")

    return H


# ---------------------------------------------------------------- Hilfsbefehle
def eigene_adressen():
    namen = {socket.gethostname(), "localhost"}
    ips = {"127.0.0.1"}
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None):
            ips.add(info[4][0])
    except Exception:
        pass
    return sorted(namen), sorted(i for i in ips if ":" not in i)


def zertifikat_erzeugen(crt, key, extra):
    try:
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.x509.oid import NameOID
    except ImportError:
        sys.exit("Dafür wird das Paket cryptography gebraucht:  python -m pip install cryptography")
    import ipaddress
    namen, ips = eigene_adressen()
    for x in extra:
        try:
            ipaddress.ip_address(x)
            ips.append(x)
        except ValueError:
            namen.append(x)
    k = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, socket.gethostname()), x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Klassenbuch-Vermittler")])
    san = [x509.DNSName(n) for n in sorted(set(namen))] + [x509.IPAddress(ipaddress.ip_address(i)) for i in sorted(set(ips))]
    jetzt = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(k.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(jetzt - datetime.timedelta(days=1))
            .not_valid_after(jetzt + datetime.timedelta(days=3650))
            .add_extension(x509.SubjectAlternativeName(san), critical=False)
            .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
            .sign(k, hashes.SHA256()))
    Path(key).write_bytes(k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    Path(crt).write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    print(f"Zertifikat erzeugt: {crt}\nGültig für: {', '.join(sorted(set(namen)) + sorted(set(ips)))}")
    print("Damit die Browser keine Warnung zeigen: dieses Zertifikat auf den Schulgeräten als vertrauenswürdige Stammzertifizierungsstelle verteilen.")


STARTSEITE = """<!DOCTYPE html>
<html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Klassenbuch öffnen</title>
<style>body{font-family:system-ui,sans-serif;background:#f4f6f8;display:grid;place-items:center;min-height:100vh;margin:0}
.box{background:#fff;border:1px solid #dde3ea;border-radius:16px;padding:28px 32px;max-width:460px;text-align:center}
a{display:block;margin:8px 0;padding:10px;border:1px solid #c9d1da;border-radius:10px;color:#1e40af;text-decoration:none}
.hint{color:#64748b;font-size:13px}</style></head>
<body><div class="box"><h1>📘 Klassenbuch</h1><p id="st">Suche einen erreichbaren Klassenbuch-PC …</p>
<div id="links" hidden>__RUHE__<p class="hint">Von Hand versuchen:</p>__LINKS__</div></div>
<script>
const SERVER = __SERVER__;
const probe = (u, ms) => Promise.race([fetch(u + "api/lebt", { cache: "no-store" }).then(r => r.ok), new Promise(r => setTimeout(() => r(false), ms))]).catch(() => false);
(async () => {
  for (const u of SERVER) if (await probe(u, 2500)) { document.getElementById("st").textContent = "Öffne " + u; location.href = u; return; }
  document.getElementById("st").textContent = "Gerade ist kein Klassenbuch-PC erreichbar.";
  document.getElementById("links").hidden = false;
})();
</script></body></html>
"""


def startseite(c):
    n = c["netz"] if c.has_section("netz") else {}
    adressen = [a.strip().rstrip("/") + "/" for a in (n.get("haupt", ""), n.get("reserve", "")) if a.strip()]
    if not adressen:
        sys.exit("Bitte im Abschnitt [netz] die Adressen haupt = … und reserve = … eintragen.")
    ruhe = Ruhezeit(c["server"].get("ruhezeit", "") if c.has_section("server") else "").info()
    links = "".join(f'<a href="{a}">{"Haupt-PC" if i == 0 else "Reserve-PC"}: {a}</a>' for i, a in enumerate(adressen))
    html = (STARTSEITE.replace("__SERVER__", json.dumps(adressen)).replace("__LINKS__", links)
            .replace("__RUHE__", f'<p>Ruhezeit täglich von {ruhe["von"]} bis {ruhe["bis"]} Uhr: In dieser Zeit sind die Klassenbuch-PCs aus.</p>' if ruhe else ""))
    ziel = BASIS / "Klassenbuch-oeffnen.html"
    ziel.write_text(html, encoding="utf-8")
    print(f"{ziel.name} erzeugt. Diese Datei in einen Ordner legen, den alle Lehrkräfte sehen, oder die Adresse als Lesezeichen verteilen.")


# ---------------------------------------------------------------- Start
def main():
    args = sys.argv[1:]
    c = einstellungen()
    s = c["server"] if c.has_section("server") else {}
    n = c["netz"] if c.has_section("netz") else {}
    crt = BASIS / s.get("zertifikat", "vermittler.crt")
    key = BASIS / s.get("zertifikat_schluessel", "vermittler.key")
    rolle = s.get("rolle", "haupt").strip().lower()
    rolle = rolle if rolle in ("haupt", "reserve") else "haupt"
    andere_rolle = "reserve" if rolle == "haupt" else "haupt"
    if "--zertifikat" in args:
        extra = [urllib.parse.urlparse(n.get(x, "")).hostname for x in ("haupt", "reserve") if n.get(x, "").strip()]
        return zertifikat_erzeugen(crt, key, [e for e in extra if e])
    if "--startseite" in args:
        return startseite(c)
    if "--wecken" in args:
        mac = n.get(f"{andere_rolle}_mac", "")
        print("Weckruf gesendet." if wecken(mac, n.get("broadcast", "255.255.255.255")) else f"Bitte {andere_rolle}_mac im Abschnitt [netz] eintragen.")
        return
    entfernt = speicher_aus(c, "daten")
    if entfernt is None:
        sys.exit("Im Abschnitt [daten] fehlt die Adresse (url) oder der Pfad.")
    plan = speicher_aus(c, "planung")
    if "--pruefen" in args:
        fehler = 0
        for titel, sp in (("Datenordner", entfernt), ("Planungsordner", plan)):
            if sp is None:
                print(f"{titel}: nicht eingerichtet")
                continue
            try:
                l = sp.liste("")
                print(f"{titel} {sp.name}: erreichbar, {0 if l is None else len(l)} Einträge")
                if sp is entfernt:
                    sp.ordner_anlegen("klassenbuch")
                    sp.ordner_anlegen(INTERN)
                    sp.schreiben(INTERN + "/verbindungstest.json", json.dumps({"zeit": jetzt_ms(), "rechner": socket.gethostname()}).encode())
                    print("  Schreiben: OK")
            except Exception as e:
                fehler += 1
                print(f"{titel} {sp.name}: FEHLER {e}")
        if fehler:
            sys.exit(1)
        return
    sich = c["sicherung"] if c.has_section("sicherung") else {}
    spiegel = BASIS / sich.get("spiegel", "spiegel")
    bestand = Bestand(entfernt, spiegel, plan)
    konten = Konten(bestand, int(s.get("angemeldet_bleiben_tage", "30")))
    windows = platform.system() == "Windows"
    neustart = s.get("neustart_befehl", 'shutdown /r /t 120 /c "Klassenbuch: geplanter Neustart"' if windows else "sudo -n /usr/bin/systemctl reboot")
    aus = s.get("herunterfahren_befehl", 'shutdown /s /t 120 /c "Klassenbuch: Ruhezeit"' if windows else "sudo -n /usr/bin/systemctl poweroff")
    wartung = Wartung(bestand, rolle, n.get(rolle, "").strip(), neustart, ja(s.get("neustart_erlaubt", "nein")))
    ruhe = Ruhezeit(s.get("ruhezeit", ""))
    ruhe_aus = ja(s.get("ruhezeit_herunterfahren", "nein"))

    if "--zuruecksetzen" in args or "--liste" in args:
        try:
            bestand.abgleichen()
        except Exception as e:
            print("Hinweis: IServ nicht erreichbar, nutze die lokale Kopie:", e)
        if "--liste" in args:
            for k, z in sorted(konten.zugaenge().items()):
                print(f"{k:8} seit {z.get('seit', '?')}")
            return
        k = args[args.index("--zuruecksetzen") + 1].upper()
        if not konten.zuruecksetzen(k):
            sys.exit(f"{k} hat noch keinen Zugang.")
        return print(f"Zugang von {k} gelöscht. {k} meldet sich mit dem Einladungscode neu an.")

    https = ja(s.get("https", "ja"))
    app = {"konten": konten, "bestand": bestand, "wartung": wartung, "https": https, "laut": "--laut" in args, "ruhe": ruhe,
           "einladung": s.get("einladungscode", "").strip(), "name": s.get("name", "Klassenbuch"), "andere": n.get(andere_rolle, "").strip(),
           "admins": {a.strip().upper() for a in s.get("admins", "").split(",") if a.strip()},
           "app_datei": (lambda a: a if a.is_absolute() else HIER / a)(Path(s.get("app", "unterricht.html")))}
    if not app["einladung"]:
        log("Hinweis: kein Einladungscode gesetzt, neue Personen können sich nicht registrieren.")
    # Beim Hochfahren ist das Netz oft noch nicht bereit: bis zu 30 Sekunden lang alle 5 Sekunden versuchen.
    # Der Server startet trotzdem sofort mit der lokalen Kopie, der Abgleich läuft dann im Hintergrund weiter.
    start_ok = False
    for versuch in range(6):
        try:
            log(f"Erster Abgleich mit IServ: {bestand.abgleichen()} Dateien geholt")
            start_ok = True
            break
        except Exception as e:
            if versuch == 0:
                log("IServ noch nicht erreichbar (Netz startet evtl. noch), neuer Versuch alle 5 Sekunden:", e)
            time.sleep(5)
    if not start_ok:
        log("IServ beim Start nicht erreichbar, arbeite mit der lokalen Kopie weiter.")
    # den anderen PC wecken (falls er morgens noch aus ist)
    if n.get(f"{andere_rolle}_mac", "").strip() and not ruhe.aktiv():
        try:
            wecken(n.get(f"{andere_rolle}_mac"), n.get("broadcast", "255.255.255.255"))
            log("Weckruf an den", "Reserve-PC" if andere_rolle == "reserve" else "Haupt-PC", "gesendet")
        except Exception as e:
            log("Weckruf nicht möglich:", e)

    port = int(s.get("port", "8443"))
    srv = Server((s.get("adresse", "0.0.0.0"), port), handler_fuer(app))
    if https:
        if not crt.exists():
            sys.exit(f"HTTPS ist eingeschaltet, aber {crt.name} fehlt. Erst  python klassenbuch_vermittler.py --zertifikat  ausführen.")
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        ctx.load_cert_chain(crt, key)
        srv.socket = ctx.wrap_socket(srv.socket, server_side=True)

    takt = max(15, int(s.get("abgleich_sekunden", "120")))
    zip_ordner = BASIS / sich.get("zip_ordner", "sicherungen")
    zip_tage = int(sich.get("tage", "90"))

    def abschluss(grund):
        """Letzter Abgleich und Status, bevor der PC aus- oder neu startet."""
        try:
            bestand.abgleichen()
        except Exception as e:
            log("Letzter Abgleich fehlgeschlagen (Änderungen bleiben gemerkt):", e)
        try:
            zip_heute(spiegel, zip_ordner, zip_tage)
            wartung.status_schreiben({"aus": grund})
        except Exception:
            pass

    def hintergrund():
        zuletzt, ruhe_erledigt = 0, ruhe.aktiv()
        while True:
            try:
                if time.time() - zuletzt >= takt:
                    m = bestand.abgleichen()
                    if m:
                        log(f"Abgleich: {m} geänderte Dateien aus dem IServ-Ordner")
                    wartung.status_schreiben()
                    z = zip_heute(spiegel, zip_ordner, zip_tage)
                    if z:
                        log("Sicherung erstellt:", z.name)
                    zuletzt = time.time()
            except Exception as e:
                log("Abgleich fehlgeschlagen:", e)
                zuletzt = time.time() - takt + 30  # nach 30 Sekunden erneut versuchen
            try:
                p = wartung.faellig()
                if p:
                    log("Geplanter Neustart:", p.get("hinweis", ""), "von", p.get("von", ""))
                    abschluss("neustart")
                    befehl_ausfuehren(neustart if wartung.erlaubt else "", "Neustart")
                if ruhe.aktiv() and not ruhe_erledigt:
                    ruhe_erledigt = True
                    log("Ruhezeit beginnt.")
                    abschluss("ruhezeit")
                    if ruhe_aus:
                        befehl_ausfuehren(aus, "Herunterfahren")
                elif not ruhe.aktiv():
                    ruhe_erledigt = False
            except Exception as e:
                log("Wartung:", e)
            time.sleep(10)
    threading.Thread(target=hintergrund, daemon=True).start()

    namen, ips = eigene_adressen()
    log(f"Klassenbuch-Vermittler {VERSION} ({'Haupt-PC' if rolle == 'haupt' else 'Reserve-PC'}) auf Port {port}. Adresse: {n.get(rolle, '').strip() or ('https' if https else 'http') + '://' + namen[0] + ':' + str(port) + '/'}")
    log(f"Datenordner: {entfernt.name}" + (f" · Planungsordner: {plan.name}" if plan else "") + (f" · Ruhezeit {s.get('ruhezeit')}" if ruhe.info() else ""))
    # Beim Herunterfahren (systemd, Windows-Dienst, Strg+C) noch einmal abgleichen und sauber enden.
    # Wird der PC hart ausgeschaltet, bleibt trotzdem nichts kaputt: jede Datei wird erst vollständig
    # geschrieben und dann ersetzt, und noch nicht an IServ übertragene Änderungen stehen in ausstehend.json.
    import signal

    def beenden(sig, _frame):
        log("Signal zum Beenden erhalten, letzter Abgleich …")
        abschluss("beendet")
        log("beendet")
        os._exit(0)

    for name in ("SIGTERM", "SIGBREAK", "SIGHUP"):
        if hasattr(signal, name):
            try:
                signal.signal(getattr(signal, name), beenden)
            except Exception:
                pass
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        abschluss("beendet")
        log("beendet")


if __name__ == "__main__":
    main()
