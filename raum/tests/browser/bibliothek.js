// Bibliothek in der Vollansicht des Players (3192): Reiter Playlists, Alben, Kuenstler, Titel, Als Naechstes, Suche, Drill-down mit Zurueck.
// Geprueft wird: Aufbau (links Jetzt laeuft, rechts die Bibliothek, nichts ragt heraus), Reiter nur fuer nicht leere Ordner, Tippen auf
// Playlist/Album spielt, Titel mit "Jetzt"/"Als Naechstes", Kuenstler -> Alben -> Titel mit Zurueck (Scrollstand bleibt), lange Listen
// (122 Alben, 500 Titel) nur als sichtbare Zeilen im DOM, Cover erst bei Bedarf, Scrollen und Ziehen spielen NIE (Maus und - in Chromium -
// echte Touch-Gesten), kein Kontextmenue, Suche mit der Bildschirmtastatur, Tastatur offen = Bibliothek bleibt sichtbar, abgelaufene
// Kennung (410) laedt neu, alter Server (keine Bibliothek) ohne Meldung, verlaengerte Rueckkehrzeit beim Stoebern, Festhalten (Einbrennschutz),
// nichts als HTML, alle Themes (Kontrast), Bilder in SHOTS. 3245: Beschriftung der Kacheln und Zeilen mit Namen wie von Music Assistant
// ("Kuenstler - Album", lange Namen): Titel und Untertitel ganz sichtbar, nichts ueberlappt, getrennt am ersten " - ", in allen Themes,
// bei 1800x1200 und 1920x1280.
//   RAUM_UI=... RAUM_CTL=... SHOTS=<ordner> [BROWSER=firefox] node tests/browser/bibliothek.js   (ueber lauf.sh: SKRIPT=bibliothek.js)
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
  lautstaerke: 0.17, position: 50, dauer: 213, cover: 'abcdef012345', kann: KANN.slice(), zufall: false, wiederholen: 'aus', als_naechstes: LISTE, eigen: true, bibliothek: true }, o || {}));
const THEMEN = [['hell', 'light', ''], ['dunkel', 'dark', 'dunkel'], ['saga', 'dark', 'saga'], ['sayuri', 'dark', 'sayuri'], ['pergament', 'light', 'pergament']];

