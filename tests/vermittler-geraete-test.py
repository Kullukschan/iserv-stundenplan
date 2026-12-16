#!/usr/bin/env python3
"""Prüft: nur Dienstgeräte mit Gerätezertifikat kommen per HTTPS durch, Internet-Netze werden abgelehnt,
Adressen außerhalb der erlaubten Netze bekommen 403. Braucht: pip install cryptography wsgidav cheroot
Aufruf: python3 tests/vermittler-geraete-test.py"""
import json, os, shutil, socket, ssl, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROG = ROOT / "vermittler" / "klassenbuch_vermittler.py"
tmp = Path(tempfile.mkdtemp(prefix="geraete-"))
procs = []


def ini(extra="", https="ja", port=8291):
    (tmp / "vermittler.ini").write_text(f"""[server]
rolle = haupt
port = {port}
https = {https}
adresse = 127.0.0.1
geheimschluessel = test-geheimschluessel-nur-fuer-den-test-1234567890
app = {ROOT / 'unterricht.html'}
{extra}
[netz]
haupt = https://localhost:{port}/
[daten]
art = ordner
pfad = {tmp / 'iserv'}
""", encoding="utf-8")


def run(*a, ok=True):
    env = dict(os.environ, VERMITTLER_INI=str(tmp / "vermittler.ini"), GERAETE_CA_PASSWORT=os.environ.get("GERAETE_CA_PASSWORT", ""))
    r = subprocess.run([sys.executable, str(PROG), *a], env=env, capture_output=True, text=True, timeout=60)
    if ok and r.returncode:
        raise SystemExit(f"FEHLER bei {a}: {r.stdout}{r.stderr}")
    return r


def warte(port):
    for _ in range(80):
        try:
            socket.create_connection(("127.0.0.1", port), timeout=0.5).close()
            return
        except OSError:
            time.sleep(0.25)
    raise SystemExit("Server startet nicht")


def check(c, msg):
    if not c:
        raise SystemExit("FEHLER: " + msg)


try:
    (tmp / "iserv").mkdir()
    ini()
    run("--zertifikat")
    out = run("--geraete-ca").stdout
    os.environ["GERAETE_CA_PASSWORT"] = out.split("Passwort: ")[1].split()[0]
    out = run("--geraet", "Laptop-MUE").stdout
    p12_pw = out.split("Importieren: ")[1].split()[0]
    check((tmp / "geraete" / "Laptop-MUE.p12").exists(), "kein Gerätezertifikat")
    # p12 in PEM umwandeln (für den Test-Client)
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.serialization import pkcs12
    k, c, _ = pkcs12.load_key_and_certificates((tmp / "geraete" / "Laptop-MUE.p12").read_bytes(), p12_pw.encode())
    (tmp / "client.pem").write_bytes(c.public_bytes(serialization.Encoding.PEM) + k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))

    srv = subprocess.Popen([sys.executable, str(PROG)], env=dict(os.environ, VERMITTLER_INI=str(tmp / "vermittler.ini")), stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    procs.append(srv)
    warte(8291)

    def hole(mit_geraet):
        ctx = ssl.create_default_context(cafile=str(tmp / "vermittler.crt"))
        if mit_geraet:
            ctx.load_cert_chain(str(tmp / "client.pem"))
        op = urllib.request.build_opener(urllib.request.HTTPSHandler(context=ctx), urllib.request.ProxyHandler({}))
        try:
            with op.open("https://localhost:8291/api/lebt", timeout=5) as r:
                return r.status
        except urllib.error.HTTPError as e:
            return e.code
        except Exception as e:
            return type(e).__name__

    check(hole(True) == 200, "Dienstgerät abgewiesen: " + str(hole(True)))
    ohne = hole(False)
    check(ohne != 200, "Gerät ohne Zertifikat durchgelassen")
    srv.terminate(); srv.wait(10)

    # Internet-Netze werden beim Start abgelehnt
    ini("erlaubte_netze = 0.0.0.0/0")
    r = run(ok=False)
    check(r.returncode and "Internet" in (r.stdout + r.stderr), "0.0.0.0/0 nicht abgelehnt")
    # Ohne HTTPS nur auf 127.0.0.1
    (tmp / "vermittler.ini").write_text((tmp / "vermittler.ini").read_text().replace("adresse = 127.0.0.1", "adresse = 0.0.0.0").replace("https = ja", "https = nein").replace("erlaubte_netze = 0.0.0.0/0", ""))
    r = run(ok=False)
    check(r.returncode and "127.0.0.1" in (r.stdout + r.stderr), "HTTP im Schulnetz nicht abgelehnt")
    # Erlaubte Netze ohne 127.0.0.1: Zugriff wird mit 403 abgewiesen
    ini("erlaubte_netze = 10.0.0.0/8", https="nein", port=8292)
    srv = subprocess.Popen([sys.executable, str(PROG)], env=dict(os.environ, VERMITTLER_INI=str(tmp / "vermittler.ini")), stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    procs.append(srv)
    warte(8292)
    op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        op.open("http://127.0.0.1:8292/api/lebt", timeout=5)
        code = 200
    except urllib.error.HTTPError as e:
        code = e.code
    check(code == 403, f"Adresse außerhalb der erlaubten Netze nicht abgewiesen: {code}")
    print("OK – Gerätezertifikate, nur Schulnetz, kein HTTP im Netz")
finally:
    for p in procs:
        try:
            p.kill()
        except Exception:
            pass
    shutil.rmtree(tmp, ignore_errors=True)
