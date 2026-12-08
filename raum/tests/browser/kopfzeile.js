// Kopfzeile des Raumdisplays (3193): Noten-Schalter (Player-Karte ein/aus) und Mikrofon-Knopf mit zwei Funktionen.
// Geprueft wird: Noten aus und wieder an, die Liste bekommt den Platz (Zuhause ohne HA verborgen, Liste ueber alle Zeilen, ganz
// sichtbar), mit HA bleibt Zuhause ohne Player, Punkt am Symbol bei laufender Musik, der Player erscheint nicht von selbst (auch
// nicht, wenn Musik startet), "Zeig den Player" oeffnet das Vollbild trotzdem, Zustand uebersteht Neuladen und Neustart des Dienstes.
// Mikrofon: kurz tippen = Zuhoeren, halten fuellt einen Ring, vorher loslassen = nichts, 3 s halten = aus (Rechner inaktiv, rot mit
// Strich, "Mikrofon aus"), Tipp im Aus-Zustand = Hinweis ohne Zuhoeren, Neuladen und Neustart bleiben aus (Rechner nie aktiv),
// Tastatur und Menue, "Bewegung reduzieren" = Ring in Stufen, wieder an = Rechner aktiv. Jedes Ziel wird vor dem Benutzen auf
// Sichtbarkeit geprueft. 3227: scheitert das Schreiben von einstellungen.json, sagen Hinweis und Kopfzeile "nicht dauerhaft gespeichert".
// Bilder (SHOTS) je Theme: Kopfzeile normal, Ring halb, Mikrofon aus, Player aus mit grosser Liste.
//   RAUM_UI=... RAUM_CTL=... SHOTS=<ordner> [BROWSER=firefox] node tests/browser/kopfzeile.js   (ueber lauf.sh: SKRIPT=kopfzeile.js)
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
  funktionen: ALLE.slice(), lautstaerke: null, stumm: false, position: null, dauer: null, cover: '', kann: null, zufall: null, wiederholen: null,
  position_zeit: null, deckel: null, als_naechstes: [] }, o || {});
const LID = 'm0e1f2a3', TID = 'm5e6f7a8';
const LOKAL = (z) => M(LID, 'Küche', z, { eigen: true, titel: 'Sternenlied', kuenstler: 'Die Beispielband', app: 'Music Assistant', lautstaerke: 0.2,
  cover: 'abcdef012345', kann: ['zurueck', 'weiter', 'lautstaerke'] });
const TV = (z) => M(TID, 'Apple TV', z, { eigen: false, titel: 'Folge Eins', serie: 'Die Serie', staffel: 2, folge: 5, app: 'Netflix' });
const AKT = [{ id: 'a1b2c3d4', name: 'Küchenlicht', wirkung: 'umschalten', art: 'light', zustand: 'on', erreichbar: true },
  { id: 'e5f60718', name: 'Stehlampe', wirkung: 'ausschalten', art: 'switch', zustand: 'off', erreichbar: true }];
// lange Einkaufsliste mit Rubriken (Beispieldaten)
const POSTEN = [['Kühlregal', ['Butter', 'Joghurt', 'Mozzarella']], ['Obst & Gemüse', ['Karotten', 'Gurken', 'Zitronen']],
  ['Sonstiges', ['Weizenmehl', 'Kaffee']]];
const EINTRAEGE = POSTEN.flatMap(([, l], i) => l.map((t, j) => ({ id: 300 + i * 10 + j, text: t })));
const LISTE = { id: 31, art: 'seite', titel: 'Einkaufsliste', icon: '', bearbeiten: true, mehr: false, eintraege: EINTRAEGE,
  gruppen: POSTEN.map(([titel], i) => ({ titel, eintraege: EINTRAEGE.filter((e) => Math.floor((e.id - 300) / 10) === i) })), erledigt: [],
  rubriken_folge: POSTEN.map(([t]) => t) };
const THEMEN = [['dunkel', 'dark', 'dunkel'], ['saga', 'dark', 'saga'], ['sayuri', 'dark', 'sayuri'], ['pergament', 'light', 'pergament']];

