// Browser-Test: Zeitraster je Abteilung, Konflikte über echte Uhrzeiten, eigene Einträge, Import.
// Ausführen: node tests/smoke-test.js   (braucht Playwright und Chrome/Chromium; CHROME_PATH optional)
const path = require("path");
const { chromium } = require("playwright");
const { spawn, execFileSync } = require("child_process");
const fs = require("fs"), os = require("os");
const PY = process.env.PYTHON || (process.platform === "win32" ? "python" : "python3");
const SOLVER = path.resolve(__dirname, "../solver/stundenplan_solver.py");

const check = (cond, msg) => { if (!cond) throw new Error(msg); };

let solverProc = null;
(async () => {
  // Solver-Dienst starten (Python + OR-Tools), wie auf dem Schul-PC
  solverProc = spawn(PY, [SOLVER, "--server"], { stdio: ["ignore", "pipe", "inherit"] });
  await new Promise((ok, bad) => { solverProc.stdout.once("data", ok); solverProc.once("exit", c => bad(new Error("Solver startet nicht (" + c + ")"))); });
  const browser = await chromium.launch({ executablePath: process.env.CHROME_PATH || undefined });
  const p = await browser.newPage({ viewport: { width: 1400, height: 1100 } });
  const errors = [];
  p.on("pageerror", e => errors.push(e.message));
  p.on("console", m => m.type() === "error" && errors.push(m.text()));
  await p.goto("file://" + path.resolve(__dirname, "../stundenplan.html"));
  await p.evaluate(() => localStorage.clear());
  await p.reload();

  // Karte (Quelle) auf die Stunde `label` am Tag `day` ziehen. Ablageflächen entstehen erst beim Ziehen.
  async function dragTo(source, day, label) {
    const src = p.locator(source).first();
    await src.hover();
    await p.mouse.down();
    await p.mouse.move(600, 400, { steps: 5 });
    const zone = p.locator(`.daybody[data-day="${day}"] .zone`, { hasText: new RegExp(`^${label}\\. `) }).first();
    await zone.waitFor();
    await zone.hover();
    await p.mouse.move((await zone.boundingBox()).x + 10, (await zone.boundingBox()).y + 10, { steps: 3 });
    await p.mouse.up();
    return p.textContent("#msg");
  }
  const view = async (mode, name) => {
    await p.selectOption("#viewMode", mode);
    await p.selectOption("#viewEntity", { label: name });
  };

  // 1) Grundstufe: Montag 2. Stunde 08:55, Dienstag 2. Stunde 08:50
  await view("class", "3a");
  let msg = await dragTo('#pool .card:has-text("Sport")', 0, "2");
  check(msg.includes("08:55–09:40"), "Montag 2. Stunde Grundstufe falsch: " + msg);
  msg = await dragTo('#pool .card:has-text("Mathe")', 1, "2");
  check(msg.includes("08:50–09:35"), "Dienstag 2. Stunde Grundstufe falsch: " + msg);

  // 2) KRA in Sekundarstufe Montag 2. Stunde (08:45–09:30) überschneidet sich mit Sport 08:55–09:40
  await view("class", "7a");
  msg = await dragTo('#pool .card:has-text("Biologie")', 0, "2");
  check(msg.includes("KRA hat 08:55–09:40 schon Sport"), "Abteilungsübergreifender Konflikt nicht erkannt: " + msg);

  // 3) Eigener Eintrag (Beispiel: Klassenkonferenz Mi 14:35–15:05 mit YIL) blockiert YIL in der 8. Stunde
  msg = await dragTo('#pool .card:has-text("Englisch")', 2, "8");
  check(msg.includes("YIL hat 14:35–15:05 schon Klassenkonferenz"), "Konflikt mit eigenem Eintrag nicht erkannt: " + msg);

  // 3b) Schienen: WPU 7/8 mit 3 Stunden, WPU Französisch hat 4 -> 1 Stunde einzeln
  check(await p.locator('#pool .bandcard:has-text("WPU 7/8")').count() === 1, "Schienenkarte fehlt");
  check((await p.textContent('#pool .card:not(.bandcard):has-text("WPU Französisch")')).includes("1 offen"), "Französisch sollte 1 einzelne Stunde haben");
  check(await p.locator('#pool .card:not(.bandcard):has-text("WPU Spanisch")').count() === 0, "Spanisch sollte vollständig in der Schiene sein");
  msg = await dragTo('#pool .bandcard', 3, "3");
  check(msg.includes("Schiene WPU 7/8 → Donnerstag"), "Schiene nicht gesteckt: " + msg);
  check(await p.locator('#cal .bandcard').count() === 1, "Schiene nicht im Plan");
  msg = await dragTo('#pool .bandcard', 3, "3");
  check(msg.includes("MÜL hat") && msg.includes("Schiene WPU 7/8"), "Doppelte Schiene nicht als Konflikt erkannt: " + msg);
  await p.click("#btnUndo");
  check((await p.textContent('#pool .bandcard')).includes("2 offen"), "Schiene sollte 2 offene Stunden haben");
  await view("teacher", "MÜL – Frau Müller");
  check(await p.locator('#cal .bandcard').count() === 1, "Schiene fehlt in der Ansicht der Lehrkraft");
  await view("class", "7a");

  // 3c) Sperrzeiten: SCH freitags gesperrt (Muss), YIL montags vor 08:45 möglichst frei (Soll)
  await view("class", "3a");
  msg = await dragTo('#pool .card:has-text("Deutsch")', 4, "3");
  check(msg.includes("SCH ist gesperrt"), "Muss-Sperrzeit nicht erkannt: " + msg);
  check(await p.locator('#cal .card.has-warn:has-text("Deutsch")').count() === 1, "Gesperrte Stunde nicht rot markiert");
  await p.click("#btnUndo");
  await view("class", "7a");
  check(await p.locator('#cal .blocked.soft').count() === 0, "Klasse 7a hat keine Sperrzeit");
  msg = await dragTo('#pool .card:not(.bandcard):has-text("Englisch")', 0, "1");
  check(msg.includes("Wunsch: YIL"), "Soll-Sperrzeit nicht erkannt: " + msg);
  check(await p.locator('#cal .card.has-soft:has-text("Englisch")').count() === 1, "Soll-Verletzung nicht gelb markiert");
  await p.click("#btnUndo");
  await view("teacher", "SCH – Herr Schmidt");
  check(await p.locator('.daybody[data-day="4"] .blocked').count() === 1, "Sperrzeit nicht im Plan der Lehrkraft sichtbar");
  await p.click("[data-tab=data]");
  await p.selectOption("#blkKind", "rooms");
  await p.selectOption("#blkEntity", { label: "101" });
  await p.click('[data-blkadd="day"]');
  check(await p.locator('[data-blk="0"][data-bfield="from"]').inputValue() === "00:00", "Ganzer Tag nicht angelegt");
  await p.click("[data-tab=plan]");
  await view("class", "7a");

  // 3d) Regeln: Beispielregel Mathe höchstens 1 Stunde pro Tag (Soll); neue Muss-Regel Sport nie in der 1. Stunde
  await view("class", "3a");
  msg = await dragTo('#pool .card:has-text("Mathe")', 1, "3");
  check(msg.includes("Wunsch:") && msg.includes("Mathe 3a hat am Dienstag 2 Stunde(n)"), "Regel Stunden pro Tag nicht erkannt: " + msg);
  await p.click("#btnUndo");
  await p.click("[data-tab=rules]");
  check(await p.locator("#ruleList .rule").count() === 3, "Beispielregeln fehlen");
  await p.click("#btnAddRule");
  const rule4 = () => p.locator("#ruleList .rule").nth(3);
  await rule4().locator(`select[data-scf="value"]`).selectOption({ label: "Sport" });
  await rule4().locator(`[data-rk="from"]`).fill("1");
  await rule4().locator(`[data-rk="from"]`).dispatchEvent("change");
  await rule4().locator(`[data-rk="to"]`).fill("1");
  await rule4().locator(`[data-rk="to"]`).dispatchEvent("change");
  await rule4().locator(`select[data-rstrength]`).selectOption("hard");
  check((await rule4().textContent()).includes("Sport: findet nie statt in der 1. Stunde"), "Regeltext falsch: " + await rule4().textContent());
  await p.click("[data-tab=plan]");
  await view("class", "7a");
  msg = await dragTo('#pool .card:not(.bandcard):has-text("Sport")', 4, "1");
  check(msg.includes("Achtung") && msg.includes("Zeitfensters") && !msg.includes("Wunsch: Sport 7a/8b"), "Muss-Regel nicht erkannt: " + msg);
  await p.click("#btnUndo");

  // 3e) Automatische Planung: alle offenen Stunden stecken, Bericht prüfen, Rückgängig
  await p.click("#btnOptimize");
  await p.selectOption("#optEngine", "heur");
  await p.selectOption("#optSeconds", "5");
  const t0 = Date.now();
  await p.click("#optStart");
  await p.waitForFunction(() => document.querySelector("#optReport").textContent.includes("Fertig"), null, { timeout: 60000 });
  const report = await p.textContent("#optReport");
  console.log("Optimierung:", Math.round((Date.now() - t0) / 1000) + " s,", (await p.textContent("#progress")), "|", report.replace(/\s+/g, " ").slice(0, 300));
  check(!report.includes("Muss-Verstoß"), "Automatische Planung erzeugt Muss-Verstöße: " + report);
  await p.click("#btnUndo");

  // 3e2) Solver-Programm über den lokalen Dienst
  await p.selectOption("#optEngine", "solver");
  await p.waitForFunction(() => document.querySelector("#solverState").textContent.includes("bereit"), null, { timeout: 5000 });
  const before = await p.evaluate(() => JSON.parse(localStorage.getItem("stundenplaner-v1")).lessons.length);
  await p.click("#optStart");
  await p.waitForFunction(() => document.querySelector("#optReport").textContent.includes("Fertig"), null, { timeout: 60000 });
  const sreport = (await p.textContent("#optReport")).replace(/\s+/g, " ");
  console.log("Solver:", (await p.textContent("#progress")), "|", sreport.slice(0, 300));
  check(sreport.includes("Alle offenen Stunden") && !sreport.includes("Muss-Verstoß") && !sreport.includes("Muss-Regeln"), "Solver-Ergebnis fehlerhaft: " + sreport);
  await p.click("#btnUndo");
  check(await p.evaluate(() => JSON.parse(localStorage.getItem("stundenplaner-v1")).lessons.length) === before, "Rückgängig nach Solver klappt nicht");

  // 3e3) Ersatzweg über Dateien: Auftrag speichern, Solver im Datei-Modus, Ergebnis einlesen
  await p.locator("#solverFile summary").click();
  const [dl] = await Promise.all([p.waitForEvent("download"), p.click("#btnJobExport")]);
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "sp-")), job = path.join(tmp, "auftrag.json"), out = path.join(tmp, "ergebnis.json");
  await dl.saveAs(job);
  execFileSync(PY, [SOLVER, job, out]);
  await p.setInputFiles("#resultFile", out);
  await p.waitForFunction(() => document.querySelector("#optReport").textContent.includes("Fertig"), null, { timeout: 5000 });
  check((await p.textContent("#optReport")).includes("Alle offenen Stunden"), "Ergebnisdatei nicht übernommen");
  await p.click("#btnUndo");
  await p.selectOption("#optEngine", "heur");
  await p.click("#btnOptimize");

  // 3f) Stundentafel: Vorlage übernehmen, +/−, Jahrgangswert, Schiene aus Zellen, WPU-Knopf
  await p.click("[data-tab=tafel]");
  await p.selectOption("#tafelDept", { label: "Grundstufe" });
  await p.selectOption("#tafelPreset", "grund");
  await p.click("#btnTafelPreset");
  check(await p.locator('#tafelTable input[data-tc]:not([data-tc^="grade"])[data-ts="Deutsch"]').first().inputValue() === "8", "Grundschul-Vorlage: Deutsch Klasse 3 sollte 8 sein");
  await p.selectOption("#tafelDept", { label: "Sekundarstufe" });
  await p.selectOption("#tafelPreset", "sek");
  await p.click("#btnTafelPreset");
  const sums = await p.locator("#tafelTable tr.sum b").allTextContents();
  check(sums.every(x => x === "31"), "Summe ISS 7/8 sollte 31 sein: " + sums);
  const c7 = await p.evaluate(() => JSON.parse(localStorage.getItem("stundenplaner-v1")).classes.find(c => c.name === "7a").id);
  await p.click(`button[data-tpm="1"][data-tc="${c7}"][data-ts="Deutsch"]`);
  await p.waitForTimeout(50);
  check(await p.locator(`input[data-tc="${c7}"][data-ts="Deutsch"]`).inputValue() === "5", "Plus-Knopf wirkt nicht");
  check(await p.locator(`input[data-tc="grade:7"][data-ts="Deutsch"]`).inputValue() === "5", "Jahrgangswert nicht aktualisiert");
  await p.locator(`input[data-tc="grade:8"][data-ts="Ethik"]`).fill("1");
  await p.locator(`input[data-tc="grade:8"][data-ts="Ethik"]`).dispatchEvent("change");
  await p.waitForTimeout(50);
  const c8 = await p.evaluate(() => JSON.parse(localStorage.getItem("stundenplaner-v1")).classes.find(c => c.name === "8b").id);
  check(await p.locator(`input[data-tc="${c8}"][data-ts="Ethik"]`).inputValue() === "1", "Jahrgangswert nicht auf Klassen übertragen");
  await p.locator(`td.tc[data-tsel="${c7}|Naturwissenschaften"]`).click({ position: { x: 3, y: 3 } });
  await p.locator(`td.tc[data-tsel="${c8}|Naturwissenschaften"]`).click({ position: { x: 3, y: 3 } });
  await p.check("#tafelMixed");
  await p.click("#btnTafelBand");
  check((await p.textContent("#tafelMsg")).includes("mit 3 Kursen und 3 Stunde(n)"), "Schiene aus Zellen fehlgeschlagen: " + await p.textContent("#tafelMsg"));
  check(await p.locator(`td.tc[data-tsel="${c7}|Naturwissenschaften"] .bandsym`).count() === 1, "Schienensymbol in der Tafel fehlt");
  await p.selectOption("#wpuGrade", "7");
  await p.fill("#wpuStudents", "26");
  await p.click("#btnWpu");
  check((await p.textContent("#tafelMsg")).includes("WPU 7 angelegt: je 2 Kurse à 3 Stunden"), "WPU-Knopf: " + await p.textContent("#tafelMsg"));
  await p.click("[data-tab=plan]");
  await view("class", "7a");

  // 4) Neuen eigenen Eintrag anlegen
  await p.selectOption("#evCat", { label: "Fachkonferenz" });
  await p.fill("#evTitle", "Mathe");
  await p.selectOption("#evDay", "3");
  await p.fill("#evFrom", "13:30");
  await p.fill("#evTo", "14:15");
  await p.fill("#evTeachers", "MÜL");
  await p.click("#evSave");
  check((await p.textContent("#evMsg")).includes("eingetragen"), "Eintrag nicht gespeichert: " + await p.textContent("#evMsg"));
  await view("teacher", "MÜL – Frau Müller");
  check(await p.locator('.eventcard:has-text("Fachkonferenz: Mathe")').count() === 1, "Eintrag nicht in der Ansicht der Lehrkraft");

  // 5) Zeitraster-Editor zeigt die Zeiten je Tag
  await p.click("[data-tab=raster]");
  await p.selectOption("#rasterDept", { label: "Grundstufe" });
  const mo = await p.locator('#rasters > div:nth-child(1) input[data-field="from"]').nth(1).inputValue();
  const di = await p.locator('#rasters > div:nth-child(2) input[data-field="from"]').nth(1).inputValue();
  check(mo === "08:55" && di === "08:50", `Zeitraster falsch: Mo ${mo}, Di ${di}`);

  // 6) CSV-Import
  await p.click("[data-tab=import]");
  await p.selectOption("#impKind", "courses");
  await p.fill("#impText", "Fach;Lehrkraft;Klassen;Stunden\nMusik;SCH;3a/4a;2");
  await p.click("#btnImport");
  const imp = await p.textContent("#impMsg");
  check(imp.startsWith("1 neu"), "Import fehlgeschlagen: " + imp);

  // 7) Excel-Import
  await p.selectOption("#impKind", "teachers");
  await p.setInputFiles("#impFile", path.join(__dirname, "fixtures/lehrkraefte.xlsx"));
  await p.waitForFunction(() => document.querySelector("#impText").value.includes("BEC"));
  await p.click("#btnImport");
  check((await p.textContent("#impMsg")).startsWith("2 neu"), "Excel-Import fehlgeschlagen: " + await p.textContent("#impMsg"));

  // 8) Rollen: Passwort festlegen, neu laden -> normaler Modus
  await p.click("[data-tab=data]");
  await p.fill("#pwNew", "geheim1");
  await p.click("#pwSet");
  await p.waitForFunction(() => document.querySelector("#pwMsg").textContent.includes("gespeichert"));
  await p.reload();
  check(await p.locator("body.user-mode").count() === 1, "Normaler Modus nicht aktiv");
  check(!(await p.locator("[data-tab=data]").isVisible()), "Stammdaten im normalen Modus sichtbar");
  check(!(await p.locator("#pool").isVisible()), "Offene Stunden im normalen Modus sichtbar");
  await p.selectOption("#evCat", { label: "Ausflug" });
  await p.fill("#evTitle", "Zoo");
  await p.selectOption("#evDay", "4");
  await p.fill("#evFrom", "08:00"); await p.fill("#evTo", "12:00");
  await p.fill("#evClasses", "3a");
  await p.click("#evSave");
  check((await p.textContent("#evMsg")).includes("Ausflug: Zoo"), "Normaler Nutzer kann keine Veranstaltung anlegen: " + await p.textContent("#evMsg"));
  await view("teacher", "YIL – Herr Yilmaz");
  await p.locator('.eventcard:has-text("Klassenkonferenz")').click();
  check((await p.textContent("#evMsg")).includes("Nur Admins"), "Fremde Veranstaltung im normalen Modus änderbar");
  await p.fill("#pwLogin", "falsch"); await p.click("#btnLogin");
  check(await p.locator("body.user-mode").count() === 1, "Falsches Passwort akzeptiert");
  await p.fill("#pwLogin", "geheim1"); await p.click("#btnLogin");
  await p.waitForFunction(() => !document.body.classList.contains("user-mode"));

  await p.click("[data-tab=plan]");
  await view("teacher", "KRA – Frau Kraus");
  if (process.env.SCREENSHOT) await p.screenshot({ path: process.env.SCREENSHOT, fullPage: true });

  check(!errors.length, "Fehler im Browser: " + errors.join("; "));
  console.log("OK");
  await browser.close();
  solverProc.kill();
})().catch(e => { console.error(e.message); if (solverProc) solverProc.kill(); process.exit(1); });
