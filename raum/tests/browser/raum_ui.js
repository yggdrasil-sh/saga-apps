// Browser-Tests der Raumdisplay-Oberflaeche (Ticket 2965) gegen tests/browser/buehne.py (Attrappe + saga-raum).
//   RAUM_UI=http://127.0.0.1:9025 RAUM_CTL=http://127.0.0.1:9026 SHOTS=<ordner> node tests/browser/raum_ui.js
// Prueft: Bildschirmtastatur (WLAN-Passwort mit Umlauten und Sonderzeichen ergibt genau die Zeichenfolge, Anzeigen/
// Verbergen, nie kurz eingeblendet, Ruecktaste loescht ein Graphem, Cursor, Tastatur in jedem Feld, Inhalt nach dem
// Schliessen nicht mehr im DOM) und einen Rauchtest der Ansichten (Einrichten, Koppeln, Gekoppelt, Ruhezustand, Gesperrt,
// Offline) mit Screenshots.
'use strict';
const { chromium } = require(process.env.PLAYWRIGHT || 'playwright-core');
const fs = require('fs'), path = require('path');
const E = process.env;
const UI = E.RAUM_UI || 'http://127.0.0.1:9025', CTL = E.RAUM_CTL || 'http://127.0.0.1:9026', SHOTS = E.SHOTS || '';
const res = [];
function ok(name, cond, info) { res.push(!!cond); console.log((cond ? 'OK  ' : 'FAIL') + ' ' + name + (cond || info === undefined ? '' : ' -> ' + JSON.stringify(info).slice(0, 2000))); }
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
async function until(fn, ms = 15000, step = 100) { const end = Date.now() + ms; let v; while (Date.now() < end) { v = await fn().catch(() => null); if (v) return v; await sleep(step); } return v; }
async function ctl(p, body) {
  const r = await fetch(CTL + p, body === undefined ? {} : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  return r.json();
}

const TEST_LAYOUT = { sprache: 'test', name: 'Test', kurz: 'TS',
  ebenen: { klein: [['e', '\u0301', 'ก', 'ิ', 'a']], gross: [['E']], zeichen: [['1']] } };

(async () => {
  const browser = await chromium.launch({ channel: E.PW_CHANNEL || undefined });
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 800 }, colorScheme: 'dark', locale: 'de-DE', timezoneId: 'Europe/Berlin' });
  const page = await ctx.newPage();
  const fehler = [];
  page.on('pageerror', (e) => fehler.push(String(e)));
  page.on('console', (m) => { if (m.type() === 'error') fehler.push(m.text()); });
  const antwortFehler = [];   // 3310: Konsole nennt bei 404 keine Adresse - die Antworten mit Status >= 400 merken, damit die Fehlermeldung sie zeigt
  ctx.on('response', (r) => { if (r.status() >= 400) antwortFehler.push(r.status() + ' ' + r.url()); });
  // zweites Layout als Daten: Sprachumschalter und kombinierende Zeichen (Graphem-Test)
  await page.route('**/tastatur/sprachen.json', (r) => r.fulfill({ contentType: 'application/json', body: JSON.stringify(['de', 'test']) }));
  await page.route('**/tastatur/test.json', (r) => r.fulfill({ contentType: 'application/json', body: JSON.stringify(TEST_LAYOUT) }));
  const shot = async (name) => { if (SHOTS) { await page.screenshot({ path: path.join(SHOTS, name) }); console.log('Bild ' + name); } };
  const ansicht = () => page.getAttribute('#seite', 'data-ansicht');
  const warteAnsicht = async (a, ms) => ok('Ansicht ' + a, await until(async () => (await ansicht()) === a, ms), await ansicht());
  const feldWert = (id) => page.evaluate((i) => window.Tastatur.registrieren(document.getElementById(i)).wert, id);
  const feldText = (id) => page.evaluate((i) => document.getElementById(i).textContent, id);
  const tastaturOffen = () => page.evaluate(() => !document.getElementById('tastatur').hidden);
  const steuer = (a) => page.locator(`#tastatur .taste[data-aktion="${a}"]`).first().click();

  async function ebeneFuer(ch) {
    return page.evaluate((c) => {
      const T = window.Tastatur, L = T.layouts[T.sprache].ebenen;
      const hat = (e) => (L[e] || []).some((r) => r.includes(c));
      return hat('klein') ? 'klein' : hat('gross') ? 'gross' : hat('zeichen') ? 'zeichen' : null;
    }, ch);
  }
  async function zustandTastatur() { return page.evaluate(() => ({ ebene: Tastatur.ebene, gross: Tastatur.gross(), umschalt: Tastatur.umschalt, feststell: Tastatur.feststell })); }
  // ein Zeichen mit echten Klicks auf die Bildschirmtastatur tippen (Ebene ueber Umschalt/?123 wechseln)
  async function taste(ch, pruefe) {
    if (ch === ' ') { await steuer('leer'); if (pruefe) await pruefe(); return; }
    const soll = await ebeneFuer(ch);
    if (!soll) throw new Error('Zeichen nicht im Layout: ' + ch);
    let z = await zustandTastatur();
    if (soll === 'zeichen' && z.ebene !== 'zeichen') await steuer('ebene');
    if (soll !== 'zeichen' && z.ebene === 'zeichen') await steuer('ebene');
    z = await zustandTastatur();
    if (soll === 'gross' && !z.gross) await steuer('umschalt');
    if (soll === 'klein' && z.feststell) await steuer('feststell');
    if (soll === 'klein' && z.umschalt) await steuer('umschalt');
    await page.locator(`#tastatur .taste[data-aktion="zeichen"][data-z=${JSON.stringify(ch)}]`).first().click();
    if (pruefe) await pruefe();
  }
  async function tippe(text, pruefe) { for (const ch of text) await taste(ch, pruefe); }

  try {
    await page.goto(UI + '/');
    await warteAnsicht('einrichten');
    ok('keine <input>/<textarea> auf der Seite', await page.evaluate(() => document.querySelectorAll('input, textarea, select, [contenteditable]').length === 0));
    const attrs = await page.evaluate(() => [...document.querySelectorAll('.feld')].map((f) => ({ id: f.id, ac: f.getAttribute('autocomplete'),
      sp: f.getAttribute('spellcheck'), cap: f.getAttribute('autocapitalize'), cor: f.getAttribute('autocorrect'), im: f.getAttribute('inputmode') })));
    ok('alle Felder ohne Vorschlaege/Autokorrektur', attrs.length >= 4 && attrs.every((a) => a.ac === 'off' && a.sp === 'false' && a.cap === 'off' && a.cor === 'off' && a.im === 'none'), attrs);
    const alleFelder = attrs.map((a) => a.id).filter((i) => i !== 'pb-suche').sort();      // 3192: das Suchfeld der Bibliothek prueft bibliothek.js
    const getestet = new Set();

    // --- Barrierefreiheit (Ticket 3005): Rollen, Labels, Bedienung per Tastatur, Fokusring, Kontraste, 44 px ---
    const hex = (c) => { const m = c.match(/rgba?\((\d+), (\d+), (\d+)/); return m ? [1, 2, 3].map((i) => +m[i]) : null; };
    const lum = (rgb) => { const [r, g, b] = rgb.map((v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; }); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
    const kontrast = (a, b) => { const x = lum(hex(a)), y = lum(hex(b)); return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05); };
    const fokusId = () => page.evaluate(() => { const a = document.activeElement; return a ? (a.id || (a.classList.contains('taste') ? 'taste:' + a.dataset.aktion + '|' + (a.dataset.z || '') : a.tagName)) : ''; });
    const inTastatur = () => page.evaluate(() => !!document.activeElement && document.activeElement.classList.contains('taste'));
    const tabstops = () => page.evaluate(() => [...document.querySelectorAll('#tastatur .taste')].filter((b) => b.tabIndex === 0).length);
    const ansage = () => page.textContent('#tastatur-ansage');

    const rollen = await page.evaluate(() => [...document.querySelectorAll('.feld')].map((f) => ({ id: f.id, role: f.getAttribute('role'), ro: f.getAttribute('aria-readonly'),
      name: (f.getAttribute('aria-labelledby') || '').split(' ').map((i) => (document.getElementById(i) || {}).textContent || '').join(' ').trim(),
      desc: !!document.getElementById(f.getAttribute('aria-describedby') || '-'), rd: f.getAttribute('aria-roledescription'), tab: f.tabIndex })));
    ok('Felder: Rolle textbox, nicht schreibgeschuetzt, Name und Fehlerbeschreibung verknuepft',
      rollen.length >= 4 && rollen.every((r) => r.role === 'textbox' && r.ro === 'false' && r.name && r.desc && r.tab === 0), rollen);
    ok('Passwortfeld traegt die Rollenbeschreibung "Passwortfeld", die anderen nicht',
      rollen.every((r) => (r.id === 'feld-passwort') === (r.rd === 'Passwortfeld')), rollen);
    ok('Adressfeld per Rolle und Name auffindbar', (await page.getByRole('textbox', { name: 'Saga-Adresse' }).count()) === 1);
    ok('Tastatur ist eine Werkzeugleiste mit Namen', (await page.getAttribute('#tastatur', 'role')) === 'toolbar' && (await page.getAttribute('#tastatur', 'aria-label')) === 'Bildschirmtastatur');
    ok('Ansage-Bereich (hoeflich, unsichtbar) vorhanden', (await page.getAttribute('#tastatur-ansage', 'aria-live')) === 'polite' && (await page.getAttribute('#tastatur-ansage', 'role')) === 'status');

    // Bedienung nur mit der Tastatur: Feld per Tab/Fokus, Enter oeffnet, Pfeil nach unten geht in die Tasten
    await page.focus('#feld-adresse');
    ok('Feld hat Fokus', (await fokusId()) === 'feld-adresse');
    await page.keyboard.press('Enter');
    ok('Enter am Feld oeffnet die Tastatur, Fokus bleibt im Feld', (await tastaturOffen()) && (await fokusId()) === 'feld-adresse');
    const tasten = await page.evaluate(() => [...document.querySelectorAll('#tastatur .taste')].map((b) => ({ a: b.dataset.aktion, z: b.dataset.z || '', name: b.getAttribute('aria-label') || b.textContent.trim(), t: b.tabIndex })));
    ok('jede Taste hat einen Namen', tasten.length > 30 && tasten.every((t) => t.name), tasten.filter((t) => !t.name));
    const namen = Object.fromEntries(tasten.filter((t) => t.a !== 'zeichen').map((t) => [t.a, t.name]));
    ok('Sondertasten sinnvoll beschriftet (Umschalt, Ruecktaste, Cursor links/rechts, Ziffern, Fertig)',
      namen.umschalt === 'Umschalt' && namen.ruecktaste === 'Rücktaste' && /links/.test(namen.links) && /rechts/.test(namen.rechts) && namen.ebene === 'Ziffern und Zeichen' && namen.fertig === 'Fertig' && /Feststell/.test(namen.feststell), namen);
    ok('Satzzeichen mit Wort statt Symbol', await page.evaluate(() => { const b = document.querySelector('#tastatur .taste[data-z="-"]'); return !b || b.getAttribute('aria-label') === 'Bindestrich'; }));
    ok('Roving Tabindex: genau eine Taste per Tab erreichbar', (await tabstops()) === 1);
    ok('Umschalt/Feststell tragen aria-pressed', (await page.getAttribute('#tastatur [data-aktion="umschalt"]', 'aria-pressed')) === 'false');
    await page.keyboard.press('ArrowDown');
    ok('Pfeil nach unten im Feld geht in die Tasten', await inTastatur());
    const f0 = await fokusId();
    await page.keyboard.press('ArrowRight');
    const f1 = await fokusId();
    ok('Pfeil rechts bewegt den Fokus, Tabindex wandert mit', f1 !== f0 && (await inTastatur()) && (await tabstops()) === 1 && (await page.evaluate(() => document.activeElement.tabIndex)) === 0, { f0, f1 });
    await page.keyboard.press('ArrowDown');
    const f2 = await fokusId();
    ok('Pfeil nach unten wechselt die Reihe', f2 !== f1 && (await inTastatur()), { f1, f2 });
    await page.keyboard.press('ArrowUp');
    await page.keyboard.press('Home');
    const fHome = await page.evaluate(() => { const a = document.activeElement; return a === a.parentElement.querySelector('.taste'); });
    ok('Home springt an den Reihenanfang', fHome);
    await page.keyboard.press('End');
    ok('Ende springt ans Reihenende', await page.evaluate(() => { const a = document.activeElement; const l = a.parentElement.querySelectorAll('.taste'); return a === l[l.length - 1]; }));
    await page.keyboard.press('Home');
    // Zeichentaste mit Enter und mit Leertaste druecken: je genau ein Zeichen, Fokus bleibt auf der Taste
    const erstes = await page.evaluate(() => document.activeElement.dataset.z);
    ok('erste Taste der oberen Reihe ist ein Zeichen', !!erstes, erstes);
    await page.keyboard.press('Enter');
    ok('Enter auf der Taste tippt genau ein Zeichen', (await feldWert('feld-adresse')) === erstes, await feldWert('feld-adresse'));
    ok('Fokus bleibt auf der Taste', (await inTastatur()) && (await fokusId()) === 'taste:zeichen|' + erstes, await fokusId());
    await page.keyboard.press(' ');
    ok('Leertaste auf der Taste tippt genau ein weiteres Zeichen, kein Leerzeichen', (await feldWert('feld-adresse')) === erstes + erstes, await feldWert('feld-adresse'));
    ok('Ansage nennt das Zeichen', (await ansage()).replace(/​/g, '') === erstes, await ansage());
    // Umschalt mit der Tastatur: Tastatur wird neu gebaut, der Fokus bleibt in der Tastatur auf Umschalt
    await page.locator('#tastatur [data-aktion="umschalt"]').first().focus();
    await page.keyboard.press('Enter');
    ok('Umschalt per Tastatur: Fokus bleibt auf Umschalt (nach Neuaufbau)', (await fokusId()) === 'taste:umschalt|' && (await page.getAttribute('#tastatur [data-aktion="umschalt"]', 'aria-pressed')) === 'true', await fokusId());
    ok('weiter genau ein Tab-Stopp', (await tabstops()) === 1);
    await page.keyboard.press('Enter');
    // angesteckte Tastatur: Buchstabe tippt ins Feld, Ruecktaste loescht
    await page.keyboard.type('q');
    ok('physische Taste tippt ins Feld, auch mit Fokus in der Tastatur', (await feldWert('feld-adresse')) === erstes + erstes + 'q', await feldWert('feld-adresse'));
    await page.keyboard.press('Backspace');
    ok('Ruecktaste loescht', (await feldWert('feld-adresse')) === erstes + erstes);
    // Tab verlaesst die Werkzeugleiste (ein Tab-Stopp, kein Fokus-Gefangener)
    await page.keyboard.press('Tab');
    ok('Tab verlaesst die Tastatur', !(await inTastatur()), await fokusId());
    await page.keyboard.press('Shift+Tab');
    ok('Shift+Tab kommt zur Tastatur zurueck (ein Stopp)', await inTastatur());
    // Fokusring sichtbar (nur per Tastatur)
    const ring = await page.evaluate(() => { const a = document.activeElement, c = getComputedStyle(a), p = getComputedStyle(document.getElementById('tastatur'));
      return { stil: c.outlineStyle, breite: parseFloat(c.outlineWidth), farbe: c.outlineColor, grund: p.backgroundColor, visible: a.matches(':focus-visible') }; });
    ok('Fokusring: durchgezogen, mind. 3 px, :focus-visible', ring.visible && ring.stil === 'solid' && ring.breite >= 3, ring);
    ok('Fokusring dunkel: Kontrast >= 3:1 zur Tastatur', kontrast(ring.farbe, ring.grund) >= 3, ring);
    await shot('raum-a11y-tastatur-dunkel.png');
    await page.keyboard.press('Escape');
    ok('Escape schliesst die Tastatur, Fokus zurueck im Feld', !(await tastaturOffen()) && (await fokusId()) === 'feld-adresse', await fokusId());
    await page.evaluate(() => Tastatur.registrieren(document.getElementById('feld-adresse')).leeren());

    // --- Feinschliff (Ticket 3028): Ruecktaste gedrueckt halten, Tastenabstand, Umschalt-Zustand ---
    {
      await page.locator('#feld-adresse').click();
      await page.waitForSelector('#tastatur:not([hidden])');
      const taste_ = '#tastatur [data-aktion="ruecktaste"]';
      // Ereignisse im Seitenkontext (deterministisch): Tipp = genau ein Zeichen, Halten wiederholt, danach kein zusaetzlicher Klick
      const lauf = (halten, vorher) => page.evaluate(async ({ halten, vorher }) => {
        const f = Tastatur.registrieren(document.getElementById('feld-adresse'));
        f.setzen(vorher);
        let n = 0; const o = f.ruecktaste.bind(f); f.ruecktaste = () => { n++; o(); };
        const b = document.querySelector('#tastatur [data-aktion="ruecktaste"]');
        const pe = (t) => b.dispatchEvent(new PointerEvent(t, { bubbles: true, isPrimary: true, button: 0, pointerType: 'touch' }));
        const warte = (ms) => new Promise((r) => setTimeout(r, ms));
        pe('pointerdown');
        await warte(halten);
        pe('pointerup');
        const nBeimLoslassen = n;
        b.click();                                   // der Klick, den der Browser nach dem Loslassen schickt
        await warte(300);
        const r = { n, nBeimLoslassen, wert: f.wert };
        f.ruecktaste = o;
        return r;
      }, { halten, vorher });
      let r = await lauf(120, 'abcdefghij');
      ok('Ruecktaste kurz getippt: genau ein Zeichen weg, keine Wiederholung', r.n === 1 && r.wert === 'abcdefghi', r);
      r = await lauf(1000, 'abcdefghijklmnopqrstuvwxyz0123456789');
      ok('Ruecktaste gedrueckt halten: nach ca. 400 ms wiederholt (ca. 70 ms Takt)', r.nBeimLoslassen >= 6 && r.nBeimLoslassen <= 12, r);
      ok('... der Klick nach dem Loslassen loescht nicht noch ein Zeichen', r.n === r.nBeimLoslassen && r.wert.length === 36 - r.n, r);
      r = await lauf(900, 'ab');
      ok('Halten bis das Feld leer ist: stoppt von selbst, nichts bleibt haengen', r.wert === '' && r.n === 2, r);
      ok('... auch nach dem Loslassen kein Nachlauf', (await lauf(150, 'xy')).n === 1);
      // echte Maus: Halten loescht mehrere Zeichen, Loslassen beendet es
      await page.evaluate(() => Tastatur.registrieren(document.getElementById('feld-adresse')).setzen('abcdefghijklmnopqrstuvwxyz'));
      const bb = await page.locator(taste_).first().boundingBox();
      await page.mouse.move(bb.x + bb.width / 2, bb.y + bb.height / 2);
      await page.mouse.down();
      await page.waitForTimeout(250);
      const w1 = (await feldWert('feld-adresse')).length;
      await page.waitForTimeout(900);
      await page.mouse.up();
      await page.waitForTimeout(200);
      const w2 = (await feldWert('feld-adresse')).length;
      await page.waitForTimeout(400);
      const w3 = (await feldWert('feld-adresse')).length;
      ok('Maus: vor 400 ms noch nichts wiederholt, beim Halten mehrere Zeichen weg, nach dem Loslassen Ruhe', w1 === 26 && w2 < 20 && w3 === w2, { w1, w2, w3 });
      // Abstaende: Tasten mind. 8 px auseinander
      const ab = await page.evaluate(() => ({ reihe: parseFloat(getComputedStyle(document.querySelector('#tastatur .reihe')).columnGap),
        tastatur: parseFloat(getComputedStyle(document.getElementById('tastatur')).rowGap) }));
      ok('Tastenabstand mind. 8 px (waagrecht und senkrecht)', ab.reihe >= 8 && ab.tastatur >= 8, ab);
      // Umschalt an sieht nicht aus wie "Fertig": andere Flaeche, Akzentrand, lesbare Akzentschrift
      await steuer('umschalt');
      const an = await page.evaluate(() => { const g = (e) => getComputedStyle(e); const u = document.querySelector('#tastatur [data-aktion="umschalt"]'),
        f = document.querySelector('#tastatur [data-aktion="fertig"]'), n = document.querySelector('#tastatur [data-aktion="umschalt"]:not(.an)');
        return { an: u.classList.contains('an'), bg: g(u).backgroundColor, fg: g(u).color, rand: g(u).borderTopColor, fertig: g(f).backgroundColor, aus: n ? g(n).backgroundColor : null }; });
      ok('Umschalt an: eigene Flaeche (nicht die von "Fertig"), Akzentrand, Schrift mit Kontrast >= 4.5:1',
        an.an && an.bg !== an.fertig && an.rand === an.fertig && an.fg === an.fertig && kontrast(an.fg, an.bg) >= 4.5, an);
      await shot('raum-tastatur-umschalt-an.png');
      await steuer('umschalt');
      await steuer('fertig');
      await page.evaluate(() => Tastatur.registrieren(document.getElementById('feld-adresse')).leeren());
    }

    // --- 3064: "Weiter" bei offener Tastatur sichtbar, Ruecktaste stoppt bei blur/visibilitychange ---
    {
      const lage = (feld, knopf) => page.evaluate(({ feld, knopf }) => {
        const r = (id) => document.getElementById(id).getBoundingClientRect();
        const k = r(knopf), f = r(feld), sc = document.getElementById(feld).closest('.ueber, .ansicht').getBoundingClientRect();
        const oben = document.elementFromPoint(k.left + k.width / 2, k.top + k.height / 2);
        return { knopfUnten: Math.round(k.bottom), feldOben: Math.round(f.top), feldUnten: Math.round(f.bottom), bereichOben: Math.round(sc.top),
          tastatur: Math.round(document.getElementById('tastatur').getBoundingClientRect().top), getroffen: !!oben && (oben.id === knopf || !!oben.closest('#' + knopf)) };
      }, { feld, knopf });
      const sichtbar = (g) => g.knopfUnten <= g.tastatur && g.getroffen && g.feldOben >= g.bereichOben && g.feldUnten <= g.tastatur;
      // 1280x800 auf der Buehne schon vorher frei; 1024x600 (niedrigeres Fenster) war vorher bis auf 20 px verdeckt
      let g;
      for (const [w, h] of [[1024, 600], [1280, 800]]) {
        await page.setViewportSize({ width: w, height: h });
        await sleep(200);
        await page.locator('#feld-adresse').click();
        await page.waitForSelector('#tastatur:not([hidden])');
        await sleep(300);
        g = await lage('feld-adresse', 'einrichten-weiter');
        ok('3064: Einrichten bei offener Tastatur: "Weiter" ganz sichtbar und antippbar, Feld bleibt sichtbar (' + w + 'x' + h + ')', sichtbar(g), g);
        if (w === 1024) { await shot('raum-tastatur-weiter-sichtbar-1024.png'); await steuer('fertig'); }
      }
      // Ruecktaste halten, dann verliert das Fenster den Fokus bzw. wird verdeckt: Wiederholung stoppt sofort
      for (const art of ['blur', 'visibilitychange']) {
        const r = await page.evaluate(async (art) => {
          const f = Tastatur.registrieren(document.getElementById('feld-adresse'));
          f.setzen('abcdefghijklmnopqrstuvwxyz');
          const b = document.querySelector('#tastatur [data-aktion="ruecktaste"]');
          const warte = (ms) => new Promise((res) => setTimeout(res, ms));
          b.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true, isPrimary: true, button: 0, pointerType: 'touch' }));
          await warte(600);
          const vor = f.wert.length;
          if (art === 'blur') window.dispatchEvent(new Event('blur'));
          else { Object.defineProperty(document, 'hidden', { configurable: true, get: () => true }); document.dispatchEvent(new Event('visibilitychange')); }
          const beim = f.wert.length;
          await warte(800);
          const nach = f.wert.length;
          if (art !== 'blur') delete document.hidden;
          const laeuft = !!(Tastatur.wdhTimer || Tastatur.wdhIntervall);
          Tastatur.wdhStopp();
          return { vor, beim, nach, laeuft };
        }, art);
        ok('3064: Ruecktaste gehalten, dann ' + art + ': Wiederholung stoppt sofort, Feld wird nicht weiter geleert', r.vor < 26 && r.nach === r.beim && r.nach > 0 && !r.laeuft, r);
      }
      // kurzer Tipp nach dem Stopp loescht wieder genau ein Zeichen (das Merkzeichen ist verfallen)
      await sleep(500);
      const vorTipp = (await feldWert('feld-adresse')).length;
      await steuer('ruecktaste');
      ok('3064: nach dem Stopp loescht ein Tipp wieder genau ein Zeichen', (await feldWert('feld-adresse')).length === vorTipp - 1, { vorTipp });
      await steuer('fertig');
      await page.evaluate(() => Tastatur.registrieren(document.getElementById('feld-adresse')).leeren());
      // dieselbe Regel in den Dialogen: WLAN (Passwortfeld unten) und "+ Eintrag"
      for (const [dlg, feld, knopf] of [['wlan', 'feld-ssid', 'wlan-verbinden'], ['wlan', 'feld-passwort', 'wlan-verbinden']]) {
        await page.evaluate((d) => { document.getElementById(d).hidden = false; }, dlg);
        await page.locator('#' + feld).click();
        await page.waitForSelector('#tastatur:not([hidden])');
        await sleep(300);
        g = await lage(feld, knopf);
        ok('3064: Dialog ' + dlg + '/' + feld + ': "' + knopf + '" bei offener Tastatur sichtbar, Feld sichtbar', sichtbar(g), g);
        await steuer('fertig');
        await page.evaluate((d) => { document.getElementById(d).hidden = true; }, dlg);
      }
    }

    // Bedienung per Touch darf sich nicht verschlechtern: ein Tipp = ein Zeichen, Fokus bleibt im Feld, kein Fokusring
    {
      const tctx = await browser.newContext({ viewport: { width: 1280, height: 800 }, hasTouch: true, colorScheme: 'dark', locale: 'de-DE' });
      const tp = await tctx.newPage();
      await tp.goto(UI + '/');
      await tp.waitForSelector('#v-einrichten:not([hidden])');
      await tp.touchscreen.tap(300, (await tp.locator('#feld-adresse').boundingBox()).y + 20);
      await tp.waitForSelector('#tastatur:not([hidden])');
      const z1 = tp.locator('#tastatur .taste[data-z="q"]').first();
      const bb = await z1.boundingBox();
      await tp.touchscreen.tap(bb.x + bb.width / 2, bb.y + bb.height / 2);
      await tp.touchscreen.tap(bb.x + bb.width / 2, bb.y + bb.height / 2);
      const t = await tp.evaluate(() => ({ wert: Tastatur.registrieren(document.getElementById('feld-adresse')).wert, aktiv: document.activeElement.id,
        ring: [document.getElementById('feld-adresse'), document.activeElement].some((e) => e.matches(':focus-visible')), taste: document.querySelectorAll('#tastatur .taste:focus').length }));
      ok('Touch: zwei Tipps = genau zwei Zeichen, kein Doppel', t.wert === 'qq', t);
      ok('Touch: Fokus bleibt im Feld, keine Taste nimmt ihn, kein Fokusring', t.aktiv === 'feld-adresse' && t.taste === 0 && !t.ring, t);
      await tp.evaluate(() => Tastatur.registrieren(document.getElementById('feld-adresse')).leeren());
      await tctx.close();
    }

    // Kontraste und Groesse in hell und dunkel (WCAG AA: Text 4.5:1, Bedienelemente und Rahmen 3:1; Ziele mind. 44 px)
    await page.focus('#feld-adresse');
    await page.keyboard.press('Enter');
    for (const schema of ['dark', 'light']) {
      await page.emulateMedia({ colorScheme: schema });
      const m = await page.evaluate(() => {
        const c = (e) => getComputedStyle(e);
        const such = (sel) => document.querySelector(sel);
        const tastatur = c(such('#tastatur')).backgroundColor, karte = c(such('#v-einrichten .karte')).backgroundColor;
        const taste = (sel) => { const e = such(sel); return { t: c(e).color, b: c(e).backgroundColor, r: c(e).borderTopColor }; };
        const feld = c(such('#feld-adresse'));
        return { tastatur, karte, feldRand: feld.borderTopColor, feldBg: feld.backgroundColor, label: c(such('#lbl-adresse')).color,
          zeichen: taste('#tastatur .taste[data-aktion="zeichen"]'), steuer: taste('#tastatur .taste.steuer'), fertig: taste('#tastatur .taste.fertig'),
          leer: taste('#tastatur .taste.leertaste'), fehler: c(such('#einrichten-fehler')).color, leise: c(such('.leise')).color,
          fokus: getComputedStyle(document.documentElement).getPropertyValue('--fokus').trim(), grund: c(document.body).backgroundColor };
      });
      const k = (a, b) => kontrast(a, b);
      const n = schema === 'dark' ? 'dunkel' : 'hell';
      ok(`Kontrast ${n}: Tastentext >= 4.5`, [m.zeichen, m.steuer, m.fertig, m.leer].every((x) => k(x.t, x.b) >= 4.5), m);
      ok(`Kontrast ${n}: Tastenrand zur Tastatur >= 3`, [m.zeichen, m.steuer, m.fertig].every((x) => k(x.r, m.tastatur) >= 3), m);
      ok(`Kontrast ${n}: Feldrand zu Karte und Feldflaeche >= 3`, k(m.feldRand, m.karte) >= 3 && k(m.feldRand, m.feldBg) >= 3, m);
      ok(`Kontrast ${n}: Beschriftung und Hinweis >= 4.5`, k(m.label, m.karte) >= 4.5 && k(m.leise, m.grund) >= 4.5 && k(m.leise, m.karte) >= 4.5, m);
      ok(`Kontrast ${n}: Fehlerfarbe >= 4.5`, k(m.fehler, m.karte) >= 4.5, m);
      const fokusFarbe = await page.evaluate(() => { const d = document.createElement('i'); d.style.color = 'var(--fokus)'; document.body.appendChild(d); const c = getComputedStyle(d).color; d.remove(); return c; });
      ok(`Kontrast ${n}: Fokusfarbe >= 3 zu Tastatur, Tasten, Karte und Grund`, [m.tastatur, m.zeichen.b, m.steuer.b, m.karte, m.grund].every((b) => k(fokusFarbe, b) >= 3), { fokusFarbe, m });
      const gr = await page.evaluate(() => {
        const ziele = [...document.querySelectorAll('#tastatur .taste, .feld, #v-einrichten .knopf')].filter((e) => e.offsetParent);
        return { n: ziele.length, min: Math.min(...ziele.map((e) => { const r = e.getBoundingClientRect(); return Math.min(r.width, r.height); })) };
      });
      ok(`Zielgroesse ${n}: Tasten, Felder und Knoepfe mind. 44 px`, gr.n > 30 && gr.min >= 44, gr);
      await page.focus('#feld-adresse');
      await page.keyboard.press('ArrowDown');
      await shot(`raum-a11y-tastatur-${n}.png`);
    }
    await page.keyboard.press('Escape');
    await page.emulateMedia({ colorScheme: 'dark' });
    await page.evaluate(() => Tastatur.registrieren(document.getElementById('feld-adresse')).leeren());
    // Anmeldung (Einrichten) mit Fokusring am Feld, hell und dunkel
    for (const schema of ['dark', 'light']) {
      await page.emulateMedia({ colorScheme: schema });
      await page.focus('#feld-adresse');
      await page.keyboard.press('Shift+Tab');
      await page.keyboard.press('Tab');
      ok('Fokusring am Feld ' + schema, await page.evaluate(() => { const c = getComputedStyle(document.getElementById('feld-adresse')); return document.activeElement.id === 'feld-adresse' && c.outlineStyle === 'solid' && parseFloat(c.outlineWidth) >= 3; }));
      await shot(`raum-a11y-einrichten-${schema === 'dark' ? 'dunkel' : 'hell'}.png`);
    }
    await page.emulateMedia({ colorScheme: 'dark' });
    await page.evaluate(() => document.activeElement.blur());

    // --- Adressfeld: Tastatur erscheint, Feld bleibt sichtbar ---
    await page.click('#feld-adresse');
    ok('Tastatur erscheint im Adressfeld', await until(tastaturOffen));
    const lage = await page.evaluate(() => ({ feld: document.getElementById('feld-adresse').getBoundingClientRect().bottom,
      tastatur: document.getElementById('tastatur').getBoundingClientRect().top,
      tasten: [...document.querySelectorAll('#tastatur .taste')].map((b) => { const r = b.getBoundingClientRect(); return Math.min(r.width, r.height); }) }));
    ok('aktives Feld nicht verdeckt', lage.feld <= lage.tastatur, lage);
    ok('Tasten mindestens 48 px', Math.min(...lage.tasten) >= 48, Math.min(...lage.tasten));
    const ADR = '127.0.0.1:' + (E.RAUM_ATT_PORT || '9024');     // Attrappe der Buehne (lauf.sh: RAUM_ATT_PORT)
    await tippe(ADR);
    ok('Adresse per Tastatur', (await feldWert('feld-adresse')) === ADR, await feldWert('feld-adresse'));
    getestet.add('feld-adresse');
    await shot('raum-einrichten-tastatur.png');
    await steuer('fertig');
    ok('Fertig schliesst die Tastatur', !(await tastaturOffen()));

    // --- WLAN: Passwort mit Umlauten und Sonderzeichen ---
    await page.click('#einrichten-wlan');
    await page.click('#feld-ssid');
    ok('Tastatur erscheint im SSID-Feld', await until(tastaturOffen));
    await tippe('Heimnetz 5G');
    getestet.add('feld-ssid');
    await page.click('#feld-passwort');
    ok('Tastatur bleibt offen beim Feldwechsel', await tastaturOffen());
    ok('Auge-Taste nur im Passwortfeld', (await page.locator('#tastatur [data-aktion="auge"]').count()) === 1);
    const PW = 'Ää Öö Üü ß !"#$%&\'()*+,-./:;<=>?@[\\]^_`{|}~ €§° Zz9';
    let einmalSichtbar = false;
    await tippe(PW, async () => {
      const t = await page.evaluate(() => document.getElementById('feld-passwort').textContent);
      if (!/^•*$/.test(t)) einmalSichtbar = true;            // auch kein kurzes Einblenden des letzten Zeichens
    });
    getestet.add('feld-passwort');
    ok('Passwort nie im Klartext eingeblendet', !einmalSichtbar);
    ok('Passwort im Feld genau richtig', (await feldWert('feld-passwort')) === PW, await feldWert('feld-passwort'));
    // Grapheme im Browser zaehlen (Intl.Segmenter des System-node stuerzt auf dem Testrechner ab)
    const n = await page.evaluate((p) => [...new Intl.Segmenter('de', { granularity: 'grapheme' }).segment(p)].length, PW);
    ok('verborgen: nur Punkte im DOM', (await feldText('feld-passwort')) === '•'.repeat(n));
    ok('Passwort: Ansage nennt nur die Anzahl, nie Zeichen', /^Zeichen \d+\u200b?$/.test(await ansage()), await ansage());
    ok('Passwortfeld: Rolle textbox mit Rollenbeschreibung und Name', (await page.getByRole('textbox', { name: 'WLAN-Passwort' }).count()) === 1 && (await page.getAttribute('#feld-passwort', 'aria-roledescription')) === 'Passwortfeld');
    ok('Passwort nicht im DOM', !(await page.evaluate((p) => document.documentElement.outerHTML.includes(p) || document.body.textContent.includes(p), PW)));
    await steuer('auge');
    ok('Anzeigen zeigt Klartext', (await feldText('feld-passwort')) === PW);
    ok('Auge gedrueckt', (await page.getAttribute('#tastatur [data-aktion="auge"]', 'aria-pressed')) === 'true');
    await shot('raum-wlan-passwort-sichtbar.png');
    await steuer('auge');
    ok('Verbergen zeigt wieder Punkte', (await feldText('feld-passwort')) === '•'.repeat(n));
    await steuer('auge');
    await steuer('fertig');
    ok('Schliessen der Tastatur verbirgt wieder', (await feldText('feld-passwort')) === '•'.repeat(n));
    await page.click('#wlan-verbinden');
    ok('WLAN verbunden', await until(async () => (await page.isHidden('#wlan')) && (await page.textContent('#toast-text')).includes('WLAN')));
    const w = await ctl('/wlan');
    const pwDort = w.pw ? Buffer.from(w.pw, 'base64') : null;
    ok('Andockstelle bekommt genau das Passwort (UTF-8, ohne Zeilenende)', pwDort && pwDort.equals(Buffer.from(PW, 'utf8')), pwDort && pwDort.toString('utf8'));
    ok('Andockstelle bekommt die SSID', w.ssid && Buffer.from(w.ssid, 'base64').toString('utf8') === 'Heimnetz 5G');
    const nachher = await page.evaluate((p) => ({ html: document.documentElement.outerHTML.includes(p), text: document.body.textContent.includes(p),
      pw: Tastatur.registrieren(document.getElementById('feld-passwort')).wert, pwDom: document.getElementById('feld-passwort').textContent,
      ssid: document.getElementById('feld-ssid').textContent }), PW);
    ok('Inhalt nach dem Schliessen nicht mehr im DOM', !nachher.html && !nachher.text && nachher.pw === '' && nachher.pwDom === '' && nachher.ssid === '', nachher);

    // --- Grapheme, Cursor, Sprachumschalter ---
    await page.click('#einrichten-wlan');
    await page.click('#feld-ssid');
    await tippe('ac');
    await steuer('links');
    await tippe('b');
    ok('Cursor links und einfuegen', (await feldWert('feld-ssid')) === 'abc', await feldWert('feld-ssid'));
    await steuer('rechts');
    await steuer('ruecktaste');
    ok('Ruecktaste', (await feldWert('feld-ssid')) === 'ab');
    await steuer('ruecktaste'); await steuer('ruecktaste');
    await steuer('sprache');
    ok('Sprachumschalter wechselt das Layout (Daten)', (await page.evaluate(() => Tastatur.sprache)) === 'test');
    await tippe('e\u0301');
    await tippe('กิ');
    const g = await feldWert('feld-ssid');
    ok('kombinierte Zeichen eingefuegt', g === 'e\u0301กิ', [...g].map((c) => c.codePointAt(0).toString(16)));
    await steuer('ruecktaste');
    ok('Ruecktaste loescht Thai-Konsonant + Vokalzeichen ganz', (await feldWert('feld-ssid')) === 'e\u0301');
    await steuer('ruecktaste');
    ok('Ruecktaste loescht e + U+0301 ganz', (await feldWert('feld-ssid')) === '');
    await tippe('ae\u0301');
    await steuer('links');
    await steuer('ruecktaste');
    ok('Ruecktaste mitten im Text (Graphem vor dem Cursor)', (await feldWert('feld-ssid')) === 'e\u0301', await feldWert('feld-ssid'));
    await steuer('sprache');
    ok('zurueck auf Deutsch', (await page.evaluate(() => Tastatur.sprache)) === 'de');
    await page.click('#wlan-abbrechen');
    ok('Abbrechen leert die Felder', (await feldWert('feld-ssid')) === '' && (await feldText('feld-ssid')) === '');

    // --- Adresse uebernehmen -> Koppeln ---
    await page.click('#einrichten-weiter');
    await warteAnsicht('koppeln');
    ok('QR-Code und vier Symbole', await until(async () => (await page.isVisible('#qr')) && (await page.locator('#symbole img').count()) === 4));
    ok('QR geladen', await until(() => page.evaluate(() => document.getElementById('qr').naturalWidth > 0)));
    ok('Code im Format K7Q-4MX', /^[2-9A-HJKMNP-Z]{3}-[2-9A-HJKMNP-Z]{3}$/.test(await page.textContent('#code')), await page.textContent('#code'));
    ok('Symbole geladen', await until(() => page.evaluate(() => [...document.querySelectorAll('#symbole img')].every((i) => i.naturalWidth > 0))));
    await shot('raum-koppeln.png');

    await ctl('/einloesen', { name: '' });          // 3077: wie Saga ab 3056 ohne eigenen Namen (Name = Raum)
    await warteAnsicht('gekoppelt');
    ok('Gekoppelt mit Name', (await page.textContent('#v-gekoppelt h1')).includes('Beispiel Person'));
    ok('Knopf "Das bin ich nicht"', await page.isVisible('#gekoppelt-trennen'));
    await shot('raum-gekoppelt.png');
    await page.click('#gekoppelt-weiter');
    await warteAnsicht('ruhe');
    ok('Listen und Termine', await until(async () => (await page.locator('#listen .eintrag').count()) === 3 && (await page.locator('#termine .termin').count()) >= 3));
    ok('3086: ohne HA keine Kachel-Leiste', await page.isHidden('#ha-leiste'));
    ok('Uhr in Zeitzone', /^\d\d:\d\d$/.test((await page.textContent('#v-ruhe .js-uhr')).trim()));
    await shot('raum-ruhezustand.png');

    // Eintrag hinzufuegen (Tastatur im Dialog)
    await page.click('#listen button[data-liste]');
    ok('Tastatur erscheint im Eintragsfeld', await until(tastaturOffen));
    const lage2 = await page.evaluate(() => ({ feld: document.getElementById('feld-eintrag').getBoundingClientRect().bottom, tastatur: document.getElementById('tastatur').getBoundingClientRect().top }));
    ok('Eintragsfeld nicht verdeckt', lage2.feld <= lage2.tastatur, lage2);
    // vom Programm geoeffnet: Fokus im Feld, die angesteckte Tastatur tippt auch Leerzeichen (nicht erneut "+ Eintrag")
    ok('Eintrag-Dialog: Fokus im Eintragsfeld', (await fokusId()) === 'feld-eintrag', await fokusId());
    await page.keyboard.type('a b');
    ok('angesteckte Tastatur im Eintrag-Dialog: Leerzeichen kommt im Feld an', (await feldWert('feld-eintrag')) === 'a b', await feldWert('feld-eintrag'));
    await page.evaluate(() => Tastatur.registrieren(document.getElementById('feld-eintrag')).leeren());
    await tippe('Käse');
    getestet.add('feld-eintrag');
    await page.click('#eintrag-ok');
    ok('Eintrag in der Liste', await until(async () => (await page.textContent('#listen')).includes('Käse')));
    ok('Eintragsfeld geleert', (await feldWert('feld-eintrag')) === '' && (await feldText('feld-eintrag')) === '');
    // Abhaken mit Rueckgaengig
    await page.locator('#listen .eintrag', { hasText: 'Milch' }).locator('.haken').click();
    ok('Rueckgaengig angeboten', await until(() => page.isVisible('#toast-knopf')));
    ok('abgehakt', await until(async () => !(await page.textContent('#listen')).includes('Milch')));
    await page.click('#toast-knopf');
    ok('Rueckgaengig holt den Eintrag zurueck', await until(async () => (await page.textContent('#listen')).includes('Milch')));
    // 3044: Checklisten-Seite nach Rubriken, Abhaken und Rueckgaengig wie bei Listen
    await ctl('/seite', {});
    ok('Checklisten-Seite: Rubriken als Ueberschriften', await until(async () => (await page.locator('#listen .rubrik').count()) === 3));
    const rub = await page.locator('#listen .rubrik').allTextContents();
    ok('Rubriken in der Reihenfolge der Seite', JSON.stringify(rub) === JSON.stringify(['Obst & Gemüse', 'Backwaren', 'Kühlregal']), rub);
    await shot('raum-checkliste-rubriken.png');
    await page.locator('#listen .eintrag', { hasText: 'Baguette' }).locator('.haken').click();
    ok('Seite: abgehakt (steht nicht mehr als offener Punkt da)', await until(async () => (await page.locator('#listen .eintrag:not(.erledigt)', { hasText: 'Baguette' }).count()) === 0));
    await page.click('#toast-knopf');
    ok('Seite: Rueckgaengig holt den Punkt unter seine Rubrik zurueck', await until(async () => page.evaluate(() => {
      const r = [...document.querySelectorAll('#listen .rubrik')].find((x) => x.textContent === 'Backwaren');
      return !!r && !!r.nextElementSibling && r.nextElementSibling.textContent.includes('Baguette');
    })));

    // 3044 (Nachtrag): abgehakte Punkte bleiben durchgestrichen und blasser stehen, Tipp = wieder aufhaken, am Ende ausblenden
    const erl = page.locator('#listen .eintrag.nachlauf');
    ok('erledigte Punkte: Mehl (Backwaren) und Zitronen (Obst) sichtbar, durchgestrichen und blasser',
      await until(async () => (await erl.count()) === 2) && await page.evaluate(() => [...document.querySelectorAll('#listen .eintrag.nachlauf')].every((li) => {
        const t = getComputedStyle(li.querySelector('.text')); return t.textDecorationLine.includes('line-through') && parseFloat(getComputedStyle(li).opacity) < 1;
      })));
    const folge = await page.evaluate(() => [...document.querySelectorAll('#listen .rubrik')].map((r) => r.textContent + ':' + r.nextElementSibling.textContent));
    ok('erledigte Punkte stehen unter ihrer Rubrik in Seitenreihenfolge', folge.length === 3 && folge[0].startsWith('Obst & Gemüse:') && folge[0].includes('Zitronen')
      && folge[1].startsWith('Backwaren:') && folge[1].includes('Mehl'), folge);
    ok('Abhaken-Knopf der Punkte nennt "Wieder aufhaken"', (await erl.first().locator('.haken').getAttribute('aria-label')).startsWith('Wieder aufhaken'));
    // lesbar in allen Themes (WCAG-Kontrast des durchgestrichenen, blasseren Texts gegen die Karte >= 4.5) + Bilder
    const kontrastErl = () => page.evaluate(() => {
      const rgb = (c) => { const m = c.match(/[\d.]+/g).map(Number); return { r: m[0], g: m[1], b: m[2], a: m.length > 3 ? m[3] : 1 }; };
      const lum = (c) => { const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); }; return 0.2126 * f(c.r) + 0.7152 * f(c.g) + 0.0722 * f(c.b); };
      const li = document.querySelector('#listen .eintrag.nachlauf');
      let grund = null;
      for (let e = li; e && !grund; e = e.parentElement) { const c = rgb(getComputedStyle(e).backgroundColor); if (c.a > 0.5) grund = c; }
      const t = rgb(getComputedStyle(li.querySelector('.text')).color), o = parseFloat(getComputedStyle(li).opacity);
      const mix = { r: t.r * o + grund.r * (1 - o), g: t.g * o + grund.g * (1 - o), b: t.b * o + grund.b * (1 - o) };
      const a = lum(mix), b = lum(grund);
      return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
    });
    for (const [name, schema, th] of [['hell', 'light', ''], ['dunkel-system', 'dark', ''], ['dunkel', 'dark', 'dunkel'], ['saga', 'dark', 'saga'], ['sayuri', 'dark', 'sayuri'], ['pergament', 'dark', 'pergament']]) {
      await page.emulateMedia({ colorScheme: schema });
      await ctl('/zustand_extra', th ? { theme: th } : {});
      await until(async () => (await page.evaluate(() => document.documentElement.dataset.theme || '')) === th);
      await sleep(400);
      const k = await kontrastErl();
      ok('erledigter Punkt lesbar im Theme ' + name + ' (Kontrast ' + k.toFixed(1) + ')', k >= 4.5, k);
      if (name === 'hell' || name === 'sayuri') {       // hoeres Fenster, damit auch die Rubrik Backwaren mit dem erledigten Punkt im Bild ist
        await page.setViewportSize({ width: 1280, height: 1150 }); await sleep(300);
        await shot('raum-checkliste-erledigt-' + name + '.png');
        await page.setViewportSize({ width: 1280, height: 800 });
      }
    }
    await page.emulateMedia({ colorScheme: 'dark' });
    await ctl('/zustand_extra', {});
    await until(async () => (await page.evaluate(() => document.documentElement.dataset.theme || '')) === '');
    // --- 3064: ohne Zeitzone vom Server folgt die Uhr einem spaeteren Wechsel der Systemzone ---
    {
      const hhmm = (tz) => new Intl.DateTimeFormat('de-DE', { hour: '2-digit', minute: '2-digit', timeZone: tz }).format(new Date());
      const zeigt = async (p, tz) => until(async () => (await p.textContent('#v-ruhe .js-uhr')).trim() === hhmm(tz), 20000);
      await ctl('/zustand_extra', { zeitzone: 'Asia/Kolkata' });
      ok('3064: Uhr folgt der Zeitzone vom Server (Asia/Kolkata)', await zeigt(page, 'Asia/Kolkata'), await page.textContent('#v-ruhe .js-uhr'));
      await ctl('/zustand_extra', { zeitzone: null });
      ok('3064: ohne Zeitzone vom Server gilt die Systemzone (Europe/Berlin)', await zeigt(page, 'Europe/Berlin'), await page.textContent('#v-ruhe .js-uhr'));
      // eigener Kontext ohne feste Zeitzone, damit die Systemzone per CDP zur Laufzeit wechseln kann
      const zctx = await browser.newContext({ viewport: { width: 1280, height: 800 }, colorScheme: 'dark', locale: 'de-DE' });
      const zp = await zctx.newPage();
      const cdp = await zctx.newCDPSession(zp);
      await cdp.send('Emulation.setTimezoneOverride', { timezoneId: 'Asia/Tokyo' });
      await zp.goto(UI + '/');
      await zp.waitForSelector('#v-ruhe:not([hidden])');
      ok('3064: Systemzone beim Start (Asia/Tokyo)', await zeigt(zp, 'Asia/Tokyo'), await zp.textContent('#v-ruhe .js-uhr'));
      await cdp.send('Emulation.setTimezoneOverride', { timezoneId: 'America/New_York' });
      ok('3064: Wechsel der Systemzone zur Laufzeit (America/New_York) ohne Neuladen', await zeigt(zp, 'America/New_York'), await zp.textContent('#v-ruhe .js-uhr'));
      await zctx.close();
      await ctl('/zustand_extra', {});
      ok('3064: Zeitzone vom Server wieder da (Europe/Berlin)', await zeigt(page, 'Europe/Berlin'));
    }
    await erl.filter({ hasText: 'Mehl' }).locator('.haken').click();
    ok('Tipp auf erledigten Punkt: wieder offen (nicht mehr erledigt)', await until(async () => (await page.locator('#listen .eintrag:not(.erledigt)', { hasText: 'Mehl' }).count()) === 1
      && (await erl.filter({ hasText: 'Mehl' }).count()) === 0));
    ok('... der Dienst hat /oeffnen am Server aufgerufen', await until(async () => (await ctl('/status')).oeffnen === 1));
    // Restzeit laeuft lokal weiter: 4 s Rest -> verschwindet ohne neuen /zustand; 20 s Rest -> verblasst (Animation)
    await ctl('/erledigt', { erledigt: [{ id: 301, text: 'Kurz', rubrik: 'Backwaren', rest_s: 3 }, { id: 302, text: 'Lang', rubrik: 'Backwaren', rest_s: 20 }] });
    ok('Rest 3 s und 20 s sichtbar', await until(async () => (await erl.count()) === 2));
    ok('Rest 20 s: verblasst sanft (Klasse, Dauer = Restzeit)', await until(async () => page.evaluate(() => {
      const li = [...document.querySelectorAll('#listen .eintrag.nachlauf')].find((x) => x.textContent.includes('Lang'));
      return !!li && li.classList.contains('verblasst') && parseFloat(li.style.transitionDuration) > 15 && parseFloat(li.style.transitionDuration) <= 20;
    })));
    ok('Rest 3 s: ohne neuen Zustand nach Ablauf entfernt', await until(async () => (await erl.filter({ hasText: 'Kurz' }).count()) === 0, 8000) && (await erl.filter({ hasText: 'Lang' }).count()) === 1);
    await page.emulateMedia({ reducedMotion: 'reduce' });
    await ctl('/erledigt', { erledigt: [{ id: 303, text: 'Ruhig', rubrik: 'Backwaren', rest_s: 15 }, { id: 304, text: 'Gleich', rubrik: 'Backwaren', rest_s: 2 }] });
    ok('reduced-motion: keine Animation (Klasse verblasst fehlt), Zeile bleibt bis zum Ablauf',
      await until(async () => (await erl.count()) === 2) && (await page.locator('#listen .eintrag.verblasst').count()) === 0);
    ok('reduced-motion: Ablauf entfernt die Zeile trotzdem', await until(async () => (await erl.filter({ hasText: 'Gleich' }).count()) === 0, 6000));
    await page.emulateMedia({ reducedMotion: 'no-preference' });
    await ctl('/erledigt', { erledigt: [] });
    ok('keine erledigten Punkte mehr: keine Zeilen', await until(async () => (await erl.count()) === 0));
    // 3175: abgehakter Punkt in den letzten 30 s bleibt ueber weitere Zustaende (Abfragen) verblasst: Zeile wird nicht neu gebaut und
    // springt nicht auf volle Deckkraft; auch ein Neuzeichnen durch geaenderte Listen setzt dort an, wo das Verblassen steht
    {
      const t0 = Date.now();
      await ctl('/erledigt', { erledigt: [{ id: 311, text: 'Blitz', rubrik: 'Backwaren', rest_s: 25 }] });
      const blitz = () => page.evaluate(() => { const li = [...document.querySelectorAll('#listen .eintrag.nachlauf')].find((x) => x.textContent.includes('Blitz'));
        return li ? { verblasst: li.classList.contains('verblasst'), o: parseFloat(getComputedStyle(li).opacity), alt: !!li.dataset.alt } : null; });
      ok('3175: Rest 25 s: verblasst', await until(async () => { const b = await blitz(); return b && b.verblasst; }));
      await page.evaluate(() => { for (const li of document.querySelectorAll('#listen .eintrag.nachlauf')) li.dataset.alt = '1';
        window.__blitz = { max: 0, start: null, ohne: 0 };
        const f = () => { const li = [...document.querySelectorAll('#listen .eintrag.nachlauf')].find((x) => x.textContent.includes('Blitz'));
          if (li) { const o = parseFloat(getComputedStyle(li).opacity); if (window.__blitz.start === null) window.__blitz.start = o;
            window.__blitz.max = Math.max(window.__blitz.max, o); if (!li.classList.contains('verblasst')) window.__blitz.ohne++; }
          window.__blitz.lauf = requestAnimationFrame(f); };
        f(); });
      for (let i = 0; i < 4; i++) { await ctl('/zustand_extra', {}); await sleep(400); }
      const b1 = await blitz();
      ok('3175: nach mehreren Zustaenden dieselbe Zeile (nicht neu gebaut) und weiter verblasst', b1 && b1.alt && b1.verblasst, b1);
      // geaenderte Listen (zweiter erledigter Punkt): die Zeile wird neu gebaut, setzt aber bei der Restzeit an
      await ctl('/erledigt', { erledigt: [{ id: 311, text: 'Blitz', rubrik: 'Backwaren', rest_s: 25 - (Date.now() - t0) / 1000 }, { id: 312, text: 'Zweit', rubrik: 'Backwaren', rest_s: 600 }] });
      ok('3175: zweiter Punkt erscheint', await until(async () => (await erl.filter({ hasText: 'Zweit' }).count()) === 1));
      await sleep(1200);
      const r = await page.evaluate(() => { cancelAnimationFrame(window.__blitz.lauf); return window.__blitz; });
      ok('3175: Deckkraft sprang nie nach oben (Start ' + (r.start || 0).toFixed(2) + ', Hoechstwert ' + r.max.toFixed(2) + ')', r.start !== null && r.max <= r.start + 0.03, r);
      // Pruefer: der Start allein erkennt den alten Fehler nicht (alt beginnt jede Zeile bei .92, auch die erste); hoechstens der Stand
      // der Restzeit (.92 * 25/30), sonst ist die Zeile irgendwann auf volle Deckkraft gesprungen
      ok('3175: Deckkraft nie ueber dem Stand der Restzeit (Hoechstwert ' + r.max.toFixed(2) + ')', r.max <= 0.92 * 25 / 30 + 0.03, r);
      ok('3175: auch nach dem Neubau nie ohne Verblassen gezeichnet', r.ohne === 0, r);
      await ctl('/erledigt', { erledigt: [] });
      ok('3175: Aufraeumen', await until(async () => (await erl.count()) === 0));
    }

    ok('Tastatur in jedem Eingabefeld getestet', JSON.stringify([...getestet].sort()) === JSON.stringify(alleFelder), { getestet: [...getestet], alleFelder });

    // Hell: Tastatur
    await page.emulateMedia({ colorScheme: 'light' });
    await page.click('#listen button[data-liste]');
    await until(tastaturOffen);
    await shot('raum-tastatur-hell.png');
    await page.click('#eintrag-abbrechen');
    await page.emulateMedia({ colorScheme: 'dark' });

    // --- Sprache (Ticket 2966): Punkt = Mikrofon, hoert zu, Antwort mit Rueckgaengig-Karte, Timer mit Stopp ---
    ok('Punkt: Mikrofon bereit', await until(async () => (await page.getAttribute('#punkt', 'data-mikro')) === 'bereit'));
    ok('Mikro-Knopf sichtbar', await page.isVisible('#mikro-knopf'));
    await ctl('/rechner_ev', { ev: 'wach', score: 0.9 });
    ok('Overlay: hoert zu', await until(async () => (await page.isVisible('#sprache')) && (await page.textContent('#sprache-titel')).includes('höre zu')));
    ok('Punkt: hoert', (await page.getAttribute('#punkt', 'data-mikro')) === 'hoert');
    await ctl('/rechner_ev', { ev: 'pegel', p: 0.6 });
    await shot('raum-hoert-zu.png');
    await ctl('/sprache_antwort', { sagen: 'Tee steht auf der Liste.', eintrag: true, eintrag_text: 'Tee',
      client_actions: [{ art: 'timer', name: 'Nudeln', sekunden: 300 }], weiter_zuhoeren: false });
    await ctl('/rechner_ev', { ev: 'text', text: 'setz Tee auf die Liste', t_satzende: 0 });
    ok('Antwort sichtbar', await until(async () => (await page.textContent('#sprache-sagen')).includes('Tee steht')));
    ok('Erkannter Text in Anfuehrungszeichen', (await page.textContent('#sprache-erkannt')).includes('„setz Tee auf die Liste“'));
    ok('Karte mit Rueckgaengig', await page.isVisible('#sprache-karten .sprache-karte button'));
    ok('Timer aus client_action', await until(async () => (await page.locator('#v-ruhe .timer').count()) === 1));
    await shot('raum-sprache-antwort.png');
    await page.emulateMedia({ colorScheme: 'light' });
    await shot('raum-sprache-antwort-hell.png');
    await page.emulateMedia({ colorScheme: 'dark' });
    ok('Eintrag in der Liste', await until(async () => (await page.textContent('#listen')).includes('Tee')));
    await page.click('#sprache-karten .sprache-karte button');
    ok('Rueckgaengig gemacht', await until(async () => (await page.textContent('#sprache-karten')).includes('Rückgängig gemacht')));
    ok('Eintrag wieder weg', await until(async () => !(await page.textContent('#listen')).includes('Tee')));
    await page.click('#sprache-zu');
    ok('Overlay geschlossen', await until(() => page.isHidden('#sprache')));
    await page.locator('#v-ruhe .timer .timer-stopp').click();
    ok('Timer gestoppt', await until(async () => (await page.locator('#v-ruhe .timer').count()) === 0));
    // 3018/3022: Sprache Thai aus Saga, keine Thai-Stimme -> deutsche Ansage, Antwort als Text in Thai-Schrift
    await ctl('/zustand_extra', { sprache: 'th', assistent: 'Saga' });
    ok('Rechner bekommt Sprache th', await until(async () => (await ctl('/rechner_cmds')).some((c) => c.cmd === 'einstellen' && c.sprache === 'th')));
    const THAI = 'ตอนนี้เวลาเที่ยงตรง พรุ่งนี้มีนัดหมอฟันตอนสิบโมงเช้าค่ะ';
    await ctl('/sprache_antwort', { sagen: THAI, sprache: 'th', weiter_zuhoeren: false });
    await ctl('/rechner_ev', { ev: 'wach', score: 0.9 });        // wie im echten Ablauf: erst Wake Word, dann Text (11b)
    await ctl('/rechner_ev', { ev: 'text', text: 'กี่โมงแล้ว', t_satzende: 0 });
    ok('Thai-Antwort als Text sichtbar', await until(async () => (await page.textContent('#sprache-sagen')) === THAI));
    ok('Antwort mit lang=th', (await page.getAttribute('#sprache-sagen', 'lang')) === 'th');
    const sagenTh = (await ctl('/rechner_cmds')).filter((c) => c.cmd === 'sagen').pop() || {};
    ok('Rechner spricht nur die deutsche Ansage', sagenTh.sprache === 'de' && sagenTh.text.startsWith('Für Thai habe ich noch keine Stimme'), sagenTh);
    const thaiSchrift = await page.evaluate(() => {
      const el = document.getElementById('sprache-sagen');
      return { breit: el.getBoundingClientRect().width > 100, font: getComputedStyle(el).fontFamily };
    });
    ok('Thai-Schrift zuerst in der Liste', thaiSchrift.breit && thaiSchrift.font.startsWith('"Noto Sans Thai"'), thaiSchrift);
    await shot('raum-sprache-thai-text.png');
    await page.click('#sprache-zu');
    ok('Overlay geschlossen (Thai)', await until(() => page.isHidden('#sprache')));
    await ctl('/zustand_extra', {});
    ok('ohne Sprache von Saga wieder raum.toml (de)', await until(async () => {
      const e = (await ctl('/rechner_cmds')).filter((c) => c.cmd === 'einstellen').pop(); return e && e.sprache === 'de'; }));
    // 3045: Folgemodus - Ring laeuft ab, in allen Themes sichtbar (Kontrast), weg sobald gesprochen wird
    const ringInfo = () => page.evaluate(() => { const l = document.querySelector('.folge-lauf'), b = document.querySelector('.folge-bahn');
      const r = document.querySelector('.folge-ring'); const cs = getComputedStyle(l);
      return { an: getComputedStyle(r).display !== 'none', dauer: cs.animationDuration, lauf: cs.stroke, bahn: getComputedStyle(b).stroke,
        titel: document.getElementById('sprache-titel').textContent, folge: document.getElementById('sprache').dataset.folge }; });
    const nSagen = async () => (await ctl('/rechner_cmds')).filter((c) => c.cmd === 'sagen').length;
    const sagen0 = await nSagen();
    for (const th of ['', 'dunkel', 'saga', 'sayuri', 'pergament']) {
      await ctl('/zustand_extra', th ? { theme: th } : {});
      await until(async () => (await page.evaluate(() => document.documentElement.dataset.theme || '')) === th);
      await ctl('/rechner_ev', { ev: 'zuhoeren', folge: true, frist_s: 5 });
      ok('Folgemodus sichtbar (' + (th || 'hell') + ')', await until(async () => (await ringInfo()).an));
      const ri = await ringInfo();
      ok('Ring: 5 s, Text "weiter zu", Farben gesetzt (' + (th || 'hell') + ')', ri.dauer === '5s' && /weiter zu/.test(ri.titel) && ri.lauf !== ri.bahn && ri.folge === '1', ri);
      if (th === 'saga' || th === '') await shot('raum-folge-' + (th || 'hell') + '.png');
      await ctl('/rechner_ev', { ev: 'pegel', v: 0.7, stimme: true });
      ok('Ring weg sobald gesprochen wird (' + (th || 'hell') + ')', await until(async () => !(await ringInfo()).an));
      await ctl('/rechner_ev', { ev: 'leer' });
      ok('Stille im Folgemodus: zurueck in Ruhe, nichts gesagt (' + (th || 'hell') + ')', await until(() => page.isHidden('#sprache')) &&
        (await nSagen()) === sagen0);
    }
    await ctl('/zustand_extra', {});
    // 3047: nach dem Wake Word nichts erkannt -> "Ich hab dich nicht verstanden" angezeigt und gesagt
    await ctl('/rechner_ev', { ev: 'wach', score: 0.9 });
    await until(async () => (await page.getAttribute('#punkt', 'data-mikro')) === 'hoert');
    await ctl('/rechner_ev', { ev: 'leer' });
    ok('Nicht verstanden angezeigt', await until(async () => (await page.textContent('#sprache-sagen')).includes('Ich hab dich nicht verstanden')));
    ok('... und gesagt', (await ctl('/rechner_cmds')).filter((c) => c.cmd === 'sagen' && c.text === 'Ich hab dich nicht verstanden.').length === 1 && (await nSagen()) === sagen0 + 1);
    await shot('raum-nicht-verstanden.png');
    await page.click('#sprache-zu');
    await until(() => page.isHidden('#sprache'));
    // 3053: Karte zum Nachlesen - kommt mit der Antwort (ohne Schleier), bleibt nach der Antwort und hinter neuen Fragen,
    // gross und per Touch scrollbar, Beschriftungen vom Server, Schliessen; Themes und "Bewegung reduzieren"
    const REZEPT = { art: 'nachlesen', rezept: true, titel: 'Pfannkuchen', hinweis: 'Für 4 Personen, etwa 30 Minuten',
      zutaten: ['250 g Mehl', '3 Eier', '500 ml Milch', '1 Prise Salz', '2 EL Zucker', 'Butter zum Ausbacken'],
      schritte: ['Mehl, Salz und Zucker in einer Schüssel mischen.', 'Eier und die Hälfte der Milch dazugeben und glatt rühren.',
        'Restliche Milch unterrühren, den Teig 20 Minuten ruhen lassen.', 'Etwas Butter in einer Pfanne erhitzen.',
        'Eine kleine Kelle Teig hineingeben und die Pfanne schwenken, bis der Boden bedeckt ist.',
        'Nach etwa 2 Minuten wenden, wenn die Unterseite goldbraun ist.', 'Fertige Pfannkuchen im Ofen bei 80 Grad warm halten.',
        'Mit Apfelmus, Zimt und Zucker oder Marmelade servieren.'],
      texte: { zutaten: 'Zutaten', schritte: 'Zubereitung', schliessen: 'Schließen' } };
    await ctl('/sprache_antwort', { sagen: 'Hier ist das Rezept für Pfannkuchen, ich zeige es dir an.', karten: [REZEPT], ki: false });
    await ctl('/rechner_ev', { ev: 'wach', score: 0.9 });
    await ctl('/rechner_ev', { ev: 'text', text: 'wie mache ich pfannkuchen', t_satzende: 0 });
    ok('Karte zum Nachlesen sichtbar, Ruhezustand verdeckt', await until(async () => (await page.isVisible('#v-nachlesen')) && (await page.isHidden('#v-ruhe'))));
    ok('Antwort mit Karte: kein Schleier darueber', await page.isHidden('#sprache'));
    const nlInfo = () => page.evaluate(() => {
      const $ = (q) => document.querySelector(q);
      const li = $('#nl-schritte li'), z = $('#nl-zutaten li'), b = $('#nl-zu'), t = $('#nl-titel'), inh = $('#nl-inhalt');
      return { titel: t.textContent, hinweis: $('#nl-hinweis').textContent, zutaten: document.querySelectorAll('#nl-zutaten li').length,
        schritte: document.querySelectorAll('#nl-schritte li').length, knopf: b.textContent, knopfH: b.getBoundingClientRect().height,
        knopfB: b.getBoundingClientRect().width, schrift: parseFloat(getComputedStyle(li).fontSize), zSchrift: parseFloat(getComputedStyle(z).fontSize),
        titelSchrift: parseFloat(getComputedStyle(t).fontSize), nummer: getComputedStyle(li, '::before').content,
        ueberlauf: inh.scrollHeight > inh.clientHeight, scroll: inh.scrollTop, touch: getComputedStyle(inh).touchAction,
        knopfOben: b.getBoundingClientRect().top, vh: innerHeight, lang: $('#v-nachlesen').lang,
        anim: document.getAnimations().filter((x) => x.effect && x.effect.getComputedTiming().iterations === Infinity).length };
    });
    let ni = await nlInfo();
    ok('Karte: Titel, Hinweis, 6 Zutaten, 8 nummerierte Schritte, Knopf "Schließen"', ni.titel === 'Pfannkuchen' && ni.hinweis.startsWith('Für 4')
      && ni.zutaten === 6 && ni.schritte === 8 && ni.knopf === 'Schließen' && ni.nummer === 'counter(schritt)' && ni.lang === 'de', ni);
    ok('Karte: aus Abstand lesbar (Schritte/Zutaten >= 3,2 vh, Titel >= 5 vh), Knopf gross', ni.schrift >= 0.032 * ni.vh && ni.zSchrift >= 0.032 * ni.vh
      && ni.titelSchrift >= 0.05 * ni.vh && ni.knopfH >= 72 && ni.knopfB >= 160, ni);
    ok('Karte: keine Endlos-Animation', ni.anim === 0, ni);
    await shot('raum-nachlesen-dunkel.png');
    await page.emulateMedia({ colorScheme: 'light' });
    await shot('raum-nachlesen-hell.png');
    await page.emulateMedia({ colorScheme: 'dark' });
    // Ende der Antwort: Karte bleibt
    await ctl('/rechner_ev', { ev: 'gesprochen' });
    await sleep(1800);
    ok('nach der Antwort bleibt die Karte', (await page.isVisible('#v-nachlesen')) && (await page.isHidden('#sprache')));
    // per Touch scrollen (nur der Inhalt, Kopf mit Schliessen bleibt stehen)
    const nctx = await browser.newContext({ viewport: { width: 1280, height: 800 }, hasTouch: true, colorScheme: 'dark', locale: 'de-DE' });
    const np = await nctx.newPage();
    await np.goto(UI + '/');
    await until(async () => np.isVisible('#v-nachlesen'));
    const kopf0 = await np.evaluate(() => document.getElementById('nl-zu').getBoundingClientRect().top);
    const cdp = await nctx.newCDPSession(np);
    const box = await np.locator('#nl-inhalt').boundingBox();
    // Finger auf die Schritte, langsam nach oben wischen (echte Touch-Ereignisse, wie am Surface)
    const tx = Math.round(box.x + box.width * 0.7), ty0 = Math.round(box.y + box.height * 0.8);
    await cdp.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [{ x: tx, y: ty0 }] });
    for (let i = 1; i <= 12; i++) {
      await cdp.send('Input.dispatchTouchEvent', { type: 'touchMove', touchPoints: [{ x: tx, y: ty0 - i * 25 }] });
      await sleep(16);
    }
    await cdp.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] });
    await sleep(500);
    const nlNach = await np.evaluate(() => ({ scroll: document.getElementById('nl-inhalt').scrollTop, kopf: document.getElementById('nl-zu').getBoundingClientRect().top,
      sichtbar: !document.getElementById('v-nachlesen').hidden }));
    ok('Touch-Wischen scrollt den Inhalt, Kopf und Schliessen bleiben stehen', (ni.ueberlauf ? nlNach.scroll > 0 : true) && nlNach.kopf === kopf0 && nlNach.sichtbar,
      { nlNach, kopf0, ueberlauf: ni.ueberlauf, touch: ni.touch });
    await nctx.close();
    // neue Frage: Schleier darueber, danach ist die Karte wieder da
    await ctl('/rechner_ev', { ev: 'wach', score: 0.9 });
    ok('Aktivierung: Schleier ueber der Karte, Karte dahinter', await until(async () => (await page.isVisible('#sprache'))) && (await page.isVisible('#v-nachlesen')));
    await shot('raum-nachlesen-zuhoeren.png');
    await ctl('/sprache_antwort', { sagen: 'Es ist zwölf Uhr.', weiter_zuhoeren: false });
    await ctl('/rechner_ev', { ev: 'text', text: 'wie spät ist es', t_satzende: 0 });
    ok('kurze Antwort im Schleier ueber der Karte', await until(async () => (await page.textContent('#sprache-sagen')).includes('zwölf')) && (await page.isVisible('#v-nachlesen')));
    await page.click('#sprache-zu');
    ok('Antwort zu, Karte wieder da', await until(() => page.isHidden('#sprache')) && (await page.isVisible('#v-nachlesen')));
    // Themes: lesbar (Kontrast Text/Grund >= 4.5) und ohne Endlos-Animation, auch mit "Bewegung reduzieren"
    for (const th of ['', 'dunkel', 'saga', 'sayuri', 'pergament']) {
      await ctl('/zustand_extra', th ? { theme: th, ruhig: th === 'sayuri' } : {});
      await until(async () => (await page.evaluate(() => document.documentElement.dataset.theme || '')) === th);
      await sleep(300);
      const k = await page.evaluate(() => {
        let e = document.querySelector('#nl-schritte-karte'), bg = 'rgba(0, 0, 0, 0)';
        while (e && /rgba\(.*, 0\)$|transparent/.test(bg = getComputedStyle(e).backgroundColor)) e = e.parentElement;
        if (!e) bg = getComputedStyle(document.documentElement).getPropertyValue('--grund').trim();
        return { text: getComputedStyle(document.querySelector('#nl-schritte li')).color, bg, sichtbar: !document.getElementById('v-nachlesen').hidden,
          knopf: !!document.getElementById('nl-zu').offsetParent };
      });
      let kon = 0;
      try { kon = /^rgb/.test(k.bg) ? kontrast(k.text, k.bg) : 99; } catch (e) { kon = 0; }
      ok('Karte im Theme ' + (th || 'hell') + ': sichtbar, Knopf da, Kontrast ' + kon.toFixed(1), k.sichtbar && k.knopf && kon >= 4.5, k);
      ok('Karte im Theme ' + (th || 'hell') + ': keine Endlos-Animation', (await nlInfo()).anim === 0);
      if (th) await shot('raum-nachlesen-' + th + '.png');
    }
    await ctl('/zustand_extra', {});
    await until(async () => (await page.evaluate(() => document.documentElement.dataset.theme || '')) === '');
    // Inhalt vom Modell (kann fremden Text enthalten) nur als Text: Auszeichnung erscheint woertlich, kein Element, kein Skript
    await ctl('/sprache_antwort', { sagen: 'Bitte.', ki: false, karten: [Object.assign({}, REZEPT, {
      titel: '<img src=x onerror="window.__nlXss=1">Toast', hinweis: '<script>window.__nlXss=2<\/script>',
      zutaten: ['<b>fett</b>'], schritte: ['<a href="http://example.invalid/">Link</a>'] })] });
    await ctl('/rechner_ev', { ev: 'wach', score: 0.9 });
    await ctl('/rechner_ev', { ev: 'text', text: 'toast rezept', t_satzende: 0 });
    await until(async () => (await page.textContent('#nl-titel')).includes('Toast'));
    await sleep(300);
    const xs = await page.evaluate(() => ({ el: document.querySelectorAll('#v-nachlesen img, #v-nachlesen b, #v-nachlesen a, #v-nachlesen script').length,
      xss: window.__nlXss || 0, titel: document.getElementById('nl-titel').textContent, zutat: document.querySelector('#nl-zutaten li').textContent,
      schritt: document.querySelector('#nl-schritte li').textContent, hinweis: document.getElementById('nl-hinweis').textContent }));
    ok('Karte: Modelltext nur als Text (kein Element, kein Skript)', xs.el === 0 && xs.xss === 0 && xs.titel.startsWith('<img')
      && xs.zutat === '<b>fett</b>' && xs.schritt.startsWith('<a href') && xs.hinweis.startsWith('<script>'), xs);
    await ctl('/rechner_ev', { ev: 'gesprochen' });
    // 3207: Karte nur mit Hinweis (aeltere Server): Hinweis gross im Inhalt, kein leeres Feld, nichts leise im Kopf
    await ctl('/sprache_antwort', { sagen: 'Bitte.', ki: false, karten: [{ art: 'nachlesen', rezept: false, titel: 'Waschmaschine entkalken',
      hinweis: 'Dazu habe ich keine Schritte gefunden. Schau in die Anleitung des Herstellers.', zutaten: [], schritte: [] }] });
    await ctl('/rechner_ev', { ev: 'wach', score: 0.9 });
    await ctl('/rechner_ev', { ev: 'text', text: 'waschmaschine entkalken', t_satzende: 0 });
    await until(async () => (await page.textContent('#nl-titel')).includes('Waschmaschine'));
    await sleep(300);
    const nh = await page.evaluate(() => {
      const g = document.getElementById('nl-hinweis-gross'), k = document.getElementById('nl-hinweis-karte'), r = k.getBoundingClientRect();
      const sichtbar = (id) => { const e = document.getElementById(id); return !e.hidden && !e.closest('[hidden]') && e.getBoundingClientRect().height > 0; };
      return { text: g.textContent, karte: sichtbar('nl-hinweis-karte'), kopf: sichtbar('nl-hinweis'), zutaten: sichtbar('nl-zutaten-karte'),
        schritte: sichtbar('nl-schritte-karte'), px: parseFloat(getComputedStyle(g).fontSize), kopfPx: parseFloat(getComputedStyle(document.getElementById('nl-hinweis')).fontSize),
        h: Math.round(r.height), vh: innerHeight };
    });
    ok('Karte nur mit Hinweis: Hinweis gross im Inhalt (nicht im Kopf), keine leeren Spalten', nh.text.startsWith('Dazu habe ich keine Schritte') && nh.karte
      && !nh.kopf && !nh.zutaten && !nh.schritte && nh.px > nh.kopfPx && nh.px >= 0.03 * nh.vh, nh);
    await shot('raum-nachlesen-nur-hinweis.png');
    await ctl('/rechner_ev', { ev: 'gesprochen' });
    await ctl('/sprache_antwort', { sagen: 'Bitte.', ki: false, karten: [REZEPT] });
    await ctl('/rechner_ev', { ev: 'wach', score: 0.9 });
    await ctl('/rechner_ev', { ev: 'text', text: 'wie mache ich pfannkuchen', t_satzende: 0 });
    await until(async () => (await page.textContent('#nl-titel')) === 'Pfannkuchen');
    await sleep(300);
    ok('... mit Zutaten/Schritten wieder wie bisher: Hinweis im Kopf, keine Hinweis-Karte', await page.evaluate(() => !document.getElementById('nl-hinweis').hidden
      && document.getElementById('nl-hinweis-karte').hidden && document.getElementById('nl-hinweis').textContent.startsWith('Für 4 Personen')));
    await ctl('/rechner_ev', { ev: 'gesprochen' });
    // Schliessen
    await page.click('#nl-zu');
    ok('Schliessen: Karte weg, Ruhezustand wieder da', await until(async () => (await page.isHidden('#v-nachlesen')) && (await page.isVisible('#v-ruhe'))));
    // 3027: Theme aus /zustand; ohne Feld oder "hell" kein Attribut und kein Schmuck (Standard unveraendert)
    const thema = () => page.evaluate(() => document.documentElement.dataset.theme || '');
    ok('Ohne theme kein data-theme, Schmuck verborgen', (await thema()) === '' && await page.isHidden('.deko') && await page.isHidden('.uhr-runen'));
    await ctl('/zustand_extra', { theme: 'saga' });
    ok('Theme saga gesetzt', await until(async () => (await thema()) === 'saga'));
    const sagaInfo = await page.evaluate(() => ({ deko: getComputedStyle(document.querySelector('.deko-saga')).display,
      uhr: getComputedStyle(document.querySelector('#v-ruhe .uhr')).fontFamily }));
    ok('Saga: Schmuck eingeblendet, Uhr in Fraunces', sagaInfo.deko === 'block' && /^"?Fraunces"?,/.test(sagaInfo.uhr), sagaInfo);
    // 3039: keine Endlos-Animation im Ruhezustand; Effekte laufen nur als Durchlauf (Klasse "an"); ruhig schaltet sie ab
    const endlos = () => page.evaluate(() => document.getAnimations().filter((x) => x.effect && x.effect.getComputedTiming().iterations === Infinity).length);
    ok('Saga: keine Endlos-Animation im Ruhezustand', (await endlos()) === 0, await endlos());
    await page.evaluate(() => document.querySelector('.deko-saga > span').classList.add('an'));
    ok('Saga: ein Durchlauf laeuft (Klasse an)', await until(() => page.evaluate(() => document.getAnimations().length > 0), 3000));
    ok('Saga: Durchlauf endet von selbst (kein Endlos-Lauf)', await until(() => page.evaluate(() => document.getAnimations().length === 0), 8000));
    await page.evaluate(() => document.querySelectorAll('.an').forEach((e) => e.classList.remove('an')));   // von Hand gesetzt, kein Zuhoerer von impulse()
    await ctl('/zustand_extra', { theme: 'sayuri' });
    ok('Sayuri: keine Endlos-Animation im Ruhezustand', await until(async () => (await thema()) === 'sayuri') && (await endlos()) === 0, await endlos());
    ok('ohne ruhig kein data-ruhig', !(await page.evaluate(() => document.documentElement.hasAttribute('data-ruhig'))));
    await ctl('/zustand_extra', { theme: 'sayuri', ruhig: true });
    ok('ruhig: data-ruhig gesetzt', await until(() => page.evaluate(() => document.documentElement.hasAttribute('data-ruhig'))));
    await page.evaluate(() => document.querySelectorAll('.deko-sayuri > .nebel, .deko-sayuri > .blatt, .uhr-block').forEach((e) => e.classList.add('an')));
    await sleep(300);
    const ruhigInfo = await page.evaluate(() => ({ anim: document.getAnimations().length,
      nebel: getComputedStyle(document.querySelector('.deko-sayuri > .n1')).animationName, blatt: getComputedStyle(document.querySelector('.deko-sayuri > .b1')).display }));
    ok('ruhig: keine Animation trotz Klasse an, Blaetter ausgeblendet', ruhigInfo.anim === 0 && ruhigInfo.nebel === 'none' && ruhigInfo.blatt === 'none', ruhigInfo);
    await page.evaluate(() => document.querySelectorAll('.an').forEach((e) => e.classList.remove('an')));
    await ctl('/zustand_extra', { theme: 'sayuri', ruhig: false });
    ok('ruhig false: data-ruhig weg', await until(() => page.evaluate(() => !document.documentElement.hasAttribute('data-ruhig'))));
    // 3054: Beruehrung meldet die Oberflaeche dem Dienst (kurz heller), gedrosselt auf einmal je 5 s
    const beruehrt = [];
    const merk = (rq) => { if (rq.url().endsWith('/api/beruehrt') && rq.method() === 'POST') beruehrt.push(Date.now()); };
    page.on('request', merk);
    await sleep(5100);
    await page.mouse.click(5, 5);
    await page.mouse.click(6, 6);
    await page.mouse.click(7, 7);
    ok('Beruehrung: POST /api/beruehrt, gedrosselt', await until(async () => beruehrt.length === 1, 3000) && (await sleep(500), beruehrt.length === 1), beruehrt.length);
    page.off('request', merk);
    await ctl('/zustand_extra', { theme: 'saga' });
    await until(async () => (await thema()) === 'saga');
    await ctl('/zustand_extra', { theme: 'pergament' });
    ok('Pergament baut sich einmal auf (pg-bau)', await until(async () => (await thema()) === 'pergament' &&
      await page.evaluate(() => document.documentElement.classList.contains('pg-bau'))));
    ok('pg-bau danach wieder weg', await until(() => page.evaluate(() => !document.documentElement.classList.contains('pg-bau')), 8000));
    await ctl('/zustand_extra', { theme: 'hell' });
    ok('Theme hell: kein data-theme, Schmuck verborgen', await until(async () => (await thema()) === '') && await page.isHidden('.deko'));
    await ctl('/zustand_extra', {});
    await ctl('/rechner_weg', {});
    ok('Punkt: Mikrofon aus ohne Rechner', await until(async () => (await page.getAttribute('#punkt', 'data-mikro')) === 'aus', 8000));
    ok('Mikro-Knopf weg', await page.isHidden('#mikro-knopf'));
    ok('Punkt beschriftet', ((await page.getAttribute('#punkt', 'aria-label')) || '').startsWith('Mikrofon aus'));

    // --- 3082/3086: Home Assistant als Kachel-Leiste unter beiden Spalten: Aktionen als Knopf, Anzeigen als Wert ---
    {
      const AKT = [{ id: 'a1b2c3d4', name: 'Küchenlicht', wirkung: 'umschalten', art: 'light', zustand: 'on', erreichbar: true },
        { id: 'e5f60718', name: 'Stehlampe im Wohnzimmer neben dem großen Sofa am Fenster zum Garten hin', wirkung: 'ausschalten', art: 'switch', zustand: 'off', erreichbar: true },
        { id: 'c0ffee01', name: 'Gemütlich', wirkung: 'Szene aktivieren', art: 'scene', zustand: '2026-12-03T10:00:00+00:00', erreichbar: true },
        { id: 'c0ffee02', name: 'Radio', wirkung: 'abspielen oder pausieren', art: 'media_player', zustand: 'paused', erreichbar: true }];
      const ANZ = [{ id: '9f8e7d6c', name: 'Temperatur', zustand: '21.5', einheit: '°C', erreichbar: true, art: 'sensor' },
        { id: '11223344', name: 'Musik', zustand: 'idle', einheit: '', erreichbar: true, art: 'media_player' },
        { id: '55667788', name: 'Luftfeuchte im Badezimmer oben unter dem Dach', zustand: '', einheit: '%', erreichbar: false, art: 'sensor' }];
      const mit = (liste, id, f) => liste.map((x) => (x.id === id ? Object.assign({}, x, f) : x));
      const thema = (th) => until(async () => (await page.evaluate(() => document.documentElement.dataset.theme || '')) === th);
      await page.emulateMedia({ colorScheme: 'dark' });
      await ctl('/zustand_extra', {});
      await ctl('/ha', { aktionen: AKT, anzeigen: ANZ, warten: 0, gegen: {}, erwartet: {}, schaltet: {} });
      const aktionen = page.locator('#ha-raster .ha-aktion');
      const kacheln = () => page.evaluate(() => [...document.querySelectorAll('#ha-raster .ha-kachel')].map((k) => {
        const r = k.getBoundingClientRect(), u = k.querySelector('.ha-unter'), w = k.querySelector('.ha-wert'), s = k.querySelector('svg.ha-symbol'), n = k.querySelector('.ha-name');
        return { tag: k.tagName, id: k.dataset.id, name: n.textContent, unter: u && !u.hidden ? u.textContent : null, wert: w ? w.textContent : null,
          wertLabel: w ? w.getAttribute('aria-label') : null, label: k.getAttribute('aria-label'), pressed: k.getAttribute('aria-pressed'), an: k.classList.contains('an'),
          symbol: s && s.getAttribute('data-symbol'), sym: s ? [s.getAttribute('aria-hidden'), s.getAttribute('stroke'), s.getAttribute('fill')].join('|') : '',
          x: Math.round(r.left), y: Math.round(r.top), w: Math.round(r.width), h: r.height, disabled: !!k.disabled, busy: k.getAttribute('aria-busy'),
          ueber: k.scrollWidth > k.clientWidth + 1, zeilen: Math.round(n.clientHeight / parseFloat(getComputedStyle(n).lineHeight)) };
      }));
      const kachel = async (id) => (await kacheln()).find((k) => k.id === id) || {};
      ok('3086: Leiste mit 4 Knoepfen und 3 Anzeigen', await until(async () => (await page.isVisible('#ha-leiste')) && (await aktionen.count()) === 4
        && (await page.locator('#ha-raster .ha-anzeige').count()) === 3));
      ok('3086: alte Karte "Zuhause" oben rechts entfaellt', (await page.locator('#ha-karte, #listen .ha-kachel').count()) === 0);
      ok('3086: Leiste ist nav "Zuhause"', await page.evaluate(() => { const n = document.getElementById('ha-leiste'); return n.tagName === 'NAV' && n.getAttribute('aria-label') === 'Zuhause'; }));
      ok('3082: Dienst meldet kann=ha', JSON.stringify((await ctl('/status')).zustand_kann) === '["ha,medien,stimme,bibliothek"]');      // 3172: stimme, 3192: bibliothek
      // Lage (3089, Raster 3027): Kachel "Zuhause" im Standard rechts unten, halbe Breite, buendig mit dem Raster; so viele
      // HA-Kacheln je Reihe wie die Kachel Felder breit ist (2), mind. 72 px; darunter scrollt nur das Kachel-Raster
      const lage = () => page.evaluate(() => {
        const r = document.querySelector('#v-ruhe .raster').getBoundingClientRect(), z = document.querySelector('#v-ruhe .k-zuhause').getBoundingClientRect();
        const g = document.getElementById('ha-raster'), gr = g.getBoundingClientRect(), gap = parseFloat(getComputedStyle(document.querySelector('#v-ruhe .raster')).columnGap);
        const li = document.querySelector('#listen .karte'), uhr = document.querySelector('#v-ruhe .uhr').getBoundingClientRect();
        const ks = [...document.querySelectorAll('#ha-raster .ha-kachel')].map((k) => k.getBoundingClientRect());
        const reihen = {};
        ks.forEach((k) => { const y = Math.round(k.top + g.scrollTop); reihen[y] = (reihen[y] || 0) + 1; });
        return { links: z.left - (r.left + (r.width + gap) / 2), rechts: r.right - z.right, unterRand: r.bottom - z.bottom, breite: z.width - (r.width - gap) / 2,
          rasterH: r.height, unten: Math.max(z.bottom, gr.bottom), zUnten: z.bottom, gUnten: gr.bottom, vh: innerHeight,
          reihen: Object.keys(reihen).sort((a, b) => a - b).map((y) => reihen[y]), minH: Math.min(...ks.map((k) => k.height)),
          breiten: [...new Set(ks.map((k) => Math.round(k.width)))], leisteH: g.clientHeight, leisteScroll: g.scrollHeight > g.clientHeight + 1,
          listeOben: li ? li.getBoundingClientRect().top : 0, listeH: document.querySelector('#v-ruhe .k-liste').getBoundingClientRect().height,
          rasterUnten: r.bottom, uhrUnten: uhr.bottom, docW: document.documentElement.scrollWidth, w: innerWidth };
      });
      const rechtsUnten = (l) => Math.abs(l.links) < 1.5 && Math.abs(l.rechts) < 1.5 && Math.abs(l.unterRand) < 1.5 && Math.abs(l.breite) < 2 && l.gUnten <= l.zUnten + 1;
      let la = await lage();
      ok('3089: Zuhause rechts unten, halbe Breite, buendig mit dem Raster', rechtsUnten(la) && la.unten <= la.vh, la);
      ok('3089: Ueberschrift "Zuhause" sichtbar', await page.isVisible('#ha-titel') && (await page.textContent('#ha-titel')).trim() === 'Zuhause');
      ok('3089: 2 je Reihe (2 + 2 + 2 + 1), gleich breit, mind. 72 px hoch', JSON.stringify(la.reihen) === '[2,2,2,1]' && la.breiten.length === 1 && la.minH >= 72, la);
      let k = await kacheln();
      ok('3086: Symbol je Domain (Licht, Schalter, Szene, Musik; Thermometer, Musik, neutral)',
        JSON.stringify(k.map((x) => x.symbol)) === JSON.stringify(['light', 'switch', 'scene', 'media_player', 'thermometer', 'media_player', 'haus'])
        && k.every((x) => x.sym === 'true|currentColor|none'), k.map((x) => [x.symbol, x.sym]));
      ok('3086: Aktionen sind Knoepfe, Anzeigen nicht', k.slice(0, 4).every((x) => x.tag === 'BUTTON') && k.slice(4).every((x) => x.tag === 'DIV'), k.map((x) => x.tag));
      const [licht, lampe, szene, radio] = k;
      ok('3086: Licht an: "An" mit Akzent, aria-label mit Zustand, aria-pressed beim Umschalten',
        licht.unter === 'An' && licht.an && licht.label === 'Küchenlicht, an' && licht.pressed === 'true', licht);
      ok('3086: Schalter aus: "Aus" neutral, kein aria-pressed (schaltet nur aus)', lampe.unter === 'Aus' && !lampe.an && lampe.pressed === null
        && lampe.label === lampe.name + ', aus' && AKT[1].name.startsWith(lampe.name), lampe);
      ok('3086: Szene ohne Zustand (Zeitstempel aus HA nicht gezeigt): nur Symbol und Name', szene.unter === null && szene.label === 'Gemütlich' && !szene.an, szene);
      ok('3086: media_player pausiert: "Pausiert", nicht an', radio.unter === 'Pausiert' && !radio.an && radio.label === 'Radio, pausiert', radio);
      ok('3086: langer Name gekuerzt, nichts laeuft ueber', lampe.zeilen <= 1 && !k.some((x) => x.ueber), k.map((x) => [x.zeilen, x.ueber]));
      ok('3086: Anzeigen: Wert deutsch mit Einheit, idle = "Nichts läuft", nicht erreichbar als Strich mit Label',
        JSON.stringify(k.slice(4).map((x) => [x.name, x.wert, x.wertLabel, x.label])) === JSON.stringify([['Temperatur', '21,5 °C', null, 'Temperatur, 21,5 °C'],
          ['Musik', 'Nichts läuft', null, 'Musik, Nichts läuft'], [ANZ[2].name, '–', 'nicht erreichbar', ANZ[2].name + ', nicht erreichbar']]), k.slice(4));
      const farben = (id) => page.evaluate((i) => {
        const e = document.querySelector('#ha-raster [data-id="' + i + '"]'), p = document.createElement('span');
        p.style.color = 'var(--akzent)';
        document.body.appendChild(p);
        const akzent = getComputedStyle(p).color;
        p.remove();
        return { akzent, symbol: getComputedStyle(e.querySelector('svg')).color, rand: getComputedStyle(e).borderTopColor, text: getComputedStyle(e).color,
          toenung: getComputedStyle(e, '::before').backgroundColor };
      }, id);
      let f1 = await farben('a1b2c3d4'), f2 = await farben('e5f60718');
      ok('3086: "an" leuchtet im Akzent (Symbol, Rand, Toenung), "aus" neutral', f1.symbol === f1.akzent && f1.rand === f1.akzent && f1.toenung === f1.akzent
        && f2.symbol === f2.text && f2.rand !== f2.akzent, { f1, f2 });
      // media_player ehrlich: aus, nicht verfuegbar, spielt
      for (const [z, soll, an] of [['off', 'Aus', false], ['unavailable', 'Nicht verfügbar', false], ['playing', 'Spielt', true], ['standby', 'Nichts läuft', false],
        ['on', 'Nichts läuft', false], ['paused', 'Pausiert', false]]) {
        await ctl('/ha', { anzeigen: mit(ANZ, '11223344', { zustand: z }) });
        ok('3086: Anzeige media_player ' + z + ' -> ' + soll + (an ? ' (leuchtet)' : ''), await until(async () => { const x = await kachel('11223344'); return x.wert === soll && x.an === an; }, 8000),
          await kachel('11223344'));
      }
      ok('3086: Anzeige "Spielt" nicht als Knopf', (await kachel('11223344')).tag === 'DIV');
      await ctl('/ha', { anzeigen: ANZ });
      const html = await page.evaluate(() => document.getElementById('ha-leiste').outerHTML);
      ok('3082: keine Entitaets-IDs in der Oberflaeche', !/light\.|media_player\.|sensor\.|switch\./.test(html));
      ok('3086: keine Animation in der Leiste', await page.evaluate(() => [...document.querySelectorAll('#ha-leiste, #ha-leiste *')].every((e) => e.getAnimations().length === 0
        && getComputedStyle(e).transitionDuration.split(',').every((d) => parseFloat(d) === 0))));
      // Fokusrahmen sichtbar (Tastatur), nicht abgeschnitten
      await page.keyboard.press('Shift');
      await aktionen.first().focus();
      const fokus = await page.evaluate(() => { const b = document.activeElement, cs = getComputedStyle(b), l = document.getElementById('ha-leiste').getBoundingClientRect(), r = b.getBoundingClientRect();
        const aussen = parseFloat(cs.outlineWidth) + parseFloat(cs.outlineOffset);
        return { fv: b.matches(':focus-visible'), stil: cs.outlineStyle, breite: parseFloat(cs.outlineWidth), drin: r.left - aussen >= l.left - 0.5 && r.top - aussen >= l.top - 0.5 }; });
      ok('3086: Fokusrahmen sichtbar und nicht abgeschnitten', fokus.fv && fokus.stil === 'solid' && fokus.breite >= 2 && fokus.drin, fokus);
      await page.evaluate(() => document.activeElement.blur());

      // Tipp: sofort "schaltet …" (gesperrt), danach der erwartete Zustand, auch wenn HA noch kurz den alten meldet
      // (Attrappe: "HA" meldet den neuen Zustand erst 5 s nach dem Knopf, der Dienst fragt sofort und nach 3 s ab)
      await ctl('/ha', { warten: 1.2, schaltet: { a1b2c3d4: 'off' }, schaltet_s: 5 });
      let vorher = (await ctl('/status')).ha_ausgeloest.length;
      await aktionen.first().click();
      ok('3086: waehrend der Anfrage "schaltet …", gesperrt, aria-busy', await until(async () => { const x = await kachel('a1b2c3d4');
        return x.unter === 'schaltet …' && x.disabled && x.busy === 'true' && x.label === 'Küchenlicht, schaltet' && !x.an; }, 1000), await kachel('a1b2c3d4'));
      await aktionen.first().click({ force: true }).catch(() => null);
      await page.evaluate(() => document.querySelector('#ha-raster .ha-aktion').click());
      ok('3086: nach Erfolg erwarteter Zustand (umschalten: an -> "Aus")', await until(async () => { const x = await kachel('a1b2c3d4'); return x.unter === 'Aus' && !x.an && x.busy !== 'true' && x.pressed === 'false'; }, 5000),
        await kachel('a1b2c3d4'));
      ok('3082: genau einmal ausgeloest', JSON.stringify((await ctl('/status')).ha_ausgeloest.slice(vorher)) === '["a1b2c3d4"]', (await ctl('/status')).ha_ausgeloest);
      ok('3082: Ansage fuer Screenreader', (await page.textContent('#ha-ansage')) === 'Küchenlicht ist erledigt.');
      await sleep(3500);                                    // Dienst fragt sofort und nach 3 s neu; HA meldet hier noch "on"
      ok('3086: alter Zustand vom Server ueberschreibt den erwarteten nicht', (await kachel('a1b2c3d4')).unter === 'Aus', await kachel('a1b2c3d4'));
      await ctl('/ha', { warten: 0 });
      ok('3086: HA zieht nach (Attrappe meldet "off")', await until(async () => (await ctl('/status')).ha_zustaende.a1b2c3d4 === 'off', 8000));
      await sleep(2500);
      ok('3086: HA bestaetigt: bleibt "Aus"', (await kachel('a1b2c3d4')).unter === 'Aus');
      await ctl('/ha', { aktionen: AKT, schaltet: {}, schaltet_s: 0 });   // jemand schaltet wieder ein: nach der Bestaetigung gilt der Server
      ok('3086: nach der Bestaetigung gilt der Server sofort wieder (nicht erst nach 10 s)', await until(async () => { const x = await kachel('a1b2c3d4'); return x.unter === 'An' && x.an; }, 2000), await kachel('a1b2c3d4'));
      // zustand_erwartet der Antwort hat Vorrang vor der Wirkung; ein anderer Wert innerhalb von 10 s ueberschreibt ihn nicht,
      // danach gilt wieder HA. Radio: pausiert, "abspielen oder pausieren" (ergaebe "Spielt"), Saga erwartet "off"
      await ctl('/ha', { erwartet: { c0ffee02: 'off' } });
      await page.locator('#ha-raster .ha-aktion[data-id="c0ffee02"]').click();
      const t0 = Date.now();
      ok('3086: zustand_erwartet der Antwort ("Aus", nicht leuchtend)', await until(async () => { const x = await kachel('c0ffee02'); return x.unter === 'Aus' && !x.an; }, 5000), await kachel('c0ffee02'));
      await ctl('/ha', { aktionen: mit(AKT, 'c0ffee02', { zustand: 'playing' }) });       // anderer Wert, keine Bestaetigung
      await sleep(4000);
      ok('3086: abweichender Wert innerhalb von 10 s ueberschreibt die Erwartung nicht', (await kachel('c0ffee02')).unter === 'Aus' && Date.now() - t0 < 9500, await kachel('c0ffee02'));
      ok('3086: nach ~10 s ohne Bestaetigung wieder der Zustand von HA', await until(async () => { const x = await kachel('c0ffee02'); return x.unter === 'Spielt' && x.an; }, 9000), await kachel('c0ffee02'));
      ok('3086: Frist etwa 10 s', Date.now() - t0 >= 9500, Date.now() - t0);
      // "on" erwartet: bestaetigt durch jeden Zustand ausser aus/nicht verfuegbar (z. B. "playing")
      await ctl('/ha', { erwartet: { c0ffee02: 'on' }, aktionen: mit(AKT, 'c0ffee02', { zustand: 'off' }) });
      await until(async () => (await kachel('c0ffee02')).unter === 'Aus' && !(await kachel('c0ffee02')).disabled, 8000);
      await page.locator('#ha-raster .ha-aktion[data-id="c0ffee02"]').click();
      ok('3086: erwartet "on" -> "An" mit Akzent', await until(async () => { const x = await kachel('c0ffee02'); return x.unter === 'An' && x.an; }, 5000), await kachel('c0ffee02'));
      await ctl('/ha', { aktionen: mit(AKT, 'c0ffee02', { zustand: 'playing' }) });
      ok('3086: HA meldet "playing": bestaetigt, "Spielt"', await until(async () => (await kachel('c0ffee02')).unter === 'Spielt', 5000), await kachel('c0ffee02'));
      await ctl('/ha', { erwartet: {}, aktionen: AKT });
      // Szene: Haken statt Zustand
      await page.locator('#ha-raster .ha-aktion[data-id="c0ffee01"]').click();
      ok('3086: Szene zeigt kurz den Haken', await until(async () => (await kachel('c0ffee01')).unter === '✓', 5000));
      ok('3086: Haken verschwindet wieder, Szene ohne zweite Zeile', await until(async () => { const x = await kachel('c0ffee01'); return x.unter === null && !x.disabled; }, 5000));
      // Fehler von Saga: der ehrliche Satz als Hinweis, alter Zustand, Knopf wieder frei
      await ctl('/erzwingen', { endung: '/ha/aktion', status: 502, body: { error: 'Home Assistant antwortet nicht.', code: 'raum_ha_fehler', sagen: 'Home Assistant antwortet nicht.' } });
      await aktionen.nth(1).click();
      ok('3082: Fehlersatz aus der Server-Antwort', await until(async () => (await page.isVisible('#toast')) && (await page.textContent('#toast-text')) === 'Home Assistant antwortet nicht.'));
      const i502 = fehler.findIndex((f) => /status of 502/.test(f));
      ok('3082: 502 des Dienstes genau einmal in der Konsole', i502 >= 0 && fehler.filter((f) => /status of 502/.test(f)).length === 1, fehler);
      if (i502 >= 0) fehler.splice(i502, 1);
      ok('3086: nach Fehler alter Zustand ("Aus"), Knopf nach kurzer Sperre frei', (await kachel('e5f60718')).unter === 'Aus'
        && await until(async () => !(await kachel('e5f60718')).disabled, 3000), await kachel('e5f60718'));
      // Rueckgaengig wie bei den Listen (Saga liefert ein Token, wenn die Gegen-Aktion freigegeben ist)
      await ctl('/ha', { gegen: { a1b2c3d4: 'e5f60718' } });
      await until(async () => !(await kachel('a1b2c3d4')).disabled, 5000);
      const vorUndo = (await ctl('/status')).ha_ausgeloest.length;
      await aktionen.first().click();
      ok('3082: Toast mit Satz von Saga und Rueckgaengig', await until(async () => (await page.isVisible('#toast-knopf')) && (await page.textContent('#toast-text')) === 'Küchenlicht ist erledigt.'));
      await page.click('#toast-knopf');
      ok('3082: Rueckgaengig loest die Gegen-Aktion aus', await until(async () => JSON.stringify((await ctl('/status')).ha_ausgeloest.slice(vorUndo)) === '["a1b2c3d4","e5f60718"]'),
        (await ctl('/status')).ha_ausgeloest);
      await ctl('/ha', { gegen: {}, aktionen: AKT });
      // Doppeltipp per Touch (250 ms Abstand, schnelle Antwort) und ein zweites Fenster: je genau ein Aufruf
      const tctx = await browser.newContext({ viewport: { width: 1280, height: 800 }, colorScheme: 'dark', locale: 'de-DE', timezoneId: 'Europe/Berlin', hasTouch: true });
      const tp = await tctx.newPage();
      await tp.goto(UI + '/');
      await tp.waitForSelector('#ha-raster .ha-aktion');
      const tk = tp.locator('#ha-raster .ha-aktion').nth(1);
      await until(async () => !(await tk.isDisabled()), 5000);
      let vor2 = (await ctl('/status')).ha_ausgeloest.length;
      await tk.tap();
      await sleep(250);
      await tk.tap({ force: true }).catch(() => null);
      await sleep(1500);
      ok('3082: zwei Touch-Taps im Abstand von 250 ms loesen genau einmal aus', JSON.stringify((await ctl('/status')).ha_ausgeloest.slice(vor2)) === '["e5f60718"]',
        (await ctl('/status')).ha_ausgeloest.slice(vor2));
      await until(async () => !(await tk.isDisabled()) && !(await aktionen.nth(1).isDisabled()), 5000);
      vor2 = (await ctl('/status')).ha_ausgeloest.length;
      await aktionen.nth(1).click();
      await sleep(300);
      await tk.tap();
      await sleep(1500);
      ok('3082: zweites Fenster innerhalb 1 s: genau ein Aufruf (Sperre im Dienst)', JSON.stringify((await ctl('/status')).ha_ausgeloest.slice(vor2)) === '["e5f60718"]',
        (await ctl('/status')).ha_ausgeloest.slice(vor2));
      await tctx.close();
      fehler.splice(0, fehler.length, ...fehler.filter((f) => !/status of 409/.test(f)));
      // Wert folgt dem Zustand-Takt
      await ctl('/ha', { anzeigen: mit(ANZ, '9f8e7d6c', { zustand: '22' }) });
      ok('3082: Wert aktualisiert (22 °C)', await until(async () => (await kachel('9f8e7d6c')).wert === '22 °C', 8000));
      await ctl('/ha', { anzeigen: ANZ });
      await until(async () => (await kachel('9f8e7d6c')).wert === '21,5 °C', 8000);

      // aelterer Server (3082) ohne art/zustand/erreichbar bei Aktionen: neutrales Symbol, Wirkung als zweite Zeile, Haken
      await ctl('/ha', { aktionen: [{ id: 'a1b2c3d4', name: 'Küchenlicht an', wirkung: 'einschalten' }], anzeigen: [{ id: '11223344', name: 'Musik', zustand: 'playing', einheit: '', erreichbar: true }] });
      ok('3086: alter Server: Kacheln wie bisher', await until(async () => { const x = await kachel('a1b2c3d4'); return x.symbol === 'power' && x.unter === 'einschalten'; }, 8000), await kachel('a1b2c3d4'));
      k = await kacheln();
      ok('3086: alter Server: Label mit Wirkung, Anzeige neutral mit Wert', k[0].label === 'Küchenlicht an: einschalten' && !k[0].an && k[0].pressed === null
        && k[1].symbol === 'haus' && k[1].wert === 'Spielt', k);
      await until(async () => !(await kachel('a1b2c3d4')).disabled, 5000);
      await aktionen.first().click();
      ok('3086: alter Server: Haken nach dem Tipp', await until(async () => (await kachel('a1b2c3d4')).unter === '✓', 5000), await kachel('a1b2c3d4'));
      ok('3086: alter Server: danach wieder die Wirkung', await until(async () => (await kachel('a1b2c3d4')).unter === 'einschalten', 5000));

      // Themes: lesbar (Kontrast gegen die Kachel), "an" im Akzent; Bilder 1920x1280 mit Licht an, Schalter aus, Szene,
      // Musik "Nichts läuft" und Temperatur
      const BILD_AKT = [AKT[0], Object.assign({}, AKT[1], { name: 'Stehlampe' }), AKT[2]];
      const BILD_ANZ = [ANZ[1], ANZ[0]];
      await ctl('/ha', { aktionen: BILD_AKT, anzeigen: BILD_ANZ });
      await until(async () => (await kacheln()).length === 5 && (await kachel('a1b2c3d4')).unter === 'An', 8000);
      const kontrastHa = () => page.evaluate(() => {
        const rgb = (c) => { const m = c.match(/[\d.]+/g).map(Number); return { r: m[0], g: m[1], b: m[2], a: m.length > 3 ? m[3] : 1 }; };
        const lum = (c) => { const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); }; return 0.2126 * f(c.r) + 0.7152 * f(c.g) + 0.0722 * f(c.b); };
        const k = (e) => { let g = null;
          for (let p = e; p && !g; p = p.parentElement) { const c = rgb(getComputedStyle(p).backgroundColor); if (c.a > 0.5) g = c; }
          if (!g) g = rgb(getComputedStyle(document.body).backgroundColor);
          const a = lum(rgb(getComputedStyle(e).color)), b = lum(g); return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05); };
        const sel = [...document.querySelectorAll('#ha-raster .ha-name, #ha-raster .ha-unter:not([hidden]), #ha-raster .ha-wert')];
        return Math.min(...sel.map(k));
      });
      await page.evaluate(() => { document.getElementById('toast').hidden = true; });
      for (const [name, schema, th] of [['hell', 'light', ''], ['dunkel', 'dark', 'dunkel'], ['saga', 'dark', 'saga'], ['sayuri', 'dark', 'sayuri'], ['pergament', 'dark', 'pergament']]) {
        await page.emulateMedia({ colorScheme: schema });
        await ctl('/zustand_extra', th ? { theme: th } : {});
        await thema(th);
        await until(() => page.evaluate(() => !document.documentElement.classList.contains('pg-bau')), 8000);
        await sleep(400);
        const kt = await kontrastHa();
        ok('3086: Kacheln lesbar im Theme ' + name + ' (Kontrast ' + kt.toFixed(1) + ')', kt >= 4.5, kt);
        f1 = await farben('a1b2c3d4');
        f2 = await farben('e5f60718');
        ok('3086: Theme ' + name + ': "an" im Akzent des Themes, "aus" neutral', f1.symbol === f1.akzent && f1.rand === f1.akzent && f2.symbol !== f2.akzent, { f1, f2 });
        if (['saga', 'sayuri', 'pergament'].includes(name)) {
          await page.setViewportSize({ width: 1920, height: 1280 });
          await sleep(300);
          la = await lage();
          ok('3089: 1920x1280 ' + name + ': Zuhause rechts unten, 2 + 2 + 1, nichts quer gescrollt', rechtsUnten(la)
            && JSON.stringify(la.reihen) === '[2,2,1]' && la.minH >= 72 && la.docW <= la.w && la.unten <= la.vh, la);
          const sf = await page.evaluate(() => [...document.querySelectorAll('#ha-raster .ha-name, #ha-raster .ha-unter:not([hidden]), #ha-raster .ha-wert')]
            .map((e) => getComputedStyle(e).fontFamily));
          ok('3089: ' + name + ': Name, Zustand und Wert in einer Schrift', sf.length >= 5 && new Set(sf).size === 1, sf);
          await shot('raum-3086-' + name + '-1920.png');
          await page.setViewportSize({ width: 1280, height: 800 });
          await sleep(300);
          await shot('raum-3086-' + name + '-1280.png');
        }
      }
      await page.emulateMedia({ colorScheme: 'dark' });
      await ctl('/zustand_extra', {});
      await thema('');
      // viele Eintraege: darunter scrollt nur das Kachel-Raster in der Kachel; Listen und Uhr bleiben sichtbar
      const viele = (n, p, f) => Array.from({ length: n }, (_, i) => f(p + i, i));
      const anz = (n) => viele(n, 'w', (id, i) => ({ id, name: ['Temperatur', 'Luftfeuchte', 'Musik', 'Strom'][i % 4] + (i > 3 ? ' ' + i : ''), zustand: String(20 + i / 2), einheit: '°C', erreichbar: true, art: 'sensor' }));
      const akt = (n) => viele(n, 'k', (id, i) => ({ id, name: ['Küchenlicht', 'Flurlicht', 'Stehlampe', 'Fernseher'][i % 4] + (i > 3 ? ' ' + i : ''), wirkung: 'umschalten',
        art: ['light', 'light', 'switch', 'media_player'][i % 4], zustand: i % 3 ? 'off' : 'on', erreichbar: true }));
      for (const [bw, bh] of [[1280, 800], [1920, 1280]]) {
        await page.setViewportSize({ width: bw, height: bh });
        for (const [na, nk] of [[0, 4], [3, 2], [12, 12]]) {
          await ctl('/ha', { anzeigen: anz(na), aktionen: akt(nk) });
          await until(async () => (await page.locator('#ha-raster .ha-anzeige').count()) === na && (await aktionen.count()) === nk);
          await sleep(300);
          la = await lage();
          if (nk === 4) ok('3089: ' + bw + 'x' + bh + ' 4 Knoepfe: zwei Reihen, kein Scrollen', JSON.stringify(la.reihen) === '[2,2]' && !la.leisteScroll, la);
          if (na === 12) ok('3089: ' + bw + 'x' + bh + ' 12+12: Kachel-Raster scrollt in sich, bleibt in der Kachel',
            la.gUnten <= la.zUnten + 1 && la.leisteScroll && la.reihen.every((n) => n <= 2) && la.reihen.length === 12 && rechtsUnten(la), la);
          ok('3086: ' + bw + 'x' + bh + ' ' + na + '+' + nk + ': Liste und Uhr bleiben sichtbar, nichts quer gescrollt',
            la.listeOben < la.rasterUnten - 60 && la.uhrUnten <= la.rasterUnten && la.docW <= la.w && la.minH >= 72 && la.unten <= la.vh, la);
          if (na === 12 || (na === 3 && bw === 1920)) await shot('raum-3086-' + na + '-' + nk + '-' + bw + '.png');
        }
      }
      await page.setViewportSize({ width: 1280, height: 800 });
      // wie Saga: hoechstens 20 Aktionen und 12 Anzeigen
      await ctl('/ha', { aktionen: akt(25), anzeigen: anz(15) });
      ok('3082: hoechstens 20 Knoepfe und 12 Werte (Grenzen von Saga)', await until(async () => (await aktionen.count()) === 20 && (await page.locator('#ha-raster .ha-anzeige').count()) === 12));
      await ctl('/ha', { aktionen: [] });
      ok('3086: nur Anzeigen: Leiste nur mit Anzeigen', await until(async () => (await aktionen.count()) === 0 && (await page.isVisible('#ha-leiste'))));
      const mitLeiste = (await lage()).listeH;
      await ctl('/ha', { aktionen: [], anzeigen: [] });
      ok('3089: ohne Aktionen und Anzeigen: keine Zuhause-Kachel, die Liste waechst hinein', await until(() => page.isHidden('#ha-leiste'))
        && await until(async () => (await page.evaluate(() => document.querySelector('#v-ruhe .k-liste').getBoundingClientRect().height)) > mitLeiste + 50));
    }

    // --- Gesperrt / Offline ---
    await ctl('/erzwingen', { endung: '/zustand', status: 403, body: { code: 'raum_gesperrt' }, dauer: true });
    await warteAnsicht('gesperrt', 15000);
    ok('Text gesperrt', (await page.textContent('#v-gesperrt')).includes('Verbindungen › Raumdisplays'));
    await shot('raum-gesperrt.png');
    await ctl('/aufheben', {});
    await warteAnsicht('ruhe', 15000);
    await ctl('/erzwingen', { endung: '/zustand', status: 503, body: {}, dauer: true });
    await warteAnsicht('offline', 15000);
    ok('Offline: Uhr laeuft', /^\d\d:\d\d$/.test((await page.textContent('#v-offline .js-uhr')).trim()));
    ok('Offline-Text', (await page.textContent('#v-offline')).includes('Saga nicht erreichbar'));
    await shot('raum-offline.png');
    await ctl('/aufheben', {});
    await warteAnsicht('ruhe', 15000);

    // --- 3086: nach einem Update des Dienstes laedt sich die Seite selbst neu, aber nur im Ruhezustand und einmal ---
    {
      const meta = () => page.evaluate(() => document.querySelector('meta[name="saga-raum-version"]').getAttribute('content'));
      const alt = () => page.evaluate(() => window.__alteSeite === 1);
      await warteAnsicht('ruhe', 15000);
      ok('3086: Seite traegt die Version des Dienstes', (await meta()) === 'raum/9.9.9-test', await meta());
      await page.evaluate(() => { window.__alteSeite = 1; document.getElementById('toast').hidden = true; });
      let ladungen = 0;
      page.on('load', () => { ladungen++; });
      await page.mouse.click(5, 300);                         // gerade beruehrt: erst nach 15 s Ruhe neu laden
      await ctl('/version', { version: 'raum/9.9.10-test' });
      await sleep(5000);
      ok('3086: kurz nach einer Beruehrung kein Neuladen', (await alt()) && ladungen === 0);
      await page.evaluate(() => document.getElementById('menue-knopf').click());   // Dialog offen (ohne neue Beruehrung)
      await sleep(12000);
      ok('3086: offenes Menue: kein Neuladen', (await alt()) && ladungen === 0);
      await page.evaluate(() => document.getElementById('m-schliessen').click());
      ok('3086: im Ruhezustand neu geladen', await until(async () => !(await alt()) && ladungen === 1, 8000), ladungen);
      ok('3086: neue Seite mit neuer Version', (await meta()) === 'raum/9.9.10-test', await meta());
      await warteAnsicht('ruhe', 15000);
      // keine Schleife: Die Pruefabfrage sieht die neue Seite, beim Neuladen kommt aber (z. B. aus einem Zwischenspeicher)
      // noch die alte -> genau ein Neuladen, danach bleibt die Seite stehen. (Nur die Abfrage wird umgeschrieben: ein per
      // route.fulfill gelieferter Dokument-Aufruf darf in Chromium keinen WebSocket zu 127.0.0.1 oeffnen.)
      await page.route(UI + '/', async (r) => {
        if (r.request().isNavigationRequest()) return r.continue();
        const res = await r.fetch();
        r.fulfill({ response: res, body: (await res.text()).replace('content="raum/9.9.10-test"', 'content="raum/9.9.11-test"') });
      });
      await page.evaluate(() => { window.__alteSeite = 1; });
      await ctl('/version', { version: 'raum/9.9.10-test', ws: 'raum/9.9.11-test' });
      ok('3086: einmal neu geladen', await until(async () => !(await alt()) && ladungen === 2, 8000), ladungen);
      await warteAnsicht('ruhe', 15000);
      await sleep(5000);
      ok('3086: alte Seite trotz neuer Version: kein zweites Neuladen (keine Schleife)', ladungen === 2 && (await meta()) === 'raum/9.9.10-test'
        && (await page.evaluate(() => sessionStorage.getItem('saga-raum-neu-geladen'))) === 'raum/9.9.11-test', ladungen);
      await page.unroute(UI + '/');
      // Dienst meldet eine neue Version, liefert aber noch die alte Seite: nicht neu laden
      await page.evaluate(() => { window.__alteSeite = 1; });
      await ctl('/version', { version: 'raum/9.9.10-test', ws: 'raum/9.9.12-test' });
      await sleep(4000);
      ok('3086: Dienst liefert noch die alte Seite: kein Neuladen', (await alt()) && ladungen === 2, ladungen);
      await ctl('/version', { version: 'raum/9.9.10-test' });   // wie gerade geladen: im weiteren Lauf kein Neuladen mehr
      await warteAnsicht('ruhe', 15000);
    }

    // --- Das bin ich nicht (Menue mit Rueckfrage) ---
    const vor = await ctl('/status');
    await page.click('#menue-knopf');
    ok('Menue zeigt Konto', (await page.textContent('#m-konto')).includes('Beispiel Person'));
    ok('3077 Menue: ohne Namen Person · Raum', (await page.textContent('#m-konto')).trim() === 'Beispiel Person · Küche', await page.textContent('#m-konto'));
    ok('3077 Kopf: ohne Namen nur der Raum', (await page.textContent('#ort')).trim() === 'Küche', await page.textContent('#ort'));
    await page.click('#m-trennen');
    await page.click('#m-trennen-ja');
    await warteAnsicht('koppeln', 15000);
    const nach = await ctl('/status');
    ok('entkoppeln am Server und neue Kopplung', nach.entkoppeln === vor.entkoppeln + 1 && nach.geraete === 0 && nach.starts > vor.starts, { vor, nach });
    ok('keine JS-Fehler', fehler.length === 0, { fehler, antwortFehler });
  } catch (e) {
    ok('Ausnahme', false, String(e && e.stack || e));
  } finally {
    await browser.close();
  }
  const f = res.filter((x) => !x).length;
  console.log(`== ${res.length - f} ok, ${f} fail`);
  process.exit(f ? 1 : 0);
})();