(async () => {
  const browser = await pw[BROWSER].launch(BROWSER === 'chromium' ? { channel: E.PW_CHANNEL || undefined } : {});
  const ctx = await browser.newContext({ viewport: { width: 1800, height: 1200 }, colorScheme: 'dark', locale: 'de-DE', timezoneId: 'Europe/Berlin' });
  let page = await ctx.newPage();
  const fehler = [];
  const beobachten = (p) => {
    p.on('pageerror', (e) => fehler.push(String(e)));
    p.on('console', (m) => { if (m.type() === 'error' && !/status of (404|409)|WebSocket|ws:\/\/|NS_ERROR_CONNECTION_REFUSED|ERR_CONNECTION_REFUSED/.test(m.text())) fehler.push(m.text()); });
  };
  beobachten(page);
  const shot = async (name) => { if (!SHOTS) return; if (E.BROWSER) name = name.replace('kopfzeile-', 'kopfzeile-' + BROWSER + '-'); await page.screenshot({ path: path.join(SHOTS, name) }); console.log('Bild ' + name); };
  const ansicht = () => page.getAttribute('#seite', 'data-ansicht');
  const thema = (th) => until(async () => (await page.evaluate(() => document.documentElement.dataset.theme || '')) === th);
  // sichtbar (nicht hidden, kein verborgener Vorfahr, Groesse > 0) -> [Breite, Hoehe], sonst null
  const sichtbar = (sel) => page.evaluate((s) => {
    const e = document.querySelector(s);
    if (!e || e.closest('[hidden]')) return null;
    const cs = getComputedStyle(e), r = e.getBoundingClientRect();
    if (cs.display === 'none' || cs.visibility === 'hidden' || !r.width || !r.height) return null;
    return [Math.round(r.width), Math.round(r.height)];
  }, sel);
  const klick = async (sel, name) => { const s = await sichtbar(sel); ok(`${name}: sichtbar vor dem Tippen`, !!s, sel); if (s) await page.click(sel); return !!s; };
  const cmds = () => ctl('/rechner_cmds');
  const anzahl = async (cmd) => (await cmds()).filter((c) => c.cmd === cmd).length;
  const letzteEinstellung = async () => (await cmds()).filter((c) => c.cmd === 'einstellen').slice(-1)[0] || {};
  const stumm = () => page.evaluate(() => !!(window.RaumApp.zustand() || {}).sprache && window.RaumApp.zustand().sprache.stumm === true);
  const playerAus = () => page.evaluate(() => !!((window.RaumApp.zustand() || {}).anzeige || {}).player_aus);
  const gedrueckt = () => page.getAttribute('#noten-knopf', 'aria-pressed');
  const kachel = (typ) => page.evaluate((t) => { const e = document.querySelector('.kachel[data-typ="' + t + '"]'); if (!e || e.hidden) return null;
    const r = e.getBoundingClientRect(); return { gh: e.style.getPropertyValue('--gh'), gy: e.style.getPropertyValue('--gy'), h: Math.round(r.height) }; }, typ);
  const listeGanz = () => page.evaluate(() => { const b = document.getElementById('listen'); return b.clientHeight > 0 && b.scrollHeight <= b.clientHeight + 2; });
  const setze = async (medien) => {
    await ctl('/medien', { medien, covers: { [LID]: [200, 80, 110], [TID]: [60, 110, 200] } });
    const soll = JSON.stringify(medien.map((m) => [m.id, m.zustand]));
    await until(() => page.evaluate((s) => JSON.stringify((((window.RaumApp.zustand() || {}).zustand || {}).medien || []).map((m) => [m.id, m.zustand])) === s, soll), 8000);
    await sleep(500);
  };
  const toastText = () => page.evaluate(() => (document.getElementById('toast').hidden ? '' : document.getElementById('toast-text').textContent));
  const toastWeg = () => page.evaluate(() => { document.getElementById('toast').hidden = true; });
  // Mikrofon-Knopf mit der Maus (Zeiger wie ein Finger) halten; unterwegs optional etwas pruefen
  const halten = async (ms, mitte) => {
    const b = await page.locator('#mikro-knopf').boundingBox();
    await page.mouse.move(b.x + b.width / 2, b.y + b.height / 2);
    await page.mouse.down();
    const t0 = Date.now();
    if (mitte) { await sleep(mitte.ms); await mitte.fn(); }
    await sleep(Math.max(0, ms - (Date.now() - t0)));
    await page.mouse.up();
  };
  // Stand des Rings nur, wenn er wirklich gezeichnet wird (Attribut hidden, display, Groesse)
  const ringStand = () => page.evaluate(() => { const r = document.getElementById('halte-ring'), b = r.getBoundingClientRect();
    return r.hasAttribute('hidden') || getComputedStyle(r).display === 'none' || !b.width ? null : Number(r.dataset.stand); });
  const neuLaden = async () => { await page.reload(); await until(async () => (await ansicht()) === 'ruhe', 15000); await sleep(800); };
  const neustart = async () => {
    await ctl('/neustart', {});
    await until(async () => (await ansicht()) === 'start', 5000);
    ok('Neustart: Oberflaeche verbindet sich wieder (Ruhezustand)', await until(async () => (await ansicht()) === 'ruhe', 20000));
    await sleep(800);
  };
  const kontrast = (sel) => page.evaluate((s) => {
    // rgb()/rgba() und color(srgb r g b / a) (so liefern Browser color-mix): Kanaele 0..255
    const rgb = (c) => { const m = c.match(/[\d.]+/g).map(Number), k = /^color\(/.test(c) ? 255 : 1;
      return { r: m[0] * k, g: m[1] * k, b: m[2] * k, a: m.length > 3 ? m[3] : 1 }; };
    const lum = (c) => { const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); }; return 0.2126 * f(c.r) + 0.7152 * f(c.g) + 0.0722 * f(c.b); };
    const misch = (v, u) => ({ r: v.r * v.a + u.r * (1 - v.a), g: v.g * v.a + u.g * (1 - v.a), b: v.b * v.a + u.b * (1 - v.a), a: 1 });
    const e = document.querySelector(s), kette = [];
    for (let p = e; p; p = p.parentElement) kette.push(rgb(getComputedStyle(p).backgroundColor));
    let g = rgb(getComputedStyle(document.body).backgroundColor.replace('rgba(0, 0, 0, 0)', 'rgb(255, 255, 255)'));
    for (const c of kette.reverse()) g = c.a > 0 ? misch(c, g) : g;
    const f = misch(rgb(getComputedStyle(e).color), g), a = lum(f), b = lum(g);
    return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
  }, sel);
  const akzentHinterlegt = () => page.evaluate(() => {
    const p = document.createElement('div');
    p.style.background = 'var(--akzent)';
    document.body.appendChild(p);
    const soll = getComputedStyle(p).backgroundColor;
    p.remove();
    return getComputedStyle(document.getElementById('noten-knopf')).backgroundColor === soll;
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
    await ctl('/listen', { listen: [LISTE] });
    ok('Mikrofon bereit', await until(async () => (await page.getAttribute('#punkt', 'data-mikro')) === 'bereit'));

    // --- A: Noten-Schalter -------------------------------------------------------------------------------------------------------
    await setze([LOKAL('playing')]);
    const nk = await sichtbar('#noten-knopf');
    ok('Noten-Symbol sichtbar, Trefferflaeche mind. 48 px', !!nk && nk[0] >= 48 && nk[1] >= 48, nk);
    ok('... gedrueckt (Player sichtbar), in der Akzentfarbe hinterlegt', (await gedrueckt()) === 'true' && await akzentHinterlegt());
    ok('... Player-Karte sichtbar, kein Punkt', !!(await sichtbar('#medien .p-fenster')) && !(await sichtbar('#noten-punkt')));
    const mitPlayer = await kachel('liste');
    ok('mit spielendem Player: Zuhause waechst, die Liste ist eine Zeile hoch', mitPlayer && mitPlayer.gh === '1' && !!(await kachel('zuhause')), mitPlayer);
    ok('... die lange Liste passt dann nicht ganz', !(await listeGanz()));
    await shot('kopfzeile-hell-player-an.png');
    await klick('#noten-knopf', 'Noten-Symbol');
    ok('Noten aus: nicht mehr gedrueckt, nicht in der Akzentfarbe', await until(async () => (await gedrueckt()) === 'false') && !(await akzentHinterlegt()));
    ok('... im Dienst gemerkt (anzeige.player_aus)', await until(playerAus, 4000));
    ok('... Player-Karte weg (keine Karte im DOM)', await page.isHidden('#medien') && (await page.locator('#medien .p-folie').count()) === 0);
    const ohne = await kachel('liste');
    ok('Liste bekommt den Platz: Zuhause (ohne HA) verborgen, Liste ueber alle drei Zeilen', (await kachel('zuhause')) === null && ohne && ohne.gh === '3' && ohne.h > mitPlayer.h * 2,
      [ohne, mitPlayer]);
    ok('... und ist ganz sichtbar (kein Ueberlauf)', await until(listeGanz, 3000));
    ok('Punkt am Noten-Symbol: Musik laeuft, Player aus', !!(await sichtbar('#noten-punkt')) && /Musik läuft/.test(await page.getAttribute('#noten-knopf', 'aria-label')));
    ok('kein Vollbild geoeffnet', !(await sichtbar('#player-voll')));
    // Musik startet auf einem anderen Player: der Player erscheint NICHT von selbst
    await setze([LOKAL('idle'), TV('idle')]);
    ok('nichts spielt: kein Punkt', !(await sichtbar('#noten-punkt')) && (await page.getAttribute('#noten-knopf', 'aria-label')) === 'Player anzeigen');
    await setze([LOKAL('playing'), TV('playing')]);
    await sleep(800);
    ok('Musik startet: Player bleibt aus, Liste behaelt den Platz, kein Vollbild', await page.isHidden('#medien') && (await kachel('liste')).gh === '3'
      && (await kachel('zuhause')) === null && !(await sichtbar('#player-voll')) && (await gedrueckt()) === 'false');
    ok('... Punkt wieder da', !!(await sichtbar('#noten-punkt')));
    // ausdruecklicher Wunsch per Sprache: "Zeig den Player" oeffnet das Vollbild trotzdem
    await ctl('/sprache_antwort', { sagen: 'Okay.', client_actions: [{ art: 'player', aktion: 'zeigen' }], weiter_zuhoeren: false });
    await ctl('/rechner_ev', { ev: 'wach', score: 0.9 });
    await ctl('/rechner_ev', { ev: 'text', text: 'zeig den player', t_satzende: 0 });
    await until(async () => (await page.textContent('#sprache-sagen')).length > 0, 5000);
    await klick('#sprache-zu', 'Schliessen der Antwort');
    ok('"Zeig den Player" oeffnet das Vollbild trotz Player aus', await until(async () => !!(await sichtbar('#player-voll')), 4000));
    await klick('#player-voll .p-zu', 'Vollbild schliessen');
    await until(async () => !(await sichtbar('#player-voll')), 3000);
    ok('... nach dem Schliessen bleibt die Karte aus', await page.isHidden('#medien') && (await gedrueckt()) === 'false');
    // mit HA: Zuhause bleibt, nur ohne Player
    await ctl('/ha', { aktionen: AKT, anzeigen: [] });
    await until(async () => (await page.locator('#ha-raster .ha-aktion').count()) === 2, 5000);
    const zh = await kachel('zuhause');
    ok('mit HA: Zuhause bleibt (HA-Knoepfe sichtbar), ohne Player, waechst nicht', !!zh && zh.gh === '1' && await page.isHidden('#medien')
      && !!(await sichtbar('#ha-raster .ha-aktion')) && (await page.textContent('#ha-titel')) === 'Zuhause', zh);
    await ctl('/ha', { aktionen: [], anzeigen: [] });
    await until(async () => (await kachel('zuhause')) === null, 5000);
    // 3227 (Nebenpunkt): eigenes Layout, in das kein Nachbar hineinwachsen kann - Zuhause bleibt stehen und sagt ehrlich
    // "Player ausgeblendet" statt "Keine Geraete freigegeben" (es sind ja Player freigegeben)
    await ctl('/zustand_extra', { layout: { version: 1, spalten: 4, zeilen: 3, standard: false, kacheln: [{ typ: 'zuhause', x: 0, y: 0, w: 1, h: 1 },
      { typ: 'liste', x: 1, y: 0, w: 2, h: 2 }, { typ: 'uhr', x: 3, y: 0, w: 1, h: 3 }, { typ: 'termine', x: 1, y: 2, w: 2, h: 1 }] } });
    ok('Layout ohne Nachbarn, Player aus: Zuhause sagt "Player ausgeblendet"', await until(async () => !!(await kachel('zuhause')) && !!(await sichtbar('#ha-leer'))
      && (await page.textContent('#ha-leer')) === 'Player ausgeblendet', 5000), await page.textContent('#ha-leer'));
    await setze([]);
    ok('... ohne Player wirklich nichts freigegeben: "Keine Geräte freigegeben"', await until(async () => (await page.textContent('#ha-leer')) === 'Keine Geräte freigegeben'
      && !!(await sichtbar('#ha-leer')), 5000), await page.textContent('#ha-leer'));
    await setze([LOKAL('playing'), TV('playing')]);
    await ctl('/zustand_extra', { layout: null });
    await until(async () => (await kachel('zuhause')) === null, 5000);
    // Neuladen und Neustart des Dienstes
    await neuLaden();
    ok('nach Neuladen: Player bleibt aus, Liste ueber alle Zeilen', (await gedrueckt()) === 'false' && await page.isHidden('#medien') && (await kachel('liste')).gh === '3');
    await neustart();
    ok('nach Neustart des Dienstes: Player bleibt aus', await until(async () => (await gedrueckt()) === 'false' && (await kachel('liste') || {}).gh === '3', 8000)
      && await page.isHidden('#medien'));
    // wieder ein
    await setze([LOKAL('playing')]);
    await klick('#noten-knopf', 'Noten-Symbol');
    ok('Noten wieder an: gedrueckt, Karte sichtbar, Zuhause waechst wieder', await until(async () => (await gedrueckt()) === 'true' && !!(await sichtbar('#medien .p-fenster')), 4000)
      && (await kachel('liste')).gh === '1' && !(await sichtbar('#noten-punkt')));
    ok('... im Dienst gemerkt', await until(async () => !(await playerAus()), 4000));
    await klick('#medien .p-folie:not(.p-aus) .m-cover.p-oeffnen', 'Cover der Player-Karte');
    ok('... Karte oeffnet per Tipp das Vollbild wie bisher', await until(async () => !!(await sichtbar('#player-voll')), 3000));
    await klick('#player-voll .p-zu', 'Vollbild schliessen');
    await until(async () => !(await sichtbar('#player-voll')), 3000);

    // --- B: Mikrofon-Knopf -------------------------------------------------------------------------------------------------------
    const mk = await sichtbar('#mikro-knopf');
    ok('Mikrofon-Knopf sichtbar, mind. 48 px, Beschriftung nennt das Halten', !!mk && mk[0] >= 48 && mk[1] >= 48
      && /3 Sekunden halten/.test(await page.getAttribute('#mikro-knopf', 'aria-label')), mk);
    let zu = await anzahl('zuhoeren');
    await klick('#mikro-knopf', 'Mikrofon');
    ok('kurz tippen = Zuhoeren (Befehl an den Rechner)', await until(async () => (await anzahl('zuhoeren')) === zu + 1, 3000));
    ok('... Mikrofon bleibt an', !(await stumm()));
    zu = await anzahl('zuhoeren');
    let halb = null;
    await halten(1600, { ms: 1400, fn: async () => { halb = await ringStand(); } });
    ok('halten: Ring fuellt sich (nach 1,4 s etwa zur Haelfte)', halb !== null && halb >= 35 && halb <= 60, halb);
    await sleep(500);
    ok('vorher loslassen: nichts - Mikrofon an, kein Zuhoeren, Ring weg', !(await stumm()) && (await anzahl('zuhoeren')) === zu && (await ringStand()) === null);
    const nEin = (await cmds()).length;
    await halten(3400);
    ok('3 s halten: Mikrofon aus (Dienst)', await until(stumm, 4000));
    ok('... Rechner bekommt aktiv=false (Aufnahme zu)', await until(async () => (await letzteEinstellung()).aktiv === false, 4000)
      && (await cmds()).slice(nEin).filter((c) => c.cmd === 'einstellen').every((c) => c.aktiv === false));
    ok('... Symbol rot mit Strich, daneben "Mikrofon aus"', await page.evaluate(() => document.getElementById('mikro-knopf').classList.contains('stumm'))
      && !!(await sichtbar('#mikro-knopf .mikro-strich')) && (await page.textContent('#mikro-aus-text')) === 'Mikrofon aus' && !!(await sichtbar('#mikro-aus-text')));
    ok('... Beschriftung fuer Vorleser', /Mikrofon ist aus/.test(await page.getAttribute('#mikro-knopf', 'aria-label')));
    ok('... kein Zuhoeren durch das Halten', (await anzahl('zuhoeren')) === zu);
    ok('... Ring nach dem Loslassen weg', await until(async () => (await ringStand()) === null, 2000));
    await toastWeg();
    await klick('#mikro-knopf', 'Mikrofon (aus)');
    ok('Tipp im Aus-Zustand: Hinweis, kein Zuhoeren', await until(async () => /Mikrofon ist aus – zum Einschalten 3 Sekunden halten/.test(await toastText()), 2000)
      && (await anzahl('zuhoeren')) === zu && await stumm());
    await toastWeg();
    await page.focus('#mikro-knopf');
    await page.keyboard.press('Enter');
    ok('Tastatur (Enter) im Aus-Zustand: Hinweis, kein Zuhoeren', await until(async () => /zum Einschalten/.test(await toastText()), 2000) && (await anzahl('zuhoeren')) === zu);
    const rp = await page.evaluate(() => fetch('/api/zuhoeren', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' }).then((r) => r.status));
    ok('Dienst lehnt Zuhoeren ab (409), auch ohne Oberflaeche', rp === 409 && (await anzahl('zuhoeren')) === zu, rp);
    await neuLaden();
    ok('nach Neuladen: Mikrofon bleibt aus (rot, "Mikrofon aus")', await stumm() && !!(await sichtbar('#mikro-aus-text')) && !!(await sichtbar('#mikro-knopf')));
    await neustart();
    ok('nach Neustart des Dienstes: Mikrofon bleibt aus', await until(stumm, 8000) && !!(await sichtbar('#mikro-aus-text')));
    const nachNeustart = (await cmds()).slice((await cmds()).map((c) => c.cmd).lastIndexOf('_neustart') + 1).filter((c) => c.cmd === 'einstellen');
    ok('... der neu gestartete Dienst schaltet den Rechner nie aktiv', nachNeustart.length > 0 && nachNeustart.every((c) => c.aktiv === false), nachNeustart);
    // "Bewegung reduzieren": Ring in Stufen (Viertel) statt fliessend
    await page.emulateMedia({ reducedMotion: 'reduce' });
    const stufen = [];
    // abgetastet wird, bis die Stufe 50 % da ist (nicht nach festem Takt: 50 % sind erst nach 1,5 s erreicht, der Dienst tastet im Takt
    // von 100 ms und die Abtastung beginnt erst nach dem Tastendruck) - Obergrenze 2,3 s, das Halten endet vor den 3 s des Ausschaltens
    await halten(2500, { ms: 400, fn: async () => { const bis = Date.now() + 1900; for (;;) { const v = await ringStand(); stufen.push(v); if (v >= 50 || Date.now() > bis) break; await sleep(100); } } });
    ok('weniger Bewegung: Ring fuellt sich stufig (0, 25, 50 %)', stufen.every((v) => v === null || v % 25 === 0) && stufen.includes(25) && stufen.includes(50), stufen);
    await page.emulateMedia({ reducedMotion: 'no-preference' });
    ok('... vorher losgelassen: bleibt aus', await stumm());
    // Einschalten ueber das Menue (Weg fuer Tastatur und Vorleser)
    await klick('#menue-knopf', 'Zahnrad');
    ok('Menue: "Mikrofon einschalten"', (await page.textContent('#m-mikro')) === 'Mikrofon einschalten');
    await klick('#m-mikro', 'Menue Mikrofon');
    ok('... Mikrofon wieder an, Rechner aktiv (Wake Word laeuft wieder)', await until(async () => !(await stumm()) && (await letzteEinstellung()).aktiv === true, 4000));
    ok('... Knopf wieder normal, "Mikrofon aus" weg', !(await page.evaluate(() => document.getElementById('mikro-knopf').classList.contains('stumm'))) && !(await sichtbar('#mikro-aus-text')));
    zu = await anzahl('zuhoeren');
    await klick('#mikro-knopf', 'Mikrofon');
    ok('... kurz tippen = wieder Zuhoeren', await until(async () => (await anzahl('zuhoeren')) === zu + 1, 3000));
    await toastWeg();
    await page.focus('#mikro-knopf');
    await page.keyboard.press('Enter');
    ok('Tastatur (Enter) bei Mikrofon an = Zuhoeren', await until(async () => (await anzahl('zuhoeren')) === zu + 2, 3000));
    // Aus und wieder an per Halten
    await halten(3400);
    ok('3 s halten: aus', await until(stumm, 4000));
    await halten(3400);
    ok('nochmal 3 s halten: wieder an, Rechner aktiv', await until(async () => !(await stumm()) && (await letzteEinstellung()).aktiv === true, 4000));
    ok('... Mikrofon-Knopf bleibt sichtbar', !!(await sichtbar('#mikro-knopf')));
    // 3227: Schreiben von einstellungen.json scheitert - die Oberflaeche sagt "nicht dauerhaft gespeichert" (Hinweis und Kopfzeile)
    await ctl('/schreibfehler', { an: true });
    await toastWeg();
    await halten(3400);
    ok('Schreibfehler: 3 s halten schaltet trotzdem aus', await until(stumm, 4000));
    ok('... Hinweis "nicht dauerhaft gespeichert"', await until(async () => /nicht dauerhaft gespeichert/.test(await toastText()), 3000), await toastText());
    ok('... Kopfzeile: "Mikrofon aus – nicht dauerhaft gespeichert", auch fuer Vorleser', await until(async () => (await page.textContent('#mikro-aus-text')) === 'Mikrofon aus – nicht dauerhaft gespeichert'
      && !!(await sichtbar('#mikro-aus-text')), 3000) && /nicht dauerhaft gespeichert/.test(await page.getAttribute('#mikro-knopf', 'aria-label')), await page.textContent('#mikro-aus-text'));
    ok('... kein waagerechtes Scrollen (Kopfzeile passt)', await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    await shot('kopfzeile-mikro-aus-nicht-gemerkt.png');
    await page.setViewportSize({ width: 1280, height: 800 });
    await sleep(300);
    ok('... auch bei 1280x800 kein waagerechtes Scrollen', await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    await page.setViewportSize({ width: 1800, height: 1200 });
    await ctl('/schreibfehler', { an: false });
    await toastWeg();
    await klick('#noten-knopf', 'Noten (Schreiben klappt wieder)');
    ok('Schreiben klappt wieder: kein Hinweis, Kopfzeile wieder "Mikrofon aus" (jetzt gemerkt)', await until(async () => (await page.textContent('#mikro-aus-text')) === 'Mikrofon aus', 3000)
      && !/nicht dauerhaft/.test(await toastText()), [await page.textContent('#mikro-aus-text'), await toastText()]);
    await klick('#noten-knopf', 'Noten');
    await until(async () => (await gedrueckt()) === 'true', 4000);
    await halten(3400);
    ok('... wieder an, ohne Hinweis', await until(async () => !(await stumm()), 4000) && !/nicht dauerhaft/.test(await toastText()), await toastText());

    // --- C: Themes (Bilder: Kopfzeile normal, Ring halb, Mikrofon aus, Player aus mit grosser Liste) --------------------------------
    await page.evaluate(() => document.activeElement && document.activeElement.blur());     // kein Fokusring aus dem Tastatur-Test in den Bildern
    for (const [th, schema, attr] of THEMEN) {
      await page.emulateMedia({ colorScheme: schema });
      await ctl('/zustand_extra', { theme: th });
      ok(`Theme ${th} aktiv`, await thema(attr));
      await sleep(th === 'pergament' ? 3800 : 600);
      await toastWeg();
      ok(`Theme ${th}: Noten gedrueckt in der Akzentfarbe`, (await gedrueckt()) === 'true' && await akzentHinterlegt());
      ok(`Theme ${th}: Noten-Symbol gut lesbar (>= 3:1)`, (await kontrast('#noten-knopf')) >= 3, await kontrast('#noten-knopf'));
      await shot(`kopfzeile-${th}-normal.png`);
      await halten(1700, { ms: 1500, fn: async () => { await shot(`kopfzeile-${th}-ring-halb.png`); } });
      ok(`Theme ${th}: vorher losgelassen - Mikrofon bleibt an`, !(await stumm()));
      await halten(3400);
      ok(`Theme ${th}: Mikrofon aus`, await until(stumm, 4000));
      await sleep(700);
      await toastWeg();
      ok(`Theme ${th}: "Mikrofon aus" gut lesbar (>= 4.5:1)`, (await kontrast('#mikro-aus-text')) >= 4.5, await kontrast('#mikro-aus-text'));
      ok(`Theme ${th}: Mikrofon-Symbol (rot) gut lesbar (>= 3:1)`, (await kontrast('#mikro-knopf')) >= 3, await kontrast('#mikro-knopf'));
      await shot(`kopfzeile-${th}-mikro-aus.png`);
      await klick('#menue-knopf', `Theme ${th}: Zahnrad`);
      await klick('#m-mikro', `Theme ${th}: Menue Mikrofon`);
      await until(async () => !(await stumm()), 4000);
      await klick('#noten-knopf', `Theme ${th}: Noten-Symbol`);
      ok(`Theme ${th}: Player aus, Liste ueber alle Zeilen und ganz sichtbar, Punkt (Musik laeuft)`, await until(async () => (await gedrueckt()) === 'false'
        && (await kachel('liste') || {}).gh === '3', 4000) && await until(listeGanz, 3000) && !!(await sichtbar('#noten-punkt')));
      await sleep(th === 'pergament' ? 3800 : 600);
      await toastWeg();
      await shot(`kopfzeile-${th}-player-aus.png`);
      await klick('#noten-knopf', `Theme ${th}: Noten-Symbol`);
      await until(async () => (await gedrueckt()) === 'true', 4000);
    }
    await ctl('/zustand_extra', { theme: 'hell' });
    await page.emulateMedia({ colorScheme: 'dark' });
    await sleep(600);
    ok('am Ende: Mikrofon an, Player sichtbar', !(await stumm()) && (await gedrueckt()) === 'true' && !(await playerAus()));

    // --- D: echter Touch (Kontext mit hasTouch) -----------------------------------------------------------------------------------
    // Am Geraet (Firefox-Kiosk, Touchscreen) kommen Touch-Ereignisse; Firefox/Chromium schicken dabei frueh pointercancel. Chromium:
    // echte Touch-Eingabe per CDP (Input.dispatchTouchEvent). Beide Browser: nachgestellte Firefox-Folge pointerdown, touchstart,
    // pointercancel (frueh), touchend - das Halten darf dabei nicht abbrechen, ein Tipp nicht verloren gehen.
    const ctxT = await browser.newContext({ viewport: { width: 1800, height: 1200 }, colorScheme: 'dark', locale: 'de-DE', timezoneId: 'Europe/Berlin',
      hasTouch: true });
    const alt = page;
    page = await ctxT.newPage();
    beobachten(page);
    // das Laden der Seite ist hier nicht Gegenstand: nur auf das Dokument warten (einmal Firefox: "load" kam nicht in 30 s),
    // danach zaehlt der Ruhezustand ueber den WebSocket
    await page.goto(UI + '/', { waitUntil: 'domcontentloaded' }).catch(async (e) => { console.log('Hinweis: goto ' + String(e).split('\n')[0]);
      await page.goto(UI + '/', { waitUntil: 'domcontentloaded' }); });
    await alt.close();
    ok('Touch: Ruhezustand im zweiten Kontext', await until(async () => (await ansicht()) === 'ruhe', 15000));
    await sleep(800);
    await page.evaluate(() => { window.__kontext = 0; document.addEventListener('contextmenu', (e) => { if (!e.defaultPrevented) window.__kontext++; }); });
    ok('Touch: Mikrofon-Knopf sichtbar', !!(await sichtbar('#mikro-knopf')));
    const mitte = async () => { const b = await page.locator('#mikro-knopf').boundingBox(); return { x: b.x + b.width / 2, y: b.y + b.height / 2 }; };
    // nachgestellte Firefox-Folge mit fruehem pointercancel (synthetische Ereignisse, beide Browser)
    const folge = (ms) => page.evaluate(async (ms) => {
      const mk = document.getElementById('mikro-knopf'), r = mk.getBoundingClientRect(), x = r.left + r.width / 2, y = r.top + r.height / 2;
      const zeiger = (typ) => mk.dispatchEvent(new PointerEvent(typ, { pointerId: 41, pointerType: 'touch', isPrimary: true, button: 0, buttons: typ === 'pointerdown' ? 1 : 0,
        clientX: x, clientY: y, bubbles: true, cancelable: true }));
      const finger = (typ) => { const t = new Touch({ identifier: 5, target: mk, clientX: x, clientY: y });
        mk.dispatchEvent(new TouchEvent(typ, { touches: typ === 'touchstart' ? [t] : [], targetTouches: typ === 'touchstart' ? [t] : [], changedTouches: [t],
          bubbles: true, cancelable: true })); };
      zeiger('pointerdown');
      finger('touchstart');
      await new Promise((r) => setTimeout(r, 60));
      zeiger('pointercancel');
      await new Promise((r) => setTimeout(r, ms));
      finger('touchend');
      return true;
    }, ms);
    let zuT = await anzahl('zuhoeren');
    ok('Touch-Folge mit pointercancel: Tipp = Zuhoeren', (await folge(80).catch((e) => String(e))) === true && await until(async () => (await anzahl('zuhoeren')) === zuT + 1, 3000));
    zuT = await anzahl('zuhoeren');
    ok('Touch-Folge mit pointercancel: 3,3 s halten = Mikrofon aus', (await folge(3300).catch((e) => String(e))) === true && await until(stumm, 4000)
      && (await anzahl('zuhoeren')) === zuT);
    ok('... Rechner aktiv=false', await until(async () => (await letzteEinstellung()).aktiv === false, 4000));
    await folge(1500);
    await sleep(400);
    ok('Touch-Folge: 1,5 s halten (vorher losgelassen) = nichts', await stumm() && (await anzahl('zuhoeren')) === zuT);
    await folge(3300);
    ok('Touch-Folge: nochmal 3,3 s halten = wieder an', await until(async () => !(await stumm()) && (await letzteEinstellung()).aktiv === true, 4000)
      && (await anzahl('zuhoeren')) === zuT);
    if (BROWSER === 'chromium') {
      const cdp = await ctxT.newCDPSession(page);
      const touch = async (ms, mitte_) => {
        const p = await mitte();
        await cdp.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [{ x: p.x, y: p.y, id: 1, radiusX: 8, radiusY: 8, force: 1 }] });
        const t0 = Date.now();
        if (mitte_) { await sleep(mitte_.ms); await mitte_.fn(); }
        await sleep(Math.max(0, ms - (Date.now() - t0)));
        await cdp.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] });
      };
      zuT = await anzahl('zuhoeren');
      await touch(80);
      ok('CDP-Touch: kurz tippen = Zuhoeren', await until(async () => (await anzahl('zuhoeren')) === zuT + 1, 3000) && !(await stumm()));
      zuT = await anzahl('zuhoeren');
      let halbT = null;
      await touch(1600, { ms: 1400, fn: async () => { halbT = await ringStand(); } });
      await sleep(400);
      ok('CDP-Touch: Ring fuellt sich, vorher loslassen = nichts', halbT !== null && halbT >= 35 && halbT <= 60 && !(await stumm()) && (await anzahl('zuhoeren')) === zuT, halbT);
      await touch(3300);
      ok('CDP-Touch: 3,3 s halten = Mikrofon aus, kein Zuhoeren', await until(stumm, 4000) && (await anzahl('zuhoeren')) === zuT);
      await toastWeg();
      await touch(80);
      ok('CDP-Touch: Tipp im Aus-Zustand = Hinweis', await until(async () => /zum Einschalten/.test(await toastText()), 2000) && (await anzahl('zuhoeren')) === zuT);
      await touch(3300);
      ok('CDP-Touch: 3,3 s halten = wieder an, Rechner aktiv', await until(async () => !(await stumm()) && (await letzteEinstellung()).aktiv === true, 4000)
        && (await anzahl('zuhoeren')) === zuT);
      ok('CDP-Touch: Noten-Symbol per Touch-Tipp', await (async () => { const b = await page.locator('#noten-knopf').boundingBox();
        await page.touchscreen.tap(b.x + b.width / 2, b.y + b.height / 2);
        const aus = await until(async () => (await gedrueckt()) === 'false', 3000);
        await page.touchscreen.tap(b.x + b.width / 2, b.y + b.height / 2);
        return aus && await until(async () => (await gedrueckt()) === 'true', 3000); })());
    }
    ok('Touch: kein Kontextmenue beim Halten', (await page.evaluate(() => window.__kontext)) === 0);
    ok('Touch: am Ende Mikrofon an', !(await stumm()));
    ok('keine Skript-Fehler im Browser', fehler.length === 0, fehler);
  } catch (e) {
    ok('Test ohne Ausnahme', false, String(e && e.stack || e));
  }
  await browser.close();
  await ctl('/ende', {});
  console.log(`\nKOPFZEILE ${res.filter(Boolean).length}/${res.length}`, res.every(Boolean) ? '- ALLES GRUEN' : '- FEHLER');
  process.exit(res.every(Boolean) ? 0 : 1);
})();
