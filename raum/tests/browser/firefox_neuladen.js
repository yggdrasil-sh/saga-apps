// 3086: Neuladen nach einem Update des Dienstes in Firefox (der Kiosk-Browser, kiosk.py) gegen tests/browser/buehne.py.
//   PYTHONPATH=<aiohttp, qrcode> SKRIPT=firefox_neuladen.js sh tests/browser/lauf.sh
'use strict';
const { firefox } = require(process.env.PLAYWRIGHT || 'playwright-core');
const E = process.env, UI = E.RAUM_UI, CTL = E.RAUM_CTL;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const res = [];
function ok(n, c, i) { res.push(!!c); console.log((c ? 'OK  ' : 'FAIL') + ' ' + n + (c || i === undefined ? '' : ' -> ' + JSON.stringify(i))); }
async function ctl(p, body) { const r = await fetch(CTL + p, body === undefined ? {} : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }); return r.json(); }
async function until(fn, ms) { const e = Date.now() + ms; let v; while (Date.now() < e) { v = await fn().catch(() => null); if (v) return v; await sleep(200); } return v; }
(async () => {
  const browser = await firefox.launch();
  const page = await (await browser.newContext({ viewport: { width: 1280, height: 800 } })).newPage();
  let ladungen = 0;
  page.on('load', () => { ladungen++; });
  page.on('pageerror', (e) => console.log('PAGEERR', String(e)));
  await page.goto(UI + '/');
  await sleep(1500);
  await page.evaluate((a) => fetch('/api/einrichtung', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ adresse: a }) }), '127.0.0.1:' + E.RAUM_ATT_PORT);
  await sleep(3000);
  await ctl('/einloesen', {});
  await sleep(3000);
  await page.evaluate(() => fetch('/api/weiter', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' }));
  const an = () => page.getAttribute('#seite', 'data-ansicht');
  const meta = () => page.evaluate(() => document.querySelector('meta[name="saga-raum-version"]').content);
  ok('Firefox: Ruhezustand', await until(async () => (await an()) === 'ruhe', 10000));
  await page.evaluate(() => { window.__alt = 1; });
  const n = ladungen;
  await ctl('/version', { version: 'raum/9.9.20-test' });
  ok('Firefox: nach Versionswechsel neu geladen', await until(async () => ladungen === n + 1 && !(await page.evaluate(() => window.__alt === 1)), 10000), ladungen);
  ok('Firefox: neue Version, WebSocket wieder verbunden', await until(async () => (await meta()) === 'raum/9.9.20-test' && (await an()) === 'ruhe', 10000), [await meta(), await an()]);
  ok('Firefox: sessionStorage gesetzt', (await page.evaluate(() => sessionStorage.getItem('saga-raum-neu-geladen'))) === 'raum/9.9.20-test');
  await sleep(4000);
  ok('Firefox: kein zweites Neuladen', ladungen === n + 1, ladungen);
  await browser.close();
  const f = res.filter((x) => !x).length;
  console.log(`== ${res.length - f} ok, ${f} fail`);
  process.exit(f ? 1 : 0);
})();
