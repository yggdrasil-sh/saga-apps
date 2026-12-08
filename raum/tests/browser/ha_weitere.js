// Kachel "Zuhause": "+N weitere" ist antippbar und zeigt alle Geraete in einer Ansicht ueber dem Ruhezustand.
//   RAUM_UI=... RAUM_CTL=... RAUM_ATT_PORT=... SHOTS=<ordner> [BROWSER=firefox] node tests/browser/ha_weitere.js   (ueber lauf.sh: SKRIPT=ha_weitere.js)
// Geprueft: Tippziel, alle Geraete da, Bedienung wie in der Kachel (genau ein Ausloesen), Schliessen (Knopf, daneben, Escape),
// Rueckkehr nach Ruhe-Zeit (gefaelschte Uhr), Zu bei Sprachphase, kein Zustand nach dem Schliessen, Bilder vorher/nachher.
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

const NAMEN = ['Küchenlicht', 'Stehlampe', 'Gemütlich', 'Leselicht', 'Flurlicht', 'Terrasse', 'Schreibtisch', 'Kaffeemaschine', 'Ventilator', 'Radio', 'Bad Spiegel', 'Keller'];
const AKT = NAMEN.map((n, i) => ({ id: 'a0' + String(i).padStart(6, '0'), name: n, wirkung: 'umschalten', art: i % 3 === 2 ? 'switch' : 'light', zustand: i % 2 ? 'off' : 'on', erreichbar: true }));
const ANZ = [{ id: '11223344', name: 'Temperatur Wohnzimmer', zustand: '21.5', einheit: '°C', erreichbar: true, art: 'sensor' },
  { id: '9f8e7d6c', name: 'Luftfeuchte', zustand: '48', einheit: '%', erreichbar: true, art: 'sensor' }];

