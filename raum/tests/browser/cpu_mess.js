// CPU-Messung der Themes im Ruhezustand (Ticket 3039): je Theme N Sekunden Leerlauf, CPU-Zeit des Browser-Prozessbaums.
//   RAUM_UI=... RAUM_CTL=... [BROWSER=firefox|chromium] [DAUER=30] [VORLAUF=0] [CSSDATEI=<Versuchs-CSS>] [EINZEL=<Auswahl>: Klasse an auf das erste Element, nur dieser Effekt] [THEMEN=hell,saga] [RUHIG=1] node tests/browser/cpu_mess.js
// Gibt je Theme "CPU in % eines Kerns" und (falls vorhanden) die Paint-Zaehler aus. Nur Vergleichswerte (headless, Software-Rendering).
'use strict';
const pw = require(process.env.PLAYWRIGHT || 'playwright-core');
const fs = require('fs');
const E = process.env;
const UI = E.RAUM_UI || 'http://127.0.0.1:9025', CTL = E.RAUM_CTL || 'http://127.0.0.1:9026';
const DAUER = Number(E.DAUER || 30), BROWSER = E.BROWSER || 'firefox';
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
async function until(fn, ms = 20000) { const end = Date.now() + ms; while (Date.now() < end) { if (await fn().catch(() => null)) return true; await sleep(100); } return false; }
async function ctl(p, body) { const r = await fetch(CTL + p, body === undefined ? {} : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }); return r.json(); }
const TICKS = 100;
function baum(wurzel) {
  const kinder = {};
  for (const d of fs.readdirSync('/proc')) {
    if (!/^\d+$/.test(d)) continue;
    try { const s = fs.readFileSync('/proc/' + d + '/stat', 'utf8'); const r = s.slice(s.lastIndexOf(')') + 2).split(' ');
      (kinder[r[1]] = kinder[r[1]] || []).push([d, Number(r[11]) + Number(r[12]), s.slice(s.indexOf('(') + 1, s.lastIndexOf(')'))]); } catch (e) { /* weg */ }
  }
  const out = []; const todo = [String(wurzel)];
  while (todo.length) { for (const k of kinder[todo.pop()] || []) { out.push(k); todo.push(k[0]); } }
  return out;
}
const cpu = () => baum(process.pid).filter((p) => /firefox|chrom|headless|Web Content|Isolated|GPU|RDD|Socket|Utility/i.test(p[2])).reduce((a, p) => a + p[1], 0);

(async () => {
  const browser = await pw[BROWSER].launch({ headless: true });
  const ctx = await browser.newContext({ viewport: { width: 1800, height: 1200 }, colorScheme: 'dark', locale: 'de-DE', timezoneId: 'Europe/Berlin', bypassCSP: !!E.CSSDATEI });
  const page = await ctx.newPage();
  await page.goto(UI + '/');
  const ansicht = () => page.getAttribute('#seite', 'data-ansicht');
  await until(async () => (await ansicht()) === 'einrichten');
  await page.evaluate(() => fetch('/api/einrichtung', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ adresse: '127.0.0.1:9024' }) }));
  await until(async () => (await ansicht()) === 'koppeln');
  await until(async () => /^[2-9A-HJKMNP-Z]{3}-[2-9A-HJKMNP-Z]{3}$/.test(await page.textContent('#code')));
  await ctl('/einloesen', {});
  await until(async () => (await ansicht()) === 'gekoppelt');
  await page.click('#gekoppelt-weiter');
  await until(async () => (await ansicht()) === 'ruhe');
  const themen = (E.THEMEN || 'hell,dunkel,saga,sayuri,pergament').split(',');
  for (const th of themen) {
    await ctl('/zustand_extra', Object.assign(th === 'hell' ? {} : { theme: th }, E.RUHIG ? { ruhig: true } : {}));
    await until(async () => (await page.evaluate(() => document.documentElement.dataset.theme || '')) === (th === 'hell' ? '' : th));
    await sleep(5000 + Number(E.VORLAUF || 0) * 1000);       // Aufbau (Pergament 3,6 s, Schriften) abwarten; VORLAUF = mehr, z. B. bis die erste Szene vorbei ist
    if (E.CSSDATEI) await page.addStyleTag({ content: fs.readFileSync(E.CSSDATEI, 'utf8') });      // Versuchs-CSS (Vergleich von Varianten)
    if (E.EINZEL) await page.evaluate((sel) => { const l = document.querySelectorAll(sel); if (l[0]) l[0].classList.add('an'); }, E.EINZEL);   // einen Effekt allein messen
    const p0 = await page.evaluate(() => window.mozPaintCount).catch(() => undefined);
    const c0 = cpu(), t0 = Date.now();
    await sleep(DAUER * 1000);
    const c1 = cpu(), t1 = Date.now();
    const p1 = await page.evaluate(() => window.mozPaintCount).catch(() => undefined);
    const pct = ((c1 - c0) / TICKS) / ((t1 - t0) / 1000) * 100;
    console.log(`${BROWSER} ${th.padEnd(10)} cpu ${pct.toFixed(1).padStart(6)} %` + (typeof p0 === 'number' ? `  paints ${p1 - p0} in ${DAUER} s` : ''));
    if (E.SHOTS) await page.screenshot({ path: E.SHOTS + '/' + (E.PREFIX || 'cpu') + '-' + th + '.png' });
  }
  await browser.close();
})().catch((e) => { console.error(e); process.exit(1); });
