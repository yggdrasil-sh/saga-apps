// Wiedergabe auf dem Display (3128): <audio>-Element der Oberflaeche in einem echten Browser - Quelle ueber den lokalen Pfad, Autoplay,
// Pause/Weiter, Lautstaerke, Deckel, lokales Ducking, Ende, Stopp, Ereignisse zurueck an den Dienst (Meldungen an Saga). Die Quelle
// ist ein kurzer WAV-Ton, den die Attrappe "Saga" ueber /medien/strom/<id> liefert; der Dienst reicht ihn durch.
//   RAUM_BRUECKE=1 RAUM_UI=... RAUM_CTL=... [BROWSER=firefox] node tests/browser/wiedergabe.js   (ueber lauf.sh: SKRIPT=wiedergabe.js)
// Chromium: --autoplay-policy=no-user-gesture-required; Firefox: dieselben Prefs wie das Kiosk-Profil (saga_raum/kiosk.py).
'use strict';
const pw = require(process.env.PLAYWRIGHT || 'playwright-core');
const E = process.env;
const UI = E.RAUM_UI || 'http://127.0.0.1:9025', CTL = E.RAUM_CTL || 'http://127.0.0.1:9026', BROWSER = E.BROWSER || 'chromium';
const res = [];
function ok(name, cond, info) { res.push(!!cond); console.log((cond ? 'OK  ' : 'FAIL') + ' ' + name + (cond || info === undefined ? '' : ' -> ' + JSON.stringify(info).slice(0, 1500))); }
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
async function until(fn, ms = 15000, step = 100) { const end = Date.now() + ms; let v; while (Date.now() < end) { v = await fn().catch(() => null); if (v) return v; await sleep(step); } return v; }
async function ctl(p, body) { const r = await fetch(CTL + p, body === undefined ? {} : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }); return r.json(); }
const SID = 'W'.repeat(32), SID2 = 'V'.repeat(32);

