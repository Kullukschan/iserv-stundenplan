// Kurzer Browser-Test: zieht Kurse ins Raster, prüft Konflikte, Raumwechsel und CSV-Import.
// Ausführen: node tests/smoke-test.js   (braucht Playwright und Chrome/Chromium)
const path = require("path");
const { chromium } = require("playwright");

(async () => {
  const browser = await chromium.launch({ executablePath: process.env.CHROME_PATH || undefined });
  const p = await browser.newPage({ viewport: { width: 1300, height: 900 } });
  const errors = [];
  p.on("pageerror", e => errors.push(e.message));
  p.on("console", m => m.type() === "error" && errors.push(m.text()));
  await p.goto("file://" + path.resolve(__dirname, "../stundenplan.html"));

  const slot = (d, h) => `td.slot[data-day="${d}"][data-period="${h}"]`;
  await p.dragAndDrop("#pool .card >> nth=0", slot(0, 0));
  await p.dragAndDrop("#pool .card >> nth=0", slot(0, 0));
  const conflict = await p.textContent("#msg");
  if (!conflict.includes("Achtung")) throw new Error("Konflikt nicht erkannt: " + conflict);

  await p.dragAndDrop(`${slot(0, 0)} .card >> nth=1`, slot(1, 2));
  const moved = await p.textContent("#msg");
  if (!moved.includes("Di, 3. Stunde")) throw new Error("Verschieben fehlgeschlagen: " + moved);

  await p.click("[data-tab=import]");
  await p.selectOption("#impKind", "courses");
  await p.fill("#impText", "Fach;Lehrkraft;Klassen;Stunden\nMusik;SCH;5a/5b;2");
  await p.click("#btnImport");
  const imp = await p.textContent("#impMsg");
  if (!imp.startsWith("1 neu")) throw new Error("Import fehlgeschlagen: " + imp);

  if (errors.length) throw new Error("Fehler im Browser: " + errors.join("; "));
  console.log("OK");
  await browser.close();
})().catch(e => { console.error(e.message); process.exit(1); });
