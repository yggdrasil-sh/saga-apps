// Jetzt laeuft (3051): Kachel fuer freigegebene media_player im Ruhezustand - gross mit Cover, Titel, Fortschritt und Knoepfen,
// ruhig (aus), ausgegraut (nicht verfuegbar); Knoepfe nur fuer gemeldete Funktionen; Zustand nach Abspielen/Pause sofort erwartet;
// Raster waechst, wenn ein Player spielt; alle Themes (Kontrast), Bilder in SHOTS. 3191: EINE Karte je Player im Karussell (Pfeile,
// Punkte), Reihenfolge wie geliefert; Vorrang, Haltezeit und Vollbild prueft karussell.js.
//   RAUM_UI=... RAUM_CTL=... SHOTS=<ordner> [BROWSER=firefox] node tests/browser/medien.js   (ueber lauf.sh: SKRIPT=medien.js)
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
const M = (id, name, zustand, o) => Object.assign({ id, name, erreichbar: true, zustand, titel: '', kuenstler: '', album: '', serie: '', staffel: null, folge: null, app: '',
  funktionen: ALLE.slice(), lautstaerke: null, stumm: false, position: null, dauer: null, cover: '' }, o || {});
const MUSIK = M('m1a2b3c4', 'Wohnzimmer', 'playing', { titel: 'I Wanna Be A Hippy', kuenstler: 'Technohead', app: 'Navidrome', lautstaerke: 0.4, position: 50, dauer: 213, cover: 'abcdef012345',
  kann: ['zurueck', 'weiter', 'spulen', 'zufall', 'wiederholen', 'lautstaerke'], zufall: false, wiederholen: 'aus' });
const TV = M('m5e6f7a8', 'Fernseher', 'paused', { titel: 'Folge Eins', serie: 'Die Serie', staffel: 2, folge: 5, app: 'Netflix', funktionen: ['abspielen', 'pausieren', 'naechste', 'vorherige'] });
const AUS = M('m9a8b7c6', 'Schlafzimmer', 'off');
const WEG = M('mfedcba98', 'Küche', 'unavailable', { funktionen: [] });
const IDLE = M('m0a1b2c3d', 'Bad', 'idle');
const AKT = [{ id: 'a1b2c3d4', name: 'Küchenlicht', wirkung: 'umschalten', art: 'light', zustand: 'on', erreichbar: true },
  { id: 'e5f60718', name: 'Stehlampe', wirkung: 'ausschalten', art: 'switch', zustand: 'off', erreichbar: true }];
const ANZ = [{ id: '9f8e7d6c', name: 'Temperatur', zustand: '21.5', einheit: '°C', erreichbar: true, art: 'sensor' }];
const THEMEN = [['hell', 'light', ''], ['dunkel', 'dark', 'dunkel'], ['saga', 'dark', 'saga'], ['sayuri', 'dark', 'sayuri'], ['pergament', 'light', 'pergament']];
const L = (zuhause, rest) => ({ version: 1, spalten: 4, zeilen: 3, standard: false, kacheln: [].concat(rest, [Object.assign({ typ: 'zuhause' }, zuhause)]) });

