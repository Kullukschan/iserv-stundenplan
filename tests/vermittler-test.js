// Ende-zu-Ende-Test des Klassenbuch-Vermittlers mit echtem WebDAV-Server (wsgidav):
// Haupt- und Reserve-PC, Anmeldung mit Einladungscode, Schreibregeln, Abgleich zwischen den PCs,
// Nachreichen bei IServ-Ausfall, Wartungsplanung, Ruhezeit-Logik, Startseite.
// Voraussetzung: pip install wsgidav cheroot. Ausführen: node tests/vermittler-test.js
const path = require("path");
const fs = require("fs");
const os = require("os");
const { spawn, execFileSync } = require("child_process");
const crypto = require("crypto");
const { chromium } = require("playwright");
const check = (cond, msg) => { if (!cond) throw new Error(msg); };
const ROOT = path.resolve(__dirname, "..");
const PLAN = path.resolve(__dirname, "fixtures/plan-beispiel.json");
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "vermittler-"));
const DAV = path.join(tmp, "iserv"), PORT_DAV = 8191, PORT_H = 8192, PORT_R = 8193;
const procs = [];
let browser = null;
const sleep = ms => new Promise(r => setTimeout(r, ms));
function start(args, env, name) {
  const p = spawn("python3", args, { env: { ...process.env, ...env }, stdio: ["ignore", "pipe", "pipe"] });
  p.out = ""; p.stdout.on("data", d => p.out += d); p.stderr.on("data", d => p.out += d); p.name = name;
  procs.push(p); return p;
}
async function waitHttp(url, ms = 15000) { const t = Date.now(); while (Date.now() - t < ms) { try { const r = await fetch(url); if (r.status < 500) return; } catch { } await sleep(200); } throw new Error("nicht erreichbar: " + url); }
function ini(rolle, port) {
  const dir = path.join(tmp, rolle); fs.mkdirSync(dir, { recursive: true });
  fs.writeFileSync(path.join(dir, "vermittler.ini"), `[server]
rolle = ${rolle}
port = ${port}
https = nein
adresse = 127.0.0.1
geheimschluessel = test-geheimschluessel-nur-fuer-den-test-1234567890
admins = SCH
abgleich_sekunden = 15
app = ${path.join(ROOT, "unterricht.html")}
[netz]
haupt = http://127.0.0.1:${PORT_H}/
reserve = http://127.0.0.1:${PORT_R}/
[daten]
url = http://127.0.0.1:${PORT_DAV}/daten/
benutzer = dienst
passwort = geheim
[planung]
url = http://127.0.0.1:${PORT_DAV}/planung/
`);
  return path.join(dir, "vermittler.ini");
}
// TOTP wie in der Authenticator-App (RFC 6238); je Person nie zweimal derselbe Zeitschritt
function totp(secret, step) {
  const al = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"; let bits = "";
  for (const ch of secret) bits += al.indexOf(ch).toString(2).padStart(5, "0");
  const key = Buffer.from(bits.match(/.{8}/g).map(b => parseInt(b, 2)));
  const msg = Buffer.alloc(8); msg.writeBigUInt64BE(BigInt(step));
  const h = crypto.createHmac("sha1", key).update(msg).digest(), o = h[19] & 15;
  return String((h.readUInt32BE(o) & 0x7fffffff) % 1000000).padStart(6, "0");
}
const lastStep = {}, secrets = {};
async function freshCode(k) {
  let st; while ((st = Math.floor(Date.now() / 30000)) <= (lastStep[k] || 0)) await sleep(1000);
  lastStep[k] = st; return totp(secrets[k], st);
}
function einladung(iniPath, k) {
  const out = execFileSync("python3", [path.join(ROOT, "vermittler/klassenbuch_vermittler.py"), "--einladung", k], { env: { ...process.env, VERMITTLER_INI: iniPath } }).toString();
  return out.match(/[A-Z0-9]{4}-[A-Z0-9]{4}-[A-Z0-9]{4}-[A-Z0-9]{4}/)[0];
}
const startDav = () => start([path.join(__dirname, "webdav_testserver.py"), DAV, String(PORT_DAV)], {}, "webdav");

