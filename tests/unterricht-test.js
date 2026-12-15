// Browser-Test für unterricht.html: Plan laden, Stunde dokumentieren (Entwurf → Zusammenfassung → Bestätigen),
// Wisch-Auswahl, Doppelstunde, gemeinsamer Ordner mit zwei Lehrkräften, Konflikte, Auswertung, Fachfarben.
// Ausführen: node tests/unterricht-test.js   (braucht Playwright und Chrome/Chromium; CHROME_PATH optional)
const path = require("path");
const fs = require("fs");
const { chromium } = require("playwright");
const check = (cond, msg) => { if (!cond) throw new Error(msg); };
const APP = "file://" + path.resolve(__dirname, "../unterricht.html");
const PLAN = path.resolve(__dirname, "fixtures/plan-beispiel.json");

// Nachgebauter Ordner (wie ein IServ-Gruppenordner), gemeinsam für mehrere Browser-Fenster
const FAKE_FS = () => {
  window.__files = window.__files || {};
  const dirH = prefix => ({
    kind: "directory", name: prefix || "Klassenbuch",
    async *entries() {
      const seen = new Set();
      for (const p of Object.keys(window.__files)) {
        if (!p.startsWith(prefix)) continue;
        const rest = p.slice(prefix.length), name = rest.split("/")[0];
        if (seen.has(name)) continue; seen.add(name);
        yield [name, rest.includes("/") ? dirH(prefix + name + "/") : fileH(prefix + name)];
      }
    },
    async getDirectoryHandle(name) { return dirH(prefix + name + "/"); },
    async getFileHandle(name, o = {}) {
      if (!(prefix + name in window.__files)) { if (!o.create) throw new DOMException("nicht da", "NotFoundError"); window.__files[prefix + name] = { text: "", t: Date.now() }; }
      return fileH(prefix + name);
    }
  });
  const fileH = p => ({
    kind: "file", name: p.split("/").pop(),
    async getFile() { const f = window.__files[p]; return { lastModified: f.t, text: async () => f.text }; },
    async createWritable() { let buf = ""; return { write: async s => { buf += s; }, close: async () => { window.__files[p] = { text: buf, t: Date.now() }; } }; }
  });
  window.__fakeDir = dirH("");
};

