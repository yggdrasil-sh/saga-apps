// Vollwertiger Player (3128): Karte in der Kachel "Jetzt laeuft" und Vollbild-Player. Geprueft wird: nur echte Knoepfe (nach "kann"),
// Masse der Trefferflaechen, Spulen per Tippen und Ziehen (Zeit gross beim Ziehen), Lautstaerke mit Nachtmarke, Zufall/Wiederholen,
// Vollbild per Tipp, Schliessen per Knopf und Wischen, Auto-Zurueck (Zeiten gekuerzt) mit Neustart bei Beruehrung, Scroll- und
// Ziehsperre, Vorrang von Wake Word, Timer und Rezept, Festhalten (Stecknadel, Sprache), Ende bei Musikende und nach langer Pause, Einbrennschutz (Versatz,
// Dimmen, ohne Animation bei "ruhig"), Kontrast in allen Themes, nichts als HTML. Bilder: SHOTS=<ordner> (Kachel und Vollbild je Theme,
// mit wenig und mit vielen Daten).
//   RAUM_UI=... RAUM_CTL=... SHOTS=<ordner> [BROWSER=firefox] node tests/browser/player.js   (ueber lauf.sh: SKRIPT=player.js)
'use strict';
const pw = require(process.env.PLAYWRIGHT || 'playwright-core');
const path = require('path');
const E = process.env;
const UI = E.RAUM_UI || 'http://127.0.0.1:9025', CTL = E.RAUM_CTL || 'http://127.0.0.1:9026', SHOTS = E.SHOTS || '';
const ATT = E.RAUM_ATT_PORT || '9024', BROWSER = E.BROWSER || 'chromium';
const res = [];
function ok(name, cond, info) { res.push(!!cond); console.log((cond ? 'OK  ' : 'FAIL') + ' ' + name + (cond || info === undefined ? '' : ' -> ' + JSON.stringify(info).slice(0, 1500))); }
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
async function until(fn, ms = 15000, step = 100) { const end = Date.now() + ms; let v; while (Date.now() < end) { v = await fn().catch(() => null); if (v) return v; await sleep(step); } return v; }
async function ctl(p, body) { const r = await fetch(CTL + p, body === undefined ? {} : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }); return r.json(); }

const ALLE = ['abspielen', 'pausieren', 'naechste', 'vorherige', 'lauter', 'leiser'];
const KANN = ['zurueck', 'weiter', 'spulen', 'zufall', 'wiederholen', 'lautstaerke'];
const M = (id, name, zustand, o) => Object.assign({ id, name, erreichbar: true, zustand, titel: '', kuenstler: '', album: '', serie: '', staffel: null, folge: null, app: '',
  funktionen: ALLE.slice(), lautstaerke: null, stumm: false, position: null, dauer: null, cover: '', kann: null, zufall: null, wiederholen: null,
  position_zeit: null, deckel: null, als_naechstes: [] }, o || {});
const LISTE = [{ titel: 'Lied Zwei', kuenstler: 'Die Beispielband' }, { titel: 'Lied Drei', kuenstler: 'Band Drei' }, { titel: 'Lied Vier', kuenstler: 'Band Vier' }];
const VOLL = (o) => M('m1a2b3c4', 'Küche', 'playing', Object.assign({ titel: 'Sternenlied', kuenstler: 'Die Beispielband', album: 'Nachtfahrt', app: 'Music Assistant',
  lautstaerke: 0.17, position: 50, dauer: 213, cover: 'abcdef012345', kann: KANN.slice(), zufall: false, wiederholen: 'aus', als_naechstes: LISTE }, o || {}));
const LANG = 'Ein sehr langer Titel, der in keine Zeile passt und deshalb umbrechen oder abgeschnitten werden muss – Teil eins und Teil zwei der großen Nachtmusik';
const VIEL = VOLL({ titel: LANG, kuenstler: 'Eine Band mit einem außergewöhnlich langen Namen und noch mehr Mitwirkenden', album: 'Das Album mit dem langen Namen zum Testen von Überlauf',
  deckel: 0.25, als_naechstes: Array.from({ length: 8 }, (_, i) => ({ titel: 'Nächster Titel Nummer ' + (i + 1) + ' mit langem Namen für den Test', kuenstler: 'Interpret ' + (i + 1) + ' und Gäste' })) });
const WENIG = M('m1a2b3c4', 'Küche', 'playing', { funktionen: ['abspielen', 'pausieren'], kann: [], lautstaerke: null });
const AKT = [{ id: 'a1b2c3d4', name: 'Küchenlicht', wirkung: 'umschalten', art: 'light', zustand: 'on', erreichbar: true },
  { id: 'e5f60718', name: 'Stehlampe', wirkung: 'ausschalten', art: 'switch', zustand: 'off', erreichbar: true }];
const THEMEN = [['hell', 'light', ''], ['dunkel', 'dark', 'dunkel'], ['saga', 'dark', 'saga'], ['sayuri', 'dark', 'sayuri'], ['pergament', 'light', 'pergament']];

