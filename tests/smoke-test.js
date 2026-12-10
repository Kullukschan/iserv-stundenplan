// Browser-Test: Zeitraster je Abteilung, Konflikte über echte Uhrzeiten, eigene Einträge, Import.
// Ausführen: node tests/smoke-test.js   (braucht Playwright und Chrome/Chromium; CHROME_PATH optional)
const path = require("path");
const { chromium } = require("playwright");

const check = (cond, msg) => { if (!cond) throw new Error(msg); };

(async () => {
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

  // 4) Neuen eigenen Eintrag anlegen
  await p.fill("#evTitle", "Fachkonferenz Mathe");
  await p.selectOption("#evDay", "3");
  await p.fill("#evFrom", "13:30");
  await p.fill("#evTo", "14:15");
  await p.fill("#evTeachers", "MÜL");
  await p.click("#evSave");
  check((await p.textContent("#evMsg")).includes("eingetragen"), "Eintrag nicht gespeichert: " + await p.textContent("#evMsg"));
  await view("teacher", "MÜL – Frau Müller");
  check(await p.locator('.eventcard:has-text("Fachkonferenz Mathe")').count() === 1, "Eintrag nicht in der Ansicht der Lehrkraft");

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

  await p.click("[data-tab=plan]");
  await view("teacher", "KRA – Frau Kraus");
  if (process.env.SCREENSHOT) await p.screenshot({ path: process.env.SCREENSHOT, fullPage: true });

  check(!errors.length, "Fehler im Browser: " + errors.join("; "));
  console.log("OK");
  await browser.close();
})().catch(e => { console.error(e.message); process.exit(1); });