(async () => {
  const browser = await chromium.launch({ executablePath: process.env.CHROME_PATH || undefined });
  const errors = [];
  async function open(viewport = { width: 1300, height: 950 }) {
    const ctx = await browser.newContext({ viewport });
    const p = await ctx.newPage();
    p.on("pageerror", e => errors.push(e.message));
    p.on("console", m => m.type() === "error" && errors.push(m.text()));
    p.on("dialog", d => d.accept());
    await p.addInitScript(FAKE_FS);
    await p.goto(APP);
    return p;
  }
  async function login(p, short) {
    await p.setInputFiles("#filePlan", PLAN);
    await p.waitForSelector("#meSel option[value]:not([value=''])", { state: "attached" });
    const id = await p.evaluate(s => [...document.querySelectorAll("#meSel option")].find(o => o.textContent.startsWith(s)).value, short);
    await p.selectOption("#meSel", id);
    return id;
  }
  const p = await open();
  const sch = await login(p, "SCH");
  check(await p.locator(".card.click").count() > 0, "keine eigenen Stunden sichtbar");

  // Fachfarben: Deutsch rot getönt, Streifen rot
  const style = await p.locator(".card.click").first().getAttribute("style");
  check(/border-left:6px solid #e53935/.test(style), "Deutsch ist nicht rot: " + style);

  // Doppelstunde öffnen
  await p.locator(".card.click.dbl").first().click();
  await p.waitForSelector("#doc:not([hidden]) .tile");
  check(await p.locator("[data-mode=block].on").count() === 1, "Doppelstunde nicht als eine Doku voreingestellt");
  await p.fill("#fTopic", "Gedichtanalyse: Erlkönig");
  await p.fill("#fHw", "Strophe 3 deuten");

  const tiles = p.locator(".tile");
  const box = async i => { const b = await tiles.nth(i).boundingBox(); return { x: b.x + b.width / 2, y: b.y + b.height / 2 }; };
  async function swipe(from, to) {
    const a = await box(from), b = await box(to);
    await p.mouse.move(a.x, a.y); await p.mouse.down();
    await p.mouse.move(b.x, b.y, { steps: 12 }); await p.mouse.up();
  }
  await p.click("[data-tool=absent]");
  await swipe(0, 2);
  check(await p.locator(".tile.absent").count() === 3, "Wischen hat nicht drei Schüler als fehlend markiert");
  await swipe(1, 1);
  check(await p.locator(".tile.absent").count() === 2, "Antippen hebt nicht auf");
  await p.click("[data-tool=absent]");
  await swipe(4, 5);
  check(await p.locator(".tile.sel").count() === 2, "Markieren per Wischen klappt nicht");
  await p.click("[data-tool='tag:stoert']");
  check((await tiles.nth(4).textContent()).includes("🗣️"), "Auffälligkeit fehlt auf der Kachel");
  await swipe(6, 6);
  await p.click("[data-tool=late]");
  await p.click("#dlg [data-m='15']");
  check((await tiles.nth(6).textContent()).includes("V 15′"), "Verspätung mit Minuten fehlt");
  await p.click("[data-act=allPresent]");

  // Noch nichts gespeichert: nur Entwurf
  check(await p.evaluate(() => Object.keys(JSON.parse(localStorage.getItem("unterricht-doku-v1")).docs).length) === 0, "vor dem Bestätigen schon gespeichert");
  // Zusammenfassung öffnen, einen Eintrag korrigieren: das erste fehlende Kind war nur in der 1. Stunde weg
  await p.click("[data-act=finish]");
  await p.waitForSelector("#dlg[open] .sum");
  const firstAbsent = await tiles.nth(0).getAttribute("data-sid");
  await p.screenshot({ path: path.resolve(__dirname, "../tmp-zusammenfassung.png") });
  await p.click(`#dlg [data-sumstudent="${firstAbsent}"]`);
  const partBoxes = p.locator("#dlg [data-part]");
  check(await partBoxes.count() >= 2, "Stunden der Doppelstunde nicht einzeln wählbar");
  for (let i = 1; i < await partBoxes.count(); i++) await partBoxes.nth(i).uncheck();
  await p.click("#dlg [data-e=ok]");
  check((await p.textContent("#dlg")).includes("nur 2. Std."), "Korrektur nicht in der Zusammenfassung: " + (await p.textContent("#dlg")).slice(0, 300));
  await p.click("#dlg [data-s=ok]");
  check((await p.locator(".card.click.dbl").first().textContent()).includes("✅"), "Status ✅ fehlt");

  // Wieder öffnen, ändern, verwerfen: alter Stand bleibt
  await p.locator(".card.click.dbl").first().click();
  await p.fill("#fTopic", "Falsch");
  await p.click("[data-act=finish]");
  check((await p.textContent("#dlg")).includes("geändert"), "Änderung nicht markiert");
  await p.click("#dlg [data-s=drop]");
  const topic = await p.evaluate(() => Object.values(JSON.parse(localStorage.getItem("unterricht-doku-v1")).docs)[0].topic);
  check(topic === "Gedichtanalyse: Erlkönig", "Verwerfen hat nicht verworfen: " + topic);

  // Sozialform und Leistungsnachweis
  await p.locator(".card.click.dbl").first().click();
  await p.click("[data-social=GA]"); await p.click("[data-social=UG]"); await p.click("[data-exam=Test]");
  await p.click("[data-act=finish]");
  const sozSum = await p.textContent("#dlg");
  check(sozSum.includes("Gruppenarbeit, Unterrichtsgespräch") && sozSum.includes("📝 Test"), "Sozialform/Test nicht in der Zusammenfassung");
  await p.click("#dlg [data-s=ok]");

  // Entfall: andere Stunde, vorher ein Kind als fehlend markiert
  const single = p.locator(".card.click:not(.dbl)").first();
  await single.click();
  await p.click("[data-tool=absent]"); await p.locator("#matrix .tile").first().click(); await p.click("[data-tool=absent]");
  await p.click("[data-act=cancelLesson]");
  check((await p.textContent("#dlg")).includes("werden dabei entfernt"), "Hinweis auf entfernte Einträge fehlt");
  await p.click('#dlg [data-cr="Sonstiges"]'); await p.click('#dlg [data-cr="__ok"]');
  check(await p.locator("#dlg[open]").count() === 1, "Sonstiges ohne Begründung angenommen");
  await p.fill("#crText", "Wandertag"); await p.click('#dlg [data-cr="__ok"]');
  check(await p.locator(".cancelbox").count() === 1 && await p.locator("#matrix").count() === 0, "Entfall-Ansicht fehlt oder Anwesenheit noch sichtbar");
  await p.click("[data-act=finish]");
  check((await p.textContent("#dlg")).includes("Sonstiges: Wandertag"), "Entfall nicht in der Zusammenfassung");
  await p.click("#dlg [data-s=ok]");
  check(await p.locator(".card.click.cancelled").count() === 1 && (await p.locator(".card.click.cancelled").textContent()).includes("🚫"), "Karte zeigt den Entfall nicht");
  const cdoc = await p.evaluate(() => Object.values(JSON.parse(localStorage.getItem("unterricht-doku-v1")).docs).find(d => d.cancel));
  check(cdoc && !Object.keys(cdoc.att).length, "Entfall: Anwesenheit nicht geleert");

  // Bericht: Kurs, Zeitraum Schuljahr, Fehlstunden je Schüler:in (ein Kind 3 Stunden, eins nur 1)
  await p.click("[data-tab=stats]");
  const courseId = await p.evaluate(() => Object.values(JSON.parse(localStorage.getItem("unterricht-doku-v1")).docs)[0].courseId);
  await p.click("[data-rk=course]");
  await p.selectOption("#repSel", courseId);
  await p.click("[data-rp=year]");
  const leadCol = await p.locator("#report .bars tr.click td:nth-child(4)").allTextContents();
  const abs = leadCol.map(t => t.trim()).filter(Boolean).sort();
  check(abs.join(",") === "1,3", "Fehlstunden im Bericht falsch: " + abs.join(","));
  // nur Auffälligkeit „Stört“: zwei Einträge
  await p.click("[data-act=repNone]");
  await p.click("label.chip:has([data-cat='tag:stoert'])");
  check((await p.textContent("#report")).includes("Einzelne Einträge (2)"), "Filter auf „Stört“ wirkt nicht");
  // Themen
  await p.click("label.chip:has([data-cat=topics])");
  check((await p.textContent("#report")).includes("Gedichtanalyse"), "Kursheft zeigt Thema nicht");
  // Komplettansicht eines Kindes über Klick auf den Namen
  await p.click("[data-act=repAll]");
  await p.locator("#report tr.click").first().click();
  check(await p.locator("#repKind [data-rk=student].on").count() === 1, "Einzelübersicht nicht geöffnet");
  check((await p.textContent("#report")).includes("Nach Fach"), "Einzelübersicht ohne Fachtabelle");
  await p.emulateMedia({ media: "print" });
  await p.pdf({ path: path.resolve(__dirname, "../tmp-bericht.pdf"), format: "A4" });
  await p.emulateMedia({ media: "screen" });
  await p.click("[data-rk=class]");
  await p.screenshot({ path: path.resolve(__dirname, "../tmp-bericht.png"), fullPage: true });

  // Reihenübersicht für den Kurs: höchstens 2 Seiten
  await p.click("[data-rk=reihe]");
  await p.selectOption("#repSel", "c:" + courseId);
  await p.click("[data-rp=year]");
  const rt = await p.textContent("#report");
  check(rt.includes("Reihenübersicht") && rt.includes("Gedichtanalyse") && rt.includes("📝 Test") && rt.includes("Gruppenarbeit"), "Reihenübersicht unvollständig");
  check(await p.locator("#report .reihetab .ab").count() > 0, "Reihenübersicht zeigt keine Fehlenden");
  await p.emulateMedia({ media: "print" });
  const rpdf = await p.pdf({ path: path.resolve(__dirname, "../tmp-reihe.pdf"), format: "A4" });
  await p.emulateMedia({ media: "screen" });
  const pages = (rpdf.toString("latin1").match(/\/Type\s*\/Page[^s]/g) || []).length;
  check(pages >= 1 && pages <= 2, "Reihenübersicht hat " + pages + " Seiten");
  await p.click("[data-rk=course]");

  // Gemeinsamer Ordner: SCH verbindet, Datei SCH.json entsteht
  await p.evaluate(() => window.__klassenbuch.useDir(window.__fakeDir));
  let files = await p.evaluate(() => window.__files);
  check(files["klassenbuch/SCH.json"], "eigene Datei nicht geschrieben: " + Object.keys(files));
  // Plandatei in den Ordner legen; zweite Lehrkraft (MÜL) an einem anderen Gerät
  files["stundenplan-daten-2026-12-15.json"] = { text: fs.readFileSync(PLAN, "utf8"), t: Date.now() };
  const q = await open();
  await q.evaluate(f => { window.__files = f; }, files);
  await q.evaluate(() => window.__klassenbuch.useDir(window.__fakeDir));
  check(await q.evaluate(() => !!JSON.parse(localStorage.getItem("unterricht-plan-v1"))), "Plandatei aus dem Ordner nicht übernommen");
  const mue = await q.evaluate(() => [...document.querySelectorAll("#meSel option")].find(o => o.textContent.startsWith("MÜL")).value);
  await q.selectOption("#meSel", mue);
  await q.evaluate(() => window.__klassenbuch.syncNow());
  // MÜL sieht den Eintrag von SCH in der Klasse (nur lesend)
  await q.click("[data-tab=others]"); await q.click("[data-kind=class]");
  const clsId = await q.evaluate(cid => JSON.parse(localStorage.getItem("unterricht-plan-v1")).courses.find(c => c.id === cid).classIds[0], courseId);
  await q.selectOption("#otherSel", clsId);
  const day = await q.evaluate(() => JSON.parse(localStorage.getItem("unterricht-gemeinsam-v1")).SCH.docs);
  const date = Object.values(day)[0].date;
  // zur richtigen Woche
  for (let i = 0; i < 3 && !(await q.locator("#otherWrap [data-ro]").count()); i++) await q.click("#otherWrap [data-act=nextWeek]");
  check(await q.locator("#otherWrap [data-ro]").count() > 0, "Eintrag von SCH für MÜL nicht sichtbar (" + date + ")");
  await q.locator("#otherWrap [data-ro]").first().click();
  check((await q.textContent("#dlg")).includes("Gedichtanalyse"), "Klassenbuch-Eintrag zeigt Thema nicht");
  await q.click("#dlg [data-x]");
  // MÜL schreibt nur MÜL.json; SCH.json bleibt unverändert
  const schBefore = (await q.evaluate(() => window.__files["klassenbuch/SCH.json"].text));
  await q.click("[data-tab=me]");
  await q.locator(".card.click").first().click();
  await q.fill("#fTopic", "Bruchrechnung");
  await q.click("[data-act=allPresent]");
  await q.click("[data-act=finish]"); await q.click("#dlg [data-s=ok]");
  await q.evaluate(() => window.__klassenbuch.syncNow());
  files = await q.evaluate(() => window.__files);
  check(files["klassenbuch/MÜL.json"] && JSON.parse(files["klassenbuch/MÜL.json"].text).owner === "MÜL", "MÜL.json fehlt");
  check(files["klassenbuch/SCH.json"].text === schBefore, "fremde Datei wurde verändert");

  // Konflikt: MÜL nimmt ein Kind aus der Klasse von SCH zusätzlich in einen gleichzeitigen Kurs auf
  const conflict = await q.evaluate(([cid]) => {
    const pl = JSON.parse(localStorage.getItem("unterricht-plan-v1"));
    const slot = l => pl.departments.find(d => d.id === l.deptId).days[l.day].find(s => s.id === l.slotId);
    const mueId = pl.teachers.find(t => t.short === "MÜL").id;
    const t = l => { const s = slot(l); return [l.day, s.from, s.to]; };
    const band = new Set(pl.bands.flatMap(b => b.members));
    for (const a of pl.lessons) for (const b of pl.lessons) {
      const ca = pl.courses.find(c => c.id === a.courseId), cb = pl.courses.find(c => c.id === b.courseId);
      if (ca.teacherId !== mueId || cb.teacherId === mueId || band.has(ca.id) || band.has(cb.id)) continue;
      const [da, fa, ta] = t(a), [db, fb, tb] = t(b);
      if (da === db && fa < tb && fb < ta && !ca.classIds.some(x => cb.classIds.includes(x))) return { mine: ca.id, other: cb.id, sid: pl.students.find(s => cb.classIds.includes(s.classId)).id };
    }
  }, [courseId]);
  check(conflict, "kein gleichzeitiger Kurs im Beispielplan gefunden");
  await q.click("[data-tab=conf]");
  await q.evaluate(id => document.dispatchEvent(new CustomEvent("x")), 0);
  await q.evaluate(id => { const b = document.createElement("button"); b.dataset.memberscourse = id; document.body.append(b); b.click(); b.remove(); }, conflict.mine);
  const name = await q.evaluate(c => { const pl = JSON.parse(localStorage.getItem("unterricht-plan-v1")); const s = pl.students.find(x => x.id === c.sid); return `${s.name} (${pl.classes.find(k => k.id === s.classId).name})`; }, conflict);
  await q.fill("#memAdd", name); await q.click("#dlg [data-m=add]"); await q.click("#dlg [data-m=ok]");
  await q.click("[data-tab=conf]");
  check(await q.locator(".conf.open").count() >= 1, "Konflikt nicht erkannt");
  check(await q.isVisible("#confBadge"), "Konflikt-Zähler fehlt");
  await q.screenshot({ path: path.resolve(__dirname, "../tmp-konflikt.png") });
  while (await q.locator(".conf.open").count()) {
    await q.locator(`.conf.open [data-choice="${conflict.mine}"]`).first().click();
    await q.fill("#resText", "Förderkurs statt Regelunterricht");
    await q.click("#dlg [data-r=ok]");
  }
  // Das Kind steht danach nicht mehr in der Liste des anderen Kurses
  check(await q.evaluate(c => !document.querySelector(".conf.open"), conflict), "noch offen");
  check(await q.locator(".conf.open").count() === 0, "Konflikt nicht gelöst");
  check((await q.textContent("#confWrap")).includes("gehört zu"), "Lösung nicht protokolliert");

  // Übrige Pläne und Handy-Ansicht
  await p.click("[data-tab=others]");
  check(await p.locator("#otherWrap .card").count() > 0, "Lehrkraft-Plan leer");
  await p.click("[data-kind=student]");
  await p.locator("[data-pickcourse]").first().click();
  check(await p.locator("[data-pickstudent]").count() > 5, "Schülerliste des Kurses fehlt");
  check(await p.locator("#otherWrap .card").count() > 0, "Schüler-Plan leer");

  const m = await open({ width: 390, height: 844 });
  await m.evaluate(s => localStorage.setItem("unterricht-ich", s), sch);
  await m.reload();
  await m.setInputFiles("#filePlan", PLAN);
  await m.waitForTimeout(300);
  check(await m.locator(".week .col.show").count() === 1, "Handy zeigt nicht einen Tag");
  await m.screenshot({ path: path.resolve(__dirname, "../tmp-handy.png") });

  check(!errors.length, "Fehler im Browser: " + errors.join(" | "));

  // Fachfarben in beiden Programmen identisch
  const block = f => { const s = fs.readFileSync(path.resolve(__dirname, "..", f), "utf8"); return s.slice(s.indexOf("// ==== Fachfarben"), s.indexOf("// ==== Ende Fachfarben")); };
  check(block("unterricht.html") === block("stundenplan.html") && block("unterricht.html").length > 100, "Fachfarben in stundenplan.html und unterricht.html unterschiedlich");

  console.log("OK – alle Prüfungen bestanden");
  await browser.close();
})().catch(e => { console.error("FEHLER:", e.message); process.exit(1); });