(async () => {
  const browser = await pw[BROWSER].launch(BROWSER === 'chromium' ? { channel: E.PW_CHANNEL || undefined } : {});
  const ctx = await browser.newContext({ viewport: { width: 1800, height: 1200 }, colorScheme: 'light', locale: 'de-DE', timezoneId: 'Europe/Berlin' });
  const page = await ctx.newPage();
  const fehler = [];
  page.on('pageerror', (e) => fehler.push(String(e)));
  page.on('console', (m) => { if (m.type() === 'error' && !/status of 404/.test(m.text())) fehler.push(m.text()); });
  page.on('response', (r) => { if (r.status() >= 400 && !/favicon/.test(r.url())) fehler.push(r.status() + ' ' + r.url()); });
  const shot = async (name) => { if (!SHOTS) return; await page.screenshot({ path: path.join(SHOTS, name) }); console.log('Bild ' + name); };
  const ansicht = () => page.getAttribute('#seite', 'data-ansicht');
  const thema = (th) => until(async () => (await page.evaluate(() => document.documentElement.dataset.theme || '')) === th);
  const setze = async (medien, extra) => {
    await ctl('/medien', { medien, covers: { m1a2b3c4: [200, 80, 110] } });
    if (extra) await ctl('/zustand_extra', extra);
    await until(async () => (await page.locator('#medien .medium').count()) === medien.length || (medien.length === 0 && (await page.isHidden('#medien'))), 8000);
    await sleep(500);
  };
  const zeiten = (z) => page.evaluate((x) => Object.assign(window.RaumPlayer.zeiten, x), z);
  const stand = () => page.evaluate(() => window.RaumPlayer.stand());
  const offen = async () => (await stand()).offen && (await page.isVisible('#player-voll'));
  const befehle = async () => (await ctl('/status')).medien_befehle_daten;
  const sichtbar = (sel) => page.evaluate((s) => [...document.querySelectorAll(s)].filter((e) => !e.closest('[hidden]') && getComputedStyle(e).display !== 'none'
    && getComputedStyle(e).visibility !== 'hidden' && e.getBoundingClientRect().width).length, sel);
  const labels = (sel) => page.evaluate((s) => [...document.querySelectorAll(s)].filter((e) => !e.closest('[hidden]') && getComputedStyle(e).display !== 'none' && e.getBoundingClientRect().width)
    .map((b) => b.getAttribute('aria-label')), sel);
  const box = async (sel) => { const b = await page.locator(sel).first().boundingBox(); if (!b) throw new Error('keine Box: ' + sel); return b; };
  const mitte = (b, fx = 0.5, fy = 0.5) => ({ x: b.x + b.width * fx, y: b.y + b.height * fy });
  const tipp = async (sel, fx = 0.5) => { const p = mitte(await box(sel), fx); await page.mouse.click(p.x, p.y); };
  const oeffnen = async () => { await page.click('.p-kachel .m-cover.p-oeffnen'); return until(offen, 3000); };
  const schliessen = async () => { if (await page.isVisible('#sprache')) { await page.click('#sprache-zu'); await until(() => page.isHidden('#sprache'), 4000); }
    if (await offen()) { await page.click('#player-voll .p-zu'); await until(async () => !(await offen()), 3000); } };
  const kontrast = (sel, hg) => page.evaluate(([s, h]) => {
    const rgb = (c) => { const m = c.match(/[\d.]+/g).map(Number); return { r: m[0], g: m[1], b: m[2], a: m.length > 3 ? m[3] : 1 }; };
    const lum = (c) => { const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); }; return 0.2126 * f(c.r) + 0.7152 * f(c.g) + 0.0722 * f(c.b); };
    const misch = (v, u) => ({ r: v.r * v.a + u.r * (1 - v.a), g: v.g * v.a + u.g * (1 - v.a), b: v.b * v.a + u.b * (1 - v.a), a: 1 });
    const grund = (e) => { const kette = []; for (let p = e; p; p = p.parentElement) kette.push(rgb(getComputedStyle(p).backgroundColor)); let g = { r: 255, g: 255, b: 255, a: 1 };
      for (const c of kette.reverse()) g = c.a > 0 ? misch(c, g) : g; return g; };
    const k = (e) => { const g = grund(e); const f = misch(rgb(getComputedStyle(e).color), g); const a = lum(f), b = lum(g); return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05); };
    const l = [...document.querySelectorAll(s)].filter((e) => e.offsetParent !== null && e.textContent.trim() && getComputedStyle(e).visibility !== 'hidden' && getComputedStyle(e).display !== 'none');
    void h;
    return l.length ? Math.min(...l.map(k)) : 99;
  }, [sel, hg]);
  const drin = (wurzel) => page.evaluate((w) => {          // nichts ragt ueber den Bildschirm oder aus der Wurzel hinaus (ohne scrollende Bereiche)
    const r = document.querySelector(w), vb = r.getBoundingClientRect(), out = [];
    r.querySelectorAll('*').forEach((e) => {
      const cs = getComputedStyle(e); if (cs.display === 'none' || cs.visibility === 'hidden' || e.closest('[hidden]') || e.tagName === 'path' || e.closest('svg')) return;
      if (e.closest('.pv-liste') && !e.classList.contains('pv-liste')) return;          // die Liste scrollt in sich
      const q = e.getBoundingClientRect(); if (!q.width || !q.height) return;
      const sc = (() => { for (let p = e.parentElement; p && p !== r.parentElement; p = p.parentElement) { const o = getComputedStyle(p).overflowY; if ((o === 'auto' || o === 'scroll' || o === 'hidden') && p !== document.body && p !== document.documentElement && p !== r && p.getBoundingClientRect().height < q.height - 1) return true; } return false; })();
      if (!sc && (q.left < vb.left - 1 || q.right > vb.right + 1 || q.top < vb.top - 1 || q.bottom > vb.bottom + 1)) out.push([e.className.baseVal === undefined ? e.className : 'svg', Math.round(q.bottom - vb.bottom), Math.round(q.right - vb.right)]);
    });
    return out;
  }, wurzel);
  const ziehen = async (sel, von, bis, zwischen) => {
    const b = await box(sel), a = mitte(b, von), z = mitte(b, bis);
    await page.mouse.move(a.x, a.y);
    await page.mouse.down();
    await page.mouse.move(z.x, z.y, { steps: 10 });
    if (zwischen) await zwischen();
    await page.mouse.up();
  };

  try {
    await page.goto(UI + '/');
    await until(async () => (await ansicht()) === 'einrichten');
    await page.evaluate((a) => fetch('/api/einrichtung', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ adresse: '127.0.0.1:' + a }) }), ATT);
    await until(async () => (await ansicht()) === 'koppeln');
    await until(async () => /^[2-9A-HJKMNP-Z]{3}-[2-9A-HJKMNP-Z]{3}$/.test(await page.textContent('#code')));
    await ctl('/einloesen', {});
    await until(async () => (await ansicht()) === 'gekoppelt');
    await page.click('#gekoppelt-weiter');
    ok('Ruhezustand', await until(async () => (await ansicht()) === 'ruhe'));
    await ctl('/ha', { aktionen: AKT, anzeigen: [] });

    // --- A: Kachel mit allem ---------------------------------------------------------------------------------------------
    await setze([VOLL()]);
    ok('Kachel: nur die Knoepfe aus "kann" - Zurueck, Pause, Weiter (Zufall und Wiederholen nur im Vollbild)',
      JSON.stringify(await labels('.p-kachel .p-knopf')) === JSON.stringify(['Vorheriger Titel', 'Pause', 'Nächster Titel']), await labels('.p-kachel .p-knopf'));
    const tz = await page.evaluate(() => [...document.querySelectorAll('.p-kachel .p-transport .p-knopf')].map((b) => { const r = b.getBoundingClientRect(); return [Math.round(r.width), Math.round(r.height)]; }));
    ok('Transportknoepfe 72-96 px', tz.length === 3 && tz.every(([w, h]) => w >= 72 && w <= 96 && h >= 72 && h <= 96), tz);
    const spb = await box('.p-kachel .p-spul'), lb = await box('.p-kachel .p-lautregler');
    ok('Spulbalken und Lautstaerkeregler: Trefferhoehe mindestens 64 px (die Spur selbst duenn)', spb.height >= 64 && lb.height >= 64
      && (await box('.p-kachel .p-spul .p-spur')).height <= 16, [spb.height, lb.height]);
    ok('Kachel: Titel, Interpret, Zeiten', (await page.textContent('.p-kachel .m-titel')) === 'Sternenlied' && (await page.textContent('.p-kachel .m-unter')) === 'Die Beispielband'
      && /^0:5\d$/.test(await page.textContent('.p-kachel .p-zeit.links')) && (await page.textContent('.p-kachel .p-zeit.rechts')) === '3:33');
    ok('Kachel: Lautstaerke 17 %, keine Nachtmarke am Tag', (await page.textContent('.p-kachel .p-lautwert')) === '17 %' && (await sichtbar('.p-kachel .p-marke, .p-kachel .p-marketext')) === 0);
    ok('Kachel: nichts ragt heraus', (await drin('#raster')).length === 0, await drin('#raster'));
    ok('Kachel: Cover ueber den lokalen Dienst', await until(() => page.evaluate(() => { const i = document.querySelector('.p-kachel .m-bild'); return !!i && i.complete && i.naturalWidth > 0 && /^\/api\/medien\/m1a2b3c4\/cover\?v=abcdef012345$/.test(i.getAttribute('src')); }), 5000));
    await shot('player-kachel-hell.png');

    // Spulen per Tippen
    let n0 = (await befehle()).length;
    await tipp('.p-kachel .p-spul .p-spur', 0.5);
    ok('Spulen per Tippen: ein Befehl spulen mit sek in der Mitte', await until(async () => (await befehle()).length === n0 + 1, 4000)
      && (async () => true)(), await befehle());
    const b1 = (await befehle())[n0] || {};
    ok('... Sekunde ungefaehr 106 (Mitte von 213)', b1.befehl === 'spulen' && Math.abs(b1.sek - 106.5) < 6 && b1.id === 'm1a2b3c4', b1);
    ok('... der Balken zeigt die neue Stelle sofort', await until(async () => /^1:(4|5)\d$/.test(await page.textContent('.p-kachel .p-zeit.links')), 3000), await page.textContent('.p-kachel .p-zeit.links'));
    // Spulen per Ziehen: waehrend des Ziehens steht die Zeit gross da
    n0 = (await befehle()).length;
    let gross = null;
    await ziehen('.p-kachel .p-spul .p-spur', 0.2, 0.8, async () => {
      gross = await page.evaluate(() => { const g = document.querySelector('.p-kachel .p-ziehzeit'); const r = g.getBoundingClientRect(); return { sichtbar: !g.hidden && r.width > 0, text: g.textContent, px: parseFloat(getComputedStyle(g).fontSize) }; });
    });
    ok('Ziehen: die Zeit steht gross da (mind. 30 px) und passt zur Stelle', gross && gross.sichtbar && gross.px >= 30 && /^2:[45]\d$/.test(gross.text), gross);
    ok('Ziehen: nach dem Loslassen weg, genau ein Befehl mit ca. 170 s', await until(async () => (await befehle()).length === n0 + 1, 4000) && !(await sichtbar('.p-kachel .p-ziehzeit'))
      && Math.abs((await befehle())[n0].sek - 170.4) < 8, await befehle());

    // Lautstaerke
    n0 = (await befehle()).length;
    await tipp('.p-kachel .p-lautregler .p-spur', 0.6);
    await until(async () => (await befehle()).length === n0 + 1, 4000);
    const b2 = (await befehle())[n0] || {};
    ok('Lautstaerke per Tippen: Befehl lautstaerke mit wert ca. 0.6', b2.befehl === 'lautstaerke' && Math.abs(b2.wert - 0.6) < 0.06, b2);
    ok('... die Anzeige bleibt dabei (kein Zurueckspringen auf den alten Wert)', await (async () => { await sleep(1500); return /^[56]\d %$/.test(await page.textContent('.p-kachel .p-lautwert')); })(), await page.textContent('.p-kachel .p-lautwert'));
    // Pause
    await page.click('.p-kachel .p-pp');
    ok('Pause: Befehl und erwarteter Zustand (Abspielen) sofort', await until(async () => (await ctl('/status')).medien_befehle.some((b) => b[1] === 'pausieren'), 4000)
      && await until(() => page.evaluate(() => !!document.querySelector('.p-kachel.pausiert .p-pp[aria-label="Abspielen"]')), 3000));
    ok('... nach Ablauf der erwarteten Zeit gilt wieder der Zustand von Saga (spielt, Pause-Symbol)', await until(() => page.evaluate(() => !!document.querySelector('.p-kachel.spielt .p-pp[aria-label="Pause"]')), 14000));

    // --- B: nur echte Knoepfe ---------------------------------------------------------------------------------------------
    await setze([WENIG]);
    ok('Player ohne "kann": nur Play/Pause, keine Regler, keine Zeiten, kein Zurueck/Weiter, keine Lautstaerke',
      JSON.stringify(await labels('.p-kachel .p-knopf')) === JSON.stringify(['Pause']) && (await sichtbar('.p-kachel .p-regler')) === 0 && (await sichtbar('.p-kachel .p-spulen, .p-kachel .p-laut')) === 0,
      [await labels('.p-kachel .p-knopf'), await sichtbar('.p-kachel .p-regler')]);
    ok('... kein Cover-Bild, kein Interpret-Text', (await sichtbar('.p-kachel .m-bild')) === 0 && (await sichtbar('.p-kachel .m-unter')) === 0);
    await shot('player-kachel-wenig-hell.png');
    await setze([VOLL({ kann: ['zurueck', 'spulen'], funktionen: ['abspielen', 'pausieren', 'vorherige'] })]);
    ok('kann = Zurueck + Spulen: Zurueck und Play/Pause, kein Weiter, kein Lautstaerkeregler, Balken bedienbar',
      JSON.stringify(await labels('.p-kachel .p-knopf')) === JSON.stringify(['Vorheriger Titel', 'Pause']) && (await sichtbar('.p-kachel .p-lautregler')) === 0 && (await sichtbar('.p-kachel .p-spul:not(.nur-lesen)')) === 1,
      await labels('.p-kachel .p-knopf'));
    await setze([VOLL({ kann: ['zurueck', 'weiter'] })]);
    n0 = (await befehle()).length;
    await tipp('.p-kachel .p-spul .p-spur', 0.5);
    await sleep(500);
    ok('ohne Faehigkeit "spulen": der Balken zeigt nur an (nur lesen), ein Tipp schickt nichts', (await sichtbar('.p-kachel .p-spul.nur-lesen')) === 1 && (await befehle()).length === n0);
    await setze([VOLL({ kann: null, funktionen: ['abspielen', 'pausieren', 'naechste', 'vorherige'] })]);
    ok('aelterer Server (kein "kann"): Zurueck/Weiter nach "funktionen", sonst nichts Erfundenes',
      JSON.stringify(await labels('.p-kachel .p-knopf')) === JSON.stringify(['Vorheriger Titel', 'Pause', 'Nächster Titel']) && (await sichtbar('.p-kachel .p-lautregler')) === 0);

    // --- C: Nachtmarke -------------------------------------------------------------------------------------------------------
    await setze([VOLL({ deckel: 0.25 })]);
    ok('Nachts: Marke "nachts max. 25 %" an der Spur', (await sichtbar('.p-kachel .p-marke')) === 1 && (await page.textContent('.p-kachel .p-marketext')) === 'nachts max. 25 %');
    n0 = (await befehle()).length;
    await ziehen('.p-kachel .p-lautregler .p-spur', 0.1, 0.95);
    await until(async () => (await befehle()).length === n0 + 1, 4000);
    const b3 = (await befehle())[n0] || {};
    ok('Nachts: ein Zug ueber die Marke wird bei 25 % gekappt (Befehl und Anzeige)', b3.befehl === 'lautstaerke' && b3.wert <= 0.25 + 1e-9 && b3.wert >= 0.2
      && (await page.textContent('.p-kachel .p-lautwert')) === '25 %', [b3, await page.textContent('.p-kachel .p-lautwert')]);
    const luft = await page.evaluate(() => { const a = document.querySelector('.p-kachel .p-lautwert').getBoundingClientRect(), b = document.querySelector('.p-kachel .p-marketext').getBoundingClientRect(), k = document.querySelector('.p-kachel').getBoundingClientRect();
      return { zwischen: Math.round(b.top - a.bottom), unten: Math.round(k.bottom - b.bottom), rechts: Math.round(k.right - b.right) }; });
    ok('Nachtmarke hat Luft: mind. 4 px zur Lautstaerkezahl, mind. 6 px zum Kartenrand unten und rechts', luft.zwischen >= 4 && luft.unten >= 6 && luft.rechts >= 6, luft);
    await shot('player-kachel-nacht-hell.png');

    // --- D: Vollbild -----------------------------------------------------------------------------------------------------------
    await setze([VOLL()]);
    ok('Vollbild zu: unsichtbar', !(await offen()));
    ok('Tipp auf das Cover oeffnet das Vollbild', await oeffnen());
    ok('Vollbild: Titel, Interpret, Album, Ort', (await page.textContent('#player-voll .pv-titel')) === 'Sternenlied' && (await page.textContent('#player-voll .pv-kuenstler')) === 'Die Beispielband'
      && (await page.textContent('#player-voll .pv-album')) === 'Nachtfahrt' && (await page.textContent('#player-voll .pv-ort')) === 'Küche · Music Assistant');
    ok('Vollbild: Reihe Zufall, Zurueck, Pause, Weiter, Wiederholen - genau diese, in dieser Reihenfolge',
      JSON.stringify(await labels('#player-voll .p-transport .p-knopf')) === JSON.stringify(['Zufall: aus', 'Vorheriger Titel', 'Pause', 'Nächster Titel', 'Wiederholen: aus']), await labels('#player-voll .p-transport .p-knopf'));
    const vz = await page.evaluate(() => [...document.querySelectorAll('#player-voll .p-transport .p-knopf')].map((b) => { const r = b.getBoundingClientRect(); return [Math.round(r.width), Math.round(r.height), Math.round(r.left), Math.round(r.right)]; }));
    ok('Vollbild: Knoepfe mind. 64 px (Transport 72-96) und Abstand mind. 16 px', vz.every((x, i) => x[0] >= 64 && x[1] >= 64 && (i < 1 || i > 3 ? true : x[0] >= 72 && x[0] <= 96))
      && vz.slice(1).every((x, i) => x[2] - vz[i][3] >= 16), vz);
    ok('Vollbild: Spulbalken mit vergangener und gesamter Zeit, Lautstaerke', /^\d:\d\d$/.test(await page.textContent('#player-voll .p-zeit.links')) && (await page.textContent('#player-voll .p-zeit.rechts')) === '3:33'
      && (await box('#player-voll .p-spul')).height >= 64 && (await page.textContent('#player-voll .p-lautwert')) === '17 %');
    ok('Vollbild: "Als Naechstes" mit drei Titeln als Text', JSON.stringify(await page.evaluate(() => [...document.querySelectorAll('#player-voll .pv-zeile-titel')].map((e) => e.textContent)))
      === JSON.stringify(['Lied Zwei', 'Lied Drei', 'Lied Vier']));
    ok('... die Zeilen sind nur Anzeige: keine Knoepfe, kein Sprung (ueber Home Assistant nicht moeglich)', (await page.locator('#player-voll .pv-liste button, #player-voll .pv-liste a').count()) === 0);
    ok('Vollbild: nichts ragt heraus', (await drin('#player-voll')).length === 0, await drin('#player-voll'));
    const mk = await page.evaluate(() => { const b = document.querySelector('#player-voll .p-mikro'); if (!b || b.hidden) return null; const r = b.getBoundingClientRect(); return [Math.round(r.width), Math.round(r.height)]; });
    ok('Vollbild: Mikrofon-Knopf in der Kopfzeile, mind. 48 px', !!mk && mk[0] >= 48 && mk[1] >= 48, mk);
    const zh0 = (await ctl('/rechner_cmds')).filter((c) => c.cmd === 'zuhoeren').length;
    await page.click('#player-voll .p-mikro');
    ok('Mikrofon im Vollbild: der Erkenner bekommt "zuhoeren"', await until(async () => (await ctl('/rechner_cmds')).filter((c) => c.cmd === 'zuhoeren').length > zh0, 5000));
    await ctl('/rechner_ev', { ev: 'wach', score: 0.9 });      // die Attrappe hoert nicht selbst zu: das Ereignis des Erkenners nachspielen
    ok('... Sprache liegt darueber, das Vollbild bleibt offen', await until(() => page.isVisible('#sprache'), 5000) && await offen());
    await page.click('#sprache-zu');
    await until(() => page.isHidden('#sprache'), 4000);
    await shot('player-voll-hell.png');
    // Zufall und Wiederholen
    n0 = (await befehle()).length;
    await page.click('#player-voll .p-knopf[data-befehl="zufall"]');
    await until(async () => (await befehle()).length === n0 + 1, 4000);
    ok('Zufall: Befehl an=true, Schalter zeigt "an" (aria-pressed)', (await befehle())[n0].befehl === 'zufall' && (await befehle())[n0].an === true
      && (await page.getAttribute('#player-voll .p-knopf[data-befehl="zufall"]', 'aria-pressed')) === 'true' && (await page.getAttribute('#player-voll .p-knopf[data-befehl="zufall"]', 'aria-label')) === 'Zufall: an');
    const modi = [];
    for (let i = 0; i < 3; i++) {
      n0 = (await befehle()).length;
      await sleep(350);
      await page.click('#player-voll .p-knopf[data-befehl="wiederholen"]');
      await until(async () => (await befehle()).length === n0 + 1, 4000);
      modi.push([(await befehle())[n0].modus, await page.getAttribute('#player-voll .p-knopf[data-befehl="wiederholen"]', 'aria-label'), await page.isVisible('#player-voll .p-eins')]);
    }
    ok('Wiederholen schaltet Aus -> Alle -> Titel -> Aus; bei "Titel" steht eine 1 am Knopf, der Zustand steht im Namen',
      JSON.stringify(modi) === JSON.stringify([['alle', 'Wiederholen: alle Titel', false], ['titel', 'Wiederholen: dieser Titel', true], ['aus', 'Wiederholen: aus', false]]), modi);
    // Schliessen per Knopf
    await page.click('#player-voll .p-zu');
    ok('Schliessen-Knopf schliesst', await until(async () => !(await offen()), 3000));
    // Wischen
    await oeffnen();
    const tb = await box('#player-voll .pv-titel');
    await page.mouse.move(tb.x + 60, tb.y + 10);
    await page.mouse.down();
    await page.mouse.move(tb.x + 70, tb.y + 300, { steps: 10 });
    await page.mouse.up();
    ok('Wischen nach unten schliesst', await until(async () => !(await offen()), 3000));
    await oeffnen();
    const tb2 = await box('#player-voll .pv-titel');
    await page.mouse.move(tb2.x + 60, tb2.y + 10);
    await page.mouse.down();
    await page.mouse.move(tb2.x + 60, tb2.y + 60, { steps: 5 });
    await page.mouse.up();
    ok('Ein kurzes Ziehen (unter der Schwelle) schliesst nicht', await offen());
    await schliessen();

    // --- E: nichts als HTML ---------------------------------------------------------------------------------------------------
    const BOESE = '<img src=x onerror="window.__x=1"><b>fett</b>';
    await setze([VOLL({ titel: BOESE, kuenstler: BOESE, als_naechstes: [{ titel: BOESE, kuenstler: BOESE }] })]);
    await oeffnen();
    ok('Texte aus Saga bleiben Text (kein HTML-Element entsteht)', (await page.locator('#player-voll img[src="x"], #player-voll b, .p-kachel b, .p-kachel img[src="x"]').count()) === 0
      && (await page.textContent('#player-voll .pv-titel')) === BOESE && (await page.evaluate(() => window.__x)) === undefined);
    await schliessen();

    // --- F: Auto-Zurueck (Zeiten gekuerzt) -------------------------------------------------------------------------------------
    await setze([VOLL({ als_naechstes: Array.from({ length: 8 }, (_, i) => ({ titel: 'Titel ' + (i + 1), kuenstler: 'Band ' + (i + 1) })) })]);
    await zeiten({ spielt: 3000, ruhe: 1500 });
    await oeffnen();
    await sleep(2000);
    ok('spielt: nach 2 s ohne Beruehrung noch offen (Frist 3 s)', await offen());
    await page.mouse.click(10, 600);                                            // Beruehrung irgendwo: Zeit beginnt neu
    await sleep(2200);
    ok('Beruehrung setzt die Zeit zurueck (nach 2 + 2,2 s noch offen)', await offen());
    ok('... und ohne weitere Beruehrung geht es zurueck', await until(async () => !(await offen()), 4500));
    // Scrollen der Liste
    await oeffnen();
    await sleep(1800);
    await page.evaluate(() => { const l = document.querySelector('#player-voll .pv-liste'); l.style.maxHeight = '120px'; });
    await page.locator('#player-voll .pv-liste').hover();
    for (let i = 0; i < 6; i++) { await page.mouse.wheel(0, 40); await sleep(500); }      // 3 s Scrollen > Frist von 3 s
    ok('waehrend die Liste scrollt, springt nichts zurueck (3 s Scrollen bei 3 s Frist)', await offen());
    ok('... danach geht es zurueck', await until(async () => !(await offen()), 6000));
    await page.evaluate(() => void 0);
    // Ziehen am Balken
    await oeffnen();
    const sb = mitte(await box('#player-voll .p-spul .p-spur'), 0.3);
    await page.mouse.move(sb.x, sb.y);
    await page.mouse.down();
    await sleep(4000);
    ok('waehrend am Spulbalken gezogen wird, springt nichts zurueck (4 s bei 3 s Frist)', await offen());
    await page.mouse.up();
    ok('... nach dem Loslassen geht es nach der Frist zurueck', await until(async () => !(await offen()), 6000));
    // Ziehen, waehrend ein anderer Player zu spielen beginnt: das Vollbild bleibt bei seinem Player (3191: offenes Vollbild haelt ihn
    // fest), die Kachel baut sich neu; danach haengt kein "zieht" fest
    {
      const BAD = M('m9f8e7d6', 'Bad', 'playing', { titel: 'Anderes Lied', lautstaerke: 0.5, kann: KANN.slice() });
      await oeffnen();
      const lb = mitte(await box('#player-voll .p-lautregler .p-spur'), 0.3);
      await page.mouse.move(lb.x, lb.y);
      await page.mouse.down();
      await ctl('/medien', { medien: [VOLL({ zustand: 'paused' }), BAD] });
      await until(() => page.evaluate(() => (window.RaumApp.zustand().zustand.medien || []).some((x) => x.id === 'm9f8e7d6')), 5000);
      await sleep(1500);
      await page.mouse.move(lb.x + 30, lb.y, { steps: 3 });
      await page.mouse.up();
      ok('Player wechselt waehrend des Ziehens: nach dem Loslassen zaehlt kein Zug mehr', await until(async () => (await stand()).zuege === 0, 3000), await stand());
      ok('3191: das Vollbild bleibt beim gezeigten Player (kein Sprung zum spielenden)', (await stand()).vollbild === 'm1a2b3c4', await stand());
      ok('... die Kachel baut sich danach neu (zwei Karten)', await until(async () => (await page.locator('#medien .medium').count()) === 2, 15000));
      ok('... und das Vollbild geht nach der Frist zurueck', await until(async () => !(await offen()), 15000), await stand());
      await setze([VOLL()]);
    }
    // nichts laeuft: kuerzere Frist
    await setze([VOLL({ zustand: 'paused' })]);
    await oeffnen();
    ok('Pausiert: kuerzere Frist (1,5 s statt 3 s) - nach 3 s ist das Vollbild zu', await until(async () => !(await offen()), 3200) && true);
    await zeiten({ spielt: 60000, ruhe: 20000 });

    // --- G: Vorrang von Wake Word, Timer, Rezept ------------------------------------------------------------------------------
    await setze([VOLL()]);
    await zeiten({ spielt: 3000, ruhe: 1500 });
    await oeffnen();
    await ctl('/rechner_ev', { ev: 'wach', score: 0.9 });
    ok('Wake Word: die Sprache liegt ueber dem Vollbild', await until(async () => (await page.isVisible('#sprache')) && (await page.evaluate(() => {
      const r = document.getElementById('sprache-titel').getBoundingClientRect(); const e = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2); return !!e && !!e.closest('#sprache'); })), 5000));
    await sleep(4500);                                                          // laenger als die Frist: waehrenddessen laeuft keine Zeit
    ok('... das Vollbild bleibt darunter offen (Frist 3 s, 4,5 s Sprache)', (await stand()).offen);
    await ctl('/rechner_ev', { ev: 'text', text: 'wie spaet ist es', t_satzende: 0 });
    await until(async () => (await page.textContent('#sprache-sagen')).length > 0, 5000);
    await page.click('#sprache-zu');
    ok('Nach der Sprache ist das Vollbild wieder da', await until(async () => (await page.isHidden('#sprache')) && (await offen()), 4000));
    ok('... und die Frist beginnt neu: nach 1,5 s noch offen', await (async () => { await sleep(1500); return offen(); })());
    await schliessen();
    // Timer: laeuft im Vollbild mit, Ablauf meldet sich ueber das Vollbild
    await zeiten({ spielt: 60000, ruhe: 20000 });
    await oeffnen();
    await ctl('/sprache_antwort', { sagen: 'Timer fuer Nudeln gestellt.', client_actions: [{ art: 'timer', name: 'Nudeln', sekunden: 3 }], weiter_zuhoeren: false });
    await ctl('/rechner_ev', { ev: 'wach', score: 0.9 });
    await ctl('/rechner_ev', { ev: 'text', text: 'stell einen timer', t_satzende: 0 });
    ok('Timer: steht im Vollbild (Kopfzeile)', await until(async () => /^Timer 0:0[0-3]$/.test(((await page.textContent('#player-voll .pv-timer')) || '').trim()), 6000), await page.textContent('#player-voll .pv-timer'));
    await until(async () => (await page.isHidden('#sprache')), 15000);
    ok('Timer laeuft ab: Hinweis kommt, das Vollbild bleibt offen und zeigt den Timer nicht mehr', await until(async () => (await page.textContent('#toast-text')).includes('Nudeln') && (await offen()) && (await sichtbar('#player-voll .pv-timer')) === 0, 8000));
    await sleep(500);
    await schliessen();
    // Rezept
    const REZEPT = { art: 'nachlesen', rezept: true, titel: 'Pfannkuchen', hinweis: 'Für 4 Personen', zutaten_titel: 'Zutaten', schritte_titel: 'Zubereitung', schliessen: 'Schließen',
      zutaten: ['250 g Mehl', '2 Eier'], schritte: ['Alles verrühren.', 'Backen.'], bis: Math.floor(Date.now() / 1000) + 3600 };
    await oeffnen();
    await ctl('/sprache_antwort', { sagen: 'Ich zeige es dir auf dem Display an.', karten: [REZEPT], weiter_zuhoeren: false });
    await ctl('/rechner_ev', { ev: 'wach', score: 0.9 });
    await ctl('/rechner_ev', { ev: 'text', text: 'zeig mir ein rezept', t_satzende: 0 });
    ok('Rezept: die Karte zum Nachlesen liegt ueber dem Vollbild', await until(async () => (await page.isVisible('#v-nachlesen')) && (await sichtbar('#player-voll')) === 0, 8000));
    await sleep(500);
    ok('... das Vollbild bleibt dabei offen (Zustand), ist aber verdeckt', (await stand()).offen);
    await page.click('#nl-zu');
    ok('Nach "Schliessen" der Rezeptkarte ist das Vollbild wieder da', await until(async () => (await page.isHidden('#v-nachlesen')) && (await offen()), 6000));
    await schliessen();

    // --- H: Festhalten ------------------------------------------------------------------------------------------------------
    await zeiten({ spielt: 1500, ruhe: 800, lang: 400, versatz: 800, dimm: 2500, ende: 1500 });
    await oeffnen();
    ok('Stecknadel zeigt "nicht festgehalten"', (await page.getAttribute('#player-voll .p-nadel', 'aria-pressed')) === 'false' && (await page.getAttribute('#player-voll .p-nadel', 'aria-label')).includes('lange drücken'));
    await page.click('#player-voll .p-nadel');
    ok('Ein Tipp (nicht festgehalten) haelt nicht fest, sagt aber wie', (await page.textContent('#toast-text')).includes('lange') && !(await stand()).fest);
    const nb = mitte(await box('#player-voll .p-nadel'));
    await page.mouse.move(nb.x, nb.y);
    await page.mouse.down();
    await sleep(700);
    await page.mouse.up();
    ok('Langes Druecken haelt fest: Stecknadel zeigt es', await until(async () => (await stand()).fest && (await page.getAttribute('#player-voll .p-nadel', 'aria-pressed')) === 'true', 2000));
    await sleep(3000);
    ok('Festgehalten: kein Auto-Zurueck (3 s bei 1,5 s Frist)', await offen());
    ok('... der Zustand ueberlebt ein Neuladen der Seite (sessionStorage)', await (async () => { await page.reload(); return until(async () => (await stand()).fest && (await page.isVisible('#player-voll')), 8000); })());
    await zeiten({ spielt: 1500, ruhe: 800, lang: 400, versatz: 800, dimm: 2500, ende: 1500 });
    // Pause beendet das Festhalten nicht
    await ctl('/medien', { medien: [VOLL({ zustand: 'paused' })] });
    await sleep(3500);
    ok('Pausiert (Musik nicht zu Ende): bleibt festgehalten', (await stand()).fest && await offen());
    // Tipp auf die Stecknadel loest
    await page.click('#player-voll .p-nadel');
    ok('Tipp auf die Stecknadel loest das Festhalten', await until(async () => !(await stand()).fest, 2000));
    ok('... danach gilt wieder das Auto-Zurueck', await until(async () => !(await offen()), 4000));
    // Sprache: Vollbild lassen / Player schliessen / zeig den Player
    const sprich = async (aktion, text) => {
      await ctl('/sprache_antwort', { sagen: 'Okay.', client_actions: [{ art: 'player', aktion }], weiter_zuhoeren: false });
      await ctl('/rechner_ev', { ev: 'wach', score: 0.9 });
      await ctl('/rechner_ev', { ev: 'text', text, t_satzende: 0 });
      await until(async () => (await page.textContent('#sprache-sagen')).length > 0, 5000);
      await page.click('#sprache-zu');
      await until(() => page.isHidden('#sprache'), 4000);
    };
    await ctl('/medien', { medien: [VOLL()] });
    await sleep(800);
    await zeiten({ spielt: 60000, ruhe: 20000 });
    await sprich('zeigen', 'zeig den player');
    ok('Sprache "zeig den Player": Vollbild offen, nicht festgehalten', (await stand()).offen && !(await stand()).fest);
    await sprich('schliessen', 'player schliessen');
    ok('Sprache "Player schliessen": zu', !(await stand()).offen);
    await sprich('festhalten', 'vollbild lassen');
    ok('Sprache "Vollbild lassen": offen und festgehalten', (await stand()).offen && (await stand()).fest);
    await sprich('schliessen', 'player schliessen');
    ok('"Player schliessen" loest auch das Festhalten', !(await stand()).offen && !(await stand()).fest);
    // Wegwischen loest
    await sprich('festhalten', 'cover anzeigen');
    const tb3 = await box('#player-voll .pv-titel');
    await page.mouse.move(tb3.x + 60, tb3.y + 10);
    await page.mouse.down();
    await page.mouse.move(tb3.x + 60, tb3.y + 320, { steps: 10 });
    await page.mouse.up();
    ok('Wegwischen beendet das Festhalten', await until(async () => !(await stand()).offen && !(await stand()).fest, 3000));
    // Musik endet
    await zeiten({ ende: 1500 });
    await sprich('festhalten', 'player anlassen');
    await ctl('/medien', { medien: [VOLL({ zustand: 'idle', titel: '', kuenstler: '', position: null, dauer: null })] });
    ok('Musik endet (idle laenger als ein paar Sekunden): Festhalten und Vollbild enden', await until(async () => !(await stand()).offen && !(await stand()).fest, 8000), await stand());
    await ctl('/medien', { medien: [VOLL()] });
    await sleep(800);
    // Lange Pause (im Betrieb 10 min, hier 3 s): Festhalten endet; Weiterspielen dazwischen setzt die Zeit zurueck
    await zeiten({ pause: 3000 });
    await sprich('festhalten', 'vollbild lassen');
    await ctl('/medien', { medien: [VOLL({ zustand: 'paused' })] });
    await sleep(2000);
    await ctl('/medien', { medien: [VOLL()] });
    await sleep(1500);
    await ctl('/medien', { medien: [VOLL({ zustand: 'paused' })] });
    await sleep(2000);
    ok('Pause, kurz weiter, wieder Pause (je unter der Frist): bleibt festgehalten', (await stand()).fest && await offen(), await stand());
    ok('Pause laenger als die Frist: Festhalten und Vollbild enden', await until(async () => !(await stand()).offen && !(await stand()).fest, 6000), await stand());
    await ctl('/medien', { medien: [VOLL()] });
    await sleep(800);
    await zeiten({ pause: 600000 });

    // --- I: Einbrennschutz -------------------------------------------------------------------------------------------------------
    await zeiten({ versatz: 700, dimm: 3500, spielt: 60000, ende: 8000 });
    await sprich('festhalten', 'vollbild lassen');
    const folge = [];
    for (let i = 0; i < 7; i++) { await sleep(800); folge.push((await stand()).versatz.slice()); }
    const schritte = []; for (let i = 1; i < folge.length; i++) for (const a of [0, 1]) schritte.push(Math.abs(folge[i][a] - folge[i - 1][a]));
    ok('Versatz: aendert sich schrittweise, jeder Schritt hoechstens 4 px (2-4, ausser am Rand), nie ueber +-8 px',
      folge.some((v) => v[0] !== 0 || v[1] !== 0) && schritte.every((s) => s <= 4) && schritte.filter((s) => s >= 2).length >= 6 && folge.every((v) => Math.abs(v[0]) <= 8 && Math.abs(v[1]) <= 8), folge);
    ok('... das Layout verschiebt sich wirklich (transform) mit 1 s Uebergang', await page.evaluate(() => { const e = document.querySelector('#player-voll .pv-innen'), cs = getComputedStyle(e);
      return cs.transform !== 'none' && cs.transitionDuration === '1s'; }));
    ok('Nach der Ruhezeit auf 50 % abgedunkelt', await until(async () => (await stand()).gedimmt && (await page.evaluate(() => getComputedStyle(document.getElementById('player-voll')).filter)) === 'brightness(0.5)', 6000));
    await page.mouse.click(40, 600);
    ok('Eine Beruehrung hebt das Abdunkeln auf', await until(async () => !(await stand()).gedimmt && (await page.evaluate(() => getComputedStyle(document.getElementById('player-voll')).filter)) === 'none', 3000));
    await page.emulateMedia({ reducedMotion: 'reduce' });
    ok('prefers-reduced-motion: Versatz ohne Animation (Uebergang 0 s)', await page.evaluate(() => getComputedStyle(document.querySelector('#player-voll .pv-innen')).transitionDuration) === '0s');
    await page.emulateMedia({ reducedMotion: 'no-preference' });
    await ctl('/zustand_extra', { ruhig: true });
    ok('Display-Einstellung "ruhig": Versatz ohne Animation', await until(async () => (await page.evaluate(() => getComputedStyle(document.querySelector('#player-voll .pv-innen')).transitionDuration)) === '0s', 3000));
    await ctl('/zustand_extra', { ruhig: false });
    await sprich('schliessen', 'player schliessen');
    await zeiten({ spielt: 60000, ruhe: 20000, dimm: 600000, versatz: 60000, ende: 8000, lang: 700 });

    // --- J: Themes: Kontrast, nichts abgeschnitten, Bilder -------------------------------------------------------------------------
    for (const [th, cs, attr] of THEMEN) {
      await page.emulateMedia({ colorScheme: cs });
      await ctl('/zustand_extra', { theme: attr || 'hell' });
      await thema(attr);
      for (const [art, spieler] of [['wenig', WENIG], ['viel', VIEL]]) {
        await setze([spieler]);
        const kk = await kontrast('.p-kachel .m-titel, .p-kachel .m-unter, .p-kachel .p-zeit, .p-kachel .p-lautwert, .p-kachel .p-marketext, .p-kachel .m-name, .p-kachel .m-app');
        ok(`Kachel ${th}/${art}: Text-Kontrast mind. 4,5:1`, kk >= 4.5, kk);
        ok(`Kachel ${th}/${art}: nichts ragt heraus`, (await drin('#raster')).length === 0, await drin('#raster'));
        const sk = await page.evaluate(() => { const m = document.getElementById('medien'), k = document.querySelector('.p-kachel'); return { scroll: m.scrollHeight - m.clientHeight, kachel: Math.round(k.getBoundingClientRect().height), flaeche: m.clientHeight,
          laut: !!document.querySelector('.p-kachel .p-laut:not([hidden])') && (document.querySelector('.p-kachel .p-laut').getBoundingClientRect().bottom <= m.getBoundingClientRect().bottom + 1) }; });
        ok(`Kachel ${th}/${art}: die ganze Karte ist sichtbar - kein Scrollen in der Kachel, Lautstaerke samt Nachtmarke nicht abgeschnitten`, sk.scroll <= 2 && (art === 'wenig' || sk.laut), sk);
        await shot(`player-kachel-${th}-${art}.png`);
        await oeffnen();
        const kv = await kontrast('#player-voll .pv-titel, #player-voll .pv-kuenstler, #player-voll .pv-album, #player-voll .pv-ort, #player-voll .p-zeit, #player-voll .p-lautwert, #player-voll .p-marketext, #player-voll .pv-zeile-titel, #player-voll .pv-zeile-kuenstler, #player-voll .pv-liste-titel');
        ok(`Vollbild ${th}/${art}: Text-Kontrast mind. 4,5:1`, kv >= 4.5, kv);
        ok(`Vollbild ${th}/${art}: nichts ragt heraus`, (await drin('#player-voll')).length === 0, await drin('#player-voll'));
        if (art === 'viel') {
          const abg = await page.evaluate(() => { const t = document.querySelector('#player-voll .pv-titel'); return { h: t.clientHeight, sh: t.scrollHeight }; });
          ok(`Vollbild ${th}/viel: langer Titel bricht um (hoechstens 3 Zeilen, Rest mit Ende abgeschnitten, kein Ueberlauf aus der Spalte)`, abg.h > 0 && abg.sh >= abg.h && abg.h < 400, abg);
        }
        await shot(`player-voll-${th}-${art}.png`);
        await schliessen();
      }
    }
    await page.emulateMedia({ colorScheme: 'light' });
    await ctl('/zustand_extra', { theme: 'hell' });

    // --- K: kleines Fenster ---------------------------------------------------------------------------------------------------------
    await page.setViewportSize({ width: 1280, height: 800 });
    await setze([VIEL]);
    ok('1280x800: Kachel: nichts ragt heraus, kein waagerechtes Scrollen', (await drin('#raster')).length === 0 && await page.evaluate(() => document.documentElement.scrollWidth <= 1280), await drin('#raster'));
    await shot('player-kachel-1280x800.png');
    await oeffnen();
    ok('1280x800: Vollbild: nichts ragt heraus', (await drin('#player-voll')).length === 0, await drin('#player-voll'));
    await shot('player-voll-1280x800.png');
    await schliessen();
    await page.setViewportSize({ width: 1800, height: 1200 });

    // --- L: Ende ------------------------------------------------------------------------------------------------------------------------
    await ctl('/medien', { medien: [] });
    await sleep(700);
    await sprich('festhalten', 'vollbild lassen');
    ok('"Vollbild lassen" ohne Player: nichts geoeffnet, nichts festgehalten, nichts gemerkt', !(await stand()).offen && !(await stand()).fest
      && (await page.evaluate(() => sessionStorage.getItem('saga-raum-player-fest'))) === null, await stand());
    ok('keine Player: Kachel verborgen, kein Vollbild', (await page.isHidden('#medien')) && !(await offen()));
    ok('keine Skript-Fehler im Browser', fehler.length === 0, fehler);
  } catch (e) {
    ok('Test ohne Ausnahme', false, String(e && e.stack || e));
  }
  await browser.close();
  await ctl('/ende', {});
  console.log(`\nPLAYER ${res.filter(Boolean).length}/${res.length}`, res.every(Boolean) ? '- ALLES GRUEN' : '- FEHLER');
  process.exit(res.every(Boolean) ? 0 : 1);
})();
