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
import ipaddress, struct, threading, time, urllib.error, urllib.parse, urllib.request, zipfile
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
ABSTAND_MIN = 45
NETZE_STANDARD = "127.0.0.0/8, 10.0.0.0/8, 172.16.0.0/12, 192.168.0.0/16, ::1/128, fc00::/7, fe80::/10"  # Mindestabstand zwischen Neustarts von Haupt- und Reserve-PC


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

    def loeschen(self, rel):
        try:
            self._p(rel).unlink()
        except FileNotFoundError:
            pass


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

    def loeschen(self, rel):
        st, _, _ = self._req("DELETE", rel)
        if st not in (200, 204, 404):
            raise IOError(f"WebDAV DELETE {rel}: {st}")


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

    def loeschen(self, rel):
        """Nur für den Löschlauf des Vermittlers (Fristen), nie auf Wunsch einer Lehrkraft."""
        with self.lock:
            self.entfernt.loeschen(rel)
            try:
                self._lokal(rel).unlink()
            except FileNotFoundError:
                pass
            self.stand.pop(rel, None)
            self.ausstehend.pop(rel, None)
            self._merken()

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
                # Dateien, die es bei IServ nicht mehr gibt (Löschlauf des anderen PCs), auch hier entfernen
                da = {f"{ordner}/{e['name']}".strip("/") for e in eintraege}
                lok = self._lokal(ordner)
                if lok.is_dir():
                    for f in lok.iterdir():
                        rel_f = f"{ordner}/{f.name}".strip("/")
                        if f.is_file() and f.name.endswith(".json") and rel_f not in da and rel_f not in self.ausstehend and rel_f in self.stand:
                            f.unlink()
                            self.stand.pop(rel_f, None)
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


# ---------------------------------------------------------------- Prüfung von Unterschriften (ECDSA P-256, wie WebCrypto)
# Nur Prüfen mit öffentlichen Schlüsseln, daher reicht eine einfache, gut lesbare Umsetzung ohne Zusatzpakete.
_EC_P = 0xffffffff00000001000000000000000000000000ffffffffffffffffffffffff
_EC_A = _EC_P - 3
_EC_B = 0x5ac635d8aa3a93e7b3ebbd55769886bc651d06b0cc53b0f63bce3c3e27d2604b
_EC_N = 0xffffffff00000000ffffffffffffffffbce6faada7179e84f3b9cac2fc632551
_EC_G = (0x6b17d1f2e12c4247f8bce6e563a440f277037d812deb33a0f4a13945d898c296,
         0x4fe342e2fe1a7f9b8ee7eb4a7c0f9e162bce33576b315ececbb6406837bf51f5)


def _ec_add(p1, p2):
    if p1 is None:
        return p2
    if p2 is None:
        return p1
    if p1[0] == p2[0] and (p1[1] + p2[1]) % _EC_P == 0:
        return None
    if p1 == p2:
        m = (3 * p1[0] * p1[0] + _EC_A) * pow(2 * p1[1], -1, _EC_P) % _EC_P
    else:
        m = (p2[1] - p1[1]) * pow(p2[0] - p1[0], -1, _EC_P) % _EC_P
    x = (m * m - p1[0] - p2[0]) % _EC_P
    return x, (m * (p1[0] - x) - p1[1]) % _EC_P


def _ec_mul(k, p):
    r = None
    while k:
        if k & 1:
            r = _ec_add(r, p)
        p = _ec_add(p, p)
        k >>= 1
    return r


def _b64u(s):
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def ecdsa_pruefen(jwk, nachricht, sig_b64):
    """True, wenn sig_b64 (r||s, 64 Byte, Base64) eine gültige ECDSA-P-256/SHA-256-Unterschrift über nachricht ist."""
    try:
        q = (int.from_bytes(_b64u(jwk["x"]), "big"), int.from_bytes(_b64u(jwk["y"]), "big"))
        if (q[1] * q[1] - (q[0] ** 3 + _EC_A * q[0] + _EC_B)) % _EC_P:
            return False
        sig = base64.b64decode(sig_b64)
        if len(sig) != 64:
            return False
        r, s = int.from_bytes(sig[:32], "big"), int.from_bytes(sig[32:], "big")
        if not (0 < r < _EC_N and 0 < s < _EC_N):
            return False
        e = int.from_bytes(hashlib.sha256(nachricht if isinstance(nachricht, bytes) else nachricht.encode()).digest(), "big")
        w = pow(s, -1, _EC_N)
        x = _ec_add(_ec_mul(e * w % _EC_N, _EC_G), _ec_mul(r * w % _EC_N, q))
        return x is not None and x[0] % _EC_N == r
    except Exception:
        return False


def text_unterschrift(text):
    """Die App schreibt JSON.stringify({..., sig}) mit sig als letztem Feld. Gibt (unterschriebener Text, sig) zurück."""
    m = re.match(r'^(\{.*),"sig":"([A-Za-z0-9+/=]+)"\}$', text, re.S)
    return (m.group(1) + "}", m.group(2)) if m else (None, None)


# ---------------------------------------------------------------- Rollenliste (von einem Admin unterschrieben)
class Rollen:
    """Prüft rollen.json wie die App: unterschrieben von einem Admin, den dieser PC schon kennt
    (beim allerersten Mal von einem Admin der Liste selbst). Liefert die geprüfte Liste oder None."""
    REL = "klassenbuch/rollen.json"

    def __init__(self, bestand):
        self.b = bestand
        self.datei = BASIS / "rollen-vertrauen.json"
        self.vertrauen = json_laden(self.datei, None)
        self.cache = (None, None)
        self.lock = threading.Lock()

    def pruefen(self, daten, merken=True):
        try:
            f = json.loads(daten)
            p = json.loads(f["payload"])
        except Exception:
            return None, "Rollenliste beschädigt"
        v = self.vertrauen
        signer = (v or {}).get("admins", {}).get(p.get("by")) if v else (p.get("people", {}).get(p.get("by"), {}).get("signPub") if "admin" in (p.get("people", {}).get(p.get("by"), {}).get("roles") or []) else None)
        if not signer:
            return None, f"Rollenliste ist von {p.get('by') or '?'} unterschrieben, der hier nicht als Admin bekannt ist"
        if not ecdsa_pruefen(signer, f["payload"], f.get("sig", "")):
            return None, "Unterschrift der Rollenliste ist ungültig"
        if v and (p.get("savedAt") or 0) < (v.get("savedAt") or 0):
            return None, "Rollenliste ist älter als die bekannte"
        if merken:
            self.vertrauen = {"admins": {k: x.get("signPub") for k, x in p.get("people", {}).items() if "admin" in (x.get("roles") or [])},
                              "savedAt": p.get("savedAt") or 0, "seit": (v or {}).get("seit") or jetzt_ms()}
            json_speichern(self.datei, self.vertrauen)
        return p, None

    def aktuell(self):
        r = self.b.lesen(self.REL)
        if r is None:
            return None
        h = hashlib.sha256(r[0]).hexdigest()
        with self.lock:
            if self.cache[0] == h:
                return self.cache[1]
            p, msg = self.pruefen(r[0])
            if msg:
                log("Rollenliste nicht übernommen:", msg)
                # die zuletzt geprüfte Liste gilt weiter
                p = self.cache[1]
            self.cache = (h, p)
            return p

    def person(self, k):
        p = self.aktuell()
        return (p or {}).get("people", {}).get(k)

    def hat(self, k, rolle):
        return rolle in ((self.person(k) or {}).get("roles") or [])

    def regeln(self):
        """Lösch- und Ablageregeln. Ohne Angabe gelten die Berliner Vorgaben (Schuldatenverordnung 2023)."""
        r = dict(REGELN_STANDARD)
        r.update(((self.aktuell() or {}).get("regeln") or {}))
        r["noten"] = "lokal"  # § 10 Abs. 4: Zwischennoten digital nur lokal auf dem Dienstgerät; nicht abschaltbar
        return r


