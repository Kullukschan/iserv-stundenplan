// Ende-zu-Ende-Test des Klassenbuch-Vermittlers mit echtem WebDAV-Server (wsgidav):
// Haupt- und Reserve-PC, Anmeldung mit Einladungscode, Schreibregeln, Abgleich zwischen den PCs,
// Nachreichen bei IServ-Ausfall, Wartungsplanung, Ruhezeit-Logik, Startseite.
// Voraussetzung: pip install wsgidav cheroot. Ausführen: node tests/vermittler-test.js
const path = require("path");
const fs = require("fs");
const os = require("os");
const { spawn, execFileSync } = require("child_process");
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
einladungscode = Schule2026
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
  async function login(p, k, pw, code) {
    await p.waitForSelector("#lgK");
    if (code) { await p.click('[data-lg="first"]'); }
    await p.fill("#lgK", k); await p.fill("#lgP", pw);
    if (code) { await p.fill("#lgP2", pw); await p.fill("#lgC", code); }
    await p.click('[data-lg="ok"]');
  }
  const api = (p, method, url, body) => p.evaluate(async ([m, u, b]) => { const r = await fetch(u, { method: m, body: b == null ? undefined : typeof b === "string" ? b : JSON.stringify(b), headers: { "Content-Type": "application/json" } }); return { status: r.status, text: await r.text() }; }, [method, url, body]);

  step("1");
  // 1) Haupt-PC: SCH legt mit Einladungscode einen Zugang an (falscher Code wird abgelehnt)
  const a = await page(PORT_H, "SCH");
  await login(a, "SCH", "Lehrer-Passwort-1", "falsch");
  await a.waitForSelector("#dlg .warn");
  check((await a.textContent("#dlg")).includes("Einladungscode"), "falscher Einladungscode nicht abgelehnt");
  await a.fill("#lgC", "Schule2026"); await a.fill("#lgP", "Lehrer-Passwort-1"); await a.fill("#lgP2", "Lehrer-Passwort-1");
  await a.click('[data-lg="ok"]');
  await a.waitForFunction(() => !document.querySelector("#dlg").open);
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

  step("3");
  // 3) Reserve-PC: MÜL meldet sich an und sieht nach dem Abgleich den Eintrag von SCH
  const b = await page(PORT_R, "MÜL");
  await login(b, "MÜL", "Mueller-Passwort-2", "Schule2026");
  await b.waitForFunction(() => !document.querySelector("#dlg").open, null, { timeout: 10000 })
    .catch(async () => { throw new Error("MÜL-Anmeldung hängt: " + await b.textContent("#dlg")); });
  await b.waitForFunction(() => document.querySelector("#meSel").value && document.querySelector("#meSel").disabled, null, { timeout: 15000 });
  let seen = false;
  for (let i = 0; i < 25 && !seen; i++) {
    await sleep(1500); await b.evaluate(() => window.__klassenbuch.syncNow());
    seen = await b.evaluate(() => JSON.stringify(JSON.parse(localStorage.getItem("unterricht-gemeinsam-v1") || "{}").SCH || {}).includes("Bruchrechnung"));
  }
  check(seen, "Reserve-PC liefert den Eintrag von SCH nicht");
  // SCH kann sich auch am Reserve-PC anmelden (Zugänge liegen im IServ-Ordner)
  const a2 = await page(PORT_R, "SCH@reserve");
  await login(a2, "SCH", "Lehrer-Passwort-1");
  await a2.waitForFunction(() => !document.querySelector("#dlg").open, null, { timeout: 5000 });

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

  step("6");
  // 6) Ruhezeit-Logik und Startseite
  const rz = execFileSync("python3", ["-c", `
import sys, datetime; sys.path.insert(0, ${JSON.stringify(path.join(ROOT, "vermittler"))})
import klassenbuch_vermittler as v
r = v.Ruhezeit("22:00-05:00"); d = lambda h, m: datetime.datetime(2026, 12, 15, h, m)
print(r.aktiv(d(23, 0)), r.aktiv(d(4, 59)), r.aktiv(d(5, 0)), r.aktiv(d(21, 59)), v.Ruhezeit("").aktiv(d(23, 0)))`]).toString().trim();
  check(rz === "True True False False False", "Ruhezeit falsch berechnet: " + rz);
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
  await a3.waitForFunction(() => !document.querySelector("#dlg").open, null, { timeout: 8000 });
  dav = startDav(); await sleep(1500);
  const statusH = path.join(DAV, "daten/klassenbuch/_vermittler/status-haupt.json");
  let nach = false;
  for (let i = 0; i < 60 && !nach; i++) { await sleep(1000); try { nach = JSON.parse(fs.readFileSync(statusH, "utf8")).seit >= t7; } catch { } }
  check(nach, "nach dem Kaltstart kein Abgleich mit IServ");
  vh2.kill();

  check(!errors.filter(e => !/Bitte neu anmelden|Failed to fetch/.test(e)).length, "Fehler im Browser: " + errors.join(" | "));
  console.log("OK – Vermittler: Anmeldung, Regeln, Reserve-PC, Nachreichen, Wartung, Ruhezeit, Startseite, sauberes Beenden, Kaltstart ohne Netz");
  await browser.close();
})().catch(e => { console.error("FEHLER:", e.message); for (const p of procs) if (p.out.trim()) console.error(`--- ${p.name} ---\n` + p.out.slice(-1500)); process.exitCode = 1; })
  .finally(async () => { for (const p of procs) try { p.kill(); } catch { } if (browser) await browser.close().catch(() => { }); });