(async () => {
  const browser = await pw[BROWSER].launch(BROWSER === 'chromium' ? { channel: E.PW_CHANNEL || undefined } : {});
  const ctx = await browser.newContext({ viewport: { width: 1800, height: 1200 }, colorScheme: 'light', locale: 'de-DE', timezoneId: 'Europe/Berlin' });
  const page = await ctx.newPage();
  const fehler = [];
  page.on('pageerror', (e) => fehler.push(String(e)));
  page.on('console', (m) => { if (m.type() === 'error' && !/status of 404/.test(m.text())) fehler.push(m.text()); });
  page.on('response', (r) => { if (r.status() >= 400 && !/favicon/.test(r.url())) fehler.push(r.status() + ' ' + r.url()); });
  const shot = async (name) => { if (!SHOTS) return; if (E.BROWSER) name = name.replace('jetzt-', 'jetzt-' + BROWSER + '-');
    await page.screenshot({ path: path.join(SHOTS, name) }); console.log('Bild ' + name); };
  const ansicht = () => page.getAttribute('#seite', 'data-ansicht');
  const thema = (th) => until(async () => (await page.evaluate(() => document.documentElement.dataset.theme || '')) === th);
  const setze = async (medien, extra) => {
    await ctl('/medien', { medien, covers: { m1a2b3c4: [200, 80, 110], m5e6f7a8: [60, 110, 200] } });
    if (extra) await ctl('/zustand_extra', extra);
    await until(async () => (await page.locator('#medien .medium').count()) === medien.length || (medien.length === 0 && (await page.isHidden('#medien'))), 8000);
    await sleep(500);
  };
  const lage = () => page.evaluate(() => {
    const r = document.getElementById('raster').getBoundingClientRect();
    const gap = parseFloat(getComputedStyle(document.getElementById('raster')).rowGap);
    const z = document.querySelector('#raster > .kachel[data-typ="zuhause"]'), l = document.querySelector('#raster > .kachel[data-typ="liste"]');
    const f = (e) => { if (!e || e.hidden) return null; const b = e.getBoundingClientRect(), fw = (r.width - 3 * gap) / 4, fh = (r.height - 2 * gap) / 3;
      return [Math.round((b.left - r.left) / (fw + gap)), Math.round((b.top - r.top) / (fh + gap)), Math.round((b.width + gap) / (fw + gap)), Math.round((b.height + gap) / (fh + gap))].join(','); };
    return { zuhause: f(z), liste: f(l), h: z && !z.hidden ? z.getBoundingClientRect().height : 0, docW: document.documentElement.scrollWidth, w: innerWidth };
  });
  // alles Sichtbare der Player-Karten liegt in der Kachel, ohne abgeschnittene Knoepfe/Texte
  const drin = () => page.evaluate(() => {
    const box = document.getElementById('medien'), kb = box.closest('.kachel').getBoundingClientRect(), out = [];
    box.querySelectorAll('.medium, .medium *').forEach((e) => {
      const cs = getComputedStyle(e); if (cs.display === 'none' || cs.visibility === 'hidden' || e.closest('[hidden]') || e.tagName === 'path') return;
      const q = e.getBoundingClientRect(); if (!q.width || !q.height) return;
      const sc = (() => { for (let p = e.parentElement; p && p !== box.parentElement; p = p.parentElement) { const o = getComputedStyle(p).overflowY; if ((o === 'auto' || o === 'scroll') && p.scrollHeight > p.clientHeight + 2) return true; } return false; })();
      if (!sc && (q.left < kb.left - 1 || q.right > kb.right + 1 || q.top < kb.top - 1 || q.bottom > kb.bottom + 1)) out.push([e.className.baseVal === undefined ? e.className : 'svg', Math.round(q.bottom - kb.bottom)]);
      if (e.classList.contains('m-knopf') && (q.width < 44 || q.height < 44)) out.push(['knopf klein', q.width, q.height]);
    });
    return out;
  });
  const sichtbar = (sel) => page.evaluate((s) => [...document.querySelectorAll(s)].filter((e) => !e.closest('[hidden]') && getComputedStyle(e).display !== 'none'
    && getComputedStyle(e).visibility !== 'hidden' && e.getBoundingClientRect().width).length, sel);
  const text = (sel) => page.evaluate((s) => [...document.querySelectorAll(s)].filter((e) => getComputedStyle(e).display !== 'none' && getComputedStyle(e).visibility !== 'hidden').map((e) => e.textContent), sel);
  const vorne = async () => { await sleep(450); return page.evaluate(() => [...document.querySelectorAll('#medien .p-folie:not(.p-aus)')].map((f) => f.dataset.id).join()); };
  const weiter = async () => { await page.click('#medien .p-pfeil[data-richtung="1"]'); return vorne(); };
  const kontrast = (sel) => page.evaluate((s) => {
    const rgb = (c) => { const m = c.match(/[\d.]+/g).map(Number); return { r: m[0], g: m[1], b: m[2], a: m.length > 3 ? m[3] : 1 }; };
    const lum = (c) => { const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); }; return 0.2126 * f(c.r) + 0.7152 * f(c.g) + 0.0722 * f(c.b); };
    const k = (e) => { let g = null; for (let p = e; p && !g; p = p.parentElement) { const c = rgb(getComputedStyle(p).backgroundColor); if (c.a > 0.5) g = c; }
      if (!g) g = rgb(getComputedStyle(document.body).backgroundColor);
      const a = lum(rgb(getComputedStyle(e).color)), b = lum(g); return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05); };
    const l = [...document.querySelectorAll(s)].filter((e) => e.offsetParent && e.textContent.trim() && !e.closest('.medium.weg'));
    return l.length ? Math.min(...l.map(k)) : 99;
  }, sel);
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
    await ctl('/ha', { aktionen: AKT, anzeigen: ANZ });

    // --- A: Standard-Raster, vier Player, dazu HA-Kacheln
    await setze([MUSIK, TV, AUS, WEG]);
    let la = await lage();
    ok('spielender Player: Zuhause waechst auf zwei Felder (Liste gibt eines ab)', la.zuhause === '2,1,2,2' && la.liste === '2,0,2,1', la);
    ok('3191: Karussell - vier Karten auf einer Bahn, genau eine sichtbar (die spielende), dazu vier Punkte und zwei Pfeile',
      (await page.locator('#medien .p-folie').count()) === 4 && (await vorne()) === 'm1a2b3c4' && (await page.locator('#medien .p-punkt').count()) === 4
      && (await sichtbar('#medien .p-pfeil')) === 2, await page.evaluate(() => [...document.querySelectorAll('#medien .medium')].map((e) => e.className)));
    ok('3191: Reihenfolge wie geliefert (nicht nach Zustand)', JSON.stringify(await page.evaluate(() => [...document.querySelectorAll('#medien .p-folie')].map((e) => e.dataset.id)))
      === JSON.stringify(['m1a2b3c4', 'm5e6f7a8', 'm9a8b7c6', 'mfedcba98']));
    ok('gross: Titel, Kuenstler, App, Name',
      (await text('.medium.gross .m-titel')).join() === 'I Wanna Be A Hippy' && (await text('.medium.gross .m-unter')).join() === 'Technohead' && (await text('.medium.gross .m-app')).join() === 'Navidrome'
      && (await text('.medium.gross .m-kopf .m-name')).join() === 'Wohnzimmer', await text('.medium.gross *'));
    ok('gross: Cover geladen (ueber den lokalen Dienst, nie direkt von HA)', await until(() => page.evaluate(() => { const i = document.querySelector('.medium.gross .m-bild'); return !!i && i.complete && i.naturalWidth > 0 && /^\/api\/medien\/m1a2b3c4\/cover\?v=abcdef012345$/.test(i.getAttribute('src')); }), 5000));
    ok('gross: Zurueck, Pause, Weiter als Knoepfe (3128: Lautstaerke ist ein Regler, Zufall/Wiederholen nur im Vollbild)', JSON.stringify(await page.evaluate(() => [...document.querySelectorAll('#medien .p-folie:not(.p-aus) .medium.gross .m-knopf')].map((b) => b.getAttribute('aria-label'))))
      === JSON.stringify(['Vorheriger Titel', 'Pause', 'Nächster Titel']));
    ok('gross: Lautstaerke 40 % (Regler) und Fortschritt', (await text('.medium.gross .p-lautwert')).join() === '40 %' && /^0:5\d$/.test((await text('.medium.gross .p-zeit.links'))[0]) && (await text('.medium.gross .p-zeit.rechts'))[0] === '3:33', await text('.medium.gross .p-zeit'));
    const z1 = (await text('.medium.gross .p-zeit.links'))[0];
    const proben = [z1];                                      // die Attrappe liefert immer 0:50; weiter zaehlt der Client bis zur naechsten Antwort
    for (let i = 0; i < 6; i++) { await sleep(250); proben.push((await text('.medium.gross .p-zeit.links'))[0]); }
    ok('Fortschritt laeuft am Client weiter, solange es spielt', proben.some((x) => x !== z1), proben);
    ok('Pfeil ›: der pausierte Fernseher als ganze Karte - Titel, Serie/Staffel/Folge, Zurueck/Abspielen/Weiter (nach "funktionen")',
      (await weiter()) === 'm5e6f7a8' && (await text('.medium.gross .m-titel')).join() === 'Folge Eins' && (await text('.medium.gross .m-unter')).join() === 'Die Serie · Staffel 2, Folge 5'
      && JSON.stringify(await page.evaluate(() => [...document.querySelectorAll('#medien .p-folie:not(.p-aus) .m-knopf')].filter((b) => !b.hidden).map((b) => b.getAttribute('aria-label'))))
        === JSON.stringify(['Vorheriger Titel', 'Abspielen', 'Nächster Titel']), await text('.medium.gross .m-titel'));
    ok('ruhig (aus): nur Name und "Aus", keine Knoepfe', (await weiter()) === 'm9a8b7c6' && (await text('.medium.ruhig .m-name')).join() === 'Schlafzimmer'
      && (await text('.medium.ruhig .m-unter')).join() === 'Aus' && (await sichtbar('.medium.ruhig .m-knopf')) === 0);
    ok('nicht verfuegbar: ausgegraut, Name, "Nicht verfügbar", keine Knoepfe', (await weiter()) === 'mfedcba98' && (await text('.medium.weg .m-unter')).join() === 'Nicht verfügbar'
      && (await sichtbar('.medium.weg .m-knopf')) === 0 && (await page.evaluate(() => getComputedStyle(document.querySelector('.medium.weg')).opacity)) < 0.7);
    ok('Pfeil › am Ende: rundum wieder die spielende Karte', (await weiter()) === 'm1a2b3c4');
    ok('Kachel "Zuhause" behaelt ihre HA-Kacheln darunter', (await sichtbar('#ha-raster .ha-kachel')) >= 2 && (await text('#ha-titel')).join() === 'Zuhause');
    ok('nichts ragt aus der Kachel, Knoepfe mind. 44 px', (await drin()).length === 0, await drin());
    ok('keine Kachel "Aus-Player" mit Entitaet im DOM', !/media_player\./.test(await page.content()));
    await shot('jetzt-hell-1800x1200.png');

    // Knopf Pause: Befehl geht an Saga, Oberflaeche zeigt sofort den erwarteten Zustand (Abspielen)
    await page.click('.medium.gross .m-knopf[data-befehl="pausieren"]');
    ok('Pause: Befehl an Saga (nur id und Befehl)', await until(async () => JSON.stringify((await ctl('/status')).medien_befehle) === JSON.stringify([['m1a2b3c4', 'pausieren']]), 4000), (await ctl('/status')).medien_befehle);
    ok('Pause: Karte zeigt sofort "Abspielen" (erwarteter Zustand), bis Home Assistant ihn meldet', await until(() => page.evaluate(() =>
      !!document.querySelector('.medium.gross.pausiert[data-id="m1a2b3c4"] .m-knopf[aria-label="Abspielen"]')), 3000));
    await shot('jetzt-hell-pausiert.png');
    { const sp = await page.locator('#medien .p-folie:not(.p-aus) .medium.gross .p-lautregler .p-spur').boundingBox(); await page.mouse.click(sp.x + sp.width * 0.7, sp.y + sp.height / 2); }
    ok('Lautstaerke-Regler: Befehl lautstaerke an Saga', await until(async () => (await ctl('/status')).medien_befehle.some((b) => b[1] === 'lautstaerke'), 4000));

    ok('nach Ablauf der erwarteten Zeit zeigt die Karte wieder den Zustand von Saga (spielt, Pause-Symbol)', await until(() => page.evaluate(() =>
      !!document.querySelector('.medium.gross.spielt[data-id="m1a2b3c4"] .m-knopf[aria-label="Pause"]')), 14000));
    // --- Themes
    for (const [th, cs, attr] of THEMEN) {
      await page.emulateMedia({ colorScheme: cs });
      await ctl('/zustand_extra', { theme: attr || 'hell' });
      await thema(attr);
      await ctl('/medien', { medien: [MUSIK, TV, AUS, WEG] });
      await sleep(900);
      await shot('jetzt-' + th + '-gross.png');
      for (const sel of ['.medium.gross .m-titel', '.medium.gross .m-unter', '.medium.gross .m-name', '.medium.gross .p-zeit', '.medium.ruhig .m-name', '.medium.ruhig .m-unter']) {
        const k = await kontrast(sel);
        ok('Theme ' + th + ': Kontrast ' + sel + ' >= 4.5 (' + k.toFixed(1) + ')', k >= 4.5);
      }
      ok('Theme ' + th + ': Knopf Abspielen/Pause lesbar (>= 3:1)', await page.evaluate(() => {
        const b = document.querySelector('.medium.gross .m-pp'); if (!b) return false;
        const rgb = (c) => c.match(/[\d.]+/g).map(Number), f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
        const L = (c) => 0.2126 * f(c[0]) + 0.7152 * f(c[1]) + 0.0722 * f(c[2]); const a = L(rgb(getComputedStyle(b).color)), g = L(rgb(getComputedStyle(b).backgroundColor));
        return (Math.max(a, g) + 0.05) / (Math.min(a, g) + 0.05) >= 3; }));
    }
    await ctl('/zustand_extra', { theme: 'hell' });
    await page.emulateMedia({ colorScheme: 'light' });
    await thema('');
    await sleep(500);

    // --- B: nur ein Player, keine HA-Kacheln: Kachel heisst "Jetzt laeuft"
    await ctl('/ha', { aktionen: [], anzeigen: [] });
    await setze([MUSIK]);
    ok('nur ein Player: Titel der Kachel "Jetzt läuft", gross', (await text('#ha-titel')).join() === 'Jetzt läuft' && (await sichtbar('#medien .medium.gross')) === 1);
    ok('3191: nur ein Player - keine Punkte, keine Pfeile', (await page.locator('#medien .p-nav, #medien .p-punkt, #medien .p-pfeil').count()) === 0);
    la = await lage();
    ok('... Zuhause (2x2) bleibt sichtbar, kein Hinweis "Keine Geräte freigegeben"', la.zuhause === '2,1,2,2' && await page.isHidden('#ha-leer'), la);
    ok('nichts ragt heraus', (await drin()).length === 0, await drin());
    await shot('jetzt-hell-nur-player.png');

    // --- C: nichts spielt: ruhig; die zusaetzliche Zeile bleibt noch 10 s (kein Flattern), dann schrumpft "Zuhause" zurueck
    await setze([AUS, IDLE, WEG]);
    la = await lage();
    ok('gerade noch gespielt: Zuhause bleibt kurz gross (Haltezeit gegen Flattern)', la.zuhause === '2,1,2,2', la);
    await sleep(10600);
    la = await lage();
    ok('nichts spielt: kein Wachstum (Zuhause bleibt 2,2,2,1), alle Karten ruhig bzw. ausgegraut, ohne Knoepfe',
      la.zuhause === '2,2,2,1' && (await page.locator('#medien .medium.gross').count()) === 0 && (await page.locator('#medien .m-knopf').count()) === 0
      && (await page.evaluate(() => [...document.querySelectorAll('#medien .medium.ruhig .m-unter')].map((e) => e.textContent).join())) === 'Aus,Nichts läuft',
      [la, await page.evaluate(() => [...document.querySelectorAll('#medien .medium .m-unter')].map((e) => e.textContent))]);
    await shot('jetzt-hell-ruhig.png');

    // pausiert allein (spielt nichts): keine zusaetzliche Zeile; Saga hat ihn fuers Ducking pausiert (geduckt): wie spielend
    await setze([Object.assign({}, TV, { funktionen: ALLE.slice() })]);
    ok('nur pausiert: Zuhause bleibt 2,2,2,1, Karte in kleiner Form mit Abspielen', (await lage()).zuhause === '2,2,2,1' && (await sichtbar('#medien .medium.gross .m-pp')) === 1, await lage());
    await setze([Object.assign({}, TV, { geduckt: true })]);
    ok('von Saga fuers Ducking pausiert (geduckt): Zuhause waechst wie bei spielend', (await lage()).zuhause === '2,1,2,2', await lage());
    await setze([Object.assign({}, TV, { zustand: 'idle', funktionen: [] })]);
    await sleep(10600);
    ok('bereit (idle): nach der Haltezeit wieder 2,2,2,1', (await lage()).zuhause === '2,2,2,1', await lage());

    // --- D: Kachel zu klein (1x1): kleine Form statt grosser Karte
    await setze([MUSIK], { layout: L({ x: 3, y: 2, w: 1, h: 1 }, [{ typ: 'uhr', x: 0, y: 0, w: 2, h: 1 }, { typ: 'termine', x: 0, y: 1, w: 2, h: 2 }, { typ: 'liste', x: 2, y: 0, w: 2, h: 2 }]) });
    la = await lage();
    ok('Zuhause 1x1 ohne Nachbarn darueber mit h>=2 (Liste endet vor Zeile 3 aber breiter): bleibt 1x1', la.zuhause === '3,2,1,1', la);
    ok('1x1: Cover, Fortschritt, Lautstaerke, Vor/Zurueck weg - Titel und Abspielen/Pause bleiben',
      (await sichtbar('.medium.gross .m-cover, .medium.gross .p-spulen, .medium.gross .p-laut, .medium.gross .m-knopf[data-befehl="naechste"]')) === 0
      && (await sichtbar('.medium.gross .m-titel')) === 1 && (await sichtbar('.medium.gross .m-pp')) === 1);
    ok('1x1: nichts ragt heraus', (await drin()).length === 0, await drin());
    await shot('jetzt-hell-klein-1x1.png');
    await setze([MUSIK], { layout: L({ x: 2, y: 0, w: 2, h: 1 }, [{ typ: 'uhr', x: 0, y: 0, w: 2, h: 1 }, { typ: 'termine', x: 0, y: 1, w: 2, h: 2 }, { typ: 'liste', x: 2, y: 1, w: 2, h: 2 }]) });
    la = await lage();
    ok('Zuhause 2x1 oben (Nachbar darunter, nicht darueber): bleibt 2x1, kleine Form', la.zuhause === '2,0,2,1' && (await sichtbar('.medium.gross .m-cover')) === 0 && (await sichtbar('.medium.gross .m-pp')) === 1, la);
    await shot('jetzt-hell-klein-2x1.png');
    await setze([MUSIK, TV], { layout: L({ x: 2, y: 1, w: 2, h: 2 }, [{ typ: 'uhr', x: 0, y: 0, w: 2, h: 1 }, { typ: 'termine', x: 0, y: 1, w: 2, h: 2 }, { typ: 'liste', x: 2, y: 0, w: 2, h: 1 }]) });
    ok('Zuhause 2x2 (eigene Lage): gross mit Cover, Liste unveraendert', (await sichtbar('.medium.gross .m-cover')) === 1 && (await lage()).zuhause === '2,1,2,2');
    await ctl('/zustand_extra', { layout: null });

    // --- E: kleines Fenster (Surface Go, 1280x800) und schmal
    await page.setViewportSize({ width: 1280, height: 800 });
    await setze([MUSIK, TV, AUS, WEG]);
    await ctl('/ha', { aktionen: AKT, anzeigen: ANZ });
    await sleep(700);
    ok('1280x800: nichts ragt heraus, kein waagerechtes Scrollen', (await drin()).length === 0 && (await lage()).docW <= 1280, [await drin(), await lage()]);
    await shot('jetzt-hell-1280x800.png');
    await page.setViewportSize({ width: 1800, height: 1200 });

    // --- F: Server ohne "medien": alles wie bisher (Anzeige mit Zustand), Kachel weg
    await ctl('/medien', { medien: [] });
    await sleep(700);
    ok('keine Player: Kachel verborgen', await page.isHidden('#medien'));
    ok('keine Skript-Fehler im Browser', fehler.length === 0, fehler);
  } catch (e) {
    ok('Test ohne Ausnahme', false, String(e && e.stack || e));
  }
  await browser.close();
  await ctl('/ende', {});
  console.log(`\nJETZT-LAEUFT ${res.filter(Boolean).length}/${res.length}`, res.every(Boolean) ? '- ALLES GRUEN' : '- FEHLER');
  process.exit(res.every(Boolean) ? 0 : 1);
})();