(async () => {
  const browser = await pw[BROWSER].launch(BROWSER === 'chromium' ? { channel: E.PW_CHANNEL || undefined } : {});
  const ctx = await browser.newContext({ viewport: { width: 1800, height: 1200 }, colorScheme: 'light', locale: 'de-DE', timezoneId: 'Europe/Berlin', hasTouch: true });
  const page = await ctx.newPage();
  const fehler = [];
  page.on('pageerror', (e) => fehler.push(String(e)));
  page.on('console', (m) => { if (m.type() === 'error' && !/status of 404/.test(m.text())) fehler.push(m.text()); });
  const shot = async (name) => { if (!SHOTS) return; await page.screenshot({ path: path.join(SHOTS, name) }); console.log('Bild ' + name); };
  const ansicht = () => page.getAttribute('#seite', 'data-ansicht');
  const offen = () => page.evaluate(() => !document.getElementById('ha-alle').hidden);
  const mehrInfo = () => page.evaluate(() => { const m = document.getElementById('ha-mehr'), b = m.getBoundingClientRect();
    // Tippziel: so weit um die Mitte, wie der Knopf selbst getroffen wird (elementFromPoint), in px
    const treffer = (dx, dy) => { const e = document.elementFromPoint(b.left + b.width / 2 + dx, b.top + b.height / 2 + dy); return !!e && e.closest('#ha-mehr') === m; };
    let o = 0, u = 0; while (o < 40 && treffer(0, -(o + 1))) o++; while (u < 40 && treffer(0, u + 1)) u++;
    // der sichtbare Knopf liegt nicht auf der ersten Reihe (sonst schaltet ein Tipp auf seinen Rand das Geraet darunter)
    const k = document.querySelector('#ha-raster .ha-kachel'), kt = k ? k.getBoundingClientRect().top : 1e9;
    return { hidden: m.hidden, tag: m.tagName, text: m.textContent, w: Math.round(b.width), h: Math.round(b.height), zielH: o + u + 1,
      frei: Math.round(kt - b.bottom) }; });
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
    await ctl('/ha', { aktionen: AKT, anzeigen: ANZ, warten: 0, gegen: {}, erwartet: {}, schaltet: {} });
    const gesamt = AKT.length + ANZ.length;
    await until(async () => (await page.locator('#ha-raster .ha-kachel').count()) === gesamt);
    await sleep(500);
    const m = await until(async () => { const x = await mehrInfo(); return !x.hidden && /^\+\d+ weitere$/.test(x.text) ? x : null; }, 5000);
    ok('"+N weitere" steht im Kopf', !!m, await mehrInfo());
    const n = m ? parseInt(m.text.slice(1), 10) : 0;
    ok('"+N weitere" ist ein Knopf mit Tippziel >= 48 px', !!m && m.tag === 'BUTTON' && m.zielH >= 46 && m.w >= 48, m);
    ok('"+N weitere" liegt nicht auf der ersten Reihe', !!m && m.frei >= 0, m);
    ok('N ist kleiner als alle Geraete (nicht alle verborgen)', n > 0 && n < gesamt, { n, gesamt });
    ok('Zu: kein Dialog offen', !(await offen()));
    await shot('ha-weitere-vorher.png');

    // --- Antippen (echter Touch-Tipp)
    await page.locator('#ha-mehr').tap();
    ok('Antippen zeigt die Ansicht mit allen Geraeten', await until(offen, 2000));
    const alle = await page.evaluate(() => [...document.querySelectorAll('#ha-alle-raster .ha-kachel')].map((k) => k.querySelector('.ha-name').textContent));
    ok('alle ' + gesamt + ' Geraete stehen da, in der Reihenfolge der Kachel', alle.length === gesamt && alle.join('|') === [...NAMEN, ...ANZ.map((x) => x.name)].join('|'), alle);
    const kn = await page.evaluate(() => { const k = document.querySelector('#ha-alle-raster .ha-aktion').getBoundingClientRect(), z = document.getElementById('ha-alle-zu').getBoundingClientRect();
      const c = document.querySelector('.ha-alle-karte').getBoundingClientRect();
      return { kh: Math.round(k.height), kw: Math.round(k.width), zh: Math.round(z.height), zw: Math.round(z.width), cl: c.left, cr: c.right, ct: c.top, cb: c.bottom, W: innerWidth, H: innerHeight }; });
    ok('Kacheln >= 72 px hoch, Schliessen >= 64 px, Karte liegt im Fenster', kn.kh >= 72 && kn.zh >= 64 && kn.zw >= 64 && kn.cl >= 0 && kn.cr <= kn.W && kn.ct >= 0 && kn.cb <= kn.H, kn);
    ok('Kacheln sind Knoepfe wie in der Kachel (Zustand, aria-pressed)', await page.evaluate(() => { const b = document.querySelector('#ha-alle-raster .ha-aktion[data-id="a0000000"]');
      return b.tagName === 'BUTTON' && b.getAttribute('aria-pressed') === 'true' && b.querySelector('.ha-unter').textContent === 'An'; }));
    ok('eingeschaltete Kachel hat im Dialog denselben Rahmen wie in der Kachel Zuhause', await page.evaluate(() => {
      const r = (sel) => getComputedStyle(document.querySelector(sel)).borderTopColor;
      return r('#ha-alle-raster .ha-aktion[data-id="a0000000"]') === r('#ha-raster .ha-aktion[data-id="a0000000"]')
        && r('#ha-alle-raster .ha-aktion[data-id="a0000000"]') !== r('#ha-alle-raster .ha-aktion[data-id="a0000001"]'); }));
    // gekuerzt = ohne Zeilenbegrenzung waere der Name hoeher (scrollHeight taugt dafuer in Firefox nicht)
    const gekuerzt = await page.evaluate(() => [...document.querySelectorAll('#ha-alle-raster .ha-name')].filter((n) => {
      const h = n.getBoundingClientRect().height; n.style.webkitLineClamp = 'unset'; n.style.display = 'block';
      const frei = n.getBoundingClientRect().height; n.style.webkitLineClamp = ''; n.style.display = ''; return frei > h + 2; }).map((n) => n.textContent));
    ok('lange Namen im Dialog ungekuerzt (zweizeilig)', gekuerzt.length === 0, gekuerzt);
    ok('Wert-Anzeigen mit Wert', await page.evaluate(() => document.querySelector('#ha-alle-raster .ha-anzeige .ha-wert').textContent.length > 0));
    await shot('ha-weitere-nachher.png');

    // --- Bedienung wie in der Kachel: genau ein Ausloesen, beide Ansichten zeigen "schaltet" bzw. den neuen Zustand
    await ctl('/ha', { warten: 0.4, schaltet: { a0000000: 'off' }, schaltet_s: 0 });
    const vorher = (await ctl('/status')).ha_ausgeloest.length;
    await page.locator('#ha-alle-raster .ha-aktion[data-id="a0000000"]').tap();
    ok('Tipp in der Ansicht loest genau einmal aus', await until(async () => JSON.stringify((await ctl('/status')).ha_ausgeloest.slice(vorher)) === '["a0000000"]', 5000), (await ctl('/status')).ha_ausgeloest);
    ok('Kachel in der Ansicht zeigt den neuen Zustand', await until(async () => (await page.textContent('#ha-alle-raster .ha-aktion[data-id="a0000000"] .ha-unter')) === 'Aus', 5000));
    await ctl('/ha', { warten: 0, schaltet: {}, erwartet: {} });

    // --- Schliessen: Knopf
    await page.locator('#ha-alle-zu').tap();
    ok('Schliessen-Knopf schliesst', !(await offen()));
    ok('danach keine Kacheln mehr im Dialog (nichts doppelt gepflegt)', (await page.locator('#ha-alle-raster .ha-kachel').count()) === 0);
    ok('Kachel zeigt weiter "+N weitere"', (await mehrInfo()).text === '+' + n + ' weitere', await mehrInfo());
    // Tipp daneben
    await page.locator('#ha-mehr').tap();
    ok('wieder offen', await until(offen, 2000));
    await page.touchscreen.tap(8, 8);
    ok('Tipp daneben schliesst', await until(async () => !(await offen()), 2000));
    // Tipp in die Karte (Leerraum im Kopf) schliesst nicht
    await page.locator('#ha-mehr').tap();
    await until(offen, 2000);
    await page.locator('#ha-alle-titel').tap();
    ok('Tipp in die Karte schliesst nicht', await offen());
    await page.keyboard.press('Escape');
    ok('Escape schliesst', !(await offen()));
    await page.setViewportSize({ width: 1280, height: 800 });
    const m8 = await until(async () => { const x = await mehrInfo(); return !x.hidden && /^\+\d+ weitere$/.test(x.text) ? x : null; }, 5000);
    ok('1280x800: "+N weitere" frei ueber der ersten Reihe, Tippziel >= 48 px', !!m8 && m8.frei >= 0 && m8.zielH >= 46, m8 || await mehrInfo());
    await page.locator('#ha-mehr').tap();
    ok('1280x800: Antippen oeffnet', await until(offen, 2000));
    await page.keyboard.press('Escape');
    await page.setViewportSize({ width: 1800, height: 1200 });
    await sleep(500);

    // --- Ruhe-Zeit: nach 60 s ohne Beruehrung zurueck (gefaelschte Uhr), Beruehrung verlaengert
    await page.clock.install({ time: Date.now() });
    await page.locator('#ha-mehr').tap();
    ok('offen (Uhr)', await offen());
    await page.clock.runFor(45000);
    await sleep(1300);
    ok('nach 45 s noch offen', await offen());
    await page.locator('#ha-alle-titel').tap();                // Karte beruehrt (Kopf)
    await page.clock.runFor(45000);
    await sleep(1300);
    ok('Beruehrung setzt die Ruhe-Zeit zurueck (nach 90 s noch offen)', await offen());
    await page.clock.runFor(20000);
    await page.clock.resume();                                   // der 1-s-Takt der Seite laeuft in Echtzeit, die Seitenuhr ist vorgestellt
    ok('nach 60 s ohne Beruehrung zurueck zur Kachel', await until(async () => !(await offen()), 3000));

    // --- Gespraech: Ansicht geht zu
    await page.locator('#ha-mehr').tap();
    await until(offen, 2000);
    await until(async () => (await page.getAttribute('#punkt', 'data-mikro')) === 'bereit');
    await ctl('/rechner_ev', { ev: 'wach', score: 0.9 });
    ok('Sprache beginnt: Ansicht geht zu, das Gespraech ist sichtbar', await until(async () => !(await offen()) && (await page.isVisible('#sprache')), 5000));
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
