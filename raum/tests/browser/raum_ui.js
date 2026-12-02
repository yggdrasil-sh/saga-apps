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
    const alleFelder = attrs.map((a) => a.id).sort();
    const getestet = new Set();

    // --- Adressfeld: Tastatur erscheint, Feld bleibt sichtbar ---
    await page.click('#feld-adresse');
    ok('Tastatur erscheint im Adressfeld', await until(tastaturOffen));
    const lage = await page.evaluate(() => ({ feld: document.getElementById('feld-adresse').getBoundingClientRect().bottom,
      tastatur: document.getElementById('tastatur').getBoundingClientRect().top,
      tasten: [...document.querySelectorAll('#tastatur .taste')].map((b) => { const r = b.getBoundingClientRect(); return Math.min(r.width, r.height); }) }));
    ok('aktives Feld nicht verdeckt', lage.feld <= lage.tastatur, lage);
    ok('Tasten mindestens 48 px', Math.min(...lage.tasten) >= 48, Math.min(...lage.tasten));
    await tippe('127.0.0.1:9024');
    ok('Adresse per Tastatur', (await feldWert('feld-adresse')) === '127.0.0.1:9024', await feldWert('feld-adresse'));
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

    await ctl('/einloesen', {});
    await warteAnsicht('gekoppelt');
    ok('Gekoppelt mit Name', (await page.textContent('#v-gekoppelt h1')).includes('Beispiel Person'));
    ok('Knopf "Das bin ich nicht"', await page.isVisible('#gekoppelt-trennen'));
    await shot('raum-gekoppelt.png');
    await page.click('#gekoppelt-weiter');
    await warteAnsicht('ruhe');
    ok('Listen und Termine', await until(async () => (await page.locator('#listen .eintrag').count()) === 3 && (await page.locator('#termine .termin').count()) >= 3));
    ok('Szenen ohne HA ausgeblendet', await page.isHidden('#szenen-karte'));
    ok('Uhr in Zeitzone', /^\d\d:\d\d$/.test((await page.textContent('#v-ruhe .js-uhr')).trim()));
    await shot('raum-ruhezustand.png');

    // Eintrag hinzufuegen (Tastatur im Dialog)
    await page.click('#listen button[data-liste]');
    ok('Tastatur erscheint im Eintragsfeld', await until(tastaturOffen));
    const lage2 = await page.evaluate(() => ({ feld: document.getElementById('feld-eintrag').getBoundingClientRect().bottom, tastatur: document.getElementById('tastatur').getBoundingClientRect().top }));
    ok('Eintragsfeld nicht verdeckt', lage2.feld <= lage2.tastatur, lage2);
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
    await ctl('/rechner_weg', {});
    ok('Punkt: Mikrofon aus ohne Rechner', await until(async () => (await page.getAttribute('#punkt', 'data-mikro')) === 'aus', 8000));
    ok('Mikro-Knopf weg', await page.isHidden('#mikro-knopf'));
    ok('Punkt beschriftet', ((await page.getAttribute('#punkt', 'aria-label')) || '').startsWith('Mikrofon aus'));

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

    // --- Das bin ich nicht (Menue mit Rueckfrage) ---
    const vor = await ctl('/status');
    await page.click('#menue-knopf');
    ok('Menue zeigt Konto', (await page.textContent('#m-konto')).includes('Beispiel Person'));
    await page.click('#m-trennen');
    await page.click('#m-trennen-ja');
    await warteAnsicht('koppeln', 15000);
    const nach = await ctl('/status');
    ok('entkoppeln am Server und neue Kopplung', nach.entkoppeln === vor.entkoppeln + 1 && nach.geraete === 0 && nach.starts > vor.starts, { vor, nach });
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