REGELN_STANDARD = {
    "noten": "lokal",            # Zwischennoten nur auf dem Dienstgerät (§ 10 Abs. 4 SchulDatenV Berlin)
    "klassenbuchJahre": 2,       # Klassenbuch: 2 Jahre nach Ablauf des Schuljahres (§ 16 Abs. 3)
    "begruendungenJahre": 1,     # Begründungen für Fehlzeiten: bis Ende des folgenden Schuljahres (§ 16 Abs. 8)
    "notenJahre": 1,             # Zwischennoten: bis Ende des folgenden Schuljahres (§ 16 Abs. 1, Erforderlichkeit)
    "sicherungTage": 30,         # Tagessicherungen und ZIP-Sicherungen
    "protokollTage": 30,         # Protokolle der Vermittler-PCs
}


def schuljahr_start(d=None):
    d = d or datetime.date.today()
    return d.year if d.month >= 8 else d.year - 1


def frist_datum(jahre, heute=None):
    """Einträge vor diesem Datum sind abgelaufen: Frist beginnt mit Ablauf des Schuljahres (31.7.)."""
    return f"{schuljahr_start(heute) - jahre:04d}-08-01"


# ---------------------------------------------------------------- Zugriff nur auf eigene Schüler:innen (§ 8 Abs. 7)
class Zugriff:
    """Bestimmt, welche Einträge eine Person sehen darf: Kurse, die sie unterrichtet, Klassen, die sie leitet,
    Stunden, die sie vertritt. Schulleitung sieht alles. Verwaltung sieht Krankmeldungen."""

    def __init__(self, bestand, rollen):
        self.b, self.rollen = bestand, rollen
        self.cache = {"zeit": 0, "plan": None, "vert": {}}
        self.pruef_cache = {}
        self.lock = threading.Lock()

    def _dateien_wurzel(self):
        namen = {}
        for e in (self.b.liste("") or []):
            if e["kind"] == "file" and PLAN_DATEI.match(e["name"]):
                namen[e["name"]] = ("spiegel", e["mtime"])
        for e in self.b.plan_liste():
            if e["name"] not in namen or namen[e["name"]][1] < e["mtime"]:
                namen[e["name"]] = ("plan", e["mtime"])
        return namen

    def _lesen(self, name, quelle):
        r = self.b.plan_lesen(name) if quelle == "plan" else self.b.lesen(name)
        return json.loads(r[0]) if r else None

    def kontext(self):
        with self.lock:
            if time.time() - self.cache["zeit"] < 60:
                return self.cache
            plan, vert = None, {}
            try:
                namen = self._dateien_wurzel()
                plaene = sorted(((m, n, q) for n, (q, m) in namen.items() if n.lower().startswith("stundenplan-daten")), reverse=True)
                if plaene:
                    plan = self._lesen(plaene[0][1], plaene[0][2])
                neueste = {}
                for n, (q, m) in namen.items():
                    mt = re.match(r"^vertretung-(\d{4}-\d{2}-\d{2})", n, re.I)
                    if not mt:
                        continue
                    d = self._lesen(n, q)
                    if not d or d.get("app") != "vertretung":
                        continue
                    if mt.group(1) not in neueste or (d.get("createdAt") or 0) > (neueste[mt.group(1)].get("createdAt") or 0):
                        neueste[mt.group(1)] = d
                for datum, d in neueste.items():
                    for e in d.get("entries") or []:
                        if e.get("sub"):
                            vert.setdefault(e["sub"], set()).add(f"{datum}|{e.get('courseId')}|{e.get('from')}")
            except Exception as e:
                log("Plan für die Zugriffsprüfung nicht lesbar:", e)
            self.cache = {"zeit": time.time(), "plan": plan, "vert": vert}
            return self.cache

    def rechte(self, k):
        kx = self.kontext()
        plan = kx["plan"] or {}
        person = self.rollen.person(k) or {}
        rollen = set(person.get("roles") or [])
        tids = {t["id"] for t in plan.get("teachers", []) if t.get("short") == k}
        kl = set(person.get("classes") or []) if "kl" in rollen else set()
        kurse = set()
        for c in plan.get("courses", []):
            lehr = {c.get("teacherId")} | set(c.get("teacherIds") or [])
            if lehr & tids or set(c.get("classIds") or []) & kl:
                kurse.add(c["id"])
        klassen = set(kl)
        for c in plan.get("courses", []):
            if c["id"] in kurse:
                klassen |= set(c.get("classIds") or [])
        schueler = {s["id"]: s.get("classId") for s in plan.get("students", [])}
        return {"alles": "sl" in rollen, "krank": "sl" in rollen or "verw" in rollen, "admin": "admin" in rollen,
                "kurse": kurse, "klassen": klassen, "vert": kx["vert"].get(k, set()), "schueler": schueler}

    def geprueft(self, owner, text):
        """Unterschrift der Originaldatei prüfen (Ergebnis wird je Inhalt gemerkt)."""
        h = hashlib.sha256(text.encode()).hexdigest()
        if h in self.pruef_cache:
            return self.pruef_cache[h]
        if self.rollen.aktuell() is None:
            ok = None
        else:
            p = self.rollen.person(owner)
            msg, sig = text_unterschrift(text)
            ok = bool(p and p.get("signPub") and msg and ecdsa_pruefen(p["signPub"], msg, sig))
            if not ok and '"bereinigt":{"am"' in text.replace(" ", ""):
                ok = "bereinigt"  # vom Löschlauf gekürzt: Unterschrift entfällt, Inhalt stammt aus der geprüften Datei
        if len(self.pruef_cache) > 2000:
            self.pruef_cache.clear()
        self.pruef_cache[h] = ok
        return ok

    def filtern(self, leser, daten):
        """Datei einer anderen Person für leser zuschneiden. Abgelaufene Einträge fallen immer weg."""
        text = daten.decode("utf-8")
        obj = json.loads(text)
        owner = obj.get("owner")
        r = self.rechte(leser)
        regeln = self.rollen.regeln()
        grenze_kb = frist_datum(regeln["klassenbuchJahre"])
        kurse, vert, klassen, schueler = r["kurse"], r["vert"], r["klassen"], r["schueler"]

        def kurs_ok(cid, key=None):
            return r["alles"] or cid in kurse or (key is not None and key in vert)

        out = {k: obj.get(k) for k in ("app", "version", "owner", "ownerName", "savedAt") if k in obj}
        docs = {}
        for key, d in (obj.get("docs") or {}).items():
            if (d.get("date") or key[:10]) < grenze_kb:
                continue
            if d.get("by") == leser or kurs_ok(d.get("courseId") or key.split("|")[1] if "|" in key else "", key):
                docs[key] = d
        out["docs"] = docs
        out["members"] = {cid: v for cid, v in (obj.get("members") or {}).items() if kurs_ok(cid)}
        out["res"] = {k: v for k, v in (obj.get("res") or {}).items() if r["alles"] or any(c in kurse for c in (v.get("courses") or []))}
        over = {}
        for k, v in (obj.get("over") or {}).items():
            dk = v.get("docKey") or ""
            teile = dk.split("|")
            if dk[:10] >= grenze_kb and len(teile) > 1 and kurs_ok(teile[1], dk):
                over[k] = v
        out["over"] = over
        out["sick"] = {k: v for k, v in (obj.get("sick") or {}).items()
                       if (v.get("to") or v.get("from") or "") >= grenze_kb and (r["krank"] or schueler.get(v.get("sid")) in klassen)}
        out["grades"] = {}   # Zwischennoten verlassen das Dienstgerät nicht (§ 10 Abs. 4)
        out["grants"] = {}
        out["log"] = {k: v for k, v in (obj.get("log") or {}).items() if leser in (v.get("owner"), v.get("by"))}
        out["gefiltert"] = {"fuer": leser, "geprueft": self.geprueft(owner, text), "am": jetzt_ms()}
        return json.dumps(out, ensure_ascii=False).encode()