(async () => {
  fs.mkdirSync(path.join(DAV, "daten"), { recursive: true }); fs.mkdirSync(path.join(DAV, "planung"), { recursive: true });
  fs.copyFileSync(PLAN, path.join(DAV, "planung", "stundenplan-daten-2026-12-15.json"));
  let dav = startDav();
  await sleep(1500);
  const iniH = ini("haupt", PORT_H), iniR = ini("reserve", PORT_R);
  const vh = start([path.join(ROOT, "vermittler/klassenbuch_vermittler.py")], { VERMITTLER_INI: iniH }, "haupt");
  const vr = start([path.join(ROOT, "vermittler/klassenbuch_vermittler.py")], { VERMITTLER_INI: iniR }, "reserve");
  await waitHttp(`http://127.0.0.1:${PORT_H}/api/lebt`); await waitHttp(`http://127.0.0.1:${PORT_R}/api/lebt`);

  browser = await chromium.launch({ args: ["--no-proxy-server"] });
  const step = s => console.log("…", s);
  const errors = [];
  async function page(port, who) {
    const ctx = await browser.newContext({ viewport: { width: 1300, height: 950 } });
    const p = await ctx.newPage();
    p.on("pageerror", e => errors.push(who + ": " + e.message));
    p.on("dialog", d => d.accept());
    await p.goto(`http://127.0.0.1:${port}/`);
    return p;
  }
  // Anmeldung bis zum Code-Schritt; liefert true, wenn der Code-Schritt erreicht wurde
  async function loginPw(p, k, pw, code) {
    await p.waitForSelector("#lgK");
    if (code && !(await p.$("#lgP2"))) { await p.click('[data-lg="first"]'); }
    await p.fill("#lgK", k); await p.fill("#lgP", pw);
    if (code) { await p.fill("#lgP2", pw); await p.fill("#lgC", code); }
    await p.evaluate(() => document.querySelector("#dlg .warn")?.remove());
    await p.click('[data-lg="ok"]');
    await p.waitForSelector("#lgT, #dlg .warn");
    return !!(await p.$("#lgT"));
  }
  async function loginCode(p, k) {
    if (await p.$("#lgQr")) secrets[k] = (await p.textContent("#dlg code")).replace(/\s/g, "");
    await p.fill("#lgT", await freshCode(k)); await p.click('[data-lg="code"]');
    await p.waitForFunction(() => !document.querySelector("#dlg").open, null, { timeout: 15000 })
      .catch(async () => { throw new Error(k + "-Anmeldung hängt: " + await p.textContent("#dlg")); });
  }
  async function login(p, k, pw, code) { check(await loginPw(p, k, pw, code), "kein Code-Schritt: " + await p.textContent("#dlg")); await loginCode(p, k); }
  const api = (p, method, url, body) => p.evaluate(async ([m, u, b]) => { const r = await fetch(u, { method: m, body: b == null ? undefined : typeof b === "string" ? b : JSON.stringify(b), headers: { "Content-Type": "application/json" } }); return { status: r.status, text: await r.text() }; }, [method, url, body]);

  step("1");
  // 1) Haupt-PC: SCH legt mit Einladungscode einen Zugang an (falscher Code wird abgelehnt)
  const codeSCH = einladung(iniH, "SCH"), codeMUEL = einladung(iniH, "MÜL");
  const a = await page(PORT_H, "SCH");
  check(!await loginPw(a, "SCH", "Lehrer-Passwort-1", "FALS-CHER-CODE-1234"), "falscher Einladungscode angenommen");
  check((await a.textContent("#dlg")).includes("Einladungscode"), "falscher Einladungscode nicht abgelehnt");
  check(!await loginPw(a, "SCH", "Lehrer-Passwort-1", codeMUEL), "Einladung eines anderen Kürzels angenommen");
  await a.fill("#lgC", codeSCH); await a.fill("#lgP", "Lehrer-Passwort-1"); await a.fill("#lgP2", "Lehrer-Passwort-1");
  await a.click('[data-lg="ok"]'); await a.waitForSelector("#lgQr svg");
  secrets.SCH = (await a.textContent("#dlg code")).replace(/\s/g, "");
  await a.fill("#lgT", "000000"); await a.click('[data-lg="code"]'); await a.waitForSelector("#dlg .warn");
  check(await a.$("#lgQr"), "falscher Code beim Einrichten nicht abgelehnt");
  await loginCode(a, "SCH");
  check(!fs.readFileSync(path.join(DAV, "daten/klassenbuch/_vermittler/zugaenge/SCH.json"), "utf8").includes(secrets.SCH), "TOTP-Schlüssel im Klartext gespeichert");
  // Einladung ist verbraucht
  const used = JSON.parse(fs.readFileSync(path.join(DAV, "daten/klassenbuch/_vermittler/einladungen/SCH.json"), "utf8"));
  check(used.benutzt, "Einladung nicht als benutzt vermerkt");
  await a.waitForFunction(() => document.querySelector("#meSel").value && document.querySelector("#meSel").disabled, null, { timeout: 15000 });
  await a.waitForFunction(() => document.querySelector("#syncState").textContent.includes("SCH"), null, {timeout: 20000}).catch(()=>{});
  check((await a.textContent("#syncState")).includes("SCH"), "Anmeldung nicht sichtbar: " + await a.innerHTML("#syncState"));
  // Stunde dokumentieren und abgleichen
  await a.click("[data-tab=me]");
  await a.locator(".card.click").first().click();
  await a.fill("#fTopic", "Server-Test: Bruchrechnung"); await a.click("[data-act=allPresent]");
  await a.click("[data-act=finish]"); await a.click("#dlg [data-s=ok]");
  await a.evaluate(() => window.__klassenbuch.syncNow());
  const schFile = path.join(DAV, "daten/klassenbuch/SCH.json");
  check(fs.existsSync(schFile) && fs.readFileSync(schFile, "utf8").includes("Bruchrechnung"), "SCH.json nicht im IServ-Ordner");
  check(fs.existsSync(path.join(tmp, "haupt/spiegel/klassenbuch/SCH.json")), "keine Kopie auf dem Haupt-PC");

  step("2");
  // 2) Regeln: fremde Datei, falscher Besitzer, Löschen, interne Dateien, ohne Anmeldung
  let r = await api(a, "PUT", "/api/datei?pfad=klassenbuch/M%C3%9CL.json", { owner: "MÜL", docs: {} });
  check(r.status === 403, "fremde Datei schreiben nicht verboten: " + r.status);
  r = await api(a, "PUT", "/api/datei?pfad=klassenbuch/SCH.json", { owner: "MÜL", docs: {} });
  check(r.status === 403, "falscher Besitzer nicht verboten");
  r = await api(a, "DELETE", "/api/datei?pfad=klassenbuch/SCH.json");
  check(r.status === 405, "Löschen nicht verboten");
  r = await api(a, "GET", "/api/datei?pfad=klassenbuch/_vermittler/zugaenge/SCH.json");
  check(r.status === 400, "interne Dateien lesbar: " + r.status);
  r = await api(a, "GET", "/api/datei?pfad=../planung/stundenplan-daten-2026-12-15.json");
  check(r.status === 400, "Pfad nach oben möglich");
  const anon = await page(PORT_H, "anon");
  r = await api(anon, "GET", "/api/liste?pfad=klassenbuch");
  check(r.status === 401, "ohne Anmeldung lesbar");
  check(!fs.readFileSync(path.join(DAV, "daten/klassenbuch/_vermittler/zugaenge/SCH.json"), "utf8").includes("Lehrer-Passwort"), "Passwort im Klartext gespeichert");
  // Zwischennoten werden nicht angenommen (nur auf dem Dienstgerät)
  r = await api(a, "PUT", "/api/datei?pfad=klassenbuch/SCH.json", { owner: "SCH", docs: {}, grades: { x: { by: "SCH" } } });
  check(r.status === 400 && r.text.includes("Dienstgerät"), "Noten im Ordner angenommen: " + r.status);
  check(!fs.readFileSync(schFile, "utf8").includes('"grades":{"'), "Noten im IServ-Ordner");
  // Einladungen nur durch die Administration
  r = await api(a, "POST", "/api/einladung", { kuerzel: "NEU" });
  check(r.status === 200 && /[A-Z0-9]{4}-/.test(r.text), "Admin kann nicht einladen: " + r.text);
  // Vertretung: MÜL vertritt die von SCH dokumentierte Stunde und darf nur diese sehen
  const schDoc = Object.entries(JSON.parse(fs.readFileSync(schFile, "utf8")).docs).find(([, d]) => (d.topic || "").includes("Bruchrechnung"));
  const [vDate, vCourse, vFrom] = schDoc[0].split("|");
  fs.writeFileSync(path.join(DAV, "planung", `vertretung-${vDate}.json`), JSON.stringify({ app: "vertretung", version: 1, date: vDate, createdAt: Date.now(), entries: [{ courseId: vCourse, from: vFrom, to: "", type: "vertretung", sub: "MÜL", statt: "SCH" }] }));
  step("3");
  // 3) Reserve-PC: MÜL meldet sich an und sieht nach dem Abgleich den Eintrag von SCH
  const b = await page(PORT_R, "MÜL");
  await login(b, "MÜL", "Mueller-Passwort-2", codeMUEL);
  await b.waitForFunction(() => document.querySelector("#meSel").value && document.querySelector("#meSel").disabled, null, { timeout: 15000 });
  let seen = false;
  for (let i = 0; i < 25 && !seen; i++) {
    await sleep(1500); await b.evaluate(() => window.__klassenbuch.syncNow());
    seen = await b.evaluate(() => JSON.stringify(JSON.parse(localStorage.getItem("unterricht-gemeinsam-v1") || "{}").SCH || {}).includes("Bruchrechnung"));
  }
  check(seen, "Reserve-PC liefert den vertretenen Eintrag von SCH nicht");
  r = await api(b, "GET", "/api/datei?pfad=klassenbuch/SCH.json");
  const fSch = JSON.parse(r.text);
  check(fSch.gefiltert?.fuer === "MÜL" && !fSch.sig && Object.keys(fSch.docs).length === 1, "Datei von SCH nicht auf MÜL zugeschnitten: " + Object.keys(fSch.docs || {}).length);
  r = await api(b, "GET", "/api/liste?pfad=klassenbuch/sicherung");
  check(!r.text.includes("SCH-"), "fremde Tagessicherungen sichtbar");
  r = await api(b, "GET", `/api/datei?pfad=klassenbuch/sicherung/SCH-${new Date().toISOString().slice(0, 10)}.json`);
  check(r.status === 403 || r.status === 404, "fremde Tagessicherung lesbar: " + r.status);
  r = await api(b, "POST", "/api/einladung", { kuerzel: "NEU2" });
  check(r.status === 403, "Nicht-Admin kann einladen");
  // SCH kann sich auch am Reserve-PC anmelden (Zugänge liegen im IServ-Ordner)
  const a2 = await page(PORT_R, "SCH@reserve");
  await login(a2, "SCH", "Lehrer-Passwort-1");
  // Wiederverwendung eines Codes wird abgelehnt
  const a4 = await page(PORT_R, "SCH@replay");
  check(await loginPw(a4, "SCH", "Lehrer-Passwort-1"), "kein Code-Schritt");
  await a4.fill("#lgT", totp(secrets.SCH, lastStep.SCH)); await a4.click('[data-lg="code"]'); await a4.waitForSelector("#dlg .warn");
  check((await a4.textContent("#dlg")).includes("schon benutzt"), "benutzter Code erneut angenommen");

  step("4");
  // 4) Wartung: Admin plant Neustart; zweiter PC zu dicht dran wird abgelehnt; Nicht-Admin darf nicht
  const t0 = Date.now();
  r = await api(a, "POST", "/api/wartung", { pc: "haupt", zeit: t0 + 20 * 60e3, hinweis: "Windows-Updates" });
  check(r.status === 200, "Neustart nicht geplant: " + r.text);
  r = await api(a, "POST", "/api/wartung", { pc: "reserve", zeit: t0 + 40 * 60e3, hinweis: "zu dicht" });
  check(r.status === 400 && r.text.includes("Abstand"), "gleichzeitiger Neustart nicht verhindert");
  r = await api(b, "POST", "/api/wartung", { pc: "reserve", zeit: t0 + 120 * 60e3 });
  check(r.status === 403, "Nicht-Admin darf Neustart planen");
  await a.reload(); await a.waitForSelector("#srvBanner .warnbox", { timeout: 10000 });
  check((await a.textContent("#srvBanner")).includes("Geplanter Neustart des Haupt-PCs"), "Hinweis auf Neustart fehlt");
  await a.click("[data-tab=data]"); await a.waitForSelector("#maintWrap table");
  check((await a.textContent("#maintWrap")).includes("Windows-Updates"), "Wartungsliste fehlt");

  step("5");
  // 5) IServ fällt aus: Änderung wird angenommen, gemerkt und später nachgereicht
  dav.kill(); await sleep(800);
  await a.click("[data-tab=me]");
  await a.locator(".card.click").nth(1).click();
  await a.fill("#fTopic", "Während IServ-Ausfall"); await a.click("[data-act=allPresent]");
  await a.click("[data-act=finish]"); await a.click("#dlg [data-s=ok]");
  await a.evaluate(() => window.__klassenbuch.syncNow());
  check(fs.readFileSync(path.join(tmp, "haupt/spiegel/klassenbuch/SCH.json"), "utf8").includes("IServ-Ausfall"), "Änderung nicht auf dem Haupt-PC gemerkt");
  check(Object.keys(JSON.parse(fs.readFileSync(path.join(tmp, "haupt/ausstehend.json"), "utf8"))).length > 0, "nichts als ausstehend vermerkt");
  dav = startDav();
  let back = false;
  for (let i = 0; i < 30 && !back; i++) { await sleep(1000); back = fs.readFileSync(schFile, "utf8").includes("IServ-Ausfall"); }
  check(back, "Änderung wurde nach dem Ausfall nicht nachgereicht");
  for (let i = 0; i < 40 && !fs.readFileSync(path.join(tmp, "reserve/spiegel/klassenbuch/SCH.json"), "utf8").includes("IServ-Ausfall"); i++) await sleep(1000);
  await b.evaluate(() => window.__klassenbuch.syncNow());
  const mSh = await b.evaluate(() => JSON.stringify(JSON.parse(localStorage.getItem("unterricht-gemeinsam-v1") || "{}").SCH || {}));
  check(mSh.includes("Bruchrechnung") && !mSh.includes("IServ-Ausfall"), "MÜL sieht Stunden, die MÜL weder unterrichtet noch vertritt");

  step("6");
  // 6) Ruhezeit-Logik und Startseite
  const rz = execFileSync("python3", ["-c", `
import sys, datetime; sys.path.insert(0, ${JSON.stringify(path.join(ROOT, "vermittler"))})
import klassenbuch_vermittler as v
r = v.Ruhezeit("22:00-05:00"); d = lambda h, m: datetime.datetime(2026, 12, 15, h, m)
print(r.aktiv(d(23, 0)), r.aktiv(d(4, 59)), r.aktiv(d(5, 0)), r.aktiv(d(21, 59)), v.Ruhezeit("").aktiv(d(23, 0)))`]).toString().trim();
  check(rz === "True True False False False", "Ruhezeit falsch berechnet: " + rz);
  const sp6 = execFileSync("python3", ["-c", `
import sys; sys.path.insert(0, ${JSON.stringify(path.join(ROOT, "vermittler"))})
import klassenbuch_vermittler as v
class E:
    def neu(self, *a): pass
k = v.Konten.__new__(v.Konten); k.fehl = {}; k.ereignisse = E()
for i in range(4): k.fehler("X", "1.2.3.4", "test")
a = k.gesperrt("k:X")
k.fehler("X", "1.2.3.4", "test")
print("ERGEBNIS", a, k.gesperrt("k:X"), k.gesperrt("ip:1.2.3.4"), round((k.fehl["k:X"][1] - __import__("time").time()) / 60))`]).toString().trim().split("ERGEBNIS ").pop();
  check(sp6 === "False True True 1", "Sperre nach Fehlversuchen falsch: " + sp6);
  // Löschlauf: alte Tagessicherung und abgelaufene Einträge einer ausgeschiedenen Lehrkraft
  fs.writeFileSync(path.join(DAV, "daten/klassenbuch/sicherung/SCH-2020-01-01.json"), "{}");
  fs.writeFileSync(path.join(DAV, "daten/klassenbuch/ALT.json"), JSON.stringify({ app: "unterricht", owner: "ALT", savedAt: 1, docs: { "2020-01-01|x|08:00": { date: "2020-01-01", courseId: "x", topic: "uralt" }, "2099-01-01|x|08:00": { date: "2099-01-01", courseId: "x", topic: "bleibt" } }, sick: { a: { sid: "s", from: "2020-01-01", to: "2020-01-02" } } }));
  execFileSync("python3", [path.join(ROOT, "vermittler/klassenbuch_vermittler.py"), "--loeschlauf"], { env: { ...process.env, VERMITTLER_INI: iniH } });
  check(!fs.existsSync(path.join(DAV, "daten/klassenbuch/sicherung/SCH-2020-01-01.json")), "alte Tagessicherung nicht gelöscht");
  const alt = JSON.parse(fs.readFileSync(path.join(DAV, "daten/klassenbuch/ALT.json"), "utf8"));
  check(!JSON.stringify(alt).includes("uralt") && JSON.stringify(alt).includes("bleibt") && !Object.keys(alt.sick).length && alt.bereinigt, "abgelaufene Einträge nicht entfernt");
  execFileSync("python3", [path.join(ROOT, "vermittler/klassenbuch_vermittler.py"), "--startseite"], { env: { ...process.env, VERMITTLER_INI: iniH } });
  const sp = fs.readFileSync(path.join(tmp, "haupt/Klassenbuch-oeffnen.html"), "utf8");
  check(sp.includes(`127.0.0.1:${PORT_H}`) && sp.includes(`127.0.0.1:${PORT_R}`), "Startseite ohne beide Adressen");
  const st = await page(PORT_H, "start");
  await st.goto("file://" + path.join(tmp, "haupt/Klassenbuch-oeffnen.html"));
  await st.waitForURL(`http://127.0.0.1:${PORT_H}/`, { timeout: 8000 });
  vh.kill(); await sleep(500);
  await st.goto("file://" + path.join(tmp, "haupt/Klassenbuch-oeffnen.html"));
  await st.waitForURL(`http://127.0.0.1:${PORT_R}/`, { timeout: 10000 });
  check(fs.readdirSync(path.join(tmp, "haupt/sicherungen")).some(f => f.endsWith(".zip")), "keine ZIP-Sicherung");
  // sauberes Ende beim Herunterfahren (SIGTERM wie von systemd): letzter Abgleich, Protokolldatei
  for (let i = 0; i < 40 && vh.exitCode === null; i++) await sleep(250);
  check(vh.exitCode === 0, "Vermittler endet bei SIGTERM nicht sauber: " + vh.exitCode);
  const prot = d => fs.readdirSync(path.join(tmp, d, "protokoll")).map(f => fs.readFileSync(path.join(tmp, d, "protokoll", f), "utf8")).join("");
  check(prot("haupt").includes("letzter Abgleich") && prot("haupt").includes("beendet"), "kein Protokoll beim Beenden");

  step("7");
  // 7) Kaltstart beim Hochfahren, IServ (Netz) noch nicht da: startet trotzdem mit lokaler Kopie und holt später auf
  dav.kill(); await sleep(800);
  const t7 = Date.now();
  const vh2 = start([path.join(ROOT, "vermittler/klassenbuch_vermittler.py")], { VERMITTLER_INI: iniH }, "haupt-kaltstart");
  await waitHttp(`http://127.0.0.1:${PORT_H}/api/lebt`, 60000);
  check(prot("haupt").includes("IServ noch nicht erreichbar"), "kein Hinweis auf fehlendes Netz");
  const a3 = await page(PORT_H, "SCH@kalt");
  await login(a3, "SCH", "Lehrer-Passwort-1");
  dav = startDav(); await sleep(1500);
  const statusH = path.join(DAV, "daten/klassenbuch/_vermittler/status-haupt.json");
  let nach = false;
  for (let i = 0; i < 60 && !nach; i++) { await sleep(1000); try { nach = JSON.parse(fs.readFileSync(statusH, "utf8")).seit >= t7; } catch { } }
  check(nach, "nach dem Kaltstart kein Abgleich mit IServ");
  vh2.kill();

  check(!errors.filter(e => !/Bitte neu anmelden|Failed to fetch/.test(e)).length, "Fehler im Browser: " + errors.join(" | "));
  console.log("OK – Vermittler: Einladung, Zwei-Faktor, Regeln, nur eigene Schüler:innen, Noten nur lokal, Reserve-PC, Nachreichen, Wartung, Löschlauf, Sperre, Startseite, sauberes Beenden, Kaltstart ohne Netz");
  await browser.close();
})().catch(e => { console.error("FEHLER:", e.message); for (const p of procs) if (p.out.trim()) console.error(`--- ${p.name} ---\n` + p.out.slice(-1500)); process.exitCode = 1; })
  .finally(async () => { for (const p of procs) try { p.kill(); } catch { } if (browser) await browser.close().catch(() => { }); });
