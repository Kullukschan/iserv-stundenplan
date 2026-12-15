// Browser-Test für Schlüssel, Rollen, verschlüsselte Noten, Freigaben, Klassenleitung, Krankmeldungen und Arbeitsblatt-Import.
// Drei Lehrkräfte an einem gemeinsamen (nachgebauten) Ordner: SCH (Admin), MÜL (Lehrkraft), KRA (Klassenleitung).
// Ausführen: node tests/sicherheit-test.js
const path = require("path");
const fs = require("fs");
const { chromium } = require("playwright");
const check = (cond, msg) => { if (!cond) throw new Error(msg); };
const APP = "file://" + path.resolve(__dirname, "../unterricht.html");
const PLAN = fs.readFileSync(path.resolve(__dirname, "fixtures/plan-beispiel.json"), "utf8");
const FAKE_FS = fs.readFileSync(path.resolve(__dirname, "unterricht-test.js"), "utf8").match(/const FAKE_FS = (\(\) => \{[\s\S]*?\n\});/)[1];

(async () => {
  const browser = await chromium.launch({ executablePath: process.env.CHROME_PATH || undefined });
  const errors = [];
  let files = { "stundenplan-daten-2026-12-15.json": { text: PLAN, t: Date.now() } };
  async function open(short) {
    const ctx = await browser.newContext({ viewport: { width: 1300, height: 950 } });
    const p = await ctx.newPage();
    p.answers = [];
    p.on("pageerror", e => errors.push(short + ": " + e.message));
    p.on("console", m => m.type() === "error" && errors.push(short + ": " + m.text()));
    p.on("dialog", d => { const v = p.answers.length ? p.answers.shift() : d.defaultValue(); return d.type() === "prompt" ? d.accept(String(v)) : d.accept(); });
    await p.addInitScript(`(${FAKE_FS})()`);
    await p.goto(APP);
    await p.evaluate(f => { window.__files = f; }, files);
    await p.evaluate(() => window.__klassenbuch.useDir(window.__fakeDir));
    const id = await p.evaluate(s => [...document.querySelectorAll("#meSel option")].find(o => o.textContent.startsWith(s)).value, short);
    await p.selectOption("#meSel", id);
    await sync(p);
    p.short = short;
    return p;
  }
  // Ordnerinhalt zwischen den Geräten weiterreichen
  async function sync(p) { await p.evaluate(f => { window.__files = f; }, files); await p.evaluate(() => window.__klassenbuch.syncNow()); files = await p.evaluate(() => window.__files); }
  async function newKey(p, pw) {
    await p.click("[data-tab=data]");
    await p.click("#keysWrap [data-act=newKey]");
    await p.fill("#pw1", pw); await p.fill("#pw2", pw); await p.click("#dlg [data-p=ok]");
    await p.waitForFunction(() => document.querySelector("#syncState").textContent.includes("🔓"));
    await sync(p);
  }

  const a = await open("SCH");
  await newKey(a, "Admin-Passwort-123");
  /* confirm */
  await a.click("#keysWrap [data-act=initRoles]");
  await a.waitForSelector("#keysWrap table");
  await sync(a);
  check(files["klassenbuch/rollen.json"], "Rollenliste nicht geschrieben");
  check(files["klassenbuch/schluessel/SCH.json"] && !files["klassenbuch/schluessel/SCH.json"].text.includes('"d"'), "privater Schlüssel liegt unverschlüsselt im Ordner");

  const m = await open("MÜL");
  await newKey(m, "Mueller-Passwort-1");
  const k = await open("KRA");
  await newKey(k, "Kraus-Passwort-12");

  // Admin bestätigt Schlüssel und vergibt Klassenleitung
  await sync(a); await a.click("[data-tab=me]"); await a.click("[data-tab=data]");
  for (const s of ["MÜL", "KRA"]) { /* confirm */ await a.click(`[data-confirmkey="${s}"]`); }
  const schCourse = await a.evaluate(() => { const d = JSON.parse(localStorage.getItem("unterricht-plan-v1")); const t = d.teachers.find(x => x.short === "SCH").id; return d.courses.find(c => c.teacherId === t); });
  const klName = await a.evaluate(() => JSON.parse(localStorage.getItem("unterricht-plan-v1")).classes.map(c => c.name).join(", "));
  await a.fill('[data-klc="KRA"]', klName); await a.dispatchEvent('[data-klc="KRA"]', "change");
  await a.check('[data-role="vp"][data-rp="KRA"]');
  await a.click("[data-act=saveRoles]");
  await sync(a);
  for (const p of [m, k]) await sync(p);
  check(await m.evaluate(() => JSON.parse(localStorage.getItem("unterricht-geprueft-v1"))["SCH"] === true), "Unterschrift von SCH bei MÜL nicht gültig");
  check(await k.locator("#klTabBtn:not([hidden])").count() === 1, "KRA sieht den Reiter Klassenleitung nicht");

  // MÜL: Noten in einer Stunde eintragen (Note wählen, über Namen ziehen)
  await m.click("[data-tab=me]");
  await m.locator(".card.click").first().click();
  // Anwesenheit: Kind 4 fehlt unentschuldigt, Kind 5 fehlt entschuldigt
  const mt = m.locator("#matrix .tile");
  await m.click("[data-tool=absent]"); await mt.nth(3).click(); await mt.nth(4).click();
  await m.click("[data-tool=excused]"); await mt.nth(4).click(); await m.click("[data-tool=excused]");
  m.answers.push("Mündlich", "Referat");
  await m.click("[data-act=gNewHere]");
  await m.click('[data-gtool="2"]');
  const g = m.locator("#gmatrix .tile");
  const box = async i => { const b = await g.nth(i).boundingBox(); return { x: b.x + b.width / 2, y: b.y + b.height / 2 }; };
  const s0 = await box(0), s2 = await box(2);
  await m.mouse.move(s0.x, s0.y); await m.mouse.down(); await m.mouse.move(s2.x, s2.y, { steps: 10 }); await m.mouse.up();
  check(await m.locator("#gmatrix .tile .gr", { hasText: "2" }).count() === 3, "Wischen hat nicht drei Noten gesetzt");
  check(await g.nth(3).getAttribute("data-gsid") === await mt.nth(3).getAttribute("data-sid"), "Notenmatrix hat eine andere Reihenfolge");
  // Abwesende bekommen keine Note
  await g.nth(3).click(); await g.nth(4).click();
  check(!(await g.nth(3).locator(".gr").textContent()).trim() && !(await g.nth(4).locator(".gr").textContent()).trim(), "Abwesende haben eine Note bekommen");
  // ⊘ 6 nur bei unentschuldigtem Fehlen
  await m.click('[data-gtool="uF"]');
  await g.nth(3).click(); await g.nth(4).click(); await g.nth(0).click();
  check((await g.nth(3).locator(".gr").textContent()).includes("⊘ 6"), "⊘ 6 bei unentschuldigtem Fehlen nicht gesetzt");
  check(!(await g.nth(4).locator(".gr").textContent()).trim(), "⊘ 6 bei entschuldigtem Fehlen gesetzt");
  check((await g.nth(0).locator(".gr").textContent()).trim() === "2", "⊘ 6 bei einem anwesenden Kind gesetzt");
  // Vorschläge für mündliche Noten: 5 anwesende Kinder ohne Note in dieser Stunde
  await m.click("[data-act=gSuggest]");
  const sug = m.locator("#gmatrix .tile.sugg");
  const nSug = await sug.count(), elig = await m.locator("#gmatrix .tile:not(.gone)").evaluateAll(ts => ts.filter(t => !t.querySelector(".gr").textContent.trim()).length);
  check(nSug === Math.min(5, elig) && nSug > 0, `Vorschlag hat ${nSug} statt ${Math.min(5, elig)} Kinder`);
  check(await m.locator("#gmatrix .tile.sugg.gone").count() === 0, "Abwesende wurden vorgeschlagen");
  check((await m.textContent(".sugg-box")).includes("Vorschlag"), "Vorschlagsbox fehlt");
  // Gewichtung: Kinder ohne bisherige mündliche Noten kommen fast immer dran
  const fair = await m.evaluate(() => {
    const { suggestOral, lessonPres, membersOf, cur } = window.__klassenbuch;
    const mem = membersOf(cur().block.c).filter(s => lessonPres(s.id) === "da"), few = mem.slice(-2).map(s => s.id);
    const book = { scale: "noten", weights: {}, cols: [], marks: {}, notes: {} };
    for (let i = 0; i < 3; i++) { const id = "t" + i; book.cols.push({ id, date: "2026-11-0" + (i + 1), type: "Mündlich" }); book.marks[id] = Object.fromEntries(mem.filter(s => !few.includes(s.id)).map(s => [s.id, "2"])); }
    let hits = 0; for (let r = 0; r < 100; r++) { const sg = suggestOral(book, mem); hits += few.filter(x => sg.includes(x)).length; }
    return hits / 200;
  });
  check(fair > 0.9, "Kinder ohne mündliche Note werden zu selten vorgeschlagen: " + fair);
  // Nachträglich als fehlend markiert: die Note wird in der Zusammenfassung als „wird entfernt“ gezeigt
  await m.click("[data-tool=absent]"); await mt.nth(1).click(); await m.click("[data-tool=absent]");
  check(await g.nth(1).evaluate(e => e.classList.contains("gbad")), "Note einer fehlenden Person nicht markiert");
  await m.click("[data-act=finish]");
  const sumText = await m.textContent("#dlg");
  check(sumText.includes("Bewertung") && sumText.includes("⊘ 6") && sumText.includes("wird entfernt"), "Noten fehlen in der Zusammenfassung");
  await m.click("#dlg [data-s=ok]");
  await m.waitForTimeout(500);
  await sync(m);
  const mf = JSON.parse(files["klassenbuch/MÜL.json"].text);
  const gk = Object.keys(mf.grades)[0];
  check(gk && mf.grades[gk].sealed.keys["MÜL"] && mf.grades[gk].sealed.keys["SCH"] && !mf.grades[gk].sealed.keys["KRA"], "Noten nicht für MÜL und Admin verschlüsselt");
  check(!JSON.stringify(mf.grades).includes("Referat"), "Noten liegen im Klartext in der Datei");
  check(mf.sig, "MÜL-Datei nicht unterschrieben");
  // Notenübersicht bei MÜL
  await m.click("[data-tab=grades]");
  await m.selectOption("#gSel", gk);
  check((await m.textContent("#gradesWrap")).includes("Mündlich"), "Notenübersicht zeigt die Bewertung nicht");
  check(await m.locator("td.gcell", { hasText: "⊘ 6" }).count() === 1 && await m.locator("td.gcell", { hasText: /^2$/ }).count() === 2, "Notenübersicht: ⊘ 6 oder entfernte Note falsch");
  await m.locator("td.gcell", { hasText: "⊘ 6" }).click();
  check(await m.locator('#dlg [data-gv="2"][disabled]').count() === 1, "Notendialog erlaubt eine Note bei Fehlen");
  await m.click('#dlg [data-gv="__keep"]');

  // Arbeitsblatt-Import: zwei Ergebnis-PDFs
  const names = await m.evaluate(() => [...document.querySelectorAll(".gtable tr td:first-child")].slice(0, 2).map(td => td.textContent));
  const pdfs = [];
  for (const [i, n] of names.entries()) {
    const pp = await browser.newPage();
    await pp.setContent(`<html><head><title>AB7_${n}</title></head><body style="font-family:Arial"><h1>Auswertung</h1><p>Name: ${n}</p><div><b>${7 - i * 3}</b> richtig</div><div><b>${2 + i * 3}</b> falsch</div></body></html>`);
    const f = path.resolve(__dirname, `../tmp-AB7_${n}.pdf`); await pp.pdf({ path: f }); pdfs.push(f); await pp.close();
  }
  await m.click("[data-act=gImport]");
  await m.setInputFiles("#wsFiles", pdfs);
  await m.waitForSelector("#dlg select[data-f=sid]");
  const sel = await m.$$eval("#dlg select[data-f=sid]", s => s.map(x => x.value));
  check(sel.every(Boolean), "Namen aus den PDFs nicht zugeordnet");
  const gradesSuggested = await m.$$eval("#dlg select[data-f=grade]", s => s.map(x => x.value));
  check(gradesSuggested.join(",") === "3,5", "Notenvorschlag falsch: " + gradesSuggested);
  await m.click("#dlg [data-w=ok]");
  await m.waitForTimeout(300);
  check((await m.textContent("#gradesWrap")).includes("AB7"), "Import-Spalte fehlt");
  pdfs.forEach(f => fs.unlinkSync(f));
  await sync(m);

  // KRA kann die Noten von MÜL nicht lesen
  await sync(k); await k.click("[data-tab=grades]");
  check(!(await k.textContent("#gradesWrap")).includes("Referat"), "KRA sieht Noten von MÜL");
  // Admin gibt die Noten von MÜL für KRA frei
  await sync(a); await a.click("[data-tab=me]"); await a.click("[data-tab=data]");
  await a.click("[data-act=grantNew]");
  await a.selectOption("#grTo", "KRA");
  await a.click("#dlg [data-gr=ok]");
  await sync(a); await sync(k);
  await k.click("[data-tab=me]"); await k.click("[data-tab=grades]");
  const opts = await k.$$eval("#gSel option", o => o.map(x => x.textContent));
  check(opts.some(o => o.includes("von MÜL")), "Freigabe kommt bei KRA nicht an: " + opts);

  // SCH dokumentiert eine Stunde mit fehlendem Kind; KRA (Klassenleitung) entschuldigt
  await a.click("[data-tab=me]");
  await a.locator(".card.click").first().click();
  await a.click("[data-tool=absent]");
  await a.locator("#matrix .tile").first().click();
  const absentSid = await a.locator("#matrix .tile").first().getAttribute("data-sid");
  await a.click("[data-act=finish]"); await a.click("#dlg [data-s=ok]");
  await a.waitForTimeout(300); await sync(a); await sync(k);
  await k.click("[data-tab=kl]");
  const absClass = await k.evaluate(sid => JSON.parse(localStorage.getItem("unterricht-plan-v1")).students.find(s => s.id === sid).classId, absentSid);
  await k.selectOption("#klClass", absClass);
  await k.fill("#klFrom", "2026-01-01"); await k.dispatchEvent("#klFrom", "change");
  await k.fill("#klTo", "2027-12-31"); await k.dispatchEvent("#klTo", "change");
  const excBtn = k.locator(`[data-klexc$="|${absentSid}"]`).first();
  check(await excBtn.count() === 1, "Klassenleitung sieht die Fehlstunde nicht");
  await excBtn.click();
  await sync(k); await sync(a);
  const exc = await a.evaluate(sid => { const d = JSON.parse(localStorage.getItem("unterricht-doku-v1")); return Object.keys(d.docs); }, absentSid);
  await a.click("[data-tab=stats]"); await a.click("[data-rk=student]"); await a.selectOption("#repSel", absentSid); await a.click("[data-rp=year]");
  check((await a.textContent("#report")).includes("entschuldigt"), "Entschuldigung der Klassenleitung wirkt nicht bei SCH");
  // Fälschung: jemand ändert KRA.json ohne Unterschrift → wird ignoriert
  const kf = JSON.parse(files["klassenbuch/KRA.json"].text);
  for (const o of Object.values(kf.over)) o.att = { st: "late", min: 99, exc: true };
  files["klassenbuch/KRA.json"] = { text: JSON.stringify(kf), t: Date.now() };
  await sync(a);
  check(await a.evaluate(() => JSON.parse(localStorage.getItem("unterricht-geprueft-v1"))["KRA"] === false), "veränderte Datei nicht erkannt");
  await a.click("[data-tab=me]"); await a.click("[data-tab=stats]");
  check(!(await a.textContent("#report")).includes("99"), "gefälschter Eintrag wird übernommen");
  await sync(k); // KRA schreibt ihre Datei neu und unterschrieben
  files = await k.evaluate(() => window.__files);

  // Krankmeldung durch die Klassenleitung → in der Stunde vorgemerkt
  await k.click("[data-tab=me]"); await k.click("[data-tab=kl]");
  const sickStudent = await k.evaluate(([cid, sid]) => { const d = JSON.parse(localStorage.getItem("unterricht-plan-v1")); const s = d.students.find(x => x.classId === cid && x.id !== sid); return `${s.name} (${d.classes.find(c => c.id === cid).name})|${s.id}`; }, [absClass, absentSid]);
  const [label, sickSid] = sickStudent.split("|");
  await k.fill("#sickName", label);
  await k.fill("#sickFrom", "2026-01-01"); await k.fill("#sickTo", "2027-12-31");
  await k.click("[data-act=sickAdd]");
  await sync(k); await sync(a);
  await a.click("[data-tab=me]");
  await a.locator(".card.click").first().click();
  const tile = a.locator(`#matrix .tile[data-sid="${sickSid}"]`);
  check(await tile.count() === 1, "krank gemeldetes Kind nicht im Kurs");
  check((await tile.textContent()).includes("🤒"), "Krankmeldung nicht sichtbar");
  await a.click("[data-act=finish]").catch(() => { });
  if (await a.locator("#dlg[open]").count()) await a.click("#dlg [data-s=drop]");
  // in einer noch nicht dokumentierten Stunde ist das Kind schon als entschuldigt fehlend vorgemerkt
  const cards = a.locator(".card.click");
  for (let i = 1; i < await cards.count(); i++) {
    await cards.nth(i).click();
    const t2 = a.locator(`#matrix .tile[data-sid="${sickSid}"]`);
    const found = await t2.count();
    if (found) { check(await t2.evaluate(e => e.classList.contains("absent")), "Krankmeldung nicht als fehlend vorgemerkt"); i = 999; }
    await a.click("[data-act=finish]");
    if (await a.locator("#dlg[open]").count()) await a.click("#dlg [data-s=drop]");
    if (i === 999) break;
  }
  // Vertretungsplanung: nur KRA (Rolle) sieht den Bereich; MÜL fehlt, eine Stunde vertritt SCH, eine entfällt
  await sync(k); await sync(m); await sync(a);
  await k.click("[data-tab=me]");
  check(await k.locator("#vpTabBtn:not([hidden])").count() === 1, "Vertretungsplanung sieht den Reiter nicht");
  await m.click("[data-tab=me]");
  check(await m.locator("#vpTabBtn:not([hidden])").count() === 0, "normale Lehrkraft sieht den Reiter Vertretung");
  // Tag dieser Woche, an dem MÜL mindestens zwei Stunden hat
  const vday = await k.evaluate(() => { const d = JSON.parse(localStorage.getItem("unterricht-plan-v1")); const t = d.teachers.find(x => x.short === "MÜL").id; const cs = new Set(d.courses.filter(c => c.teacherId === t).map(c => c.id)); const n = [0, 0, 0, 0, 0]; d.lessons.filter(l => cs.has(l.courseId)).forEach(l => n[l.day]++); return n.findIndex(x => x >= 2); });
  check(vday >= 0, "MÜL hat keinen Tag mit zwei Stunden");
  const mon = new Date("2026-12-14T12:00"); const vdate = new Date(mon.getTime() + vday * 864e5).toISOString().slice(0, 10);
  await k.click("[data-tab=vp]");
  await k.fill("#vpDate", vdate); await k.dispatchEvent("#vpDate", "change");
  await k.selectOption("#stPerson", "MÜL"); await k.fill("#stFrom", vdate); await k.fill("#stTo", vdate); await k.fill("#stNote", "krank");
  await k.click("[data-act=staffAdd]");
  await k.waitForSelector("#vpWrap .vptab");
  const rowsN = await k.locator("#vpWrap .vptab tr.open").count();
  check(rowsN >= 2, "betroffene Stunden fehlen: " + rowsN);
  const freeSCH = await k.locator('#vpWrap [data-vpsub] optgroup[label=frei] option[value="SCH"]').first().count();
  const subFirst = k.locator("#vpWrap [data-vpsub]").first();
  const subWho = freeSCH ? "SCH" : await subFirst.locator("optgroup[label=frei] option").first().getAttribute("value");
  await subFirst.selectOption(subWho);
  await k.waitForTimeout(300);
  await k.locator("#vpWrap tr.open [data-vpcancel]").first().click();
  await k.waitForTimeout(300);
  check((await k.textContent("#vpWrap")).includes("Frau Müller") && await k.locator("[data-staffdel]").count() === 1, "Abwesenheit nicht in der Liste");
  check((await k.textContent(".vpprint")).includes("Raum") && (await k.textContent(".vpprint")).includes("Entfall") && (await k.textContent(".vpprint")).includes(subWho), "Vertretungsplan unvollständig");
  await sync(k);
  const kvf = JSON.parse(files["klassenbuch/KRA.json"].text);
  check(Object.keys(kvf.staff || {}).length === 1 && !Object.values(kvf.staff).some(x => JSON.stringify(x).includes("krank")), "Abwesenheit liegt im Klartext im Ordner");
  // MÜL sieht den Entfall und die Vertretung in Mein Plan; MÜL kann die Abwesenheiten nicht lesen
  await sync(m); await m.click("[data-tab=others]"); await m.click("[data-tab=me]");
  for (let i = 0; i < 2 && !(await m.locator(".card.click.cancelled").count()); i++) await m.click("[data-act=nextWeek]");
  check(await m.locator(".card.click.cancelled").count() >= 1, "Entfall bei MÜL nicht sichtbar");
  check((await m.textContent("#meWrap")).includes("vertreten durch " + subWho), "Vertretung bei MÜL nicht sichtbar");
  // die vertretende Lehrkraft hat die Stunde in Mein Plan
  const sp = subWho === "SCH" ? a : null;
  if (sp) {
    await sync(sp); await sp.click("[data-tab=others]"); await sp.click("[data-tab=me]");
    for (let i = 0; i < 2 && !(await sp.locator(".card.subcard").count()); i++) await sp.click("[data-act=nextWeek]");
    check(await sp.locator(".card.subcard").count() >= 1 && (await sp.textContent("#meWrap")).includes("Vertretung für MÜL"), "Vertretung erscheint nicht bei SCH");
  }
  check(!errors.length, "Fehler im Browser: " + errors.join(" | "));
  console.log("OK – alle Sicherheits-Prüfungen bestanden");
  await browser.close();
})().catch(e => { console.error("FEHLER:", e.message); process.exit(1); });
