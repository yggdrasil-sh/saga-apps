// Raster des Ruhezustands (3027) und Kachel "Zuhause" (3089): Lage der Kacheln aus /zustand "layout", Standard ohne
// Layout (aeltere Server), leere Zuhause-Kachel (Nachbar waechst), Timer-Kachel und Ausweichplatz, "Zuletzt gesagt",
// unbekannte Typen, kaputte Lage, schmale Fenster; Schriften und Kontrast in allen Themes, Bilder (SHOTS). Spaerliche
// Daten (1 Eintrag, 1 Termin, 2 HA, einer "Nicht verfügbar"): Karten fuellen ihre Kachel, kein HA-Wert abgeschnitten.
//   RAUM_UI=... RAUM_CTL=... RAUM_ATT_PORT=... SHOTS=<ordner> [BROWSER=firefox] node tests/browser/raster.js   (ueber lauf.sh: SKRIPT=raster.js)
// Der Kiosk ist Firefox; ohne BROWSER Chromium (wie raum_ui.js). Bilder mit BROWSER im Namen, wenn gesetzt.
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

const AKT = [{ id: 'a1b2c3d4', name: 'Küchenlicht', wirkung: 'umschalten', art: 'light', zustand: 'on', erreichbar: true },
  { id: 'e5f60718', name: 'Stehlampe', wirkung: 'ausschalten', art: 'switch', zustand: 'off', erreichbar: true },
  { id: 'c0ffee01', name: 'Gemütlich', wirkung: 'Szene aktivieren', art: 'scene', zustand: '2026-12-03T10:00:00+00:00', erreichbar: true }];
const ANZ = [{ id: '11223344', name: 'Musik', zustand: 'idle', einheit: '', erreichbar: true, art: 'media_player' },
  { id: '9f8e7d6c', name: 'Temperatur', zustand: '21.5', einheit: '°C', erreichbar: true, art: 'sensor' }];
const THEMEN = [['hell', 'light', ''], ['dunkel', 'dark', 'dunkel'], ['saga', 'dark', 'saga'], ['sayuri', 'dark', 'sayuri'], ['pergament', 'light', 'pergament']];
const EIGEN = { version: 1, spalten: 4, zeilen: 3, standard: false, kacheln: [{ typ: 'uhr', x: 0, y: 0, w: 1, h: 1 }, { typ: 'timer', x: 1, y: 0, w: 1, h: 1 },
  { typ: 'zuletzt', x: 2, y: 0, w: 2, h: 1 }, { typ: 'termine', x: 0, y: 1, w: 2, h: 2 }, { typ: 'liste', x: 2, y: 1, w: 1, h: 2 },
  { typ: 'zuhause', x: 3, y: 1, w: 1, h: 2 }, { typ: 'widget', x: 0, y: 0, w: 4, h: 3, quelle: 'x' }] };