(async () => {
  const opts = BROWSER === 'chromium'
    ? { channel: E.PW_CHANNEL || undefined, args: ['--autoplay-policy=no-user-gesture-required'] }
    : { firefoxUserPrefs: { 'media.autoplay.default': 0, 'media.autoplay.blocking_policy': 0 } };
  const browser = await pw[BROWSER].launch(opts);
  const ctx = await browser.newContext({ viewport: { width: 1200, height: 800 }, locale: 'de-DE' });
  const page = await ctx.newPage();
  const fehler = [];
  page.on('pageerror', (e) => fehler.push(String(e)));
  page.on('console', (m) => { if (m.type() === 'error' && !/status of 404/.test(m.text())) fehler.push(m.text()); });   // 404: der alte Pfad (Absicht), favicon
  const audio = (f) => page.evaluate((fn) => { const a = document.getElementById('wiedergabe'); return new Function('a', 'return ' + fn)(a); }, f);
  const stand = () => ctl('/bruecke_stand');
  try {
    const ansicht = () => page.getAttribute('#seite', 'data-ansicht');
    const ATT = E.RAUM_ATT_PORT || '9024';
    await page.goto(UI + '/');
    await until(async () => (await ansicht()) === 'einrichten');
    await page.evaluate((a) => fetch('/api/einrichtung', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ adresse: '127.0.0.1:' + a }) }), ATT);
    await until(async () => (await ansicht()) === 'koppeln');
    await until(async () => /^[2-9A-HJKMNP-Z]{3}-[2-9A-HJKMNP-Z]{3}$/.test(await page.textContent('#code')));
    await ctl('/einloesen', {});
    await until(async () => (await ansicht()) === 'gekoppelt');
    await page.click('#gekoppelt-weiter');
    await until(async () => (await ansicht()) === 'ruhe');
    ok('audio-Element da, noch ohne Quelle', (await audio("a && !a.getAttribute('src')")) === true);
    await ctl('/bruecke', { an: true });
    await until(async () => (await stand()).polls >= 1);
    // Firefox ohne Audiogeraet (z. B. die Testmaschine): schon ein lokaler Blob-Ton endet mit MediaError 3 - dann ist hier nichts zu pruefen
    const leer = await ctx.newPage();                       // eigene Seite ohne die CSP der Oberflaeche (blob: waere dort gesperrt)
    await leer.goto('about:blank');
    const geraet = await leer.evaluate(async () => {
      const n = 4410, d = new Int16Array(n), h = new DataView(new ArrayBuffer(44)), w = (o, s) => { for (let i = 0; i < s.length; i++) h.setUint8(o + i, s.charCodeAt(i)); };
      for (let i = 0; i < n; i++) d[i] = Math.round(6000 * Math.sin(2 * Math.PI * 440 * i / 22050));
      w(0, 'RIFF'); h.setUint32(4, 36 + d.byteLength, true); w(8, 'WAVEfmt '); h.setUint32(16, 16, true); h.setUint16(20, 1, true); h.setUint16(22, 1, true);
      h.setUint32(24, 22050, true); h.setUint32(28, 44100, true); h.setUint16(32, 2, true); h.setUint16(34, 16, true); w(36, 'data'); h.setUint32(40, d.byteLength, true);
      const a = new Audio(URL.createObjectURL(new Blob([h.buffer, d.buffer], { type: 'audio/wav' }))); let fehl = false;
      a.addEventListener('error', () => { fehl = true; });
      try { await a.play(); } catch (e) { return false; }
      await new Promise((r) => setTimeout(r, 1500));
      return !fehl;
    });
    await leer.close();
    if (!geraet) {
      console.log('SKIP ' + BROWSER + ': kein Audiogeraet - selbst ein lokaler Ton endet mit einem Fehler (nur Chromium prueft die Wiedergabe)');
      await browser.close(); await ctl('/ende', {});
      process.exit(0);
    }

    // --- Start: Befehl -> Quelle -> Autoplay -> Meldung "playing"
    await ctl('/bruecke', { strom: { sid: SID, sekunden: 30 }, befehl: { art: 'play_media', strom: SID, typ: 'music', titel: 'Testton', lautstaerke: 0.5 } });
    ok('Quelle ist ein lokaler Pfad (nie Saga, nie Token)', await until(() => audio("/^\\/strom\\/[A-Za-z0-9_-]{16,}$/.test(a.getAttribute('src') || '')"), 8000), await audio("a.getAttribute('src')"));
    ok('Autoplay: spielt ohne Tipp', await until(() => audio('!a.paused && a.currentTime > 0.3'), 10000), await audio('[a.paused, a.currentTime, a.readyState, a.error && a.error.code]'));
    ok('Lautstaerke aus dem Befehl (0,5)', Math.abs((await audio('a.volume')) - 0.5) < 0.01);
    console.log('Strom-Anfragen (Range):', JSON.stringify((await stand()).strom_ranges), 'Ereignisse:', JSON.stringify((await stand()).ereignisse));
    ok('Dienst bekam "playing" und meldet es an Saga (mit Position)', await until(async () => { const s = await stand(); const m = s.meldungen.filter((x) => x.state === 'playing').pop(); return m && m.strom === SID && typeof m.position === 'number'; }, 8000), (await stand()).meldungen);
    ok('Quelle nicht im Seitentext und nicht in der Adresse', !(await page.content()).includes(SID) && !page.url().includes('sgr_'));

    console.log('Strom-Anfragen danach:', JSON.stringify((await stand()).strom_ranges));
    // --- Pause / Weiter
    await ctl('/bruecke', { befehl: { art: 'pause' } });
    ok('Pause: Element pausiert, "paused" gemeldet', (await until(() => audio('a.paused'), 5000)) && (await until(async () => (await stand()).meldungen.some((x) => x.state === 'paused'), 6000)));
    await ctl('/bruecke', { befehl: { art: 'play' } });
    ok('Weiter: spielt wieder, "playing" gemeldet', await until(() => audio('!a.paused'), 5000) && await until(async () => (await stand()).meldungen.slice(-1)[0].state === 'playing', 6000));

    // --- Lautstaerke, Stumm, Deckel, Ducking
    await ctl('/bruecke', { befehl: { art: 'volume_set', level: 0.8 } });
    ok('volume_set 0,8', await until(async () => Math.abs((await audio('a.volume')) - 0.8) < 0.01, 5000));
    await ctl('/bruecke', { befehl: { art: 'volume_mute', muted: true } });
    ok('stumm', await until(() => audio('a.muted'), 5000));
    await ctl('/bruecke', { befehl: { art: 'volume_mute', muted: false } });
    await ctl('/duck', { an: true });
    ok('Ducking: Element leiser (0,8 x 0,3), gemeldete Lautstaerke bleibt 0,8', await until(async () => Math.abs((await audio('a.volume')) - 0.24) < 0.02, 5000)
      && await until(async () => { const m = (await stand()).meldungen.filter((x) => x.state === 'playing').slice(-1)[0]; return m && m.volume > 0.79; }, 6000),
      [await audio('a.volume'), (await stand()).meldungen.slice(-1)]);
    await ctl('/duck', { an: false });
    ok('Ducking zurueck: 0,8', await until(async () => Math.abs((await audio('a.volume')) - 0.8) < 0.01, 5000));
    await ctl('/bruecke', { deckel: 0.25 });
    ok('Nacht: der Deckel kappt die laufende Lautstaerke sofort (naechste Antwort)', await until(async () => (await audio('a.volume')) <= 0.2501, 8000), await audio('a.volume'));
    ok('... und die gemeldete Lautstaerke folgt', await until(async () => (await stand()).meldungen.slice(-1)[0].volume <= 0.2501, 8000));
    await ctl('/bruecke', { deckel: null });

    // --- zweiter Strom ersetzt den ersten
    const src1 = await audio("a.getAttribute('src')");
    await ctl('/bruecke', { strom: { sid: SID2, sekunden: 3 }, befehl: { art: 'play_media', strom: SID2, typ: 'music', lautstaerke: 0.3 } });
    ok('neue Quelle, neuer Pfad, spielt', await until(async () => { const s = await audio("a.getAttribute('src')"); return s && s !== src1 && !(await audio('a.paused')); }, 10000));
    const r = await page.evaluate(async (p) => (await fetch(p)).status, src1);
    ok('der alte lokale Pfad ist ungueltig (404)', r === 404, r);

    // --- Ende des Tons (bekannte Laenge): idle ohne Fehler, Quelle weg
    ok('Ende: idle ohne Fehler gemeldet', await until(async () => { const m = (await stand()).meldungen.slice(-1)[0]; return m && m.state === 'idle' && m.fehler === '' && m.strom === SID2; }, 15000), (await stand()).meldungen.slice(-2));
    ok('Ende: Quelle entfernt', await until(() => audio("!a.getAttribute('src')"), 5000));

    // --- Stopp
    await ctl('/bruecke', { strom: { sid: SID, sekunden: 20 }, befehl: { art: 'play_media', strom: SID, typ: 'music' } });
    await until(() => audio('!a.paused && a.currentTime > 0.2'), 10000);
    await ctl('/bruecke', { befehl: { art: 'stop' } });
    ok('stop: Element ohne Quelle, pausiert', await until(() => audio("a.paused && !a.getAttribute('src')"), 5000));
    ok('stop: idle gemeldet', await until(async () => (await stand()).meldungen.slice(-1)[0].state === 'idle', 6000));
    ok('keine Skript-Fehler im Browser', fehler.length === 0, fehler);
  } catch (e) {
    ok('Test ohne Ausnahme', false, String(e && e.stack || e));
  }
  await browser.close();
  await ctl('/ende', {});
  console.log(`\nWIEDERGABE ${res.filter(Boolean).length}/${res.length}`, res.every(Boolean) ? '- ALLES GRUEN' : '- FEHLER');
  process.exit(res.every(Boolean) ? 0 : 1);
})();
