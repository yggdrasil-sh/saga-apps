// Player-Karussell (3191): EINE Player-Kachel, durch die man wischt. Geprueft wird: Reihenfolge stabil (eigener Lautsprecher zuerst,
// dann wie Saga liefert, nie nach Zustand), Vorrang (alle vier Zeilen der Tabelle, dazu aeltere Saga ohne "eigen"), eigene Wahl haelt
// 30 s nach der letzten Beruehrung (gefaelschte Uhr: page.clock), offenes Vollbild haelt den Player fest, das Vollbild zeigt immer den
// sichtbaren Player (auch nach Wischen und ueber Sprache), Abfolge "A spielt -> B startet -> A stoppt -> Tipp oeffnet B", ruhige Karten
// oeffnen das Vollbild, ausgegraute nicht, ein Player = keine Punkte/Pfeile, Pfeile mit Namen, Wischen per Zug, weniger Bewegung.
// 3216: HA-Kacheln unter dem Player in kleiner Kachel Zuhause (2x1, 1x1) ganz oder gar nicht sichtbar, Rest in "+N weitere" (Abschnitt K).
// 3219: Wischen mit echtem Touch (Chromium: CDP Input.dispatchTouchEvent; Firefox: Tipps per Touch, das Wischen prueft die cage-Buehne).
// Bilder: SHOTS=<ordner> (je Theme Kachel mit zwei Playern und Vollbild nach dem Wischen auf Player 2).
//   RAUM_UI=... RAUM_CTL=... SHOTS=<ordner> [BROWSER=firefox] node tests/browser/karussell.js   (ueber lauf.sh: SKRIPT=karussell.js)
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
const LID = 'm0e1f2a3', TID = 'm5e6f7a8', AID = 'ma1a2a3a4', BID = 'mb1b2b3b4', XID = 'mc1c2c3c4', WID = 'md1d2d3d4';
const LOKAL = (z, o) => M(LID, 'Küche', z, Object.assign({ eigen: true, titel: 'Sternenlied', kuenstler: 'Die Beispielband', app: 'Music Assistant',
  lautstaerke: 0.17, cover: 'abcdef012345', kann: KANN.slice(), zufall: false, wiederholen: 'aus' }, o || {}));
const TV = (z, o) => M(TID, 'Apple TV', z, Object.assign({ eigen: false, titel: 'Folge Eins', serie: 'Die Serie', staffel: 2, folge: 5, app: 'Netflix',
  funktionen: ['abspielen', 'pausieren', 'naechste', 'vorherige'], cover: '0123456789ab' }, o || {}));
const A = (z) => M(AID, 'Wohnzimmer', z, { titel: 'Lied A', kuenstler: 'Band A', lautstaerke: 0.4 });
const B = (z) => M(BID, 'Bad', z, { titel: 'Lied B', kuenstler: 'Band B', lautstaerke: 0.3 });
const AKT = [{ id: 'a1b2c3d4', name: 'Küchenlicht', wirkung: 'umschalten', art: 'light', zustand: 'on', erreichbar: true }];
const L = (zuhause, rest) => ({ version: 1, spalten: 4, zeilen: 3, standard: false, kacheln: [].concat(rest, [Object.assign({ typ: 'zuhause' }, zuhause)]) });
const KLEIN = [['2x1', L({ x: 2, y: 0, w: 2, h: 1 }, [{ typ: 'uhr', x: 0, y: 0, w: 2, h: 1 }, { typ: 'termine', x: 0, y: 1, w: 2, h: 2 }, { typ: 'liste', x: 2, y: 1, w: 2, h: 2 }])],
  ['1x1', L({ x: 3, y: 2, w: 1, h: 1 }, [{ typ: 'uhr', x: 0, y: 0, w: 2, h: 1 }, { typ: 'termine', x: 0, y: 1, w: 2, h: 2 }, { typ: 'liste', x: 2, y: 0, w: 2, h: 2 }])]];
const THEMEN = [['dunkel', 'dark', 'dunkel'], ['saga', 'dark', 'saga'], ['sayuri', 'dark', 'sayuri'], ['pergament', 'light', 'pergament']];