(async () => {
  const browser = await pw[BROWSER].launch(BROWSER === 'chromium' ? { channel: E.PW_CHANNEL || undefined } : {});
  const ctx = await browser.newContext({ viewport: { width: 1800, height: 1200 }, colorScheme: 'light', locale: 'de-DE', timezoneId: 'Europe/Berlin' });
  const page = await ctx.newPage();
  const fehler = [];
  page.on('pageerror', (e) => fehler.push(String(e)));
  page.on('console', (m) => { if (m.type() === 'error' && !/status of 404/.test(m.text())) fehler.push(m.text()); });
  page.on('response', (r) => { if (r.status() >= 400 && !/favicon/.test(r.url())) fehler.push(r.status() + ' ' + r.url()); });
  const shot = async (name) => { if (!SHOTS) return; if (E.BROWSER) name = name.replace('client-', 'client-' + BROWSER + '-');
    await page.screenshot({ path: path.join(SHOTS, name) }); console.log('Bild ' + name); };
  const ansicht = () => page.getAttribute('#seite', 'data-ansicht');
  const thema = (th) => until(async () => (await page.evaluate(() => document.documentElement.dataset.theme || '')) === th);
  const ruhig = async () => { await until(() => page.evaluate(() => !document.documentElement.classList.contains('pg-bau')), 8000); await sleep(400); };
  // Lage aller sichtbaren Kacheln relativ zum Raster, in Feldern (gerundet) und px
  const lage = () => page.evaluate(() => {
    const r = document.getElementById('raster').getBoundingClientRect();
    const gap = parseFloat(getComputedStyle(document.getElementById('raster')).rowGap);
    const out = { r: { l: r.left, t: r.top, w: r.width, h: r.height }, gap, docW: document.documentElement.scrollWidth, w: innerWidth, k: {} };
    document.querySelectorAll('#raster > .kachel').forEach((e) => {
      if (e.hidden) return;
      const b = e.getBoundingClientRect();
      // Ueberlauf: ein sichtbarer Nachfahre ragt aus der Kachel (Zuhause: Fokusrand 6 px erlaubt)
      const rand = e.dataset.typ === 'zuhause' ? 7 : 1;
      const raus = [...e.querySelectorAll('*')].filter((c) => { if (c.closest('[hidden]') || c.closest('svg') && c.tagName !== 'svg') return false;
        const cs = getComputedStyle(c); if (cs.display === 'none' || cs.visibility === 'hidden' || cs.position === 'absolute') return false;
        const q = c.getBoundingClientRect(); if (!q.width || !q.height) return false;
        // nur, was nicht von einem scrollenden/abschneidenden Vorfahren innerhalb der Kachel gehalten wird
        for (let p = c.parentElement; p && p !== e; p = p.parentElement) { const o = getComputedStyle(p).overflowY; if (o === 'auto' || o === 'hidden' || o === 'scroll') return false; }
        return q.left < b.left - rand || q.right > b.right + rand || q.top < b.top - rand || q.bottom > b.bottom + rand; }).map((c) => c.className || c.tagName);
      out.k[e.dataset.typ] = { l: b.left - r.left, t: b.top - r.top, w: b.width, h: b.height, raus };
    });
    return out;
  });
  // Feld-Lage aus px: Spalte/Zeile und Spanne bei 4 x 3
  const felder = (la, typ, sp = 4, ze = 3) => { const k = la.k[typ]; if (!k) return null;
    const fw = (la.r.w - (sp - 1) * la.gap) / sp, fh = (la.r.h - (ze - 1) * la.gap) / ze;
    return [Math.round(k.l / (fw + la.gap)), Math.round(k.t / (fh + la.gap)), Math.round((k.w + la.gap) / (fw + la.gap)), Math.round((k.h + la.gap) / (fh + la.gap))].join(','); };
  const schriften = () => page.evaluate(() => {
    const f = (s) => { const e = document.querySelector(s); return e ? getComputedStyle(e).fontFamily : null; };
    return { name: f('#ha-raster .ha-aktion .ha-name'), unter: f('#ha-raster .ha-aktion .ha-unter:not([hidden])'), aname: f('#ha-raster .ha-anzeige .ha-name'),
      wert: f('#ha-raster .ha-anzeige .ha-wert'), body: getComputedStyle(document.body).fontFamily };
  });
  // 3089: nur ganze HA-Reihen sichtbar (keine angeschnittene Kachel), "+N weitere" stimmt; Liste mit Ausblendverlauf nur bei Ueberlauf
  const reihenGanz = () => page.evaluate(() => {
    const g = document.getElementById('ha-raster'), r = g.getBoundingClientRect();
    const ks = [...g.children].map((k) => k.getBoundingClientRect());
    const halb = ks.filter((k) => k.top < r.bottom - 1 && k.bottom > r.bottom + 1).length;
    const weg = ks.filter((k) => k.top >= r.bottom - 1).length, m = document.getElementById('ha-mehr');
    return { halb, weg, mehr: m.hidden ? '' : m.textContent, minH: Math.min(...ks.map((k) => k.height)), n: ks.length };
  });
  // Nachbesserung 3027/3089: jede Kachel mit Karte fuellt ihre Rasterflaeche (Oberkante der ersten, Unterkante der letzten
  // Karte = Kante der Kachel, Toleranz 3 px; was in einer Liste darunter scrollt, zaehlt bis zur Kachelkante), und kein
  // HA-Wert ist abgeschnitten (scrollWidth <= clientWidth, nicht auf weniger Zeilen gekuerzt)
  const fuellt = () => page.evaluate(() => {
    const out = [];
    document.querySelectorAll('#raster > .kachel').forEach((e) => {
      if (e.hidden || e.dataset.typ === 'uhr') return;
      const b = e.getBoundingClientRect();
      const ks = [...e.querySelectorAll('.karte')].filter((c) => !c.classList.contains('ha-kachel') && !c.closest('[hidden]') && c.offsetHeight)
        .map((c) => c.getBoundingClientRect());
      if (!ks.length) { out.push([e.dataset.typ, 'keine Karte']); return; }
      const oben = Math.min(...ks.map((q) => q.top)), unten = Math.min(b.bottom, Math.max(...ks.map((q) => q.bottom)));
      if (Math.abs(oben - b.top) > 3 || Math.abs(unten - b.bottom) > 3) out.push([e.dataset.typ, Math.round(oben - b.top), Math.round(b.bottom - unten)]);
    });
    document.querySelectorAll('#ha-raster .ha-wert').forEach((w) => {
      // senkrecht: Ober-/Unterlaengen ragen ein paar px ueber die Zeile, gekuerzt waere eine ganze Zeile
      if (w.scrollWidth > w.clientWidth || w.scrollHeight > w.clientHeight + parseFloat(getComputedStyle(w).fontSize) / 2) out.push(['ha-wert', w.textContent, w.scrollWidth, w.clientWidth, w.scrollHeight, w.clientHeight]);
    });
    return out;
  });
  // Pruefung 3027: Name und Wert stehen ganz in ihrer HA-Kachel (die Kachel schneidet ab, lage() sieht das nicht)
  const haTextDrin = () => page.evaluate(() => [...document.querySelectorAll('#ha-raster .ha-kachel')].filter((k) => k.offsetHeight).map((k) => {
    const b = k.getBoundingClientRect(), t = k.querySelector('.ha-text').getBoundingClientRect();
    return [k.querySelector('.ha-name').textContent, Math.round(t.top - b.top), Math.round(b.bottom - t.bottom), Math.round(b.height)]; }).filter((x) => x[1] < 1 || x[2] < 1));
  const reihenOk = (x) => x.halb === 0 && x.minH >= 72 && x.mehr === (x.weg ? '+' + x.weg + ' weitere' : '');
  const listeMaske = () => page.evaluate(() => { const b = document.getElementById('listen');
    return { klasse: b.classList.contains('ueberlauf'), maske: getComputedStyle(b).maskImage || getComputedStyle(b).webkitMaskImage || '', ueber: b.scrollHeight > b.clientHeight + 2 }; });
  const kontrast = (sel) => page.evaluate((s) => {
    const rgb = (c) => { const m = c.match(/[\d.]+/g).map(Number); return { r: m[0], g: m[1], b: m[2], a: m.length > 3 ? m[3] : 1 }; };
    const lum = (c) => { const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); }; return 0.2126 * f(c.r) + 0.7152 * f(c.g) + 0.0722 * f(c.b); };
    const k = (e) => { let g = null;
      for (let p = e; p && !g; p = p.parentElement) { const c = rgb(getComputedStyle(p).backgroundColor); if (c.a > 0.5) g = c; }
      if (!g) g = rgb(getComputedStyle(document.body).backgroundColor);
      const a = lum(rgb(getComputedStyle(e).color)), b = lum(g); return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05); };
    const l = [...document.querySelectorAll(s)].filter((e) => e.offsetParent && e.textContent.trim());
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
    await ctl('/seite', {});
    await until(async () => (await page.locator('#listen .rubrik').count()) > 0);
    // ohne abgehakte Punkte: deren Restzeit aendert sich bei jeder Abfrage der Attrappe, Pergament baute sich sonst staendig neu auf
    await ctl('/erledigt', { erledigt: [] });

    // --- alter Server: ohne layout und ohne HA -> Standard, Zuhause leer -> Liste ueber alle drei Zeilen
    let la = await lage();
    ok('ohne Layout und ohne HA: Uhr 0,0,2,1 / Termine 0,1,2,2 / Liste 2,0,2,3, keine Zuhause-Kachel',
      felder(la, 'uhr') === '0,0,2,1' && felder(la, 'termine') === '0,1,2,2' && felder(la, 'liste') === '2,0,2,3' && !la.k.zuhause && !la.k.timer && !la.k.zuletzt,
      Object.keys(la.k).map((t) => t + ':' + felder(la, t)));
    ok('ohne HA: Zuhause verborgen (kein leerer Hinweis)', await page.isHidden('#ha-leiste'));
    ok('ohne HA: Liste passt ganz, kein Ausblendverlauf', await until(async () => { const m = await listeMaske(); return !m.ueber && !m.klasse; }, 3000), await listeMaske());
    ok('ohne HA: Karten fuellen jede Kachel bis zur Unterkante', (await fuellt()).length === 0, await fuellt());
    await shot('client-hell-ohne-ha.png');

    // --- Standard mit HA: Zuhause rechts unten, halbe Breite, Ueberschrift sichtbar, eine Schriftlinie
    await ctl('/ha', { aktionen: AKT, anzeigen: ANZ, warten: 0, gegen: {}, erwartet: {}, schaltet: {} });
    await until(async () => (await page.locator('#ha-raster .ha-kachel').count()) === 5);
    await sleep(300);
    la = await lage();
    ok('Standard: Zuhause rechts unten 2,2,2,1, Liste 2,0,2,2', felder(la, 'zuhause') === '2,2,2,1' && felder(la, 'liste') === '2,0,2,2'
      && felder(la, 'uhr') === '0,0,2,1' && felder(la, 'termine') === '0,1,2,2', Object.keys(la.k).map((t) => t + ':' + felder(la, t)));
    const z = la.k.zuhause;
    ok('Standard: Zuhause halbe Breite buendig rechts und unten', Math.abs(z.l + z.w - la.r.w) < 1.5 && Math.abs(z.t + z.h - la.r.h) < 1.5
      && Math.abs(z.w - (la.r.w - la.gap) / 2) < 2, { z, r: la.r });
    ok('Ueberschrift "Zuhause" sichtbar', await page.isVisible('#ha-titel') && (await page.textContent('#ha-titel')).trim() === 'Zuhause');
    ok('Zuhause: 2 HA-Kacheln je Reihe', await page.evaluate(() => { const ys = {}; document.querySelectorAll('#ha-raster .ha-kachel').forEach((k) => { const y = Math.round(k.offsetTop); ys[y] = (ys[y] || 0) + 1; });
      return JSON.stringify(Object.values(ys)) === '[2,2,1]'; }));
    ok('Zuhause scrollt in sich, nicht die Seite', await page.evaluate(() => { const g = document.getElementById('ha-raster'); return getComputedStyle(g).overflowY === 'auto'; })
      && la.docW <= la.w);
    for (const [name, schema, th] of THEMEN) {
      await page.emulateMedia({ colorScheme: schema });
      await ctl('/zustand_extra', th ? { theme: th } : {});
      await thema(th);
      await ruhig();
      const f = await schriften();
      ok(name + ': Name, Zustand und Wert in einer Schrift (Grundschrift)', f.name && f.name === f.unter && f.name === f.aname && f.name === f.wert && f.name === f.body, f);
      la = await lage();
      ok(name + ': nichts ragt aus einer Kachel, kein Quer-Scrollen', Object.values(la.k).every((k) => !k.raus.length) && la.docW <= la.w,
        Object.entries(la.k).map(([t, k]) => [t, k.raus.slice(0, 4)]));
      const kt = await kontrast('#ha-titel, #ha-raster .ha-name, #ha-raster .ha-unter, #ha-raster .ha-wert, #termine li, #listen .titel, #listen li .text');
      ok(name + ': Kontrast Zuhause/Termine/Liste >= 4.5 (' + kt.toFixed(1) + ')', kt >= 4.5, kt);
      const rg = await reihenGanz();
      ok(name + ': Zuhause nur ganze Reihen, Hinweis "+N weitere" passt (' + rg.mehr + ')', reihenOk(rg) && rg.weg > 0, rg);
      const km = await kontrast('#ha-mehr');
      ok(name + ': "+N weitere" lesbar (' + km.toFixed(1) + ')', km >= 4.5, km);
      const lm = await listeMaske();
      if (name === 'saga') ok('saga: Uhr 2 x 1 behaelt den Runenkreis', await page.evaluate(() => getComputedStyle(document.querySelector('.k-uhr .uhr-runen')).display === 'block'));
      ok(name + ': Liste laeuft ueber -> Ausblendverlauf', lm.ueber && lm.klasse && /gradient/.test(lm.maske), lm);
      ok(name + ': Karten fuellen jede Kachel, kein HA-Wert abgeschnitten', (await fuellt()).length === 0, await fuellt());
      await shot('client-' + name + '-standard.png');
    }
    await page.emulateMedia({ colorScheme: 'light' });
    await ctl('/zustand_extra', {});
    await thema('');
    await page.setViewportSize({ width: 1280, height: 800 });
    await sleep(500);
    la = await lage();
    ok('1280x800: Standard, nichts ragt heraus', felder(la, 'zuhause') === '2,2,2,1' && Object.values(la.k).every((k) => !k.raus.length) && la.docW <= la.w,
      Object.entries(la.k).map(([t, k]) => [t, felder(la, t), k.raus.slice(0, 4)]));
    ok('1280x800: Zuhause nur ganze Reihen', reihenOk(await reihenGanz()), await reihenGanz());
    ok('1280x800: HA-Kacheln mind. 72 px hoch', await page.evaluate(() => Math.min(...[...document.querySelectorAll('#ha-raster .ha-kachel')].map((k) => k.getBoundingClientRect().height)) >= 72));
    await shot('client-hell-1280.png');
    await page.setViewportSize({ width: 1800, height: 1200 });

    // --- spaerliche echte Daten (Geraet): 1 Listeneintrag, 1 Termin, 2 HA-Eintraege (einer "Nicht verfügbar"), dazu ohne HA
    const tag = new Date(Date.now() + 5 * 86400e3), tagIso = (d) => d.toISOString().slice(0, 10);
    const SPARSAM = { listen: [{ id: 31, art: 'seite', titel: 'Einkaufsliste', icon: '🛒', bearbeiten: true, mehr: false, eintraege: [{ id: 301, text: 'Mineralwasser' }],
      gruppen: [{ titel: 'Getränke', eintraege: [{ id: 301, text: 'Mineralwasser' }] }] }],
      termine: [{ titel: 'Restmülltonne', start: tagIso(tag), ende: tagIso(new Date(tag.getTime() + 86400e3)), ganztag: true }] };
    const AKT1 = [{ id: 'b1b2b3b4', name: 'Leselicht', wirkung: 'umschalten', art: 'light', zustand: 'on', erreichbar: true }];
    const ANZ1 = [{ id: 'd1d2d3d4', name: 'Fernseher', zustand: 'unavailable', einheit: '', erreichbar: true, art: 'media_player' }];
    await ctl('/ha', { aktionen: AKT1, anzeigen: ANZ1 });
    await until(async () => (await page.locator('#ha-raster .ha-kachel').count()) === 2);
    for (const [name, schema, th] of THEMEN) {
      await page.emulateMedia({ colorScheme: schema });
      await ctl('/zustand_extra', Object.assign({}, SPARSAM, th ? { theme: th } : {}));
      await thema(th);
      await until(async () => (await page.locator('#listen li.eintrag').count()) === 1 && (await page.locator('#termine li.termin').count()) === 1);
      await ruhig();
      ok(name + ' spaerlich: Karten fuellen jede Kachel, kein HA-Wert abgeschnitten', (await fuellt()).length === 0, await fuellt());
      ok(name + ' spaerlich: "Nicht verfügbar" ganz lesbar', (await page.textContent('#ha-raster .ha-anzeige .ha-wert')).trim() === 'Nicht verfügbar');
      la = await lage();
      ok(name + ' spaerlich: nichts ragt aus einer Kachel', Object.values(la.k).every((k) => !k.raus.length) && la.docW <= la.w,
        Object.entries(la.k).map(([t, k]) => [t, k.raus.slice(0, 4)]));
      const ks = await kontrast('#ha-raster .ha-name, #ha-raster .ha-unter, #ha-raster .ha-wert, #termine li, #listen .titel, #listen li .text');
      ok(name + ' spaerlich: Kontrast >= 4.5 (' + ks.toFixed(1) + ')', ks >= 4.5, ks);
      const f = await schriften();
      ok(name + ' spaerlich: Textwert in der Schrift der Kachel', f.wert === f.name && f.wert === f.body, f);
      await shot('client-' + name + '-spaerlich.png');
    }
    // Zuhause mit einer Reihe: Reihe streckt sich (hoeher als die Mindesthoehe), aber nur bis --kachel-max
    const hz = await page.evaluate(() => ({ k: document.querySelector('#ha-raster .ha-kachel').getBoundingClientRect().height }));
    ok('spaerlich: Zuhause-Reihe gestreckt, hoechstens --kachel-max', hz.k > 100 && hz.k <= Math.max(120, 0.156 * 1200) + 1, hz);
    await page.emulateMedia({ colorScheme: 'light' });
    await ctl('/zustand_extra', SPARSAM);
    await thema('');
    await page.setViewportSize({ width: 1280, height: 800 });
    await sleep(600);
    ok('1280x800 spaerlich: Karten fuellen jede Kachel, kein HA-Wert abgeschnitten', (await fuellt()).length === 0, await fuellt());
    await shot('client-hell-spaerlich-1280.png');
    await page.setViewportSize({ width: 1800, height: 1200 });
    await ctl('/ha', { aktionen: [], anzeigen: [] });
    ok('spaerlich ohne HA: Zuhause weg, Liste ueber drei Zeilen', await until(async () => { const l = await lage(); return !l.k.zuhause && felder(l, 'liste') === '2,0,2,3'; }, 8000));
    await sleep(300);
    ok('spaerlich ohne HA: Karten fuellen jede Kachel', (await fuellt()).length === 0, await fuellt());
    await shot('client-hell-spaerlich-ohne-ha.png');
    await ctl('/ha', { aktionen: AKT, anzeigen: ANZ });
    await ctl('/zustand_extra', {});
    await until(async () => (await page.locator('#ha-raster .ha-kachel').count()) === 5);

    // --- kaputte Lage (Ueberlappung) -> Standard; unbekannter Typ wird uebersprungen
    await ctl('/zustand_extra', { layout: { version: 1, spalten: 4, zeilen: 3, kacheln: [{ typ: 'uhr', x: 0, y: 0, w: 3, h: 1 }, { typ: 'liste', x: 2, y: 0, w: 2, h: 2 }] } });
    await sleep(1500);
    la = await lage();
    ok('Ueberlappung -> Standard', felder(la, 'uhr') === '0,0,2,1' && felder(la, 'zuhause') === '2,2,2,1', Object.keys(la.k).map((t) => t + ':' + felder(la, t)));
    await ctl('/zustand_extra', { layout: { version: 1, spalten: 4, zeilen: 3, kacheln: [{ typ: 'uhr', x: 0, y: 0, w: 2, h: 1 }, { typ: 'liste', x: 2, y: 0, w: 2, h: 3 }, { typ: 'widget', x: 0, y: 1, w: 2, h: 2 }] } });
    ok('unbekannter Typ uebersprungen, leere Felder bleiben leer', await until(async () => { const l = await lage();
      return felder(l, 'uhr') === '0,0,2,1' && felder(l, 'liste') === '2,0,2,3' && !l.k.termine && !l.k.zuhause && Object.keys(l.k).length === 2; }, 8000));

    // --- eigenes Layout mit Timer und Zuletzt gesagt (Saga); viele Termine werden gekuerzt
    const viele = Array.from({ length: 8 }, (_, i) => ({ titel: 'Termin ' + (i + 1), start: new Date(Date.now() + (i + 1) * 3 * 3600e3).toISOString(), ende: '', ganztag: false }));
    await page.emulateMedia({ colorScheme: 'dark' });
    // dazu ein Geraet "Nicht verfügbar": in der schmalen Zuhause-Kachel einzeilig mit "…", nicht von der Kachel abgeschnitten
    await ctl('/ha', { aktionen: AKT, anzeigen: ANZ.concat([{ id: 'd1d2d3d5', name: 'Fernseher', zustand: 'unavailable', einheit: '', erreichbar: true, art: 'media_player' }]) });
    await until(async () => (await page.locator('#ha-raster .ha-kachel').count()) === 6);
    await ctl('/zustand_extra', { layout: EIGEN, theme: 'saga', termine: viele, termine_mehr: false });
    await thema('saga');
    ok('eigenes Layout: Lage wie geliefert, widget ignoriert', await until(async () => { const l = await lage();
      return felder(l, 'uhr') === '0,0,1,1' && felder(l, 'timer') === '1,0,1,1' && felder(l, 'zuletzt') === '2,0,2,1' && felder(l, 'termine') === '0,1,2,2'
        && felder(l, 'liste') === '2,1,1,2' && felder(l, 'zuhause') === '3,1,1,2'; }, 8000), Object.keys((await lage()).k).map((t) => t + ':' + felder(la, t)));
    ok('Timer-Kachel ohne Timer: "Kein Timer läuft"', await page.isVisible('.k-timer #ruhe-timer') && (await page.textContent('.k-timer')).includes('Kein Timer läuft'));
    ok('Zuletzt gesagt: leer "Noch nichts gesagt"', (await page.textContent('.k-zuletzt')).includes('Noch nichts gesagt'));
    ok('Zuhause 1 Feld breit: 1 HA-Kachel je Reihe', await page.evaluate(() => { const ks = [...document.querySelectorAll('#ha-raster .ha-kachel')]; return new Set(ks.map((k) => Math.round(k.offsetTop))).size === ks.length; }));
    await sleep(500);
    ok('Termine gekuerzt mit "… weitere Termine", nichts abgeschnitten', await page.evaluate(() => { const b = document.getElementById('termine');
      return b.scrollHeight <= b.clientHeight + 1 && b.textContent.includes('… weitere Termine') && b.querySelectorAll('li.termin').length < 8 && b.querySelectorAll('li.termin').length > 0; }),
      await page.evaluate(() => [document.getElementById('termine').scrollHeight, document.getElementById('termine').clientHeight, document.querySelectorAll('#termine li.termin').length]));
    // Sprache: Frage + Antwort + Timer
    await until(async () => (await page.getAttribute('#punkt', 'data-mikro')) === 'bereit');
    await ctl('/sprache_antwort', { sagen: 'Ich stelle einen Timer für die Nudeln, zehn Minuten.', client_actions: [{ art: 'timer', name: 'Nudeln', sekunden: 600 }], weiter_zuhoeren: false });
    await ctl('/rechner_ev', { ev: 'wach', score: 0.9 });
    await until(() => page.isVisible('#sprache'));
    await ctl('/rechner_ev', { ev: 'text', text: 'stell einen Timer für die Nudeln', t_satzende: 0 });
    ok('Antwort sichtbar', await until(async () => (await page.textContent('#sprache-sagen')).includes('Nudeln')));
    await page.click('#sprache-zu');
    await until(() => page.isHidden('#sprache'));
    ok('Timer in der Timer-Kachel', await until(async () => (await page.locator('.k-timer .timer').count()) === 1) && await page.isHidden('.k-timer .js-timer-leer'));
    const zl = await page.evaluate(() => ({ t: document.getElementById('zuletzt').textContent, zeit: (document.querySelector('#zuletzt .zuletzt-zeit') || {}).textContent }));
    ok('Zuletzt gesagt: Frage, Antwort, Uhrzeit', zl.t.includes('„stell einen Timer für die Nudeln“') && zl.t.includes('zehn Minuten') && /^\d\d:\d\d$/.test(zl.zeit || ''), zl);
    ok('Zuletzt gesagt nur als Text (kein HTML aus Saga)', await page.evaluate(() => [...document.querySelectorAll('#zuletzt *')].every((e) => e.tagName === 'P')));
    await page.evaluate(() => { document.getElementById('toast').hidden = true; });
    la = await lage();
    ok('Saga, Uhr 1x1: kein Runenkreis durch die Ziffern', await page.evaluate(() => getComputedStyle(document.querySelector('.k-uhr .uhr-runen')).display === 'none'));
    const rg1 = await reihenGanz();
    ok('eigenes Layout (Zuhause 1 x 2): nur ganze Reihen, Hinweis passt (' + rg1.mehr + ')', reihenOk(rg1), rg1);
    ok('eigenes Layout: HA-Namen und -Werte ganz in ihrer Kachel', (await haTextDrin()).length === 0, await haTextDrin());
    ok('Liste scrollt ans Ende: kein Ausblendverlauf mehr', await page.evaluate(() => { const b = document.getElementById('listen'); b.scrollTop = b.scrollHeight; return true; })
      && await until(async () => !(await listeMaske()).klasse, 3000));
    ok('Zuhause gescrollt: Hinweis zaehlt nur noch, was darunter liegt', await page.evaluate(() => { const g = document.getElementById('ha-raster'); g.scrollTop = g.scrollHeight; return true; })
      && await until(async () => { const x = await reihenGanz(); return x.weg === 0 && x.mehr === ''; }, 3000));
    await page.evaluate(() => { document.getElementById('ha-raster').scrollTop = 0; document.getElementById('listen').scrollTop = 0; });
    await sleep(200);
    ok('eigenes Layout: nichts ragt heraus', Object.values(la.k).every((k) => !k.raus.length), Object.entries(la.k).map(([t, k]) => [t, k.raus.slice(0, 4)]));
    const kt = await kontrast('.k-zuletzt p, .k-timer .zeit, .k-timer .name, #termine li, #termine p');
    ok('eigenes Layout: Kontrast >= 4.5 (' + kt.toFixed(1) + ')', kt >= 4.5, kt);
    await shot('client-saga-eigenes.png');
    for (const [name, schema, th] of THEMEN) {
      await page.emulateMedia({ colorScheme: schema });
      await ctl('/zustand_extra', Object.assign({ layout: EIGEN, termine: viele }, th ? { theme: th } : {}));
      await thema(th);
      await ruhig();
      const k2 = await kontrast('.k-zuletzt p, .k-timer .zeit, .k-timer .name, .k-timer .titel, #ha-titel');
      ok(name + ': Zuletzt/Timer lesbar (' + k2.toFixed(1) + ')', k2 >= 4.5, k2);
    }
    // nach 60 Minuten wieder weg (Uhr der Seite vorstellen)
    await page.evaluate(() => { const echt = Date.now; Date.now = () => echt() + 61 * 60 * 1000; });
    ok('Zuletzt gesagt nach 60 min wieder leer', await until(async () => (await page.textContent('#zuletzt')).includes('Noch nichts gesagt'), 4000));
    // Standard (ohne Timer-Kachel): laufender Timer oben in der Liste
    await page.emulateMedia({ colorScheme: 'light' });
    await ctl('/zustand_extra', {});
    await thema('');
    ok('Standard ohne Timer-Kachel: Timer oben in der Liste', await until(async () => page.evaluate(() => { const t = document.getElementById('ruhe-timer');
      return t.parentElement.dataset.typ === 'liste' && t.parentElement.firstElementChild === t && !t.hidden && t.offsetHeight > 0; }), 8000));
    await shot('client-hell-timer-in-liste.png');
    await ctl('/zustand_extra', { layout: { version: 1, spalten: 4, zeilen: 3, kacheln: [{ typ: 'uhr', x: 0, y: 0, w: 2, h: 3 }, { typ: 'termine', x: 2, y: 0, w: 2, h: 3 }] } });
    ok('ohne Liste und Timer-Kachel: Timer bei der Uhr', await until(async () => page.evaluate(() => { const t = document.getElementById('ruhe-timer');
      return t.parentElement.dataset.typ === 'uhr' && !t.hidden && t.offsetHeight > 0; }), 8000));
    await page.locator('#ruhe-timer .timer-stopp').click();
    ok('Timer gestoppt: Karte weg', await until(() => page.isHidden('#ruhe-timer')));
    // schmal: eine Spalte in Layout-Reihenfolge (Zeile, dann Spalte)
    await ctl('/zustand_extra', {});
    await page.setViewportSize({ width: 800, height: 1100 });
    await sleep(800);
    const folge = await page.evaluate(() => [...document.querySelectorAll('#raster > .kachel')].filter((e) => !e.hidden)
      .map((e) => [e.dataset.typ, e.getBoundingClientRect().top, e.getBoundingClientRect().width]).sort((a, b) => a[1] - b[1]));
    ok('schmal: eine Spalte, Reihenfolge Uhr, Liste, Termine, Zuhause', folge.map((x) => x[0]).join() === 'uhr,liste,termine,zuhause'
      && new Set(folge.map((x) => Math.round(x[2]))).size === 1, folge);
    ok('schmal: kein Quer-Scrollen', await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    const hs = await page.evaluate(() => [...document.querySelectorAll('#ha-raster .ha-kachel')].map((k) => Math.round(k.getBoundingClientRect().height)));
    ok('schmal: HA-Kacheln in Mindesthoehe (ohne feste Hoehe nicht bis --kachel-max)', hs.length > 0 && Math.max(...hs) <= Math.max(72, 0.078 * 1100) + 1, hs);
    ok('schmal: HA-Namen und -Werte ganz in ihrer Kachel', (await haTextDrin()).length === 0, await haTextDrin());
    await shot('client-hell-schmal.png');
    ok('keine JS-Fehler', fehler.length === 0, fehler);
  } catch (e) {
    ok('Ausnahme', false, String(e && e.stack || e));
  } finally {
    await browser.close();
  }
  const f = res.filter((x) => !x).length;
  console.log(`== ${res.length - f} ok, ${f} fail`);
  process.exit(f ? 1 : 0);
})();