(async () => {
  const browser = await pw[BROWSER].launch(BROWSER === 'chromium' ? { channel: E.PW_CHANNEL || undefined } : {});
  const ctx = await browser.newContext({ viewport: { width: 1800, height: 1200 }, colorScheme: 'light', locale: 'de-DE', timezoneId: 'Europe/Berlin', hasTouch: BROWSER === 'chromium' });
  const page = await ctx.newPage();
  const fehler = [], fremde = [];
  page.on('pageerror', (e) => fehler.push(String(e)));
  page.on('console', (m) => { if (m.type() === 'error' && !/status of 404/.test(m.text())) fehler.push(m.text()); });
  page.on('response', (r) => { if (r.status() >= 400 && !/favicon/.test(r.url()) && !/\/bild\?/.test(r.url())) fehler.push(r.status() + ' ' + r.url()); });
  page.on('request', (r) => { const u = new URL(r.url()); if (u.host !== new URL(UI).host && !/^(data|blob):/.test(r.url())) fremde.push(r.url()); });
  const shot = async (name) => { if (!SHOTS) return; await page.screenshot({ path: path.join(SHOTS, name) }); console.log('Bild ' + name); };
  const ansicht = () => page.getAttribute('#seite', 'data-ansicht');
  const thema = (th) => until(async () => (await page.evaluate(() => document.documentElement.dataset.theme || '')) === th);
  const setze = async (medien) => {
    await ctl('/medien', { medien, covers: { m1a2b3c4: [200, 80, 110] } });
    await until(async () => (await page.locator('#medien .medium').count()) === medien.length || (medien.length === 0 && (await page.isHidden('#medien'))), 8000);
    await sleep(500);
  };
  const stand = () => page.evaluate(() => window.RaumPlayer.stand());
  const bstand = () => page.evaluate(() => (window.RaumBib ? window.RaumBib.stand() : { id: '', status: 'fehlt', tab: '' }));      // ohne RaumBib (Stand ohne die Bibliothek): rot, kein Abbruch
  const status = () => ctl('/status');
  const offen = async () => (await stand()).offen && (await page.isVisible('#player-voll'));
  const box = async (sel) => { const b = await page.locator(sel).first().boundingBox(); if (!b) throw new Error('keine Box: ' + sel); return b; };
  const oeffnen = async () => { await page.click('.p-kachel .m-cover.p-oeffnen'); return until(offen, 3000); };
  const schliessen = async () => { if (await offen()) { await page.click('#player-voll .p-zu'); await until(async () => !(await offen()), 3000); } };
  const tab = async (art) => { await page.click(`.pb-tab[data-tab="${art}"]`); await sleep(250); };
  const kachelN = () => page.locator('.pb-kachel').count();
  const zeileN = () => page.locator('.pb-zeile').count();
  const ueber = () => page.textContent('.pb-ueber');
  const warte = (fn, ms = 6000) => until(fn, ms, 80);
  const zeiten = (z) => page.evaluate((x) => Object.assign(window.RaumPlayer.zeiten, x), z);
  const bzeiten = (z) => page.evaluate((x) => Object.assign(window.RaumBib.zeiten, x), z);
  const spielen = async () => (await status()).bib_spielen;
  const toast = () => page.evaluate(() => (document.getElementById('toast').hidden ? '' : document.getElementById('toast-text').textContent));
  // Playwright scrollt vor dem Klick selbst - der Finger bremst dann die Liste und ein Tipp zaehlt nicht: erst scrollen, kurz warten, dann klicken
  const klick = async (loc, dbl) => { await loc.scrollIntoViewIfNeeded(); await sleep(300); if (dbl) await loc.dblclick(); else await loc.click(); };
  // die erste GANZ sichtbare Kachel/Zeile (die ersten im DOM sind Puffer ausserhalb des Bildes): markiert mit data-sicht="1"
  const sichtbar1 = (sel) => page.evaluate((x) => { const f = document.querySelector('.pb-fenster').getBoundingClientRect(); document.querySelectorAll('[data-sicht]').forEach((e) => e.removeAttribute('data-sicht'));
    const k = [...document.querySelectorAll(x)].find((e) => { const b = e.getBoundingClientRect(); return b.height > 0 && b.top >= f.top && b.bottom <= f.bottom; }); if (!k) return false; k.dataset.sicht = '1'; return true; }, sel);
  const tippe = async (sel) => { const b = await box(sel); await page.mouse.click(b.x + b.width / 2, b.y + b.height / 2); };
  const kontrast = (sel) => page.evaluate((s) => {
    const rgb = (c) => { const m = c.match(/[\d.]+/g).map(Number); return { r: m[0], g: m[1], b: m[2], a: m.length > 3 ? m[3] : 1 }; };
    const lum = (c) => { const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); }; return 0.2126 * f(c.r) + 0.7152 * f(c.g) + 0.0722 * f(c.b); };
    const misch = (v, u) => ({ r: v.r * v.a + u.r * (1 - v.a), g: v.g * v.a + u.g * (1 - v.a), b: v.b * v.a + u.b * (1 - v.a), a: 1 });
    const grund = (e) => { const kette = []; for (let p = e; p; p = p.parentElement) kette.push(rgb(getComputedStyle(p).backgroundColor)); let g = { r: 255, g: 255, b: 255, a: 1 };
      for (const c of kette.reverse()) g = c.a > 0 ? misch(c, g) : g; return g; };
    const k = (e) => { const g = grund(e); const f = misch(rgb(getComputedStyle(e).color), g); const a = lum(f), b = lum(g); return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05); };
    const l = [...document.querySelectorAll(s)].filter((e) => e.offsetParent !== null && e.textContent.trim() && getComputedStyle(e).visibility !== 'hidden');
    return l.length ? Math.min(...l.map(k)) : 99;
  }, sel);
  // --- 3245: Namen wie von Music Assistant -------------------------------------------------------------------------------------------
  // Der Server reicht HA-Titel durch: Alben und Titel als "Kuenstler - Name" ohne eigenen Kuenstler (unter leer), Playlists schlicht.
  // Die Attrappe liefert "Album 001" mit unter "Kuenstler 01" - hier im Browser umgeschrieben (erfundene Namen, lang genug fuer zwei Zeilen).
  const ALBUM_REST = ' - Live in einer langen Nacht', TITEL_REST = ' (eine ziemlich lange Fassung mit einem Namen, der in der Zeile sicher umbricht und weiterläuft)';
  const echt = (e) => {
    if (e.art === 'album') return Object.assign({}, e, { titel: e.unter + ' - ' + e.titel + ALBUM_REST, unter: '' });
    if (e.art === 'track' && /^Künstler \d\d$/.test(e.unter)) return Object.assign({}, e, { titel: e.unter + ' - ' + e.titel + TITEL_REST, unter: '' });
    if (e.art === 'playlist') return Object.assign({}, e, { titel: 'Unendliche Mischung (' + e.titel + ')', unter: '' });
    return e;
  };
  const BIB_RX = /\/api\/bibliothek(_suche)?$/;
  const echtAn = () => page.route(BIB_RX, async (route) => {
    const r = await route.fetch();
    let j = null;
    try { j = await r.json(); } catch (e) { j = null; }
    if (!j || !Array.isArray(j.eintraege)) { await route.fulfill({ response: r }); return; }
    j.eintraege = j.eintraege.map(echt);
    await route.fulfill({ response: r, json: j });
  });
  // jede sichtbare Kachel/Zeile: Titel und Untertitel liegen ganz in ihr, ueberlappen sich nicht (und nicht das Cover), keiner ist
  // abgeschnitten (Titel: zwei volle Zeilen oder der ganze Text, Untertitel: ganze Zeile); Kacheln/Zeilen ueberlappen sich nicht
  const beschriftung = () => page.evaluate(() => {
    const f = document.querySelector('.pb-fenster').getBoundingClientRect(), r = (e) => e.getBoundingClientRect();
    const drin = (a, b) => a.left >= b.left - 0.5 && a.right <= b.right + 0.5 && a.top >= b.top - 0.5 && a.bottom <= b.bottom + 0.5;
    const l = [...document.querySelectorAll('.pb-innen > .pb-kachel, .pb-innen > .pb-zeile')].filter((k) => { const b = r(k); return b.height > 0 && b.bottom > f.top + 1 && b.top < f.bottom - 1; });
    const fehler = [], liste = [];
    for (const k of l) {
      const t = k.querySelector('.pb-titel'), u = k.querySelector('.pb-unter'), c = k.querySelector('.pb-cover'), kn = k.querySelector('[data-aktion]');
      const kb = r(k), tb = r(t), ub = r(u), cb = r(c), lh = parseFloat(getComputedStyle(t).lineHeight), n = t.textContent;
      liste.push([n, u.textContent, kn ? kn.getAttribute('aria-label') || '' : '']);
      if (!drin(tb, kb)) fehler.push([n, 'Titel ragt aus der Kachel', Math.round(tb.top), Math.round(tb.bottom), Math.round(kb.top), Math.round(kb.bottom)]);
      if (!drin(ub, kb)) fehler.push([n, 'Untertitel ragt aus der Kachel', Math.round(ub.top), Math.round(ub.bottom), Math.round(kb.top), Math.round(kb.bottom)]);
      if (tb.bottom > ub.top + 0.5) fehler.push([n, 'Titel und Untertitel ueberlappen', Math.round(tb.bottom), Math.round(ub.top)]);
      if (k.classList.contains('pb-kachel') && cb.bottom > tb.top + 0.5) fehler.push([n, 'Cover und Titel ueberlappen', Math.round(cb.bottom), Math.round(tb.top)]);
      if (!(t.clientHeight >= 2 * lh - 1 || t.scrollHeight <= t.clientHeight + 1)) fehler.push([n, 'Titel abgeschnitten', t.clientHeight, t.scrollHeight, lh]);
      if (u.scrollHeight > u.clientHeight + 1 || ub.height < 1) fehler.push([n, 'Untertitel abgeschnitten', u.clientHeight, u.scrollHeight]);
    }
    for (let i = 0; i < l.length; i++) for (let j = i + 1; j < l.length; j++) {
      const a = r(l[i]), b = r(l[j]);
      if (Math.min(a.right, b.right) - Math.max(a.left, b.left) > 0.5 && Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > 0.5) fehler.push(['Kacheln ueberlappen', i, j]);
    }
    return { n: l.length, fehler: fehler.slice(0, 8), liste };
  });
  // virtuelle Liste: Abstand der Reihen = gemeldete Zeilenhoehe, Gesamthoehe = Reihen x Zeilenhoehe
  const raster = () => page.evaluate(() => {
    const s = window.RaumBib.stand().virtuell, innen = document.querySelector('.pb-innen'), f = document.querySelector('.pb-fenster');
    const tops = [...new Set([...innen.children].map((e) => Math.round(e.getBoundingClientRect().top - innen.getBoundingClientRect().top)))].sort((a, b) => a - b);
    const abst = tops.slice(1).map((t, i) => t - tops[i]);
    return { ok: !!s && abst.length > 0 && abst.every((d) => Math.abs(d - s.zeile) <= 1) && Math.abs(innen.offsetHeight - Math.ceil(s.n / s.spalten) * s.zeile) <= 1 && f.scrollHeight >= innen.offsetHeight,
      zeile: s && s.zeile, spalten: s && s.spalten, abst: abst.slice(0, 4), h: innen.offsetHeight, sh: f.scrollHeight };
  });
  const ERWARTET = {
    albums: [/^Album \d{3} - Live in einer langen Nacht$/, /^Künstler \d\d$/],
    playlists: [/^Unendliche Mischung \(Playlist \d\d\)$/, /^Playlist$/],
    tracks: [/^Titel \d{3} \(eine ziemlich lange Fassung/, /^Künstler \d\d$/],
  };
  // Album "X - Y": Titel Y, Untertitel X; die Ansage (aria-label) nennt den vollen Namen "X - Y"
  const getrennt = (liste, t) => liste.length > 0 && liste.every(([ti, un, al]) => ERWARTET[t][0].test(ti) && ERWARTET[t][1].test(un)
    && (t === 'playlists' ? al.endsWith(': ' + ti) : al.endsWith(': ' + un + ' - ' + ti)));
  // alles in der Bibliothek liegt im Bild und nicht ueber der Bildschirmtastatur
  const imBild = () => page.evaluate(() => {
    const p = document.querySelector('.pv-bib').getBoundingClientRect(), t = document.getElementById('tastatur');
    const frei = t && !t.hidden ? t.getBoundingClientRect().top : innerHeight;
    return { links: Math.round(p.left), rechts: Math.round(p.right - innerWidth), oben: Math.round(p.top), unten: Math.round(p.bottom - frei), b: Math.round(p.width), h: Math.round(p.height) };
  });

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

    // --- A: alter Server (keine Bibliothek) ----------------------------------------------------------------------------------------
    await setze([VOLL({ bibliothek: false })]);
    await oeffnen();
    ok('Ohne Bibliothek (aelterer Server): Vollbild wie bisher - "Als Naechstes"-Spalte, keine Bibliothek, keine Meldung',
       (await page.isVisible('#player-voll .pv-liste')) && !(await page.isVisible('#player-voll .pv-bib')) && !(await page.evaluate(() => document.getElementById('player-voll').classList.contains('mit-bib'))) && (await toast()) === '');
    await schliessen();
    await ctl('/bib', { an: false });
    await setze([VOLL({ bibliothek: true })]);
    await oeffnen();
    await sleep(800);
    ok('Server meldet bibliothek, hat die Endpunkte aber nicht (404): Reiter ausgeblendet, "Als Naechstes"-Spalte bleibt, KEINE Fehlermeldung',
       !(await page.isVisible('#player-voll .pv-bib')) && (await page.isVisible('#player-voll .pv-liste')) && (await toast()) === '' && (await bstand()).status === 'keine', await bstand());
    await schliessen();

    // --- B: Aufbau --------------------------------------------------------------------------------------------------------------------
    await ctl('/bib', { bauen: {} });
    await setze([VOLL({ bibliothek: false })]);
    await setze([VOLL()]);
    await oeffnen();
    ok('Bibliothek da: Vollbild hat .mit-bib, die Spalte "Als Naechstes" ist weg', await until(() => page.evaluate(() => document.getElementById('player-voll').classList.contains('mit-bib') && !document.querySelector('.pv-liste').offsetParent)));
    ok('Reiter: Playlists, Alben, Künstler, Titel, Als Nächstes', await until(async () => JSON.stringify(await page.locator('.pb-tab').allTextContents()) === JSON.stringify(['Playlists', 'Alben', 'Künstler', 'Titel', 'Als Nächstes'])), await page.locator('.pb-tab').allTextContents());
    ok('Erster Reiter gewaehlt (aria-selected), Ueberschrift PLAYLISTS', (await page.getAttribute('.pb-tab[data-tab="playlists"]', 'aria-selected')) === 'true' && (await ueber()) === 'PLAYLISTS', await ueber());
    ok('Reiter sind Reiter (role=tab in tablist) und mindestens 60 px hoch', (await page.getAttribute('.pb-tabs', 'role')) === 'tablist' && (await Promise.all([0, 1, 2, 3, 4].map(async (i) => (await page.locator('.pb-tab').nth(i).boundingBox()).height))).every((h) => h >= 60));
    const l = await imBild();
    ok('Bibliothek rechts, ganz im Bild', l.links > 400 && l.rechts <= 0 && l.oben >= 0 && l.unten <= 0, l);
    const lk = await page.evaluate(() => { const c = document.querySelector('.pv-cover').getBoundingClientRect(), t = document.querySelector('.pv-titel').getBoundingClientRect(), b = document.querySelector('.pv-bib').getBoundingClientRect(),
      la = document.querySelector('.pv-links .p-laut').getBoundingClientRect(); return { cover: [Math.round(c.width), Math.round(c.height)], links: Math.round(c.right) < Math.round(b.left), laut: Math.round(la.bottom - innerHeight) }; });
    ok('Links: Cover (quadratisch), Titel, Regler - Lautstaerke noch im Bild', lk.cover[0] >= 250 && Math.abs(lk.cover[0] - lk.cover[1]) <= 2 && lk.links && lk.laut <= 0, lk);
    ok('Playlists: 11 Kacheln mit Titel; Cover-Platzhalter oder Bild', await warte(async () => (await kachelN()) === 11) && (await page.locator('.pb-kachel .pb-titel').first().textContent()) === 'Playlist 01', await kachelN());
    await sleep(700);
    ok('Cover: nur fuer Eintraege mit Bild (Attrappe: bild=true), geladen ueber /api/bibliothek/<id>/bild, nie eine fremde Adresse',
       (await page.locator('.pb-kachel img.pb-bild').count()) >= 8 && fremde.length === 0, { n: await page.locator('.pb-kachel img.pb-bild').count(), fremde });
    ok('Cover-Anfragen tragen nur Kennungen (16 Hex)', (await page.evaluate(() => performance.getEntriesByType('resource').filter((e) => /\/bibliothek\//.test(e.name)).map((e) => e.name)))
       .every((u) => /\/api\/bibliothek\/m1a2b3c4\/bild\?k=[0-9a-f]{16}$/.test(u)));
    await shot('bib-' + BROWSER + '-playlists.png');

    // --- C: Tippen spielt, Scrollen nie --------------------------------------------------------------------------------------------------
    await ctl('/bib', { leeren: true });
    await klick(page.locator('.pb-kachel .pb-kachel-knopf').nth(2));
    ok('Tipp auf eine Playlist spielt sie sofort (enqueue play)', await warte(async () => (await spielen()).length === 1 && (await spielen())[0][2] === 'play' && (await spielen())[0][0] === 'm1a2b3c4'), [await spielen(), await bstand()]);
    ok('... und meldet es (Toast "Spielt: Playlist 03")', await warte(async () => (await toast()) === 'Spielt: Playlist 03'), await toast());
    await sleep(800);
    await klick(page.locator('.pb-kachel .pb-kachel-knopf').nth(2));
    await warte(async () => (await spielen()).length === 2);
    await klick(page.locator('.pb-kachel .pb-kachel-knopf').nth(2), true);
    await sleep(600);
    ok('Doppeltipp spielt nicht dreimal (Sperre je Eintrag)', (await spielen()).length <= 3, await spielen());
    await ctl('/bib', { leeren: true });
    await tab('albums');
    ok('Alben: Ueberschrift ALBEN', (await ueber()) === 'ALBEN', await ueber());
    ok('Alben: 122 Eintraege, aber nur wenige Kacheln im DOM (virtuelle Liste)', await warte(async () => { const s = await bstand(); return s.virtuell && s.virtuell.n === 122 && (await kachelN()) > 0 && (await kachelN()) < 45; }), await bstand());
    const geo = await page.evaluate(() => [...document.querySelectorAll('.pb-kachel')].slice(0, 9).map((k) => { const b = k.getBoundingClientRect(); return [Math.round(b.left), Math.round(b.top), Math.round(b.width), Math.round(b.height)]; }));
    ok('Alben: Kacheln stehen im Raster (mehrere je Reihe, gleiche Hoehe, ohne Ueberlappung)', geo.length >= 8 && geo[0][1] === geo[1][1] && geo[1][1] === geo[2][1] && geo[0][0] < geo[1][0] && geo[1][0] < geo[2][0]
       && geo[3][1] === geo[0][1] && geo[4][1] > geo[0][1] + geo[0][3] - 2 && geo[4][0] === geo[0][0] && geo[0][2] >= 200 && geo[1][0] >= geo[0][0] + geo[0][2], geo);
    const bil0 = (await status()).bib_bilder;
    ok('Alben: Cover nur fuer die sichtbaren Kacheln geholt (nicht 122)', bil0 > 0 && bil0 < 60, bil0);
    const sc = await page.evaluate(() => document.querySelector('.pb-fenster').scrollHeight);
    ok('Scrollhoehe entspricht allen 122 Alben (ca. ' + sc + ' px)', sc > 122 / 6 * 250, sc);
    // Scrollen mit dem Mausrad
    const fb = await box('.pb-fenster');
    await page.mouse.move(fb.x + fb.width / 2, fb.y + fb.height / 2);
    await page.mouse.wheel(0, 900);
    await sleep(400);
    ok('Mausrad scrollt die Liste und spielt nichts', (await page.evaluate(() => document.querySelector('.pb-fenster').scrollTop)) > 300 && (await spielen()).length === 0, await spielen());
    // Ziehen mit gedrueckter Maus ueber einer (sichtbaren) Kachel: kein Tipp
    ok('Sichtbare Kachel gefunden', await sichtbar1('.pb-kachel .pb-kachel-knopf'));
    const kb = await box('[data-sicht="1"]');
    await page.mouse.move(kb.x + 60, kb.y + 60);
    await page.mouse.down();
    await page.mouse.move(kb.x + 60, kb.y + 20, { steps: 8 });
    await page.mouse.move(kb.x + 60, kb.y + 120, { steps: 8 });
    await page.mouse.up();
    await sleep(300);
    ok('Ziehen (Finger/Maus wandert ueber 12 px) spielt NIE', (await spielen()).length === 0, [await spielen(), (await bstand()).tipp]);
    // Lange gedrueckt: kein Tipp (mehr als tippMs)
    await bzeiten({ tippMs: 600 });
    await page.mouse.move(kb.x + 80, kb.y + 80);
    await page.mouse.down();
    await sleep(900);
    await page.mouse.up();
    await sleep(300);
    ok('Zu langes Halten ist kein Tipp', (await spielen()).length === 0, [await spielen(), (await bstand()).tipp]);
    await bzeiten({ tippMs: 1500 });
    await page.mouse.click(kb.x + 80, kb.y + 80);                      // Gegenprobe: ein sauberer Tipp auf dieselbe Stelle spielt
    ok('... derselbe Ort mit sauberem Tipp spielt (die Kachel war also getroffen)', await warte(async () => (await spielen()).length === 1), [await spielen(), (await bstand()).tipp]);
    await ctl('/bib', { leeren: true });
    // Kontextmenue
    const cm = await page.evaluate(() => { const e = new MouseEvent('contextmenu', { bubbles: true, cancelable: true }); document.querySelector('.pb-kachel .pb-kachel-knopf').dispatchEvent(e); return e.defaultPrevented; });
    ok('Kein Kontextmenue (contextmenu wird verhindert)', cm === true);
    // Wischen nach unten, das in der Bibliothek beginnt (hier auf der Ueberschrift, kein Knopf), schliesst das Vollbild nicht
    const ub = await box('.pb-ueber');
    await page.mouse.move(ub.x + 20, ub.y + ub.height / 2);
    await page.mouse.down();
    await page.mouse.move(ub.x + 20, ub.y + ub.height / 2 + 400, { steps: 10 });
    await page.mouse.up();
    await sleep(400);
    ok('Wischen nach unten in der Bibliothek schliesst das Vollbild nicht', (await offen()) && (await spielen()).length === 0, await stand());
    if (BROWSER === 'chromium') {                                     // echte Touch-Gesten (Chromium), Firefox: Buehne mit uinput
      const cdp = await ctx.newCDPSession(page);
      await page.evaluate(() => { document.querySelector('.pb-fenster').scrollTop = 0; });
      await sleep(300);
      const fb2 = await box('.pb-fenster');
      const x = Math.round(fb2.x + fb2.width / 2), y = Math.round(fb2.y + fb2.height * 0.7);
      const vor = await page.evaluate(() => document.querySelector('.pb-fenster').scrollTop);
      const tp = (type, ys) => cdp.send('Input.dispatchTouchEvent', { type, touchPoints: ys === null ? [] : [{ x, y: ys }] });
      await tp('touchStart', y);
      for (let i = 1; i <= 14; i++) { await tp('touchMove', y - i * 30); await sleep(16); }
      await tp('touchEnd', null);
      await sleep(900);
      const nach = await page.evaluate(() => document.querySelector('.pb-fenster').scrollTop);
      ok('Touch-Scrollen: die Liste bewegt sich (' + vor + ' -> ' + nach + ') und spielt nichts', nach > vor + 100 && (await spielen()).length === 0, await spielen());
      await page.evaluate(() => { document.querySelector('.pb-fenster').scrollTop = 0; });
      await sleep(300);
      const mk = await page.evaluate(() => { const b = document.querySelector('.pb-kachel .pb-kachel-knopf').getBoundingClientRect(); return { x: Math.round(b.x + b.width / 2), y: Math.round(b.y + b.height / 3) }; });
      await page.touchscreen.tap(mk.x, mk.y);
      ok('Touch-Tipp auf eine Kachel spielt', await warte(async () => (await spielen()).length === 1), await spielen());
      await ctl('/bib', { leeren: true });
    }
    await sleep(800);

    // --- D: Album tippen, Titel ansehen, zurueck -------------------------------------------------------------------------------------------
    await page.evaluate(() => { document.querySelector('.pb-fenster').scrollTop = 1200; });
    await sleep(400);
    const st1 = await page.evaluate(() => document.querySelector('.pb-fenster').scrollTop);
    // die erste GANZ sichtbare Kachel (die ersten im DOM sind Puffer ausserhalb des Bildes)
    await page.evaluate(() => { const f = document.querySelector('.pb-fenster').getBoundingClientRect(); const k = [...document.querySelectorAll('.pb-kachel')].find((x) => { const b = x.getBoundingClientRect(); return b.top >= f.top && b.bottom <= f.bottom; }); k.dataset.test = 'sicht'; });
    const tid = await page.locator('.pb-kachel[data-test="sicht"] .pb-titel').textContent();
    await klick(page.locator('.pb-kachel[data-test="sicht"] .pb-oeffnen'));
    ok('Knopf "Titel" auf der Kachel oeffnet das Album: Ueberschrift ALBEN › ' + tid.toUpperCase(), await warte(async () => (await ueber()) === 'ALBEN › ' + tid.toUpperCase()), await ueber());
    ok('Album: 8 Titel als Zeilen mit "Als Nächstes" und Jetzt', await warte(async () => (await zeileN()) === 8) && (await page.locator('.pb-zeile .pb-text-knopf').count()) === 8 && (await page.locator('.pb-zeile .pb-rund').count()) === 8, await zeileN());
    ok('Zurueck-Knopf sichtbar (mind. 60 px hoch)', (await page.isVisible('.pb-zurueck')) && (await box('.pb-zurueck')).height >= 60);
    await shot('bib-' + BROWSER + '-album-titel.png');
    await page.click('.pb-zurueck');
    ok('Zurueck: wieder die Alben, Scrollstand bleibt (' + st1 + ')', await warte(async () => (await ueber()) === 'ALBEN' && Math.abs((await page.evaluate(() => document.querySelector('.pb-fenster').scrollTop)) - st1) < 40), { u: await ueber(), s: await page.evaluate(() => document.querySelector('.pb-fenster').scrollTop) });
    ok('Zurueck: kein Zurueck-Knopf mehr, nichts gespielt', !(await page.isVisible('.pb-zurueck')) && (await spielen()).length === 0);
    await page.evaluate(() => { document.querySelector('.pb-fenster').scrollTop = 1e6; });
    await sleep(500);
    ok('Ganz unten: letztes Album "Album 122" ist da, DOM bleibt klein', (await page.locator('.pb-kachel .pb-titel').allTextContents()).includes('Album 122') && (await kachelN()) < 45, await kachelN());

    // --- E: Kuenstler -> Alben -> Titel --------------------------------------------------------------------------------------------------------
    await tab('artists');
    ok('Kuenstler: 33 Eintraege als Zeilen', await warte(async () => { const s = await bstand(); return s.virtuell && s.virtuell.n === 33 && (await zeileN()) > 5; }), await bstand());
    await klick(page.locator('.pb-zeile .pb-zeilenkopf').nth(1));
    ok('Tipp auf einen Kuenstler oeffnet seine Alben (Ueberschrift KÜNSTLER › KÜNSTLER 02), spielt nichts', await warte(async () => (await ueber()) === 'KÜNSTLER › KÜNSTLER 02') && (await spielen()).length === 0, await ueber());
    ok('Alben des Kuenstlers als Kacheln (122/33 = 3 bis 4)', await warte(async () => { const n = await kachelN(); return n >= 3 && n <= 4; }), await kachelN());
    await klick(page.locator('.pb-kachel .pb-kachel-knopf').first());
    ok('Album des Kuenstlers tippen spielt es', await warte(async () => (await spielen()).length === 1 && (await spielen())[0][2] === 'play'), await spielen());
    await klick(page.locator('.pb-kachel .pb-oeffnen').first());
    ok('Weiter hinein: Kuenstler -> Album -> Titel (3 Stufen, Ueberschrift mit Pfad)', await warte(async () => /^KÜNSTLER › KÜNSTLER 02 › ALBUM \d{3}$/.test(await ueber())), await ueber());
    await page.click('.pb-zurueck');
    await warte(async () => (await ueber()) === 'KÜNSTLER › KÜNSTLER 02');
    await page.click('.pb-zurueck');
    ok('Zweimal Zurueck: wieder die Kuenstlerliste', await warte(async () => (await ueber()) === 'KÜNSTLER' && !(await page.isVisible('.pb-zurueck'))), await ueber());
    await ctl('/bib', { leeren: true });

    // --- F: Titel (500, gekappt), Jetzt / Als Naechstes ------------------------------------------------------------------------------------------
    await tab('tracks');
    ok('Titel: 500 Eintraege, nur wenige Zeilen im DOM', await warte(async () => { const s = await bstand(); return s.virtuell && s.virtuell.n === 500 && (await zeileN()) > 5 && (await zeileN()) < 40; }), await bstand());
    ok('Titel: Hinweis, dass gekuerzt wurde und die Suche alles findet', await warte(async () => /Nur die ersten 500 Einträge.*Suche/.test(await page.textContent('.pb-hinweis'))), await page.textContent('.pb-hinweis'));
    const z0 = page.locator('.pb-zeile').first();
    ok('Titelzeile: Name, Kuenstler, Knoepfe "Als Nächstes" und Jetzt, beide mind. 60 px', (await z0.locator('.pb-titel').textContent()) === 'Titel 001' && (await z0.locator('.pb-text-knopf').textContent()) === 'Als Nächstes'
      && (await z0.locator('.pb-text-knopf').boundingBox()).height >= 60 && (await z0.locator('.pb-rund').boundingBox()).width >= 60);
    await klick(z0.locator('.pb-titel'));
    await sleep(300);
    ok('Tipp auf Name/Kuenstler einer Titelzeile spielt NICHT (nur die Knoepfe)', (await spielen()).length === 0, await spielen());
    await klick(z0.locator('.pb-text-knopf'));
    ok('Titel "Als Nächstes": enqueue next', await warte(async () => (await spielen()).length === 1 && (await spielen())[0][2] === 'next'), await spielen());
    ok('... Toast "Als Nächstes: Titel 001"', await warte(async () => (await toast()) === 'Als Nächstes: Titel 001'), await toast());
    await klick(page.locator('.pb-zeile').nth(1).locator('.pb-rund'));
    ok('Titel "Jetzt": enqueue play, anderer Titel', await warte(async () => (await spielen()).length === 2 && (await spielen())[1][2] === 'play' && (await spielen())[1][1] !== (await spielen())[0][1]), await spielen());
    await page.evaluate(() => { document.querySelector('.pb-fenster').scrollTop = 1e6; });
    await sleep(500);
    ok('Titel ganz unten: Titel 500 da', (await page.locator('.pb-zeile .pb-titel').allTextContents()).includes('Titel 500'));
    await ctl('/bib', { leeren: true });

    // --- G: Als Naechstes -------------------------------------------------------------------------------------------------------------------
    await tab('next');
    ok('Als Naechstes: die Warteschlange des Players (3 Titel), nur lesen - keine Knoepfe', (await page.locator('.pb-zeile .pb-titel').allTextContents()).join('|') === 'Lied Zwei|Lied Drei|Lied Vier' && (await page.locator('.pb-zeile button').count()) === 0, await page.locator('.pb-zeile .pb-titel').allTextContents());
    await setze([VOLL({ als_naechstes: [] })]);
    ok('Als Naechstes leer: Hinweis', await warte(async () => /Warteschlange ist leer/.test(await page.textContent('.pb-fenster'))));
    await setze([VOLL()]);

    // --- H: Suche mit der Bildschirmtastatur ------------------------------------------------------------------------------------------------------
    await tab('albums');
    await tippe('#pb-suche');
    ok('Tipp auf das Suchfeld oeffnet die Bildschirmtastatur', await warte(async () => (await page.isVisible('#tastatur')) && (await page.evaluate(() => document.body.classList.contains('tastatur-offen')))));
    const li = await imBild();
    ok('Tastatur offen: Bibliothek liegt ganz ueber der Tastatur und im Bild, mit Platz fuer Treffer', li.unten <= 0 && li.oben >= 0 && li.h >= 450, li);
    ok('Tastatur offen: die Lautstaerke links ist weg, Titel und Transport bleiben im Bild', await page.evaluate(() => { const t = document.getElementById('tastatur').getBoundingClientRect(); return [...document.querySelectorAll('.pv-links .p-transport, .pv-links .pv-titel')].every((e) => e.getBoundingClientRect().bottom <= t.top + 1); }));
    await shot('bib-' + BROWSER + '-tastatur.png');
    await page.keyboard.type('Album 05');
    ok('Eingabe landet im Suchfeld', await warte(async () => /Album 05/.test(await page.textContent('#pb-suche'))), await page.textContent('#pb-suche'));
    ok('Suche laeuft nach kurzer Pause (nicht je Taste): eine Anfrage "Album 05"', await warte(async () => { const s = (await status()).bib_suchen; return s.length >= 1 && s[s.length - 1][1] === 'Album 05'; }) && (await status()).bib_suchen.length <= 3, (await status()).bib_suchen);
    ok('Treffer: Ueberschrift SUCHE „ALBUM 05“, Treffer als Kacheln (Alben), kein Reiter gewaehlt', await warte(async () => (await ueber()) === 'SUCHE „ALBUM 05“' && (await kachelN()) >= 5 && (await page.locator('.pb-tab.an').count()) === 0), await ueber());
    await page.click('.pb-leer');
    ok('Leeren (X): Suche weg, wieder der gewaehlte Reiter Alben', await warte(async () => (await ueber()) === 'ALBEN' && (await page.getAttribute('.pb-tab[data-tab="albums"]', 'aria-selected')) === 'true'), await ueber());
    await page.keyboard.type('Titel 03');
    await warte(async () => /SUCHE/.test(await ueber()));
    ok('Titelsuche: gemischte Treffer als Zeilen (Titel mit Knoepfen)', await warte(async () => (await zeileN()) >= 5 && (await page.locator('.pb-zeile .pb-text-knopf').count()) >= 5), await zeileN());
    await shot('bib-' + BROWSER + '-suche.png');
    const nSuchen = (await status()).bib_suchen.length;
    await page.click('#tastatur .taste.fertig, #tastatur [data-aktion="fertig"]');
    ok('"Fertig" schliesst die Tastatur, Treffer bleiben', await warte(async () => !(await page.isVisible('#tastatur')) && /SUCHE/.test(await ueber())));
    await sleep(500);
    ok('"Fertig" fragt Saga nicht noch einmal nach demselben Text', (await status()).bib_suchen.length === nSuchen, (await status()).bib_suchen);
    await tab('playlists');
    ok('Reiter waehlen leert die Suche', (await page.textContent('#pb-suche')).trim() === '' || (await page.evaluate(() => document.getElementById('pb-suche').classList.contains('leer'))));
    ok('Eine Suche unter 2 Zeichen sucht nicht', await (async () => { const n = (await status()).bib_suchen.length; await tippe('#pb-suche'); await page.keyboard.type('x'); await sleep(900); const r = (await status()).bib_suchen.length === n; await page.click('.pb-leer'); await page.click('#tastatur [data-aktion="fertig"]'); return r; })());

    // --- I: abgelaufene Kennung (410) -------------------------------------------------------------------------------------------------------------------
    await tab('albums');
    await warte(async () => (await kachelN()) > 0);
    await ctl('/bib', { leeren: true, fehler: { spielen: [403, 'raum_bibliothek_unbekannt'] } });
    await klick(page.locator('.pb-kachel .pb-kachel-knopf').first());
    ok('Abgelaufene Kennung: Hinweis, Liste laedt neu (Reiter wieder da)', await warte(async () => /abgelaufen/.test(await toast())) && await warte(async () => (await kachelN()) > 0 && (await ctl('/status')).bib_abrufe.length >= 1), await toast());
    await sleep(900);
    await klick(page.locator('.pb-kachel .pb-kachel-knopf').first());
    ok('... danach spielt der naechste Tipp', await warte(async () => (await spielen()).length >= 1), await spielen());
    await ctl('/bib', { fehler: { liste: [502, 'raum_ha_fehler'] } });
    await tab('artists');
    ok('Fehler beim Laden einer Liste: Satz und "Neu laden", kein Absturz', await warte(async () => /nicht geklappt|Fehler/.test(await page.textContent('.pb-fenster')) && (await page.locator('.pb-neu').count()) === 1), await page.textContent('.pb-fenster'));
    await page.click('.pb-neu');
    ok('Neu laden holt die Liste', await warte(async () => (await zeileN()) > 5), await zeileN());

    // --- J: nichts als HTML -------------------------------------------------------------------------------------------------------------------------------
    await setze([VOLL({ als_naechstes: [{ titel: '<img src=x onerror=window.__xss=1>Lied', kuenstler: '<b>fett</b>' }] })]);
    await tab('next');
    ok('Texte sind nur Text (kein HTML aus der Warteschlange)', (await page.evaluate(() => !window.__xss && !document.querySelector('.pb-fenster img[src="x"]') && !document.querySelector('.pb-fenster b'))) && /<img src=x/.test(await page.textContent('.pb-fenster')));
    await setze([VOLL()]);

    // --- K: nur nicht leere Ordner ------------------------------------------------------------------------------------------------------------------------
    await schliessen();
    await ctl('/bib', { bauen: { mit_ordner: ['albums'], titel: 12 } });
    await oeffnen();
    ok('Nur ein nicht leerer Ordner: Reiter Alben und Als Nächstes', await warte(async () => JSON.stringify(await page.locator('.pb-tab').allTextContents()) === JSON.stringify(['Alben', 'Als Nächstes'])), await page.locator('.pb-tab').allTextContents());
    await schliessen();
    await ctl('/bib', { bauen: {} });

    // --- L: Rueckkehr beim Stoebern ------------------------------------------------------------------------------------------------------------------------------
    await zeiten({ spielt: 1500, ruhe: 1500, stoebern: 5000 });
    await oeffnen();
    ok('Ohne Bedienung kehrt das Vollbild nach der kurzen Zeit zurueck', await until(async () => !(await offen()), 4000));
    await oeffnen();
    await sleep(900);
    await klick(page.locator('.pb-tab[data-tab="albums"]'));
    await sleep(1000);
    await page.mouse.move(900, 600);
    await page.mouse.wheel(0, 300);
    await sleep(2800);                                                  // laenger als die normale Zeit (1,5 s) ohne Beruehrung, kuerzer als Z.stoebern (5 s)
    ok('Beim Stoebern (Tippen, Scrollen) bleibt es nach der normalen Zeit noch offen', (await offen()) && (await stand()).stoebert === true, await stand());
    ok('... und kehrt nach der verlaengerten Zeit zurueck', await until(async () => !(await offen()), 8000));
    await zeiten({ spielt: 60000, ruhe: 20000, stoebern: 120000 });
    ok('Beim Schliessen ist die Bibliothek weg (Zustand zurueckgesetzt)', (await bstand()).id === '' && (await page.locator('.pb-kachel, .pb-zeile').count()) === 0, await bstand());

    // --- M: Festhalten (Einbrennschutz) ------------------------------------------------------------------------------------------------------------------
    await zeiten({ versatz: 400, dimm: 1500 });
    await oeffnen();
    await tab('albums');
    const nb = await box('#player-voll .p-nadel');
    await page.mouse.move(nb.x + nb.width / 2, nb.y + nb.height / 2);
    await page.mouse.down();
    await sleep(900);
    await page.mouse.up();
    ok('Festhalten (lange auf die Stecknadel)', await until(async () => (await stand()).fest, 2500));
    ok('Festgehalten: Einbrennschutz verschiebt das Vollbild samt Bibliothek in kleinen Schritten', await until(async () => { const s = await stand(); return s.versatz[0] !== 0 || s.versatz[1] !== 0; }, 4000), await stand());
    ok('Festgehalten: die Bibliothek bleibt bedienbar (Tipp auf eine Kachel spielt)', await (async () => { await ctl('/bib', { leeren: true }); await tippe('.pb-kachel .pb-kachel-knopf'); return warte(async () => (await spielen()).length === 1); })(), await spielen());
    await page.mouse.move(2, 2);                                        // der Zeiger ruht am Rand (ein bewegter Inhalt unter ihm loest sonst Zeigerereignisse aus)
    await sleep(500);
    ok('Festgehalten und ohne Bedienung: nach der Dimmzeit abgedunkelt (50 %), Beruehren hebt es auf', (await until(async () => (await stand()).gedimmt === true, 5000)) && await (async () => { await page.mouse.click(1000, 700); return until(async () => !(await stand()).gedimmt, 1500); })(), await stand());
    await zeiten({ versatz: 600000, dimm: 600000 });                    // der Einbrennschutz bewegt sonst die Knoepfe unter dem Zeiger (nicht "stabil")
    await sleep(700);
    await page.mouse.move(2, 2);
    await tippe('#player-voll .p-nadel');
    ok('Tipp auf die Stecknadel loest das Festhalten', await until(async () => !(await stand()).fest, 2500), await stand());
    await tippe('#player-voll .p-zu');
    await until(async () => !(await offen()), 3000);
    await zeiten({ versatz: 60000, dimm: 600000 });

    // --- N: Themes: Kontrast, nichts ragt heraus, Beschriftung (3245), Bilder ----------------------------------------------------------------------------------------
    await echtAn();                                                     // ab hier Namen wie von Music Assistant ("Kuenstler - Album")
    let erstes = true;
    for (const [th, cs, attr] of THEMEN) {
      await page.emulateMedia({ colorScheme: cs });
      await ctl('/zustand_extra', { theme: attr || 'hell' });
      await thema(attr);
      await setze([VOLL()]);
      await oeffnen();
      await page.evaluate(() => document.fonts.ready.then(() => true));
      for (const [vb, vh] of [[1800, 1200], [1920, 1280]]) {
        await page.setViewportSize({ width: vb, height: vh });
        await sleep(400);
        for (const t of ['playlists', 'albums', 'tracks']) {
          await tab(t);
          await warte(async () => { const s = await bstand(); return s.virtuell && s.virtuell.n > 5 && (await page.locator('.pb-innen > *').count()) > 3; });
          await sleep(400);
          if (vb === 1800 && t !== 'playlists') {
            const k = await kontrast('.pv-bib .pb-titel, .pv-bib .pb-unter, .pv-bib .pb-tab, .pv-bib .pb-ueber, .pv-bib .pb-hinweis, .pv-bib .pb-text-knopf');
            ok(`Bibliothek ${th}/${t}: Text-Kontrast mind. 4,5:1`, k >= 4.5, k);
            const g = await imBild();
            ok(`Bibliothek ${th}/${t}: ganz im Bild`, g.rechts <= 0 && g.unten <= 0 && g.oben >= 0, g);
          }
          const b = await beschriftung();
          ok(`3245 ${th}/${t} ${vb}x${vh}: ${b.n} sichtbare ${t === 'tracks' ? 'Zeilen' : 'Kacheln'} - Titel und Untertitel ganz sichtbar, in der Kachel, ohne Ueberlappung`,
             b.n >= 4 && b.fehler.length === 0, { n: b.n, fehler: b.fehler });
          ok(`3245 ${th}/${t} ${vb}x${vh}: ${t === 'playlists' ? 'Playlist-Name als Titel, Untertitel "Playlist"' : '"X - Y" getrennt: Titel Y, Untertitel X, Ansage mit vollem Namen'}`,
             getrennt(b.liste, t), b.liste.slice(0, 3));
          const ra = await raster();
          ok(`3245 ${th}/${t} ${vb}x${vh}: virtuelle Liste - Reihenabstand ${ra.zeile} px, Gesamthoehe passt`, ra.ok, ra);
          if (vb === 1800 && t !== 'playlists') await shot(`bib-${BROWSER}-${th}-${t}.png`);
          if (vb === 1920 && t === 'albums') await shot(`bib-${BROWSER}-${th}-alben-1920.png`);
        }
        // gescrollt und zurueck: Alben scrollen, Album oeffnen, Zurueck - Scrollstand und Beschriftung bleiben
        await tab('albums');
        await warte(async () => (await kachelN()) > 3);
        await page.evaluate(() => { document.querySelector('.pb-fenster').scrollTop = 1500; });
        await sleep(400);
        const st = await page.evaluate(() => document.querySelector('.pb-fenster').scrollTop);
        ok(`3245 ${th} ${vb}x${vh}: gescrollt (${st} px) - Beschriftung ganz sichtbar`, await (async () => { const b = await beschriftung(); return b.n >= 4 && b.fehler.length === 0 && getrennt(b.liste, 'albums'); })(), await beschriftung());
        await sichtbar1('.pb-kachel');
        await klick(page.locator('[data-sicht="1"] .pb-oeffnen'));
        await warte(async () => /›/.test(await ueber()));
        await page.click('.pb-zurueck');
        ok(`3245 ${th} ${vb}x${vh}: Zurueck - Scrollstand bleibt (${st}), Raster stimmt`, await warte(async () => (await ueber()) === 'ALBEN' && Math.abs((await page.evaluate(() => document.querySelector('.pb-fenster').scrollTop)) - st) < 40)
           && (await raster()).ok, { u: await ueber(), s: await page.evaluate(() => document.querySelector('.pb-fenster').scrollTop), r: await raster() });
      }
      await page.setViewportSize({ width: 1800, height: 1200 });
      await sleep(400);
      if (erstes) {
        erstes = false;
        // Toast nennt den vollen Namen
        await tab('albums');
        await warte(async () => (await kachelN()) > 3);
        await ctl('/bib', { leeren: true });
        await sichtbar1('.pb-kachel .pb-kachel-knopf');
        const voll = (await page.getAttribute('[data-sicht="1"]', 'aria-label')).replace(/^Spielen: /, '');
        await klick(page.locator('[data-sicht="1"]'));
        ok('3245: Tipp auf ein Album - Toast "Spielt: " mit dem vollen Namen (' + voll + ')', /^Künstler \d\d - Album \d{3} - Live/.test(voll) && await warte(async () => (await toast()) === 'Spielt: ' + voll), [voll, await toast()]);
        await ctl('/bib', { leeren: true });
        // Drill-down Kuenstler -> Alben
        await tab('artists');
        await warte(async () => (await zeileN()) > 5);
        await klick(page.locator('.pb-zeile .pb-zeilenkopf').nth(1));
        await warte(async () => (await ueber()) === 'KÜNSTLER › KÜNSTLER 02' && (await kachelN()) >= 3);
        await sleep(400);
        const bd = await beschriftung();
        ok('3245: Kuenstler -> Alben: Titel = Albumname, Untertitel = Kuenstler, ganz sichtbar', bd.n >= 3 && bd.fehler.length === 0 && getrennt(bd.liste, 'albums') && bd.liste.every((x) => x[1] === 'Künstler 02'), bd);
        // Suche
        await tippe('#pb-suche');
        await page.keyboard.type('Album 01');
        await warte(async () => /SUCHE/.test(await ueber()) && (await kachelN()) >= 5);
        await sleep(400);
        const bs = await beschriftung();
        ok('3245: Suche: Alben getrennt (Titel Y, Untertitel X), ganz sichtbar', bs.n >= 3 && bs.fehler.length === 0 && getrennt(bs.liste, 'albums'), bs);
        await page.click('.pb-leer');
        await page.click('#tastatur [data-aktion="fertig"]');
        await sleep(300);
      }
      const kl = await kontrast('#player-voll .pv-titel, #player-voll .pv-kuenstler, #player-voll .pv-album, #player-voll .p-zeit');
      ok(`Jetzt laeuft links ${th}: Kontrast`, kl >= 4.5, kl);
      await schliessen();
    }
    await page.unroute(BIB_RX);
    await page.emulateMedia({ colorScheme: 'light' });
    await ctl('/zustand_extra', { theme: 'hell' });
    await thema('');

    // erwartet sind nur die Fehlerantworten, die dieser Test selbst ausloest (404 alter Server, 410 abgelaufen, 502 Fehler beim Laden)
    const echt = fehler.filter((f) => !/^(404|410|502) http:\/\/[^/]+\/api\/bibliothek(_spielen)?$/.test(f) && !/^Failed to load resource: the server responded with a status of (404|410|502)/.test(f));
    ok('Keine Seitenfehler, keine fremden Anfragen (nur die lokale Seite)', echt.length === 0 && fremde.length === 0, { echt, fremde });
  } catch (e) {
    ok('Ausnahme: ' + e.message, false, e.stack);
  } finally {
    await browser.close();
  }
  const n = res.filter(Boolean).length;
  console.log(`\nBIBLIOTHEK(${BROWSER}) ${n}/${res.length}` + (res.length && n === res.length ? ' - ALLES GRUEN' : ' - FEHLER'));
  process.exit(res.length && n === res.length ? 0 : 1);
})();