(async () => {
  const browser = await pw[BROWSER].launch(BROWSER === 'chromium' ? { channel: E.PW_CHANNEL || undefined } : {});
  const ctx = await browser.newContext({ viewport: { width: 1800, height: 1200 }, colorScheme: 'dark', locale: 'de-DE', timezoneId: 'Europe/Berlin' });
  const page = await ctx.newPage();
  // gefaelschte Uhr: laeuft normal weiter, bis der Test sie vorstellt (fastForward) - nur die Seite, nicht Dienst und Attrappe
  await page.clock.install();
  const fehler = [];
  page.on('pageerror', (e) => fehler.push(String(e)));
  page.on('console', (m) => { if (m.type() === 'error' && !/status of 404/.test(m.text())) fehler.push(m.text()); });
  page.on('response', (r) => { if (r.status() >= 400 && !/favicon/.test(r.url())) fehler.push(r.status() + ' ' + r.url()); });
  const shot = async (name) => { if (!SHOTS) return; await page.screenshot({ path: path.join(SHOTS, name) }); console.log('Bild ' + name); };
  const ansicht = () => page.getAttribute('#seite', 'data-ansicht');
  const thema = (th) => until(async () => (await page.evaluate(() => document.documentElement.dataset.theme || '')) === th);
  const stand = () => page.evaluate(() => window.RaumPlayer.stand());
  const vor = async (ms) => { await page.clock.fastForward(ms); await sleep(1300); };   // Uhr vorstellen, dann einen Takt (1 s) abwarten
  const ablaufen = () => vor(31000);                                                     // eigene Wahl sicher abgelaufen
  // Ids der Karten (Reihenfolge) und die eine sichtbare
  const bahn = () => page.evaluate(() => [...document.querySelectorAll('#medien .p-folie')].map((f) => f.dataset.id));
  const sichtbareIn = (pg) => pg.evaluate(() => [...document.querySelectorAll('#medien .p-folie')].filter((f) => getComputedStyle(f).visibility !== 'hidden'
    && (() => { const a = f.getBoundingClientRect(), b = f.closest('.p-fenster').getBoundingClientRect(); return a.right > b.left + 2 && a.left < b.right - 2; })()).map((f) => f.dataset.id));
  const sichtbare = () => sichtbareIn(page);
  const vorneIn = async (pg) => { await sleep(450); const s = await sichtbareIn(pg), st = await pg.evaluate(() => window.RaumPlayer.stand());
    return s.length === 1 && s[0] === st.sichtbar ? s[0] : 'uneins:' + JSON.stringify([s, st.sichtbar]); };
  const vorne = () => vorneIn(page);
  const setze = async (medien, warte = true) => {
    await ctl('/medien', { medien, covers: { [LID]: [200, 80, 110], [TID]: [60, 110, 200] } });
    const soll = JSON.stringify(medien.map((m) => [m.id, m.zustand]));
    await until(() => page.evaluate((s) => JSON.stringify(((window.RaumApp.zustand() || {}).zustand || {}).medien.map((m) => [m.id, m.zustand])) === s, soll), 8000);
    if (warte) await sleep(500);
  };
  const offen = async () => (await stand()).offen && (await page.isVisible('#player-voll'));
  const sichtbarSel = (sel) => '#medien .p-folie:not(.p-aus) ' + sel;
  // 3310: ein Klick bis 400 ms nach dem Wischen wird bewusst verschluckt (Wisch ist kein Tipp) - erst tippen, wenn die Sperre vorbei ist
  const tippCover = async () => { await until(async () => (await stand()).klickSperre === 0, 3000, 25); await page.click(sichtbarSel('.m-cover.p-oeffnen')); return until(offen, 3000); };
  const zu = async () => { if (await offen()) { await page.click('#player-voll .p-zu'); await until(async () => !(await offen()), 3000); } };
  const befehle = async () => (await ctl('/status')).medien_befehle || [];
  // 3224: Stell-Befehle der Regler (Lautstaerke, Spulen) an die Attrappe, und der Wert des Lautstaerke-Reglers der Küche (Karte im Karussell)
  const reglerBefehle = async () => (await befehle()).filter((b) => b[1] === 'lautstaerke' || b[1] === 'spulen').length;
  const letzteLaut = async () => { const d = ((await ctl('/status')).medien_befehle_daten || []).filter((x) => x.id === LID && x.befehl === 'lautstaerke'); return d.length ? d[d.length - 1].wert : null; };
  const lautWert = (pg) => pg.getAttribute('#medien .p-folie[data-id="' + LID + '"] .p-lautregler', 'aria-valuenow');
  const sprich = async (aktion, text) => {
    await ctl('/sprache_antwort', { sagen: 'Okay.', client_actions: [{ art: 'player', aktion }], weiter_zuhoeren: false });
    await ctl('/rechner_ev', { ev: 'wach', score: 0.9 });
    await ctl('/rechner_ev', { ev: 'text', text, t_satzende: 0 });
    await until(async () => (await page.textContent('#sprache-sagen')).length > 0, 5000);
    await page.click('#sprache-zu');
    await until(() => page.isHidden('#sprache'), 4000);
  };
  const ziehen = async (dxAnteil) => {                       // Zug quer ueber das Fenster (Maus = Zeiger wie ein Finger)
    const b = await page.locator('#medien .p-fenster').boundingBox();
    const y = b.y + b.height * 0.12, x0 = b.x + b.width * (dxAnteil < 0 ? 0.8 : 0.2);
    await page.mouse.move(x0, y);
    await page.mouse.down();
    await page.mouse.move(x0 + b.width * dxAnteil, y + 4, { steps: 12 });
    await page.mouse.up();
  };
  const kontrast = (sel) => page.evaluate((s) => {
    const rgb = (c) => { const m = c.match(/[\d.]+/g).map(Number); return { r: m[0], g: m[1], b: m[2], a: m.length > 3 ? m[3] : 1 }; };
    const lum = (c) => { const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); }; return 0.2126 * f(c.r) + 0.7152 * f(c.g) + 0.0722 * f(c.b); };
    const misch = (v, u) => ({ r: v.r * v.a + u.r * (1 - v.a), g: v.g * v.a + u.g * (1 - v.a), b: v.b * v.a + u.b * (1 - v.a), a: 1 });
    const grund = (e) => { const kette = []; for (let p = e; p; p = p.parentElement) kette.push(rgb(getComputedStyle(p).backgroundColor)); let g = { r: 255, g: 255, b: 255, a: 1 };
      for (const c of kette.reverse()) g = c.a > 0 ? misch(c, g) : g; return g; };
    const k = (e) => { const g = grund(e); const f = misch(rgb(getComputedStyle(e).color), g); const a = lum(f), b = lum(g); return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05); };
    const l = [...document.querySelectorAll(s)].filter((e) => e.offsetParent !== null && getComputedStyle(e).visibility !== 'hidden' && (e.textContent.trim() || e.tagName === 'BUTTON'));
    return l.length ? Math.min(...l.map(k)) : 99;
  }, sel);
  // Kopf der sichtbaren Karte (Name des Players): sichtbar, nicht leer abgeschnitten, ueberlappt nichts und bleibt in der Karte
  const kopf = () => page.evaluate(() => {
    const k = document.querySelector('#medien .p-folie:not(.p-aus) .medium');
    const n = k && k.querySelector('.m-kopf .m-name');
    if (!n) return { name: null };
    const zu = (e) => { const cs = getComputedStyle(e); return cs.display !== 'none' && cs.visibility !== 'hidden' && !e.closest('[hidden]') && e.getBoundingClientRect().width > 0; };
    const r = (e) => e.getBoundingClientRect(), kb = r(k);
    const teile = ['.m-kopf', '.m-texte', '.p-transport', '.m-cover', '.p-spulen', '.p-laut'].map((s) => k.querySelector(s)).filter((e) => e && zu(e));
    const ueber = [];
    for (let i = 0; i < teile.length; i++) for (let j = i + 1; j < teile.length; j++) {
      const a = r(teile[i]), b = r(teile[j]);
      if (a.left < b.right - 1 && b.left < a.right - 1 && a.top < b.bottom - 1 && b.top < a.bottom - 1) ueber.push([teile[i].className, teile[j].className]);
    }
    const nb = r(n);
    return { name: n.textContent, sichtbar: zu(n) && nb.height >= 12, breit: Math.round(nb.width), ueber,
      drin: nb.left >= kb.left - 1 && nb.right <= kb.right + 1 && nb.top >= kb.top - 1 && nb.bottom <= kb.bottom + 1 };
  });
  const kopfOk = (x, name) => !!x && x.name === name && x.sichtbar && x.breit >= 40 && x.ueber.length === 0 && x.drin;
  const drin = () => page.evaluate(() => {                    // nichts Sichtbares ragt aus der Kachel; Pfeile mind. 48 px
    const box = document.getElementById('medien'), kb = box.closest('.kachel').getBoundingClientRect(), out = [];
    box.querySelectorAll('*').forEach((e) => {
      const cs = getComputedStyle(e); if (cs.display === 'none' || cs.visibility === 'hidden' || e.closest('[hidden]') || e.closest('svg')) return;
      const q = e.getBoundingClientRect(); if (!q.width || !q.height) return;
      if (e.classList.contains('p-bahn')) return;            // die Bahn selbst ist breiter verschoben, das Fenster schneidet sie ab
      if (q.left < kb.left - 1 || q.right > kb.right + 1 || q.top < kb.top - 1 || q.bottom > kb.bottom + 1) out.push([String(e.className), Math.round(q.bottom - kb.bottom), Math.round(q.right - kb.right)]);
      if (e.classList.contains('p-pfeil') && (q.width < 48 || q.height < 48)) out.push(['pfeil klein', q.width, q.height]);
    });
    return out;
  });
  // 3216: HA-Kacheln der Kachel "Zuhause" ganz oder gar nicht - sichtbarer Anteil jeder Kachel in Prozent (Schnitt mit dem
  // Raster, das sie abschneidet, und der Kachel; unsichtbar = 0) und der Text "+N weitere" im Kopf
  const haSicht = () => page.evaluate(() => {
    const g = document.getElementById('ha-raster'), gb = g.getBoundingClientRect(), kb = g.closest('.kachel').getBoundingClientRect();
    const anteile = [...g.children].map((k) => {
      const cs = getComputedStyle(k); if (cs.display === 'none' || cs.visibility === 'hidden' || k.closest('[hidden]')) return 0;
      const q = k.getBoundingClientRect(); if (!q.height) return 0;
      const oben = Math.max(q.top, gb.top, kb.top), unten = Math.min(q.bottom, gb.bottom, kb.bottom);
      return Math.round(Math.max(0, unten - oben) / q.height * 100);
    });
    const m = document.getElementById('ha-mehr');
    return { anteile, mehr: m.hidden ? '' : m.textContent };
  });
  const haGanz = (x) => !!x && x.anteile.length > 0 && x.anteile.every((a) => a <= 1 || a >= 99)
    && x.mehr === (x.anteile.filter((a) => a <= 1).length ? '+' + x.anteile.filter((a) => a <= 1).length + ' weitere' : '');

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

    // --- A: Reihenfolge stabil -------------------------------------------------------------------------------------------------
    await setze([TV('playing'), LOKAL('idle'), A('paused')]);
    ok('Reihenfolge: eigener Lautsprecher zuerst, dann wie Saga liefert (nicht nach Zustand)', JSON.stringify(await bahn()) === JSON.stringify([LID, TID, AID]), await bahn());
    await setze([A('playing'), TV('paused'), LOKAL('idle')]);
    ok('... auch wenn sich die Zustaende aendern (spielt/pausiert sortiert nichts um)', JSON.stringify(await bahn()) === JSON.stringify([LID, AID, TID]), await bahn());
    await setze([TV('off', { eigen: undefined }), A('paused')]);
    ok('aelterer Server ohne "eigen": Reihenfolge wie geliefert', JSON.stringify(await bahn()) === JSON.stringify([TID, AID]), await bahn());

    // --- B: Vorrang-Tabelle --------------------------------------------------------------------------------------------------------
    await setze([TV('idle', { titel: '' }), LOKAL('idle')]);
    ok('Vorrang 1 - keiner spielt: der eigene Lautsprecher vorne', (await vorne()) === LID, await stand());
    ok('... mit letztem Stand: vollwertige Karte mit Titel, Interpret und Cover', (await page.textContent(sichtbarSel('.p-kachel .m-titel'))) === 'Sternenlied'
      && (await page.textContent(sichtbarSel('.p-kachel .m-unter'))) === 'Die Beispielband' && (await page.locator(sichtbarSel('.p-kachel.ruhig')).count()) === 1
      && await until(() => page.evaluate(() => { const i = document.querySelector('#medien .p-folie:not(.p-aus) .m-bild'); return !!i && i.complete && i.naturalWidth > 0; }), 5000));
    ok('... Play-Knopf "Abspielen"', (await page.getAttribute(sichtbarSel('.p-kachel .p-pp'), 'aria-label')) === 'Abspielen');
    await page.click(sichtbarSel('.p-kachel .p-pp'));
    ok('... Play schickt "abspielen" an den eigenen Lautsprecher (Saga setzt fort)', await until(async () => (await befehle()).some((b) => b[0] === LID && b[1] === 'abspielen'), 4000),
      await befehle());
    await sleep(800);                                            // Antwort des Dienstes da (erst dann setzt die Seite den erwarteten Zustand)
    await ablaufen();                                            // Tipp = Beruehrung (30 s) und erwarteter Zustand (8 s) vorbei
    await setze([TV('idle', { titel: '' }), LOKAL('idle', { titel: '', kuenstler: '', cover: '' })]);
    ok('... ohne letzten Stand (Saga meldet keinen Titel): "Nichts läuft" mit Abspielen', (await vorne()) === LID
      && (await page.textContent(sichtbarSel('.p-kachel .m-titel'))) === 'Nichts läuft' && (await page.getAttribute(sichtbarSel('.p-kachel .p-pp'), 'aria-label')) === 'Abspielen',
      [await stand(), await page.textContent(sichtbarSel('.p-kachel .m-titel')).catch(String), await page.getAttribute(sichtbarSel('.p-kachel .p-pp'), 'aria-label').catch(String)]);
    await setze([TV('idle'), LOKAL('playing')]);
    ok('Vorrang 2 - nur der lokale spielt: lokal vorne', (await vorne()) === LID, await stand());
    ok('... kein Hinweis "laeuft auch"', await page.isHidden('#medien .p-hinweis'));
    await setze([TV('playing'), LOKAL('idle')]);
    ok('Vorrang 3 - nur ein anderer spielt: der andere vorne (Apple TV)', (await vorne()) === TID, await stand());
    ok('... Reihenfolge bleibt (lokal zuerst), der zweite Punkt ist an', JSON.stringify(await bahn()) === JSON.stringify([LID, TID])
      && JSON.stringify(await page.evaluate(() => [...document.querySelectorAll('#medien .p-punkt')].map((p) => p.classList.contains('an')))) === '[false,true]');
    await setze([TV('playing'), LOKAL('playing')]);
    ok('Vorrang 4 - lokal und anderer spielen: lokal vorne', (await vorne()) === LID, await stand());
    ok('... Hinweis neben den Punkten: "Apple TV läuft auch"', (await page.textContent('#medien .p-hinweis')) === 'Apple TV läuft auch' && await page.isVisible('#medien .p-hinweis'));
    await setze([TV('playing'), LOKAL('paused')]);
    ok('lokal pausiert, Apple TV spielt: Apple TV vorne (nur ein anderer spielt)', (await vorne()) === TID, await stand());
    await setze([TV('paused'), LOKAL('idle')]);
    ok('Apple TV pausiert, lokal bereit: lokal vorne (keiner spielt)', (await vorne()) === LID, await stand());
    await setze([LOKAL('idle', { geduckt: false }), TV('paused', { geduckt: true })]);
    ok('von Saga fuers Ducking pausiert (geduckt) zaehlt wie spielend: Apple TV vorne', (await vorne()) === TID, await stand());
    await setze([LOKAL('playing', { erreichbar: false, zustand: '' }), TV('idle')]);
    ok('eigener nicht erreichbar: der naechste erreichbare vorne', (await vorne()) === TID, await stand());
    // aeltere Saga ohne "eigen": spielt vor pausiert vor dem ersten
    await setze([M(XID, 'Flur', 'paused', { titel: 'Pause' }), A('idle'), B('playing')].map((m) => Object.assign(m, { eigen: undefined })));
    ok('ohne "eigen": der spielende vorne', (await vorne()) === BID, await stand());
    await setze([A('idle'), M(XID, 'Flur', 'paused', { titel: 'Pause' })]);
    ok('ohne "eigen", keiner spielt: der pausierte vor dem bereiten', (await vorne()) === XID, await stand());

    // --- C: eigene Wahl haelt 30 s nach der letzten Beruehrung (gefaelschte Uhr) --------------------------------------------------
    await setze([TV('playing'), LOKAL('playing')]);
    ok('Ausgang: lokal vorne', (await vorne()) === LID);
    ok('Vorleser: beim Aufbau keine Ansage', (await page.textContent('#medien .p-nav [aria-live="polite"]')) === '');
    await page.click('#medien .p-pfeil[data-richtung="1"]');
    ok('Pfeil ›: Apple TV vorne, als eigene Wahl', (await vorne()) === TID && (await stand()).wahl === TID, await stand());
    ok('Vorleser: der Wechsel wird angesagt (aria-live polite)', (await page.textContent('#medien .p-nav [aria-live="polite"]')) === 'Player 2 von 2: Apple TV');
    ok('Pfeile tragen den Namen des Ziels', (await page.getAttribute('#medien .p-pfeil[data-richtung="1"]', 'aria-label')) === 'Nächster Player: Küche'
      && (await page.getAttribute('#medien .p-pfeil[data-richtung="-1"]', 'aria-label')) === 'Vorheriger Player: Küche'
      && (await page.getAttribute('#medien .p-punkte', 'aria-label')) === 'Player 2 von 2: Apple TV');
    await vor(27000);
    ok('nach gut 27 s (Uhr vorgestellt): Apple TV bleibt vorne', (await vorne()) === TID && (await stand()).halten > 0, await stand());
    await vor(4000);
    ok('nach gut 31 s: wieder der Vorrang (lokal vorne)', (await vorne()) === LID && (await stand()).wahl === '', await stand());
    await page.click('#medien .p-pfeil[data-richtung="-1"]');
    ok('Pfeil ‹ (rundum): Apple TV vorne', (await vorne()) === TID);
    await vor(20000);
    await page.mouse.click((await page.locator('#medien .p-punkte').boundingBox()).x + 2, (await page.locator('#medien .p-punkte').boundingBox()).y + 2);
    await vor(20000);
    ok('Beruehrung nach 20 s verlaengert: 40 s nach dem Pfeil noch Apple TV', (await vorne()) === TID, await stand());
    await vor(11000);
    ok('... 31 s nach der letzten Beruehrung: wieder lokal', (await vorne()) === LID, await stand());
    // Wischen
    await ziehen(-0.45);
    ok('Wischen nach links: der naechste Player (Apple TV) vorne, als eigene Wahl', (await vorne()) === TID && (await stand()).wahl === TID, await stand());
    ok('... nach dem Wischen oeffnet sich kein Vollbild (kein Klick)', !(await offen()));
    await ziehen(0.45);
    ok('Wischen nach rechts: zurueck zu Küche', (await vorne()) === LID);
    await ziehen(-0.02);
    ok('zu kurzer Zug: bleibt stehen', (await vorne()) === LID);
    // zweiter Finger mitten im Wischen (auch auf einem Regler): danach steht die Bahn wieder genau auf einer Karte, nichts haengt
    // Jeder Durchgang beginnt mit Küche vorne (der Zug davor kann ein gueltiges Wischen auf Apple TV sein, das keinen Regler hat);
    // der zweite Finger trifft den sichtbaren Lautstaerke-Regler der Küche (der Spulbalken ist ohne Dauer verborgen).
    const ptr = (type, id, x, y, prim, knopf) => page.evaluate(([type, id, x, y, prim, knopf]) => document.elementFromPoint(x, y).dispatchEvent(new PointerEvent(type,
      { pointerId: id, clientX: x, clientY: y, bubbles: true, cancelable: true, pointerType: 'touch', isPrimary: prim, button: 0, buttons: knopf })), [type, id, x, y, prim, knopf]);
    for (const regler of [false, true]) {
      await ablaufen();
      ok('zweiter Finger ' + (regler ? 'auf dem Regler' : 'im Fenster') + ': Ausgang Küche vorne', (await vorne()) === LID, await stand());
      const fb = await page.locator('#medien .p-fenster').boundingBox(), y0 = fb.y + fb.height * 0.12, x0 = fb.x + fb.width * 0.7;
      const rb = await page.locator(sichtbarSel('.p-lautregler')).boundingBox();
      if (regler) ok('Lautstaerke-Regler der vorderen Karte sichtbar', !!rb && rb.width > 0 && rb.height > 0, rb);
      if (regler && !rb) continue;
      await ptr('pointerdown', 11, x0, y0, true, 1);
      for (let i = 1; i <= 6; i++) await ptr('pointermove', 11, x0 - 20 * i, y0, true, 1);
      const x2 = regler ? rb.x + rb.width / 2 : x0 - 300, y2 = regler ? rb.y + rb.height / 2 : y0 + 40;
      if (regler) ok('zweiter Finger trifft wirklich den Regler', await page.evaluate(([x, y]) => !!document.elementFromPoint(x, y).closest('.p-lautregler'), [x2, y2]));
      const nb0 = await reglerBefehle(), lw0 = await lautWert(page);
      await ptr('pointerdown', 12, x2, y2, false, 1);
      await ptr('pointerup', 12, x2, y2, false, 0);
      await ptr('pointerup', 11, x0 - 120, y0, true, 0);
      await sleep(1500);
      const rest = await page.evaluate(() => ({ tf: document.querySelector('#medien .p-bahn').style.transform, haelt: window.RaumPlayer.haelt() }));
      ok('zweiter Finger ' + (regler ? 'auf dem Regler' : 'im Fenster') + ' waehrend des Wischens: Bahn ohne Versatz, genau eine Karte, nichts haelt',
        (await sichtbare()).length === 1 && !/px/.test(rest.tf) && !rest.haelt, [rest, await sichtbare()]);
      if (regler) ok('3224: ... der Regler nimmt den zweiten Finger nicht an: kein Lautstaerke-/Spul-Befehl, Lautstaerke unveraendert',
        (await reglerBefehle()) === nb0 && (await lautWert(page)) === lw0, [nb0, await reglerBefehle(), lw0, await lautWert(page), await letzteLaut()]);
    }
    // 3224 umgekehrt: Finger 1 zieht den Lautstaerke-Regler, ein zweiter Finger wischt ueber die Karte - kein Wechsel, und gesendet
    // wird genau der Wert unter Finger 1 (die Spur darf sich unter ihm nicht verschieben)
    {
      await ablaufen();
      const rsel = sichtbarSel('.p-lautregler');
      ok('3224: Ausgang Küche vorne, Lautstaerke-Regler sichtbar', (await vorne()) === LID && await page.isVisible(rsel), await stand());
      const sp = await page.locator(rsel + ' .p-spur').boundingBox(), rb = await page.locator(rsel).boundingBox(), fb = await page.locator('#medien .p-fenster').boundingBox();
      const ry = Math.round(rb.y + rb.height / 2), rx0 = Math.round(sp.x + sp.width * 0.3), rx1 = Math.round(sp.x + sp.width * 0.4);
      const kx = Math.round(fb.x + fb.width * 0.7), ky = Math.round(fb.y + fb.height * 0.12);
      const trifft = await page.evaluate(([a, b, c, d]) => !!document.elementFromPoint(a, b).closest('.p-lautregler') && !document.elementFromPoint(c, d).closest('.p-regler')
        && !!document.elementFromPoint(c, d).closest('.p-fenster'), [rx0, ry, kx, ky]);
      ok('3224: Finger 1 trifft den Regler, Finger 2 die Karte (keinen Regler)', trifft);
      const nb0 = await reglerBefehle(), soll = Math.round((rx1 - sp.x) / sp.width * 100) / 100;
      await ptr('pointerdown', 21, rx0, ry, true, 1);
      await ptr('pointermove', 21, rx1, ry, true, 1);
      await ptr('pointerdown', 22, kx, ky, false, 1);
      for (let i = 1; i <= 8; i++) await ptr('pointermove', 22, kx - 25 * i, ky, false, 1);
      await ptr('pointerup', 22, kx - 200, ky, false, 0);
      await ptr('pointermove', 21, rx1, ry, true, 1);
      await ptr('pointerup', 21, rx1, ry, true, 0);
      await sleep(1500);
      const rest = await page.evaluate(() => ({ tf: document.querySelector('#medien .p-bahn').style.transform, haelt: window.RaumPlayer.haelt() }));
      const w = await letzteLaut();
      ok('3224: Regler zieht, zweiter Finger wischt: kein Wechsel, Bahn ohne Versatz, genau ein Lautstaerke-Befehl mit dem Wert unter Finger 1',
        (await vorne()) === LID && !/px/.test(rest.tf) && !rest.haelt && (await reglerBefehle()) === nb0 + 1 && w !== null && Math.abs(w - soll) <= 0.02,
        [await stand(), rest, nb0, await reglerBefehle(), soll, w]);
    }
    await ablaufen();
    // --- C2 (3219): Wischen mit echtem Touch ------------------------------------------------------------------------------------
    // Bei Touch haelt der Browser den Finger zuerst implizit am getroffenen Element (Titel, Cover). Uebernimmt das Fenster den Finger
    // (setPointerCapture), bekommt dieses Element lostpointercapture, das bis zum Fenster aufsteigt - das darf kein Abbruch sein.
    // a) in beiden Browsern nachgestellt: Maus-Zug ueber den Titel, mittendrin das lostpointercapture des Titels
    {
      const titelSel = sichtbarSel('.p-texte .m-titel');
      ok('3219: Ausgang Küche vorne, Titel sichtbar', (await vorne()) === LID && await page.isVisible(titelSel), await stand());
      const tb = await page.locator(titelSel).boundingBox(), fb = await page.locator('#medien .p-fenster').boundingBox();
      const x0 = tb.x + Math.min(tb.width * 0.5, 60), y0 = tb.y + tb.height / 2;
      await page.evaluate(() => { window.zeiger3219 = null; document.addEventListener('pointerdown', (e) => { window.zeiger3219 = e.pointerId; }, { capture: true, once: true }); });
      await page.mouse.move(x0, y0);
      await page.mouse.down();
      await page.mouse.move(x0 - 40, y0 + 2, { steps: 4 });
      const los = await page.evaluate((s) => {
        const t = document.querySelector(s);
        if (!t || window.zeiger3219 === null) return false;
        t.dispatchEvent(new PointerEvent('lostpointercapture', { pointerId: window.zeiger3219, bubbles: true, isPrimary: true }));
        return true;
      }, titelSel);
      await page.mouse.move(x0 - fb.width * 0.45, y0 + 4, { steps: 10 });
      await page.mouse.up();
      ok('3219: lostpointercapture des getroffenen Elements bricht das Wischen nicht ab (Apple TV vorne, kein Vollbild)', los && (await vorne()) === TID && !(await offen()),
        [los, await stand()]);
      await ziehen(0.45);
      ok('3219: ... zurueck zu Küche', (await vorne()) === LID, await stand());
      // Firefox meldet langes Druecken mit dem Finger als contextmenu und bricht den Finger ab, wenn die Seite das Menue nicht verhindert
      const menue = await page.evaluate((sels) => sels.map((s) => { const e = document.querySelector(s);
        return e ? !e.dispatchEvent(new MouseEvent('contextmenu', { bubbles: true, cancelable: true })) : 'fehlt: ' + s; }),
      [sichtbarSel('.p-texte .m-titel'), sichtbarSel('.p-lautregler'), '#medien .p-pfeil', '#player-voll .p-nadel', '#player-voll .pv-titel']);
      ok('3219: kein Kontextmenue im Karussell (Karte, Regler, Pfeil) und im Vollbild (Stecknadel)', menue.every((x) => x === true), menue);
    }
    // b) eigenes Fenster mit Touch (hasTouch): Chromium mit echten Touch-Ereignissen ueber CDP, Firefox nur Tipps (kein Touch-Zug in Playwright)
    {
      const tctx = await browser.newContext({ viewport: { width: 1800, height: 1200 }, hasTouch: true, colorScheme: 'dark', locale: 'de-DE', timezoneId: 'Europe/Berlin' });
      const tp = await tctx.newPage();
      const tfehler = [];
      tp.on('pageerror', (e) => tfehler.push(String(e)));
      tp.on('console', (m) => { if (m.type() === 'error' && !/status of 404/.test(m.text())) tfehler.push(m.text()); });
      await tp.goto(UI + '/');
      await until(async () => (await tp.getAttribute('#seite', 'data-ansicht')) === 'ruhe' && (await tp.locator('#medien .p-folie').count()) === 2);
      const tstand = () => tp.evaluate(() => window.RaumPlayer.stand());
      const tvorne = () => vorneIn(tp);
      const toffen = async () => (await tstand()).offen && (await tp.isVisible('#player-voll'));
      const tzu = async () => { if (await toffen()) { await tp.tap('#player-voll .p-zu'); await until(async () => !(await toffen()), 3000); } };
      const ruht = async () => { await sleep(600); const r = await tp.evaluate(() => ({ tf: document.querySelector('#medien .p-bahn').style.transform, haelt: window.RaumPlayer.haelt() }));
        return (await sichtbareIn(tp)).length === 1 && !/px/.test(r.tf) && !r.haelt ? true : r; };
      // Punkt auf einem sichtbaren Element der vorderen Karte, das dort wirklich getroffen wird (sonst null)
      const punkt = async (sel, fx = 0.5, fy = 0.5) => {
        const l = tp.locator(sichtbarSel(sel)).first();
        if (!(await l.isVisible())) return null;
        const b = await l.boundingBox();
        const x = Math.round(b.x + b.width * fx), y = Math.round(b.y + b.height * fy);
        return (await tp.evaluate(([x, y, s]) => { const e = document.elementFromPoint(x, y); return !!e && !!e.closest(s); }, [x, y, sichtbarSel(sel)])) ? { x, y } : null;
      };
      // zurueck auf Küche (Pfeil, zwei Player: rundum) und warten, bis nur noch ihre Karte gezeigt wird (nach dem Gleiten)
      const zuKueche = async () => {
        if ((await tvorne()) !== LID) await tp.tap('#medien .p-pfeil[data-richtung="1"]');
        return until(async () => (await tvorne()) === LID && (await tp.locator('#medien .p-folie:not(.p-aus)').count()) === 1, 4000);
      };
      const zuTV = async () => {
        if ((await tvorne()) !== TID) await tp.tap('#medien .p-pfeil[data-richtung="1"]');
        return until(async () => (await tvorne()) === TID && (await tp.locator('#medien .p-folie:not(.p-aus)').count()) === 1, 4000);
      };
      ok('3219 Touch: Ausgang Küche vorne', (await tvorne()) === LID, await tstand());
      if (BROWSER === 'chromium') {
        const cdp = await tctx.newCDPSession(tp);
        const tev = (type, pts) => cdp.send('Input.dispatchTouchEvent', { type, touchPoints: pts.map(([x, y, id]) => ({ x: Math.round(x), y: Math.round(y), id })) });
        // Finger 1 von p um (dx, dy) in 12 Schritten zu 16 ms (wie am Display). zwei(): auf halbem Weg setzt Finger 2 dort auf und hebt wieder ab.
        // halten: so viele ms still, bevor der Finger losgeht.
        const tzug = async (p, dx, dy, zwei, halten) => {
          let z2 = null;
          await tev('touchStart', [[p.x, p.y, 1]]);
          if (halten) await sleep(halten);              // Finger erst still halten
          for (let i = 1; i <= 12; i++) {
            const q = [p.x + dx * i / 12, p.y + dy * i / 12, 1];
            await tev('touchMove', [q]);
            if (zwei && i === 6) {
              z2 = await zwei();
              if (z2) { await tev('touchStart', [q, [z2.x, z2.y, 2]]); await sleep(40); await tev('touchMove', [q]); }
            }
            await sleep(16);
          }
          await tev('touchEnd', []);
          await sleep(150);
          return z2;
        };
        const fw = (await tp.locator('#medien .p-fenster').boundingBox()).width;
        const kopf = () => punkt('.m-kopf', 0.9);            // Name des Players oben in der Karte ("Küche · Dieses Display")
        let p = await kopf();
        ok('3219 Touch: Kopf der Karte sichtbar und getroffen', !!p, p);
        if (p) {
          await tzug(p, -0.45 * fw, 4);
          ok('3219 Touch: Wischen nach links -> Apple TV, kein Vollbild', (await tvorne()) === TID && !(await toffen()), await tstand());
          await zuTV();                                      // unabhaengig vom Schritt davor: Ausgang Apple TV
          p = await kopf();
          if (p) await tzug(p, 0.45 * fw, 4);
          ok('3219 Touch: Wischen nach rechts -> Küche', !!p && (await tvorne()) === LID && !(await toffen()), await tstand());
          p = await kopf();
          if (p) await tzug(p, -20, 0);
          ok('3219 Touch: kurzer Zug (20 px) -> bleibt, Bahn ohne Versatz, kein Vollbild', !!p && (await tvorne()) === LID && (await ruht()) === true && !(await toffen()), await tstand());
        }
        p = await punkt('.m-cover.p-oeffnen');
        ok('3219 Touch: Cover sichtbar und getroffen', !!p, p);
        if (p) {
          await tzug(p, -0.45 * fw, 6);
          ok('3219 Touch: Zug auf dem Cover -> Apple TV, kein Vollbild (kein Klick)', (await tvorne()) === TID && !(await toffen()), await tstand());
        }
        await zuTV();                                        // unabhaengig vom Schritt davor: Ausgang Apple TV
        p = await punkt('.p-texte .m-titel', 0.3);
        ok('3219 Touch: Titel sichtbar und getroffen', !!p, p);
        if (p) {
          await tzug(p, 0.45 * fw, 6);
          ok('3219 Touch: Zug auf dem Titel -> Küche, kein Vollbild (kein Klick)', (await tvorne()) === LID && !(await toffen()), await tstand());
        }
        await zuKueche();
        p = await punkt('.p-texte .m-titel', 0.3);
        if (p) await tzug(p, 3, 160);
        ok('3219 Touch: senkrechter Zug -> kein Wechsel, Bahn ohne Versatz, kein Vollbild', !!p && (await tvorne()) === LID && (await ruht()) === true && !(await toffen()),
          [await tstand(), await ruht()]);
        // zweiter Finger waehrend des Wischens (im Fenster, auf dem Regler): danach steht die Bahn genau auf einer Karte, nichts haelt
        for (const regler of [false, true]) {
          await zuKueche();
          p = await kopf();
          const nb0 = await reglerBefehle(), lw0 = await lautWert(tp);
          const z2 = p && await tzug(p, -0.3 * fw, 3, regler ? () => punkt('.p-lautregler') : async () => ({ x: p.x - 200, y: p.y + 80 }));
          ok('3219 Touch: zweiter Finger ' + (regler ? 'auf dem Regler' : 'im Fenster') + ' waehrend des Wischens: Bahn ohne Versatz, genau eine Karte, nichts haelt',
            !!p && !!z2 && (await ruht()) === true, [p, z2, await ruht(), await tstand()]);
          if (regler) {
            await sleep(600);
            ok('3224 Touch: ... der Regler nimmt den zweiten Finger nicht an: kein Lautstaerke-/Spul-Befehl, Lautstaerke unveraendert',
              !!z2 && (await reglerBefehle()) === nb0 && (await lautWert(tp)) === lw0, [nb0, await reglerBefehle(), lw0, await lautWert(tp), await letzteLaut()]);
          }
        }
        // 3224 umgekehrt mit echtem Touch: Finger 1 zieht den Lautstaerke-Regler, Finger 2 wischt ueber die Karte
        {
          await zuKueche();
          const rp = await punkt('.p-lautregler', 0.3), kp = await kopf();
          ok('3224 Touch: Regler und Kopf der Karte sichtbar und getroffen', !!rp && !!kp, [rp, kp]);
          if (rp && kp) {
            const spb = await tp.locator(sichtbarSel('.p-lautregler .p-spur')).first().boundingBox();
            const rx1 = Math.round(spb.x + spb.width * 0.45), soll = Math.round((rx1 - spb.x) / spb.width * 100) / 100, nb0 = await reglerBefehle();
            await tev('touchStart', [[rp.x, rp.y, 1]]);
            await tev('touchMove', [[rx1, rp.y, 1]]);
            await tev('touchStart', [[rx1, rp.y, 1], [kp.x, kp.y, 2]]);
            for (let i = 1; i <= 12; i++) { await tev('touchMove', [[rx1, rp.y, 1], [kp.x - 0.3 * fw * i / 12, kp.y, 2]]); await sleep(16); }
            await tev('touchMove', [[rx1, rp.y, 1]]);            // Finger 2 hebt ab
            await sleep(50);
            await tev('touchEnd', []);
            await sleep(800);
            const w = await letzteLaut();
            ok('3224 Touch: Regler zieht, zweiter Finger wischt: kein Wechsel, Bahn ohne Versatz, genau ein Lautstaerke-Befehl mit dem Wert unter Finger 1',
              (await tvorne()) === LID && (await ruht()) === true && (await reglerBefehle()) === nb0 + 1 && w !== null && Math.abs(w - soll) <= 0.02,
              [await tstand(), await ruht(), nb0, await reglerBefehle(), soll, w]);
          }
        }
        await zuKueche();
        // Regler per Touch: stellt die Lautstaerke, wischt nicht
        const vorL = (await befehle()).filter((b) => b[0] === LID && b[1] === 'lautstaerke').length;
        p = await punkt('.p-lautregler', 0.2);
        const rw = p ? (await tp.locator(sichtbarSel('.p-lautregler')).first().boundingBox()).width : 0;
        if (p) await tzug(p, rw * 0.5, 2);
        ok('3219 Touch: Zug auf dem Lautstaerke-Regler stellt die Lautstaerke, kein Wechsel, Bahn ohne Versatz', !!p && (await tvorne()) === LID && (await ruht()) === true
          && await until(async () => (await befehle()).filter((b) => b[0] === LID && b[1] === 'lautstaerke').length > vorL, 3000), [p, await tstand()]);
        // Verweilen: Finger erst 0,9 s still (Firefox: contextmenu nach 0,5 s), dann wischen bzw. Stecknadel festhalten
        p = await kopf();
        if (p) await tzug(p, -0.45 * fw, 3, null, 900);
        ok('3219 Touch: 0,9 s verweilen, dann wischen -> Apple TV', !!p && (await tvorne()) === TID && !(await toffen()), await tstand());
        await zuKueche();
        await tp.tap(sichtbarSel('.m-cover.p-oeffnen'));
        const nb = (await until(toffen, 3000)) && await tp.locator('#player-voll .p-nadel').boundingBox();
        if (nb) { await tev('touchStart', [[nb.x + nb.width / 2, nb.y + nb.height / 2, 1]]); await sleep(1000); await tev('touchEnd', []); await sleep(300); }
        ok('3219 Touch: Stecknadel 1 s gedrueckt halten -> festgehalten', !!nb && (await tstand()).fest === true, [nb, await tstand()]);
        if (nb) await tp.tap('#player-voll .p-nadel');
        ok('3219 Touch: ... Tipp auf die Stecknadel loest wieder', !!nb && (await until(async () => (await tstand()).fest === false, 3000)), await tstand());
        await tzu();
        await cdp.detach();
      }
      // Tipps per Touch (beide Browser): Cover und Titel oeffnen das Vollbild, Pfeil wechselt
      await zuKueche();
      ok('3219 Touch: Cover sichtbar', await tp.isVisible(sichtbarSel('.m-cover.p-oeffnen')));
      await tp.tap(sichtbarSel('.m-cover.p-oeffnen'));
      ok('3219 Touch: Tipp aufs Cover oeffnet das Vollbild (Küche)', (await until(toffen, 3000)) && (await tstand()).vollbild === LID, await tstand());
      await tzu();
      ok('3219 Touch: Titel sichtbar', await tp.isVisible(sichtbarSel('.p-texte')));
      await sleep(500);
      await tp.tap(sichtbarSel('.p-texte'));
      ok('3219 Touch: Tipp auf den Titel oeffnet das Vollbild (Küche)', (await until(toffen, 3000)) && (await tstand()).vollbild === LID, await tstand());
      await tzu();
      ok('3219 Touch: Pfeil › sichtbar', await tp.isVisible('#medien .p-pfeil[data-richtung="1"]'));
      await tp.tap('#medien .p-pfeil[data-richtung="1"]');
      ok('3219 Touch: Tipp auf den Pfeil › -> Apple TV', (await tvorne()) === TID, await tstand());
      ok('3219 Touch: keine Skript-Fehler im Touch-Fenster', tfehler.length === 0, tfehler);
      await tctx.close();
    }
    await ablaufen();

    // --- D: Vollbild zeigt den sichtbaren Player ---------------------------------------------------------------------------------
    ok('Ausgang: lokal vorne', (await vorne()) === LID);
    await ziehen(-0.45);
    ok('zum zweiten Player gewischt (Apple TV)', (await vorne()) === TID);
    ok('Tipp aufs Cover: Vollbild oeffnet sich', await tippCover());
    ok('... und zeigt genau Apple TV (Ort, Titel, Bausteine)', (await stand()).vollbild === TID && (await page.textContent('#player-voll .pv-ort')).startsWith('Apple TV')
      && (await page.textContent('#player-voll .pv-titel')) === 'Folge Eins', [await stand(), await page.textContent('#player-voll .pv-ort')]);
    await vor(40000);
    ok('offenes Vollbild zaehlt wie Beruehrung: nach 40 s noch Apple TV (Kachel und Vollbild), obwohl lokal Vorrang hat',
      (await offen()) && (await stand()).vollbild === TID && (await stand()).sichtbar === TID, await stand());
    await zu();
    await vor(27000);
    ok('nach dem Schliessen noch gut 27 s Apple TV vorne', (await vorne()) === TID, await stand());
    await vor(4000);
    ok('... dann wieder der Vorrang', (await vorne()) === LID, await stand());
    // Vollbild offen, waehrend sich der Vorrang aendert: nichts springt
    ok('Tipp oeffnet das Vollbild mit Küche', (await tippCover()) && (await stand()).vollbild === LID);
    await setze([TV('playing'), LOKAL('paused')]);
    ok('lokal pausiert (Vorrang waere Apple TV): das Vollbild bleibt bei Küche, die Kachel dahinter auch', (await offen()) && (await stand()).vollbild === LID
      && (await stand()).sichtbar === LID, await stand());
    await zu();
    await ablaufen();
    ok('nach Schliessen und Haltezeit: Apple TV vorne (Vorrang)', (await vorne()) === TID);
    // Sprache: "zeig den Player" oeffnet den sichtbaren
    await setze([TV('playing'), LOKAL('playing')]);
    await ablaufen();
    await page.click('#medien .p-pfeil[data-richtung="1"]');
    ok('Apple TV per Pfeil vorne', (await vorne()) === TID);
    await sprich('zeigen', 'zeig den player');
    ok('Sprache "zeig den Player": Vollbild mit dem sichtbaren Player (Apple TV)', (await offen()) && (await stand()).vollbild === TID, await stand());
    await sprich('schliessen', 'player schliessen');
    await ablaufen();
    await sprich('festhalten', 'vollbild lassen');
    ok('Sprache "Vollbild lassen" ohne eigene Wahl: Vollbild mit dem Vorrang-Player (Küche), festgehalten', (await offen()) && (await stand()).fest && (await stand()).vollbild === LID, await stand());
    await sprich('schliessen', 'player schliessen');
    await ablaufen();

    // --- E: Abfolge A spielt -> B startet -> A stoppt -> Tipp oeffnet B -----------------------------------------------------------
    await setze([A('playing'), B('idle')]);
    ok('A spielt: A vorne', (await vorne()) === AID, await stand());
    await setze([A('playing'), B('playing')]);
    ok('B startet: A bleibt vorne (erster spielender in der Reihenfolge)', (await vorne()) === AID, await stand());
    await setze([A('idle'), B('playing')]);
    ok('A stoppt: B vorne', (await vorne()) === BID, await stand());
    ok('Tipp auf die Karte oeffnet das Vollbild mit B', (await tippCover()) && (await stand()).vollbild === BID && (await page.textContent('#player-voll .pv-titel')) === 'Lied B',
      [await stand(), await page.textContent('#player-voll .pv-titel')]);
    await zu();
    // ... auch ueber den Titel (zweite Tippflaeche der Karte)
    await page.click(sichtbarSel('.p-texte'));
    ok('Tipp auf den Titel: ebenfalls B', (await until(offen, 3000)) && (await stand()).vollbild === BID, await stand());
    await zu();
    await ablaufen();

    // --- F: ruhige und ausgegraute Karten ---------------------------------------------------------------------------------------
    await setze([A('playing'), M(XID, 'Schlafzimmer', 'off'), M(WID, 'Keller', 'unavailable', { funktionen: [] })]);
    ok('drei Player: drei Punkte, der erste an', JSON.stringify(await page.evaluate(() => [...document.querySelectorAll('#medien .p-punkt')].map((p) => p.classList.contains('an')))) === '[true,false,false]');
    await page.click('#medien .p-pfeil[data-richtung="1"]');
    ok('ruhige Karte (aus) vorne: Name und "Aus", ohne Knoepfe', (await vorne()) === XID && (await page.textContent(sichtbarSel('.medium.ruhig .m-unter'))) === 'Aus'
      && (await page.locator(sichtbarSel('.m-knopf')).count()) === 0);
    await page.click(sichtbarSel('.medium.ruhig'));
    ok('... Tipp oeffnet das Vollbild mit genau diesem Player', (await until(offen, 3000)) && (await stand()).vollbild === XID, await stand());
    await zu();
    await page.click('#medien .p-pfeil[data-richtung="1"]');
    ok('ausgegraute Karte (nicht verfuegbar) vorne', (await vorne()) === WID && (await page.locator(sichtbarSel('.medium.weg')).count()) === 1);
    await page.click(sichtbarSel('.medium.weg'));
    await sleep(600);
    ok('... Tipp oeffnet kein Vollbild (nichts zu bedienen)', !(await offen()));
    await page.click('#medien .p-pfeil[data-richtung="1"]');
    ok('Pfeil › am Ende: rundum zum ersten', (await vorne()) === AID);
    ok('verdeckte Karten sind unsichtbar (nicht fokussierbar): genau eine Karte sichtbar', (await sichtbare()).length === 1);
    await ablaufen();

    // --- G: ein Player: keine Punkte, keine Pfeile ------------------------------------------------------------------------------------
    await setze([LOKAL('playing')]);
    ok('ein Player: keine Punkte, keine Pfeile, kein Hinweis', (await page.locator('#medien .p-nav, #medien .p-punkt, #medien .p-pfeil').count()) === 0);
    ok('... Tipp aufs Cover oeffnet ihn', (await tippCover()) && (await stand()).vollbild === LID);
    await zu();
    ok('... kein Wischen (ein Zug bewegt nichts)', await (async () => { await ziehen(-0.45); return (await vorne()) === LID && !(await offen()); })());

    // --- H: weniger Bewegung ------------------------------------------------------------------------------------------------------
    await setze([TV('playing'), LOKAL('playing')]);
    ok('Gleiten dezent (Uebergang 0,2-0,4 s)', await page.evaluate(() => { const d = parseFloat(getComputedStyle(document.querySelector('#medien .p-bahn')).transitionDuration); return d >= 0.2 && d <= 0.4; }));
    await page.emulateMedia({ reducedMotion: 'reduce' });
    ok('prefers-reduced-motion: Bahn ohne Uebergang', (await page.evaluate(() => getComputedStyle(document.querySelector('#medien .p-bahn')).transitionDuration)) === '0s');
    await page.emulateMedia({ reducedMotion: 'no-preference' });
    await ctl('/zustand_extra', { ruhig: true });
    ok('Display-Einstellung "ruhig": Bahn ohne Uebergang', await until(async () => (await page.evaluate(() => getComputedStyle(document.querySelector('#medien .p-bahn')).transitionDuration)) === '0s', 3000));
    await ctl('/zustand_extra', { ruhig: false });

    // --- I: Themes: Kachel mit zwei Playern (Punkte), Vollbild nach dem Wischen auf Player 2 -----------------------------------------
    for (const [th, cs, attr] of THEMEN) {
      await page.emulateMedia({ colorScheme: cs });
      await ctl('/zustand_extra', { theme: attr });
      await thema(attr);
      await setze([TV('playing'), LOKAL('playing')]);
      await ablaufen();
      ok(`Theme ${th}: lokal vorne, zwei Punkte, Pfeile sichtbar`, (await vorne()) === LID && (await page.locator('#medien .p-punkt').count()) === 2
        && (await page.locator('#medien .p-pfeil:visible').count()) === 2);
      const kk = await kontrast('#medien .p-hinweis, #medien .p-folie:not(.p-aus) .m-titel, #medien .p-folie:not(.p-aus) .m-unter');
      ok(`Theme ${th}: Hinweis und Texte mind. 4,5:1`, kk >= 4.5, kk);
      const pk = await kontrast('#medien .p-pfeil');
      ok(`Theme ${th}: Pfeile (Symbolfarbe) mind. 3:1`, pk >= 3, pk);
      ok(`Theme ${th}: nichts ragt aus der Kachel, Pfeile mind. 48 px`, (await drin()).length === 0, await drin());
      { const x = await haSicht(); ok(`Theme ${th}: HA-Kachel unter dem Player ganz oder gar nicht (sichtbar ${x.anteile.join('/')} %)`, haGanz(x), x); }
      ok(`Theme ${th}: Name des Players sichtbar ("Küche · Dieses Display"), ohne Ueberlappung`, kopfOk(await kopf(), 'Küche · Dieses Display'), await kopf());
      const nk = await kontrast('#medien .p-folie:not(.p-aus) .m-kopf .m-name');
      ok(`Theme ${th}: Name mind. 4,5:1`, nk >= 4.5, nk);
      await shot(`karussell-${th}-kachel.png`);
      await ziehen(-0.45);
      ok(`Theme ${th}: gewischt auf Player 2 (Apple TV)`, (await vorne()) === TID);
      ok(`Theme ${th}: auf Player 2 steht dessen Name ("Apple TV")`, kopfOk(await kopf(), 'Apple TV'), await kopf());
      ok(`Theme ${th}: Vollbild zeigt Apple TV`, (await tippCover()) && (await stand()).vollbild === TID);
      await sleep(400);
      await shot(`karussell-${th}-voll2.png`);
      await zu();
      // kleine Kachel: der Name bleibt (kompakt in einer Zeile), nichts ragt heraus oder ueberlappt
      for (const [art, lage] of KLEIN) {
        await ctl('/zustand_extra', { layout: lage });
        await sleep(900);
        ok(`Theme ${th}, Kachel ${art}: Name sichtbar ("Apple TV"), ohne Ueberlappung, nichts ragt heraus`, kopfOk(await kopf(), 'Apple TV') && (await drin()).length === 0,
          [await kopf(), await drin()]);
        { const x = await haSicht(); ok(`Theme ${th}, Kachel ${art}: HA-Kachel unter dem Player ganz oder gar nicht (sichtbar ${x.anteile.join('/')} %), Rest in "+N weitere"`, haGanz(x), x); }
        await shot(`karussell-${th}-klein-${art}.png`);
      }
      await ctl('/zustand_extra', { layout: null });
      await sleep(600);
    }
    await ctl('/zustand_extra', { theme: 'hell' });
    await page.emulateMedia({ colorScheme: 'light' });

    // --- J: kleines Fenster ---------------------------------------------------------------------------------------------------------
    await page.setViewportSize({ width: 1280, height: 800 });
    await setze([TV('playing'), LOKAL('playing'), A('paused')]);
    ok('1280x800: nichts ragt aus der Kachel, kein waagerechtes Scrollen', (await drin()).length === 0 && await page.evaluate(() => document.documentElement.scrollWidth <= 1280), await drin());
    { const x = await kopf(); ok('1280x800: Name des sichtbaren Players sichtbar, ohne Ueberlappung', !!x.name && kopfOk(x, x.name), x); }
    { const x = await haSicht(); ok(`1280x800: HA-Kacheln ganz oder gar nicht (sichtbar ${x.anteile.join('/')} %)`, haGanz(x), x); }
    await shot('karussell-1280x800.png');
    await page.setViewportSize({ width: 1800, height: 1200 });

    // --- K: 3216 - kleine Kachel "Zuhause" (2x1, 1x1) mit Player: keine angeschnittene HA-Kachel, auch mit mehreren Aktoren und
    // nach dem Wechsel Player an/aus bei gleicher Lage (das Raster wird neu vermessen, wenn ihm der Player Platz nimmt)
    const AKT5 = AKT.concat([2, 3, 4, 5].map((i) => ({ id: 'b0c0d0e' + i, name: 'Licht ' + i, wirkung: 'umschalten', art: 'light', zustand: 'off', erreichbar: true })));
    for (const [art, lage] of KLEIN) {
      await ctl('/zustand_extra', { layout: lage });
      for (const akt of [AKT, AKT5]) {
        await ctl('/ha', { aktionen: akt, anzeigen: [] });
        await setze([]);
        await sleep(700);
        { const x = await haSicht(); ok(`Kachel ${art}, ${akt.length} Aktor(en), ohne Player: HA-Kacheln ganz oder gar nicht (sichtbar ${x.anteile.join('/')} %), erste ganz`,
          haGanz(x) && x.anteile[0] >= 99, x); }
        await setze([TV('playing'), LOKAL('playing')]);
        await sleep(700);
        { const x = await haSicht(); ok(`Kachel ${art}, ${akt.length} Aktor(en), zwei Player: HA-Kacheln ganz oder gar nicht (sichtbar ${x.anteile.join('/')} %), Rest in "+N weitere"`, haGanz(x), x);
          const hit = await page.evaluate(() => { const g = document.getElementById('ha-raster'); if (!g.classList.contains('ha-nichts')) return true;
            const q = g.firstElementChild.getBoundingClientRect(), e = document.elementFromPoint(q.left + q.width / 2, Math.min(q.top + 5, innerHeight - 1));
            return !e || !e.closest('#ha-raster'); });
          ok(`Kachel ${art}, ${akt.length} Aktor(en), zwei Player: ausgeblendete HA-Kacheln sind nicht antippbar`, hit); }
        await shot(`karussell-zuhause-${art}-${akt.length}.png`);
      }
    }
    await ctl('/ha', { aktionen: AKT, anzeigen: [] });
    await ctl('/zustand_extra', { layout: null });
    await sleep(600);

    await ctl('/medien', { medien: [] });
    await sleep(800);
    ok('keine Player: Kachel verborgen', await page.isHidden('#medien'));
    ok('keine Skript-Fehler im Browser', fehler.length === 0, fehler);
  } catch (e) {
    ok('Test ohne Ausnahme', false, String(e && e.stack || e));
  }
  await browser.close();
  await ctl('/ende', {});
  console.log(`\nKARUSSELL ${res.filter(Boolean).length}/${res.length}`, res.every(Boolean) ? '- ALLES GRUEN' : '- FEHLER');
  process.exit(res.every(Boolean) ? 0 : 1);
})();