# ---------------------------------------------------------------- Zweiter Faktor (TOTP, RFC 6238) und Verschlüsselung der Geheimnisse
B32 = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"


def totp(geheimnis_b32, schritt):
    key = base64.b32decode(geheimnis_b32 + "=" * (-len(geheimnis_b32) % 8))
    h = hmac.new(key, struct.pack(">Q", schritt), hashlib.sha1).digest()
    o = h[-1] & 0x0F
    return "%06d" % ((struct.unpack(">I", h[o:o + 4])[0] & 0x7FFFFFFF) % 1000000)


def totp_pruefen(geheimnis_b32, code, letzter=0, t=None):
    """Gibt den benutzten Zeitschritt zurück (für den Schutz gegen Wiederverwendung) oder None."""
    code = re.sub(r"\D", "", str(code or ""))
    if len(code) != 6:
        return None
    jetzt = int((t or time.time()) // 30)
    for s in (jetzt - 1, jetzt, jetzt + 1):
        if s > letzter and hmac.compare_digest(totp(geheimnis_b32, s), code):
            return s
    return None


class Tresor:
    """Verschlüsselt kleine Geheimnisse (TOTP-Schlüssel) mit dem geheimschluessel aus vermittler.ini.
    HMAC-SHA256 als Schlüsselstrom (CTR) plus HMAC zur Prüfung, nur Standardbibliothek."""

    def __init__(self, schluessel):
        roh = schluessel.strip().encode()
        if len(roh) < 32:
            raise ValueError("geheimschluessel fehlt oder ist zu kurz")
        self.k_enc = hmac.new(roh, b"verschluesseln", hashlib.sha256).digest()
        self.k_mac = hmac.new(roh, b"pruefen", hashlib.sha256).digest()

    def _strom(self, nonce, n):
        out = b""
        i = 0
        while len(out) < n:
            out += hmac.new(self.k_enc, nonce + struct.pack(">I", i), hashlib.sha256).digest()
            i += 1
        return out[:n]

    def zu(self, text):
        nonce = secrets.token_bytes(16)
        d = text.encode()
        ct = bytes(a ^ b for a, b in zip(d, self._strom(nonce, len(d))))
        tag = hmac.new(self.k_mac, nonce + ct, hashlib.sha256).digest()
        return base64.b64encode(nonce + ct + tag).decode()

    def auf(self, blob):
        raw = base64.b64decode(blob)
        nonce, ct, tag = raw[:16], raw[16:-32], raw[-32:]
        if not hmac.compare_digest(tag, hmac.new(self.k_mac, nonce + ct, hashlib.sha256).digest()):
            raise ValueError("Geheimnis beschädigt oder falscher geheimschluessel")
        return bytes(a ^ b for a, b in zip(ct, self._strom(nonce, len(ct)))).decode()


EINLADUNG_ZEICHEN = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def einladung_neu():
    roh = "".join(secrets.choice(EINLADUNG_ZEICHEN) for _ in range(16))
    return "-".join(roh[i:i + 4] for i in range(0, 16, 4))


def einladung_norm(code):
    return re.sub(r"[^A-Z0-9]", "", str(code or "").upper())


# ---------------------------------------------------------------- Sicherheitsereignisse (für die Administration sichtbar)
class Ereignisse:
    def __init__(self, tage=30):
        self.datei = BASIS / "ereignisse.json"
        self.liste = json_laden(self.datei, [])
        self.tage = tage
        self.lock = threading.Lock()

    def neu(self, art, text, k=None, ip=None):
        with self.lock:
            grenze = jetzt_ms() - self.tage * 86400000
            self.liste = [e for e in self.liste if e["zeit"] > grenze][-499:]
            self.liste.append({"zeit": jetzt_ms(), "art": art, "text": text, "kuerzel": k, "ip": ip})
            json_speichern(self.datei, self.liste)
        log("Sicherheit:", text)

    def aktuelle(self, n=100):
        grenze = jetzt_ms() - self.tage * 86400000
        return [e for e in self.liste if e["zeit"] > grenze][-n:][::-1]


class Konten:
    """Ein Zugang pro Datei (_vermittler/zugaenge/KÜRZEL.json), damit sich beide PCs nichts überschreiben.
    Anmeldung immer mit Passwort UND Code aus einer Authenticator-App (TOTP). Neue Zugänge nur mit
    persönlichem Einladungscode, der für genau ein Kürzel gilt, einmal benutzbar ist und nach 7 Tagen verfällt."""
    ORDNER = INTERN + "/zugaenge"
    EINLADUNGEN = INTERN + "/einladungen"

    def __init__(self, bestand, tresor, ereignisse, name="Klassenbuch", stunden=10, leerlauf=30):
        self.b, self.tresor, self.ereignisse, self.name = bestand, tresor, ereignisse, name
        self.lock = threading.Lock()
        self.sitzungen_datei = BASIS / "sitzungen.json"
        self.sitzungen = json_laden(self.sitzungen_datei, {})
        self.stunden, self.leerlauf = stunden, leerlauf
        self.fehl = {}       # Schlüssel (Kürzel oder IP) → (Anzahl, gesperrt bis)
        self.vorgaenge = {}  # laufende Anmeldungen zwischen Passwort und zweitem Faktor
        self.cache = {}
        self.zuletzt_gespeichert = 0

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

    def _sitzungen_speichern(self, sofort=True):
        if not sofort and time.time() - self.zuletzt_gespeichert < 300:
            return
        jetzt = time.time()
        self.sitzungen = {t: v for t, v in self.sitzungen.items() if v["bis"] > jetzt and jetzt - v.get("zuletzt", jetzt) <= self.leerlauf * 60}
        json_speichern(self.sitzungen_datei, self.sitzungen)
        self.zuletzt_gespeichert = jetzt

    # ---- Sperre bei Fehlversuchen: ab dem 5. Fehlversuch 1, 2, 4, … bis 60 Minuten
    def gesperrt(self, *schl):
        return max((self.fehl.get(s, (0, 0))[1] for s in schl), default=0) > time.time()

    def fehler(self, k, ip, grund):
        for s in (f"k:{k}", f"ip:{ip}"):
            n = self.fehl.get(s, (0, 0))[0] + 1
            bis = time.time() + min(60, 2 ** (n - 5)) * 60 if n >= 5 else 0
            self.fehl[s] = (n, bis)
            if n >= 5:
                self.ereignisse.neu("sperre", f"{s[2:]} nach {n} Fehlversuchen für {min(60, 2 ** (n - 5))} Minuten gesperrt ({grund})", k, ip)
        log("Anmeldung abgelehnt:", k, ip, grund)

    def erfolg(self, k, ip):
        self.fehl.pop(f"k:{k}", None)
        self.fehl.pop(f"ip:{ip}", None)

    # ---- Einladungen
    def einladung_erstellen(self, k, von):
        code = einladung_neu()
        self.b.schreiben(f"{self.EINLADUNGEN}/{k}.json", json.dumps({
            "hash": hashlib.sha256(einladung_norm(code).encode()).hexdigest(), "bis": jetzt_ms() + 7 * 86400000,
            "von": von, "erstellt": jetzt_ms()}).encode())
        self.ereignisse.neu("einladung", f"Einladungscode für {k} erstellt von {von}", k)
        return code

    def _einladung_ok(self, k, code):
        r = self.b.frisch(f"{self.EINLADUNGEN}/{k}.json")
        try:
            e = json.loads(r[0]) if r else None
        except Exception:
            e = None
        if not e or e.get("benutzt") or e.get("bis", 0) < jetzt_ms():
            return False
        return hmac.compare_digest(e["hash"], hashlib.sha256(einladung_norm(code).encode()).hexdigest())

    def _einladung_verbrauchen(self, k):
        rel = f"{self.EINLADUNGEN}/{k}.json"
        r = self.b.lesen(rel)
        e = json.loads(r[0]) if r else {}
        e["benutzt"] = jetzt_ms()
        self.b.schreiben(rel, json.dumps(e).encode())

    # ---- Anmeldung, Schritt 1: Passwort (bzw. Einladung beim ersten Mal)
    def anmelden(self, k, pw, code, ip):
        with self.lock:
            self.vorgaenge = {t: v for t, v in self.vorgaenge.items() if v["bis"] > time.time()}
            zk = self.zugang(k)
            if not zk:
                if not code:
                    return {"fehler": "Erstanmeldung: bitte den persönlichen Einladungscode eingeben.", "status": 401}
                if not self._einladung_ok(k, code):
                    return {"fehler": "Einladungscode ungültig, abgelaufen oder für ein anderes Kürzel.", "status": 401, "zaehlt": True}
                if len(pw) < 10:
                    return {"fehler": "Das Passwort muss mindestens 10 Zeichen haben.", "status": 400}
                salt, h = pw_hash(pw)
                art, neu = "neu", {"salt": salt, "hash": h}
            elif not pw_ok(zk, pw):
                return {"fehler": "Kürzel, Passwort oder Code falsch.", "status": 401, "zaehlt": True}
            elif zk.get("totp"):
                t = secrets.token_urlsafe(24)
                self.vorgaenge[t] = {"k": k, "art": "code", "bis": time.time() + 300, "ip": ip}
                return {"schritt": "code", "vorgang": t}
            else:
                art, neu = "einrichten", None   # alter Zugang ohne zweiten Faktor: jetzt einrichten
            geheimnis = "".join(secrets.choice(B32) for _ in range(32))
            t = secrets.token_urlsafe(24)
            self.vorgaenge[t] = {"k": k, "art": art, "neu": neu, "geheimnis": geheimnis, "bis": time.time() + 600, "ip": ip}
            uri = f"otpauth://totp/{urllib.parse.quote(self.name)}:{urllib.parse.quote(k)}?secret={geheimnis}&issuer={urllib.parse.quote(self.name)}&algorithm=SHA1&digits=6&period=30"
            return {"schritt": "einrichten", "vorgang": t, "geheimnis": geheimnis, "uri": uri}

    # ---- Anmeldung, Schritt 2: Code aus der Authenticator-App
    def zweiter_faktor(self, t, code, ip):
        with self.lock:
            v = self.vorgaenge.get(t)
            if not v or v["bis"] < time.time() or v["ip"] != ip:
                return {"fehler": "Die Anmeldung ist abgelaufen. Bitte noch einmal mit dem Passwort beginnen.", "status": 401}
            k = v["k"]
            if v["art"] == "code":
                zk = self.zugang(k)
                if not zk or not zk.get("totp"):
                    return {"fehler": "Zugang nicht gefunden", "status": 401}
                s = totp_pruefen(self.tresor.auf(zk["totp"]), code, zk.get("letzter_schritt", 0))
                if s is None:
                    v["versuche"] = v.get("versuche", 0) + 1
                    if v["versuche"] >= 3:
                        self.vorgaenge.pop(t, None)
                    return {"fehler": "Code falsch oder schon benutzt. Bitte den aktuellen Code aus der App eingeben.", "status": 401, "zaehlt": True, "k": k}
                zk["letzter_schritt"] = s
                self._speichern(k, zk)
            else:
                s = totp_pruefen(v["geheimnis"], code)
                if s is None:
                    return {"fehler": "Der Code passt nicht. Bitte prüfen, ob die Uhr des Handys stimmt, und den aktuellen Code eingeben.", "status": 401, "zaehlt": True, "k": k}
                if v["art"] == "neu":
                    if not self._einladung_ok_ohne_code(k):
                        return {"fehler": "Einladung inzwischen ungültig", "status": 401}
                    zk = dict(v["neu"], seit=datetime.datetime.now().isoformat(timespec="seconds"))
                    self._einladung_verbrauchen(k)
                    self.ereignisse.neu("zugang", f"Neuer Zugang für {k} mit zweitem Faktor eingerichtet", k, ip)
                else:
                    zk = self.zugang(k) or {}
                    self.ereignisse.neu("zugang", f"Zweiter Faktor für {k} eingerichtet", k, ip)
                zk["totp"] = self.tresor.zu(v["geheimnis"])
                zk["letzter_schritt"] = s
                self._speichern(k, zk)
                log("Zugang bereit:", k)
            self.vorgaenge.pop(t, None)
            token = secrets.token_urlsafe(32)
            self.sitzungen[hashlib.sha256(token.encode()).hexdigest()] = {"k": k, "bis": time.time() + self.stunden * 3600, "zuletzt": time.time()}
            self._sitzungen_speichern()
            return {"token": token, "k": k}

    def _einladung_ok_ohne_code(self, k):
        r = self.b.lesen(f"{self.EINLADUNGEN}/{k}.json")
        try:
            e = json.loads(r[0]) if r else None
        except Exception:
            return False
        return bool(e) and not e.get("benutzt") and e.get("bis", 0) >= jetzt_ms()

    def wer(self, token, aktiv=True):
        if not token:
            return None
        s = self.sitzungen.get(hashlib.sha256(token.encode()).hexdigest())
        jetzt = time.time()
        if not s or s["bis"] < jetzt or jetzt - s.get("zuletzt", jetzt) > self.leerlauf * 60:
            return None
        zeit, z = self.cache.get(s["k"], (0, None))
        if jetzt - zeit > 60:
            z = self.zugang(s["k"], frisch=False)
        if not z:
            return None
        if aktiv:
            s["zuletzt"] = jetzt
            self._sitzungen_speichern(sofort=False)
        return s["k"]

    def abmelden(self, token):
        with self.lock:
            self.sitzungen.pop(hashlib.sha256(token.encode()).hexdigest(), None)
            self._sitzungen_speichern()

    def passwort_aendern(self, k, alt, neu, code):
        with self.lock:
            z = self.zugang(k)
            if not z or not pw_ok(z, alt):
                return "Bisheriges Passwort falsch."
            s = totp_pruefen(self.tresor.auf(z["totp"]), code, z.get("letzter_schritt", 0)) if z.get("totp") else None
            if s is None:
                return "Code aus der Authenticator-App fehlt oder ist falsch."
            if len(neu) < 10:
                return "Das neue Passwort muss mindestens 10 Zeichen haben."
            z["salt"], z["hash"] = pw_hash(neu)
            z["letzter_schritt"] = s
            self._speichern(k, z)
            self.ereignisse.neu("passwort", f"Passwort von {k} geändert", k)
            return None

    def zuruecksetzen(self, k, von="Kommandozeile"):
        with self.lock:
            if not self.zugang(k):
                return False
            # Löschen ist über WebDAV nicht vorgesehen: der Zugang wird als gelöscht markiert.
            self._speichern(k, {"geloescht": datetime.datetime.now().isoformat(timespec="seconds"), "von": von})
            self.sitzungen = {t: v for t, v in self.sitzungen.items() if v["k"] != k}
            self._sitzungen_speichern()
            self.ereignisse.neu("zugang", f"Zugang von {k} zurückgesetzt durch {von}", k)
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


# ---------------------------------------------------------------- Löschlauf nach Fristen (§ 16 SchulDatenV Berlin)
def eintrag_abgelaufen(feld, v, key, regeln):
    kb = frist_datum(regeln["klassenbuchJahre"])
    if feld == "docs":
        return (v.get("date") or key[:10]) < kb
    if feld == "over":
        return (v.get("docKey") or "")[:10] < kb
    if feld == "sick":  # Krankmeldungen sind Begründungen für Fehlzeiten
        return (v.get("to") or v.get("from") or "") < frist_datum(regeln["begruendungenJahre"])
    if feld == "res":
        return (v.get("date") or "9999") < kb
    return False


def loeschlauf(bestand, rollen, ereignisse, zip_ordner):
    r = rollen.regeln()
    n = 0
    jetzt = time.time()
    for z in zip_ordner.glob("klassenbuch-*.zip"):
        if z.stat().st_mtime < jetzt - r["sicherungTage"] * 86400:
            z.unlink()
            n += 1
    for f in (BASIS / "protokoll").glob("vermittler-*.log"):
        if f.stat().st_mtime < jetzt - r["protokollTage"] * 86400:
            f.unlink()
            n += 1
    grenze = (datetime.date.today() - datetime.timedelta(days=r["sicherungTage"])).isoformat()
    for e in bestand.liste("klassenbuch/sicherung") or []:
        m = re.search(r"-(\d{4}-\d{2}-\d{2})\.json$", e["name"])
        if e["kind"] == "file" and m and m.group(1) < grenze:
            try:
                bestand.loeschen(f"klassenbuch/sicherung/{e['name']}")
                n += 1
            except Exception as ex:
                log("Löschen nicht möglich (nächster Versuch morgen):", e["name"], ex)
    # Dateien von Personen, die nicht mehr speichern (z. B. Schule verlassen): abgelaufene Einträge entfernen.
    # Wer noch aktiv ist, löscht selbst (die App räumt die eigene Datei bei jedem Speichern auf).
    for e in bestand.liste("klassenbuch") or []:
        if e["kind"] != "file" or not e["name"].endswith(".json") or e["name"] == "rollen.json":
            continue
        rel = f"klassenbuch/{e['name']}"
        d = bestand.lesen(rel)
        try:
            obj = json.loads(d[0])
        except Exception:
            continue
        if (obj.get("savedAt") or 0) > jetzt_ms() - 60 * 86400000:
            continue
        geaendert = False
        for feld in ("docs", "over", "sick", "res"):
            alt = obj.get(feld) or {}
            neu = {k: v for k, v in alt.items() if not eintrag_abgelaufen(feld, v, k, r)}
            if len(neu) != len(alt):
                obj[feld], geaendert = neu, True
        if obj.get("grades") or obj.get("grants"):
            obj["grades"], obj["grants"], geaendert = {}, {}, True
        if geaendert:
            obj.pop("sig", None)
            obj["bereinigt"] = {"am": jetzt_ms(), "durch": "Vermittler"}
            bestand.schreiben(rel, json.dumps(obj, ensure_ascii=False).encode())
            n += 1
    if n:
        ereignisse.neu("loeschen", f"Löschlauf nach Fristen: {n} Dateien gelöscht oder bereinigt")
    return n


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
            return k in app["admins"] or app["rollen"].hat(k, "admin")

        def ip(self):
            return self.client_address[0]

        def netz_ok(self):
            """Nur Geräte aus den erlaubten Netzen (Standard: Schulnetz, keine Internet-Adressen)."""
            try:
                a = ipaddress.ip_address(self.ip())
                if a.version == 6 and a.ipv4_mapped:
                    a = a.ipv4_mapped
            except ValueError:
                return False
            if any(a in n for n in app["netze"]):
                return True
            if not getattr(self, "_netz_gemeldet", False):
                app["ereignisse"].neu("netz", f"Zugriff von nicht erlaubter Adresse {a} abgewiesen", None, str(a))
            self.fehler(403, "Zugriff nur aus dem Schulnetz")
            return False

        def sitzung_cookie(self, token):
            return f"kb_sitzung={token}; Path=/; HttpOnly; SameSite=Strict; Max-Age={app['konten'].stunden * 3600}" + ("; Secure" if app["https"] else "")

        def info(self, k=None):
            w = app["wartung"]
            kommend = [p for p in w.plaene() if not p.get("erledigt") and not p.get("abgesagt") and p["zeit"] > jetzt_ms() - 15 * 60000]
            return {"server": app["name"], "rolle": w.rolle, "andere": app["andere"], "ruhezeit": app["ruhe"].info(),
                    "wartung": sorted(kommend, key=lambda p: p["zeit"]), "regeln": app["rollen"].regeln(),
                    "leerlauf": app["konten"].leerlauf, "admin": bool(k and self.ist_admin(k))}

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
            if not self.netz_ok():
                return
            pfad = urllib.parse.urlparse(self.path).path
            if pfad in ("/", "/index.html", "/unterricht.html"):
                datei = app["app_datei"]
                if not datei.exists():
                    return self.fehler(500, f"{datei.name} fehlt neben dem Vermittler")
                return self.antwort(200, datei.read_bytes(), "text/html; charset=utf-8", {"X-Frame-Options": "DENY"})
            if pfad == "/api/lebt":  # für die Startseite, ohne Anmeldung
                ok = not app["ruhe"].aktiv()
                return self.antwort(200 if ok else 503, {"ok": ok, "rolle": app["wartung"].rolle}, kopf={"Access-Control-Allow-Origin": "*"})
            # /api/ich zählt nicht als Aktivität (die App fragt regelmäßig nach), sonst würde nie automatisch abgemeldet
            k = app["konten"].wer(self.token(), aktiv=pfad != "/api/ich")
            if pfad == "/api/ich":
                return self.antwort(200, dict(self.info(k), kuerzel=k)) if k else self.antwort(401, dict(self.info(), fehler="nicht angemeldet"))
            if not k:
                return self.fehler(401, "nicht angemeldet")
            if pfad == "/api/wartung":
                admin = self.ist_admin(k)
                return self.antwort(200, dict(self.info(k), pcs=app["wartung"].status_beider(), darf=admin, abstand=ABSTAND_MIN,
                                              ereignisse=app["ereignisse"].aktuelle() if admin else []))
            if self.ruhe_sperre():
                return
            if pfad in ("/api/liste", "/api/datei"):
                try:
                    rel = normpfad(self.query().get("pfad", [""])[0])
                except ValueError as e:
                    return self.fehler(400, str(e))
                try:
                    return self.liste(rel, k) if pfad == "/api/liste" else self.datei(rel, k)
                except Exception as e:
                    log("Fehler beim Lesen", rel, e)
                    return self.fehler(500, "Lesefehler: " + str(e))
            self.fehler(404, "nicht gefunden")

        def liste(self, rel, k):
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
            if rel == "klassenbuch/sicherung":  # Tagessicherungen: nur die eigenen
                eigen = datei_von(k)[:-5] + "-"
                eintraege = [e for e in eintraege if e["name"].startswith(eigen)]
            self.antwort(200, eintraege)

        def datei(self, rel, k):
            ordner, _, name = rel.rpartition("/")
            if ordner not in ERLAUBTE_ORDNER or not name.endswith(".json"):
                return self.fehler(404, "nicht gefunden")
            eigen = datei_von(k)
            if ordner == "klassenbuch/sicherung" and not name.startswith(eigen[:-5] + "-"):
                return self.fehler(403, "Nur die eigenen Sicherungen")
            b = app["bestand"]
            r = b.plan_lesen(name) if ordner == "" and PLAN_DATEI.match(name) else None
            if r is None:
                r = b.lesen(rel)
            if r is None:
                return self.fehler(404, "nicht gefunden")
            daten = r[0]
            if ordner == "klassenbuch" and name not in (eigen, "rollen.json"):
                try:
                    daten = app["zugriff"].filtern(k, daten)  # nur Einträge der eigenen Schüler:innen (§ 8 Abs. 7)
                except Exception as e:
                    log("Datei nicht filterbar, wird nicht ausgeliefert:", rel, e)
                    return self.fehler(500, "Datei nicht lesbar")
            self.antwort(200, daten, kopf={"X-Mtime": str(r[1])})

        # ---- POST
        def do_POST(self):
            if not self.netz_ok():
                return
            pfad = urllib.parse.urlparse(self.path).path
            if not self.gleicher_ursprung():
                return self.fehler(403, "fremde Seite")
            try:
                d = json.loads(self.body(64 * 1024) or b"{}")
            except Exception:
                return self.fehler(400, "ungültige Anfrage")
            konten = app["konten"]
            if pfad in ("/api/anmelden", "/api/anmelden/code"):
                if self.ruhe_sperre():
                    return
                ip = self.ip()
                if pfad == "/api/anmelden":
                    k = str(d.get("kuerzel", "")).strip().upper()
                    if not KUERZEL.match(k):
                        return self.fehler(400, "Kürzel ungültig")
                    if konten.gesperrt(f"k:{k}", f"ip:{ip}"):
                        return self.fehler(429, "Zu viele Fehlversuche. Bitte später noch einmal versuchen.")
                    r = konten.anmelden(k, str(d.get("passwort", "")), str(d.get("code", "")).strip(), ip)
                else:
                    if konten.gesperrt(f"ip:{ip}"):
                        return self.fehler(429, "Zu viele Fehlversuche. Bitte später noch einmal versuchen.")
                    r = konten.zweiter_faktor(str(d.get("vorgang", "")), str(d.get("code", "")), ip)
                    k = r.get("k", "")
                    if k and konten.gesperrt(f"k:{k}"):
                        return self.fehler(429, "Zu viele Fehlversuche. Bitte später noch einmal versuchen.")
                if "fehler" in r:
                    if r.get("zaehlt"):
                        konten.fehler(k, ip, r["fehler"])
                    return self.fehler(r["status"], r["fehler"])
                if "token" in r:
                    konten.erfolg(r["k"], ip)
                    return self.antwort(200, {"kuerzel": r["k"]}, kopf={"Set-Cookie": self.sitzung_cookie(r["token"])})
                return self.antwort(200, r)
            if pfad == "/api/abmelden":
                t = self.token()
                if t:
                    konten.abmelden(t)
                return self.antwort(200, {"ok": True}, kopf={"Set-Cookie": "kb_sitzung=; Path=/; Max-Age=0"})
            k = self.nutzer()
            if not k:
                return self.fehler(401, "nicht angemeldet")
            if pfad in ("/api/einladung", "/api/zuruecksetzen"):
                if not self.ist_admin(k):
                    return self.fehler(403, "Nur die Administration")
                ziel = str(d.get("kuerzel", "")).strip().upper()
                if not KUERZEL.match(ziel):
                    return self.fehler(400, "Kürzel ungültig")
                if pfad == "/api/einladung":
                    if konten.zugang(ziel):
                        return self.fehler(409, f"{ziel} hat schon einen Zugang. Erst zurücksetzen, dann neu einladen.")
                    return self.antwort(200, {"kuerzel": ziel, "code": konten.einladung_erstellen(ziel, k), "gueltig_tage": 7})
                if ziel == k:
                    return self.fehler(400, "Den eigenen Zugang setzt eine andere Person der Administration zurück.")
                return self.antwort(200, {"ok": konten.zuruecksetzen(ziel, k)})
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
                msg = konten.passwort_aendern(k, str(d.get("alt", "")), str(d.get("neu", "")), str(d.get("code", "")))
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
            if not self.netz_ok():
                return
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
                    if "gefiltert" in obj or "bereinigt" in obj:
                        return self.fehler(400, "Ungültige Felder in der Datei")
                    if any((obj.get(f) or {}) for f in ("grades", "grants")):
                        return self.fehler(400, "Zwischennoten werden nur auf dem Dienstgerät gespeichert (§ 10 Abs. 4 SchulDatenV). Bitte die App neu laden.")
                elif ordner == "klassenbuch/schluessel" and name == eigen:
                    if obj.get("owner") != k:
                        return self.fehler(403, "Der Schlüssel gehört nicht zu Ihrem Kürzel")
                elif ordner == "klassenbuch/sicherung" and name.startswith(eigen[:-5] + "-") and re.match(r".*-\d{4}-\d{2}-\d{2}\.json$", name):
                    if b.lesen(rel) is not None:
                        return self.fehler(409, "Die Tagessicherung gibt es schon")
                    if any((obj.get(f) or {}) for f in ("grades", "grants")):
                        obj = {x: y for x, y in obj.items() if x not in ("grades", "grants", "sig")}
                        daten = json.dumps(obj, ensure_ascii=False).encode()
                elif ordner == "klassenbuch" and name == "rollen.json":
                    neu, msg = app["rollen"].pruefen(daten, merken=False)
                    if msg or neu.get("by") != k:
                        app["ereignisse"].neu("rollen", f"Rollenliste von {k} abgelehnt: {msg or 'falscher Absender'}", k, self.ip())
                        return self.fehler(403, "Nur die Administration darf die Rollenliste ändern" + (f" ({msg})" if msg else ""))
                    app["ereignisse"].neu("rollen", f"Rollenliste geändert von {k}", k, self.ip())
                else:
                    log("Schreiben abgelehnt:", k, rel)
                    return self.fehler(403, "Sie dürfen nur Ihre eigene Datei schreiben")
                b.schreiben(rel, daten)
            self.antwort(200, {"ok": True, "mtime": jetzt_ms(), "iserv": rel not in b.ausstehend})

        def do_DELETE(self):
            if self.netz_ok():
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


def _crypto():
    try:
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.hazmat.primitives.serialization import pkcs12
        from cryptography.x509.oid import NameOID, ExtendedKeyUsageOID
        return x509, hashes, serialization, ec, pkcs12, NameOID, ExtendedKeyUsageOID
    except ImportError:
        sys.exit("Dafür wird das Paket cryptography gebraucht:  python -m pip install cryptography")


def geraete_ca_erzeugen(crt):
    """Zertifizierungsstelle für Dienstgeräte. Der Schlüssel gehört auf einen USB-Stick im Tresor, nicht auf den Server."""
    x509, hashes, serialization, ec, _, NameOID, _ = _crypto()
    key = crt.with_suffix(".key")
    if crt.exists():
        sys.exit(f"{crt.name} gibt es schon. Eine neue Stelle macht alle Gerätezertifikate ungültig: alte Datei erst bewusst umbenennen.")
    k = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Klassenbuch Dienstgeräte"), x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Schule")])
    jetzt = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(k.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(jetzt - datetime.timedelta(days=1))
            .not_valid_after(jetzt + datetime.timedelta(days=3650))
            .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
            .add_extension(x509.KeyUsage(digital_signature=False, content_commitment=False, key_encipherment=False, data_encipherment=False,
                                         key_agreement=False, key_cert_sign=True, crl_sign=True, encipher_only=False, decipher_only=False), critical=True)
            .sign(k, hashes.SHA256()))
    pw = secrets.token_urlsafe(18)
    key.write_bytes(k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.BestAvailableEncryption(pw.encode())))
    crt.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    print(f"Gerätestelle erzeugt: {crt.name} (öffentlich, bleibt auf beiden Server-PCs)\n"
          f"Schlüssel: {key.name}, Passwort: {pw}\n"
          "Schlüssel und Passwort getrennt aufbewahren (z. B. USB-Stick im Tresor) und vom Server-PC löschen,\n"
          "sobald die Gerätezertifikate erstellt sind. Die Datei geraete-ca.crt auf den Reserve-PC kopieren.")


