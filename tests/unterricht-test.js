// Browser-Test für unterricht.html: Plan laden, Stunde dokumentieren, Wisch-Auswahl, Doppelstunde, Auswertung.
// Ausführen: node tests/unterricht-test.js   (braucht Playwright und Chrome/Chromium; CHROME_PATH optional)
const path = require("path");
const { chromium } = require("playwright");
const check = (cond, msg) => { if (!cond) throw new Error(msg); };

(async () => {
  const browser = await chromium.launch({ executablePath: process.env.CHROME_PATH || undefined });
  const p = await browser.newPage({ viewport: { width: 1300, height: 950 } });
  const errors = [];
  p.on("pageerror", e => errors.push(e.message));
  p.on("console", m => m.type() === "error" && errors.push(m.text()));
  p.on("dialog", d => d.accept());
  await p.goto("file://" + path.resolve(__dirname, "../unterricht.html"));
  await p.evaluate(() => localStorage.clear());
  await p.reload();

  // Plandatei laden und als Lehrkraft SCH anmelden
  await p.setInputFiles("#filePlan", path.resolve(__dirname, "fixtures/plan-beispiel.json"));
  await p.waitForSelector("#meSel option[value]:not([value=''])", { state: "attached" });
  const sch = await p.evaluate(() => [...document.querySelectorAll("#meSel option")].find(o => o.textContent.startsWith("SCH")).value);
  await p.selectOption("#meSel", sch);
  const cards = await p.locator(".card.click").count();
  check(cards > 0, "keine eigenen Stunden sichtbar");

  // Doppelstunde öffnen
  await p.locator(".card.click.dbl").first().click();
  await p.waitForSelector("#doc:not([hidden]) .tile");
  check(await p.locator("[data-mode=block].on").count() === 1, "Doppelstunde nicht als eine Doku voreingestellt");
  await p.fill("#fTopic", "Gedichtanalyse: Erlkönig");
  await p.fill("#fHw", "Strophe 3 deuten");

  // Werkzeug „Fehlt“ wählen, dann über drei Namen ziehen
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
  // nochmal antippen nimmt es weg
  await swipe(1, 1);
  check(await p.locator(".tile.absent").count() === 2, "Antippen hebt nicht auf");
  await p.click("[data-tool=absent]"); // Werkzeug aus

  // Erst Namen markieren, dann Knopf: zwei stören
  await swipe(4, 5);
  check(await p.locator(".tile.sel").count() === 2, "Markieren per Wischen klappt nicht");
  await p.click("[data-tool='tag:stoert']");
  check((await p.locator(".tile").nth(4).textContent()).includes("🗣️"), "Auffälligkeit fehlt auf der Kachel");
  // Verspätet mit Minuten-Abfrage
  await swipe(6, 6);
  await p.click("[data-tool=late]");
  await p.click("#dlg [data-m='15']");
  check((await p.locator(".tile").nth(6).textContent()).includes("V 15′"), "Verspätung mit Minuten fehlt");
  await p.click("[data-act=allPresent]");
  await p.screenshot({ path: path.resolve(__dirname, "../tmp-doku.png") });

  // Auf „jede Stunde einzeln“ wechseln: Inhalt wird in beide Stunden übernommen
  await p.click("[data-mode=split]");
  check(await p.locator("[data-part]").count() >= 2, "Einzelstunden-Auswahl fehlt");
  await p.click("[data-part='1']");
  check(await p.inputValue("#fTopic") === "Gedichtanalyse: Erlkönig", "Thema nicht in die 2. Stunde übernommen");
  await p.fill("#fTopic", "Eigene Gedichte schreiben");
  await p.click("[data-part='0']");
  check(await p.inputValue("#fTopic") === "Gedichtanalyse: Erlkönig", "1. Stunde verändert");
  await p.click("[data-mode=block]"); // zurück, 2. Stunde wird verworfen (Dialog wird bestätigt)
  check(await p.locator("[data-part]").count() === 0, "zurück zu einer Doku klappt nicht");
  await p.click("#doc .sheethead button.primary");
  check((await p.locator(".card.click.dbl").first().textContent()).includes("✅"), "Status ✅ fehlt");

  // Auswertung: zwei fehlende Schüler mit je 2 Fehlstunden
  await p.click("[data-tab=stats]");
  const options = await p.locator("#statCourse option").allTextContents();
  const dblCourse = await p.evaluate(() => JSON.parse(localStorage.getItem("unterricht-doku-v1")).docs);
  const courseId = Object.values(dblCourse)[0].courseId;
  await p.selectOption("#statCourse", courseId);
  const twos = await p.locator("tr.click td:nth-child(2)").allTextContents();
  check(twos.filter(t => +t >= 2).length === 2, "Fehlstunden des Blocks falsch gezählt: " + twos.join(","));
  check(options.length > 0, "keine Kurse in der Auswertung");
  check((await p.textContent("#statWrap")).includes("Gedichtanalyse"), "Kursheft zeigt Thema nicht");

  // Pläne anderer: Lehrkraft, Klasse, Schüler:in
  await p.click("[data-tab=others]");
  check(await p.locator("#otherWrap .card").count() > 0, "Lehrkraft-Plan leer");
  await p.click("[data-kind=class]");
  check(await p.locator("#otherWrap .card").count() > 0, "Klassen-Plan leer");
  await p.click("[data-kind=student]");
  await p.locator("[data-pickcourse]").first().click();
  check(await p.locator("[data-pickstudent]").count() > 5, "Schülerliste des Kurses fehlt");
  check(await p.locator("#otherWrap .card").count() > 0, "Schüler-Plan leer");
  await p.screenshot({ path: path.resolve(__dirname, "../tmp-schueler.png") });

  // Sicherung speichern
  await p.click("[data-tab=data]");
  const [dl] = await Promise.all([p.waitForEvent("download"), p.click("[data-act=export]")]);
  check(/unterricht-doku-SCH-/.test(dl.suggestedFilename()), "Dateiname der Sicherung falsch");

  // Handy-Ansicht
  const m = await browser.newPage({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true });
  await m.goto("file://" + path.resolve(__dirname, "../unterricht.html"));
  await m.evaluate(s => localStorage.setItem("unterricht-ich", s), sch);
  await m.reload();
  await m.setInputFiles("#filePlan", path.resolve(__dirname, "fixtures/plan-beispiel.json"));
  await m.waitForTimeout(300);
  await m.screenshot({ path: path.resolve(__dirname, "../tmp-handy.png") });
  check(await m.locator(".week .col.show").count() === 1, "Handy zeigt nicht einen Tag");

  check(!errors.length, "Fehler im Browser: " + errors.join(" | "));
  console.log("OK – alle Prüfungen bestanden");
  await browser.close();
})().catch(e => { console.error("FEHLER:", e.message); process.exit(1); });
