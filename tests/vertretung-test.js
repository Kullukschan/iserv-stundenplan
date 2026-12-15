// Browser-Test: Vertretungsplanung in der Stundenplanung, Export als Datei, Übernahme ins Klassenbuch.
// MÜL fehlt: eine Stunde vertritt eine freie Lehrkraft, eine entfällt. Danach sieht MÜL Entfall und Vertretung,
// die vertretende Lehrkraft hat die Stunde in „Mein Plan“ und kann sie dokumentieren.
// Ausführen: node tests/vertretung-test.js
const path = require("path");
const fs = require("fs");
const { chromium } = require("playwright");
const check = (cond, msg) => { if (!cond) throw new Error(msg); };
const PLANNER = "file://" + path.resolve(__dirname, "../stundenplan.html");
const APP = "file://" + path.resolve(__dirname, "../unterricht.html");
const PLAN = fs.readFileSync(path.resolve(__dirname, "fixtures/plan-beispiel.json"), "utf8");
const FAKE_FS = fs.readFileSync(path.resolve(__dirname, "unterricht-test.js"), "utf8").match(/const FAKE_FS = (\(\) => \{[\s\S]*?\n\});/)[1];

(async () => {
  const browser = await chromium.launch({ executablePath: process.env.CHROME_PATH || undefined });
  const errors = [];
  const watch = (p, n) => { p.on("pageerror", e => errors.push(n + ": " + e.message)); p.on("console", m => m.type() === "error" && errors.push(n + ": " + m.text())); p.on("dialog", d => d.accept()); };
  const plan = JSON.parse(PLAN);
  const mul = plan.teachers.find(t => t.short === "MÜL").id;
  const mulCourses = new Set(plan.courses.filter(c => c.teacherId === mul).map(c => c.id));
  const per = [0, 0, 0, 0, 0]; plan.lessons.filter(l => mulCourses.has(l.courseId)).forEach(l => per[l.day]++);
  const vday = per.findIndex(n => n >= 2); check(vday >= 0, "MÜL hat keinen Tag mit zwei Stunden");
  const now = new Date(); const mon = new Date(now); mon.setDate(now.getDate() - ((now.getDay() + 6) % 7)); mon.setHours(12);
  const vd = new Date(mon); vd.setDate(mon.getDate() + vday);
  const vdate = `${vd.getFullYear()}-${String(vd.getMonth() + 1).padStart(2, "0")}-${String(vd.getDate()).padStart(2, "0")}`;

  // 1) Stundenplanung: Abwesenheit, Vertretung, Entfall, Export
  const ctx = await browser.newContext({ viewport: { width: 1300, height: 950 }, acceptDownloads: true });
  const s = await ctx.newPage(); watch(s, "Planung");
  await s.addInitScript(t => localStorage.setItem("stundenplaner-v1", t), PLAN);
  await s.goto(PLANNER);
  await s.click(".tabs [data-tab=vp]");
  await s.fill("#vpDate", vdate); await s.dispatchEvent("#vpDate", "change");
  await s.selectOption("#vpPerson", mul); await s.fill("#vpReason", "krank"); await s.click("#vpAddAbs");
  check(await s.locator("#vpLessons tr.open").count() >= 2, "betroffene Stunden fehlen");
  const sel = s.locator("#vpLessons [data-vpsub]").first();
  const subId = await sel.locator("optgroup[label=frei] option").first().getAttribute("value");
  const subShort = plan.teachers.find(t => t.id === subId).short;
  await sel.selectOption(subId);
  await s.locator("#vpLessons tr.open [data-vpent]").first().click();
  const out = await s.textContent("#vpOut");
  check(out.includes(subShort) && out.includes("Entfall") && out.includes("MÜL"), "Vertretungsplan unvollständig");
  const [dl] = await Promise.all([s.waitForEvent("download"), s.click("#vpExport")]);
  check(dl.suggestedFilename() === `vertretung-${vdate}.json`, "Dateiname falsch: " + dl.suggestedFilename());
  const vtext = fs.readFileSync(await dl.path(), "utf8"), vobj = JSON.parse(vtext);
  check(vobj.app === "vertretung" && vobj.entries.length === 2 && !vtext.includes("krank"), "Exportdatei falsch oder enthält den Abwesenheitsgrund");
  check(!(await s.evaluate(() => localStorage.getItem("stundenplaner-v1"))).includes("krank"), "Abwesenheit landet in der Plandatei");

  // 2) Klassenbuch: Datei liegt im gemeinsamen Ordner
  const files = { "stundenplan-daten-2026-12-15.json": { text: PLAN, t: Date.now() }, [`vertretung-${vdate}.json`]: { text: vtext, t: Date.now() } };
  async function kb(short) {
    const c = await browser.newContext({ viewport: { width: 1300, height: 950 } });
    const p = await c.newPage(); watch(p, short);
    await p.addInitScript(`(${FAKE_FS})()`);
    await p.goto(APP);
    await p.evaluate(f => { window.__files = f; }, files);
    await p.evaluate(() => window.__klassenbuch.useDir(window.__fakeDir));
    const id = await p.evaluate(x => [...document.querySelectorAll("#meSel option")].find(o => o.textContent.startsWith(x)).value, short);
    await p.selectOption("#meSel", id);
    await p.click("[data-tab=me]");
    return p;
  }
  const m = await kb("MÜL");
  check(await m.locator("[data-tab=vp]").count() === 0, "Klassenbuch hat einen Reiter Vertretung");
  check(await m.locator(".card.click.cancelled").count() >= 1, "Entfall bei MÜL nicht sichtbar");
  check((await m.textContent("#meWrap")).includes("vertreten durch " + subShort), "Vertretung bei MÜL nicht sichtbar");
  const v = await kb(subShort);
  const sc = v.locator(".card.subcard");
  check(await sc.count() >= 1 && (await sc.first().textContent()).includes("Vertretung für MÜL"), "Vertretung erscheint nicht bei " + subShort);
  await sc.first().click();
  await v.fill("#fTopic", "Vertretungsstunde: Übungsblatt");
  await v.click("[data-act=allPresent]");
  check(!(await v.textContent("#docSheet")).includes("Bewertung"), "Vertretung kann Noten eintragen");
  await v.click("[data-act=finish]"); await v.click("#dlg [data-s=ok]");
  const saved = await v.evaluate(() => Object.values(JSON.parse(localStorage.getItem("unterricht-doku-v1")).docs).find(d => d.topic?.startsWith("Vertretungsstunde")));
  check(saved, "Vertretungsstunde nicht gespeichert");
  // Daten-Reiter zeigt den eingelesenen Tag
  await m.click("[data-tab=data]");
  check((await m.textContent("#vplanInfo")).includes(vdate.split("-").reverse().join(".")), "Vertretungsplan im Daten-Reiter nicht angezeigt");
  check(!errors.length, "Fehler im Browser: " + errors.join(" | "));
  console.log("OK – Vertretung: Planung → Datei → Klassenbuch");
  await browser.close();
})().catch(e => { console.error("FEHLER:", e.message); process.exit(1); });