def geraet_zertifikat(crt, name):
    x509, hashes, serialization, ec, pkcs12, NameOID, EKU = _crypto()
    key = crt.with_suffix(".key")
    if not crt.exists() or not key.exists():
        sys.exit(f"{crt.name} und {key.name} werden gebraucht (erst  --geraete-ca).")
    import getpass
    ca_pw = os.environ.get("GERAETE_CA_PASSWORT") or getpass.getpass("Passwort des Schlüssels der Gerätestelle: ")
    ca_key = serialization.load_pem_private_key(key.read_bytes(), ca_pw.encode())
    ca = x509.load_pem_x509_certificate(crt.read_bytes())
    k = ec.generate_private_key(ec.SECP256R1())
    jetzt = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])).issuer_name(ca.subject)
            .public_key(k.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(jetzt - datetime.timedelta(days=1)).not_valid_after(jetzt + datetime.timedelta(days=730))
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(x509.ExtendedKeyUsage([EKU.CLIENT_AUTH]), critical=False)
            .sign(ca_key, hashes.SHA256()))
    pw = secrets.token_urlsafe(9)
    ordner = BASIS / "geraete"
    ordner.mkdir(exist_ok=True)
    ziel = ordner / (re.sub(r"[^\w.-]", "_", name) + ".p12")
    ziel.write_bytes(pkcs12.serialize_key_and_certificates(name.encode(), k, cert, [ca], serialization.BestAvailableEncryption(pw.encode())))
    with open(ordner / "ausgegeben.csv", "a", encoding="utf-8") as f:
        f.write(f"{datetime.date.today()};{name};{cert.serial_number:x};{(jetzt + datetime.timedelta(days=730)).date()}\n")
    print(f"Gerätezertifikat: {ziel}\nPasswort zum Importieren: {pw}\n"
          "Auf dem Dienstgerät importieren (Windows: Doppelklick, Speicherort 'Aktueller Benutzer'), danach die .p12-Datei hier löschen.")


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
    if "--schluessel" in args:
        return print("geheimschluessel = " + secrets.token_urlsafe(48))
    if "--geraete-ca" in args:
        return geraete_ca_erzeugen(BASIS / s.get("geraete_ca", "geraete-ca.crt"))
    if "--geraet" in args:
        i = args.index("--geraet")
        if i + 1 >= len(args):
            sys.exit("Bitte einen Namen angeben, z. B.  --geraet Laptop-MUE")
        return geraet_zertifikat(BASIS / s.get("geraete_ca", "geraete-ca.crt"), args[i + 1])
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
        try:
            Tresor(s.get("geheimschluessel", ""))
            print("geheimschluessel: OK")
        except ValueError:
            fehler += 1
            print("geheimschluessel: FEHLT (erzeugen mit --schluessel, auf beiden PCs derselbe)")
        if ja(s.get("https", "ja")):
            for d, hilfe in ((crt, "--zertifikat"), (BASIS / s.get("geraete_ca", "geraete-ca.crt"), "--geraete-ca")):
                print(f"{d.name}: " + ("OK" if d.exists() else f"FEHLT (erzeugen mit {hilfe})"))
                fehler += 0 if d.exists() else 1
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
    try:
        tresor = Tresor(s.get("geheimschluessel", ""))
    except ValueError:
        sys.exit("In vermittler.ini fehlt im Abschnitt [server] der geheimschluessel (auf beiden PCs derselbe).\n"
                 "Einen erzeugen:  python klassenbuch_vermittler.py --schluessel")
    rollen = Rollen(bestand)
    ereignisse = Ereignisse(rollen.regeln()["protokollTage"])
    zugriff = Zugriff(bestand, rollen)
    leerlauf = min(60, max(5, int(s.get("leerlauf_minuten", "30"))))
    konten = Konten(bestand, tresor, ereignisse, s.get("name", "Klassenbuch"), min(12, max(1, int(s.get("sitzung_stunden", "10")))), leerlauf)
    windows = platform.system() == "Windows"
    neustart = s.get("neustart_befehl", 'shutdown /r /t 120 /c "Klassenbuch: geplanter Neustart"' if windows else "sudo -n /usr/bin/systemctl reboot")
    aus = s.get("herunterfahren_befehl", 'shutdown /s /t 120 /c "Klassenbuch: Ruhezeit"' if windows else "sudo -n /usr/bin/systemctl poweroff")
    wartung = Wartung(bestand, rolle, n.get(rolle, "").strip(), neustart, ja(s.get("neustart_erlaubt", "nein")))
    ruhe = Ruhezeit(s.get("ruhezeit", ""))
    ruhe_aus = ja(s.get("ruhezeit_herunterfahren", "nein"))

    if "--zuruecksetzen" in args or "--liste" in args or "--einladung" in args or "--loeschlauf" in args:
        try:
            bestand.abgleichen()
        except Exception as e:
            print("Hinweis: IServ nicht erreichbar, nutze die lokale Kopie:", e)
        if "--liste" in args:
            for k, z in sorted(konten.zugaenge().items()):
                print(f"{k:8} seit {z.get('seit', '?')}" + ("" if z.get("totp") else "  (zweiter Faktor noch nicht eingerichtet)"))
            return
        if "--loeschlauf" in args:
            return print(f"Löschlauf: {loeschlauf(bestand, rollen, ereignisse, BASIS / sich.get('zip_ordner', 'sicherungen'))} Dateien gelöscht oder bereinigt.")
        if "--einladung" in args:
            i = args.index("--einladung")
            k = args[i + 1].upper() if i + 1 < len(args) else ""
            if not KUERZEL.match(k):
                sys.exit("Bitte ein Kürzel angeben, z. B.  --einladung MÜL")
            if konten.zugang(k):
                sys.exit(f"{k} hat schon einen Zugang. Erst  --zuruecksetzen {k}")
            code = konten.einladung_erstellen(k, "Kommandozeile")
            return print(f"Einladungscode für {k} (7 Tage gültig, nur einmal benutzbar):\n\n    {code}\n\n"
                         "Persönlich übergeben. Bei der ersten Anmeldung braucht die Person außerdem eine Authenticator-App.")
        k = args[args.index("--zuruecksetzen") + 1].upper()
        if not konten.zuruecksetzen(k):
            sys.exit(f"{k} hat noch keinen Zugang.")
        return print(f"Zugang von {k} gelöscht. Neuen Einladungscode erzeugen:  python klassenbuch_vermittler.py --einladung {k}")

    https = ja(s.get("https", "ja"))
    adresse = s.get("adresse", "0.0.0.0").strip()
    if not https and adresse not in ("127.0.0.1", "localhost", "::1"):
        sys.exit("Ohne HTTPS darf der Vermittler nur auf diesem PC selbst erreichbar sein (adresse = 127.0.0.1). Für das Schulnetz https = ja.")
    try:
        netze = [ipaddress.ip_network(x.strip(), strict=False) for x in s.get("erlaubte_netze", NETZE_STANDARD).split(",") if x.strip()]
    except ValueError as e:
        sys.exit(f"erlaubte_netze ungültig: {e}")
    oeffentlich = [str(x) for x in netze if not (x.is_private or x.is_loopback or x.is_link_local)]
    if oeffentlich:
        sys.exit(f"erlaubte_netze enthält Internet-Adressen ({', '.join(oeffentlich)}). Zugriff von außen nur über ein VPN mit Schuladressen.")
    if s.get("einladungscode", "").strip():
        log("Hinweis: einladungscode in vermittler.ini wird nicht mehr benutzt. Persönliche Codes:  --einladung KÜRZEL")
    app = {"konten": konten, "bestand": bestand, "wartung": wartung, "https": https, "laut": "--laut" in args, "ruhe": ruhe,
           "name": s.get("name", "Klassenbuch"), "andere": n.get(andere_rolle, "").strip(), "rollen": rollen, "zugriff": zugriff,
           "ereignisse": ereignisse, "netze": netze,
           "admins": {a.strip().upper() for a in s.get("admins", "").split(",") if a.strip()},
           "app_datei": (lambda a: a if a.is_absolute() else HIER / a)(Path(s.get("app", "unterricht.html")))}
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
    srv = Server((adresse, port), handler_fuer(app))
    if https:
        if not crt.exists():
            sys.exit(f"HTTPS ist eingeschaltet, aber {crt.name} fehlt. Erst  python klassenbuch_vermittler.py --zertifikat  ausführen.")
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        ctx.load_cert_chain(crt, key)
        # Nur Dienstgeräte (§ 8 Abs. 5): jedes Gerät braucht ein Gerätezertifikat der Schule
        ca = BASIS / s.get("geraete_ca", "geraete-ca.crt")
        if not ca.exists():
            sys.exit(f"{ca.name} fehlt. Zugriff ist nur mit Dienstgeräten erlaubt: erst  --geraete-ca  ausführen, dann je Gerät  --geraet NAME.")
        ctx.verify_mode = ssl.CERT_REQUIRED
        ctx.load_verify_locations(cafile=str(ca))
        srv.socket = ctx.wrap_socket(srv.socket, server_side=True)

    takt = max(15, int(s.get("abgleich_sekunden", "120")))
    zip_ordner = BASIS / sich.get("zip_ordner", "sicherungen")
    zip_tage = min(int(sich.get("tage", "30")), rollen.regeln()["sicherungTage"])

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
        zuletzt, ruhe_erledigt, geloescht_am = 0, ruhe.aktiv(), None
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
            if geloescht_am != datetime.date.today() and not bestand.fehler:
                try:
                    loeschlauf(bestand, rollen, ereignisse, zip_ordner)
                    geloescht_am = datetime.date.today()
                except Exception as e:
                    log("Löschlauf:", e)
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
