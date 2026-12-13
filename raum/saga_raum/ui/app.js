/* Oberflaeche des Raumdisplays (Ticket 2965). Haelt keine Tokens: Zustaende kommen ueber den WebSocket des lokalen
 * Dienstes, Aktionen gehen per POST an ihn. Alle Texte aus Saga werden als Text gesetzt (textContent), nie als HTML. */
"use strict";
(function () {
  const $ = (id) => document.getElementById(id);
  const ANSICHTEN = ["start", "einrichten", "koppeln", "gekoppelt", "ruhe", "gesperrt", "offline"];
  let S = null;                 // letzter Zustand vom Dienst
  let versatz = 0;              // Dienst-Uhr minus Browser-Uhr (ms)
  let qrMarke = "";
  let toastTimer = 0;
  let eintragListe = null;
  let einrichtenZurueck = false;

  function zeitzone() {
    const tz = S && S.zustand && S.zustand.zeitzone;
    if (!tz) return undefined;
    try { new Intl.DateTimeFormat("de-DE", { timeZone: tz }); return tz; } catch (e) { return undefined; }
  }

  function jetzt() { return new Date(Date.now() + versatz); }

  // Uhr (3039): angezeigt wird nur hh:mm; Formatierer je Zeitzone einmal bauen und die Elemente nur anfassen, wenn sich
  // die Minute (oder die Zeitzone) aendert. Der Sekundentakt bleibt fuer Timer, Restzeiten und erledigte Punkte.
  // Fehlt die Zeitzone vom Server, gilt die des Systems (3064): deren Namen je Sekunde neu lesen (ca. 30 us), damit ein
  // spaeterer Wechsel der Systemzone den gemerkten Formatierer ersetzt; der Formatierer selbst bleibt einer je Zone.
  function systemzone() {
    try { return Intl.DateTimeFormat().resolvedOptions().timeZone || ""; } catch (e) { return ""; }
  }
  let uhrFormat = null;
  let uhrMinute = "";
  function uhr() {
    nachlaufPruefen();
    zuletztZeichnen();
    const tz = zeitzone() || systemzone() || undefined;
    const d = jetzt();
    if (!uhrFormat || uhrFormat.tz !== tz) {
      let zf = tz;                              // unbrauchbarer Systemname (z. B. "Etc/Unknown"): Standard des Browsers
      try { new Intl.DateTimeFormat("de-DE", { timeZone: zf }); } catch (e) { zf = undefined; }
      uhrFormat = { tz, zeit: new Intl.DateTimeFormat("de-DE", { hour: "2-digit", minute: "2-digit", timeZone: zf }),
        datum: new Intl.DateTimeFormat("de-DE", { weekday: "long", day: "numeric", month: "long", timeZone: zf }) };
      uhrMinute = "";
    }
    const u = uhrFormat.zeit.format(d);
    if (u !== uhrMinute) {
      const dt = uhrFormat.datum.format(d);
      uhrMinute = u;
      document.querySelectorAll(".js-uhr").forEach((e) => { if (e.textContent !== u) e.textContent = u; });
      document.querySelectorAll(".js-datum").forEach((e) => { if (e.textContent !== dt) e.textContent = dt; });
    }
    restzeiten();
  }

  function mmss(s) {
    s = Math.max(0, Math.round(s));
    return Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0");
  }

  function restzeiten() {
    if (!S) return;
    const t = jetzt().getTime() / 1000;
    const k = S.kopplung;
    setText("ablauf", k && k.status === "wartet" && k.ablauf ? "Gültig noch " + mmss(k.ablauf - t) : "");
    if (k && k.naechste && k.status !== "wartet") setText("koppeln-status", koppelnText(k) + " Nächster Versuch in " + mmss(k.naechste - t) + ".");
    if (S.sperre && S.sperre.naechste) setText("sperre-naechste", "Nächste Prüfung in " + mmss(S.sperre.naechste - t) + ".");
    if (S.offline && S.offline.naechste) setText("offline-naechste", "Nächster Versuch in " + mmss(S.offline.naechste - t) + ". Uhr und Timer laufen weiter.");
    timerZeichnen();
  }

  function setText(id, t) { const e = $(id); if (e && e.textContent !== t) e.textContent = t; }
  function zeigen(id, an) { const e = $(id); if (e) e.hidden = !an; }
  function el(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined) e.textContent = text;
    return e;
  }
  function leeren(e) { while (e.firstChild) e.removeChild(e.firstChild); }

  async function post(pfad, body) {
    try {
      const r = await fetch(pfad, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}), cache: "no-store" });
      let d = {};
      try { d = await r.json(); } catch (e) { d = {}; }
      return { ok: r.ok, status: r.status, d };
    } catch (e) {
      return { ok: false, status: 0, d: { fehler: "Dienst nicht erreichbar." } };
    }
  }

  function toast(text, undo) {
    setText("toast-text", text);
    const k = $("toast-knopf");
    k.hidden = !undo;
    k.onclick = undo ? async () => {
      $("toast").hidden = true;
      const r = await post("/api/rueckgaengig", { undo });
      if (!r.ok) toast(r.d.fehler || "Rückgängig nicht möglich.");
    } : null;
    $("toast").hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { $("toast").hidden = true; k.onclick = null; }, undo ? 8000 : 5000);
  }

  // --- Ansichten ---------------------------------------------------------------------------------------------
  function koppelnText(k) {
    switch (k.status) {
      case "starte": return "Kopplung wird vorbereitet …";
      case "wartet": return "Scanne den QR-Code mit deinem Handy (in Saga angemeldet) und vergleiche die Symbole.";
      case "abschluss": return "Gekoppelt – Verbindung wird hergestellt …";
      case "offline": return "Saga ist nicht erreichbar.";
      case "zu_viele": return "Zu viele Versuche – bitte kurz warten.";
      case "nicht_moeglich": return (k.text || "Koppeln ist gerade nicht möglich.");
      case "fehler": return "Unerwartete Antwort von Saga.";
      case "konto_abgelehnt": return "Dieses Konto darf gerade kein Display koppeln.";
      case "pausiert": return "Der Code ist abgelaufen.";
      default: return "";
    }
  }

  function koppelnZeichnen() {
    const k = S.kopplung || { status: "starte" };
    const wartet = k.status === "wartet";
    setText("koppeln-status", koppelnText(k));
    const img = $("qr");
    if (wartet && k.qr !== qrMarke) { qrMarke = k.qr; img.src = "/qr.svg?m=" + encodeURIComponent(k.qr); }
    img.hidden = !wartet;
    setText("code", wartet ? k.code_anzeige : "");
    const sy = $("symbole");
    const marke = wartet ? k.symbole.map((s) => s.id).join(",") : "";
    if (sy.dataset.marke !== marke) {
      sy.dataset.marke = marke;
      leeren(sy);
      if (wartet) {
        for (const s of k.symbole) {
          const f = el("figure", "symbol");
          const i = el("img");
          i.src = "/siegel/" + encodeURIComponent(s.id) + ".svg";
          i.alt = "";
          f.appendChild(i);
          f.appendChild(el("figcaption", "", s.name));
          sy.appendChild(f);
        }
      }
    }
    zeigen("symbole-hinweis", wartet);
    zeigen("koppeln-neu", k.status === "pausiert" || k.status === "konto_abgelehnt");
    zeigen("koppeln-adresse", !S.einrichtung.fest);
  }

  function einrichtenZeichnen() {
    zeigen("einrichten-wlan", !!S.einrichtung.wlan);
    zeigen("einrichten-zurueck", einrichtenZurueck && !!S.einrichtung.adresse);
    const f = Tastatur.registrieren($("feld-adresse"));
    if (!f.aktiv && !f.wert && S.einrichtung.adresse && !f.vorbelegt) {
      f.setzen(S.einrichtung.adresse.replace(/^https:\/\//, ""));
      f.vorbelegt = true;
    }
  }

  function tagText(d, heute) {
    const a = new Date(heute + "T00:00:00Z");
    const b = new Date(d + "T00:00:00Z");
    const diff = Math.round((b - a) / 86400000);
    if (diff === 0) return "Heute";
    if (diff === 1) return "Morgen";
    return new Intl.DateTimeFormat("de-DE", { weekday: "short", day: "numeric", month: "numeric", timeZone: "UTC" }).format(b);
  }

  function termineZeichnen(z, neu) {
    const box = $("termine");
    const tz = zeitzone();
    const heute = z.heute || new Intl.DateTimeFormat("en-CA", { timeZone: tz }).format(jetzt());
    // 3027: nur bei anderen Daten, anderer Lage oder Fenstergroesse neu bauen und kuerzen (der Zustand kommt waehrend
    // eines Gespraechs oft, Messen kostet ein Layout)
    const marke = JSON.stringify([z.termine, z.termine_mehr, heute, tz || "", rasterMarke]);
    if (!neu && box.dataset.marke === marke) return;
    box.dataset.marke = "";
    leeren(box);
    const liste = (z.termine || []).slice(0, 8);
    if (!liste.length) { box.appendChild(el("p", "leer", "Keine Termine in den nächsten Tagen.")); box.dataset.marke = marke; return; }
    const ul = el("ul", "zeilen");
    let tag = "";
    for (const t of liste) {
      let datum = (t.start || "").slice(0, 10);
      let zeit = "ganztägig";
      if (!t.ganztag) {
        const d = new Date(t.start);
        if (!isNaN(d)) {
          datum = new Intl.DateTimeFormat("en-CA", { timeZone: tz }).format(d);
          zeit = new Intl.DateTimeFormat("de-DE", { hour: "2-digit", minute: "2-digit", timeZone: tz }).format(d);
        }
      } else if (datum < heute) {
        datum = heute;
      }
      if (datum !== tag) { tag = datum; ul.appendChild(el("li", "tag", tagText(datum, heute))); }
      const li = el("li", "termin");
      li.appendChild(el("span", "zeit", zeit));
      li.appendChild(el("span", "text", t.titel || "Ohne Titel"));
      ul.appendChild(li);
    }
    box.appendChild(ul);
    if (z.termine_mehr || (z.termine || []).length > liste.length) box.appendChild(el("p", "leise mehr", "… weitere Termine"));
    if (termineKuerzen()) box.dataset.marke = marke;          // verborgen (nicht messbar): beim naechsten Zustand erneut
  }

  // 3027: Termine passen sich der Kachel an - was nicht ganz hineinpasst, faellt hinten weg (ein Tag ohne Termine darunter
  // mit), dafuer steht "… weitere Termine" da. Nur sichtbar messbar (in der Karte zum Nachlesen ist der Ruhezustand verborgen).
  function termineKuerzen() {
    const box = $("termine");
    if (!box || !box.clientHeight) return false;
    const ul = box.querySelector("ul.zeilen");
    let mehr = box.querySelector("p.mehr");
    while (ul && box.scrollHeight > box.clientHeight + 1 && ul.querySelector("li.termin")) {
      const t = ul.querySelectorAll("li.termin");
      t[t.length - 1].remove();
      if (ul.lastElementChild && ul.lastElementChild.classList.contains("tag")) ul.lastElementChild.remove();
      if (!mehr) { mehr = el("p", "leise mehr", "… weitere Termine"); box.appendChild(mehr); }
    }
    return true;
  }

  // 3044 (Nachtrag): abgehakte Punkte (l.erledigt, nie in eintraege/gruppen) in ihre Rubrik einsortieren; Reihenfolge der
  // Rubriken wie auf der Seite (l.rubriken_folge), auch wenn eine Rubrik nur noch erledigte Punkte hat
  function rubrikenMitErledigten(l, gruppen) {
    const reihe = gruppen.map((g) => ({ titel: g.titel, eintraege: g.eintraege, erledigt: [] }));
    for (const e of l.erledigt || []) {
      let g = reihe.find((x) => x.titel === e.rubrik);
      if (!g) { g = { titel: e.rubrik, eintraege: [], erledigt: [] }; reihe.push(g); }
      g.erledigt.push(e);
    }
    const folge = l.rubriken_folge || [];
    if (folge.length) {
      const pos = (t) => { const i = folge.indexOf(t); return i < 0 ? folge.length : i; };
      reihe.sort((a, b) => pos(a.titel) - pos(b.titel));
    }
    return reihe;
  }

  function erledigtZeile(l, e) {
    const li = el("li", "eintrag erledigt nachlauf");
    li.dataset.bis = String(e.bis);
    if (l.bearbeiten) {
      const b = el("button", "haken");
      b.type = "button";
      b.setAttribute("aria-label", "Wieder aufhaken: " + e.text);
      b.addEventListener("click", () => oeffnen(l, e, li));
      li.appendChild(b);
    }
    li.appendChild(el("span", "text", e.text));
    return li;
  }

  const WENIG_BEWEGUNG = window.matchMedia ? window.matchMedia("(prefers-reduced-motion: reduce)") : { matches: false };
  const wenigBewegung = () => WENIG_BEWEGUNG.matches || document.documentElement.hasAttribute("data-ruhig");
  const VERBLASSEN_S = 30;
  // Restzeit läuft lokal weiter: in den letzten VERBLASSEN_S Sekunden sanft ausblenden (ohne Animation bei
  // prefers-reduced-motion: dann nur entfernen), danach Zeile (und leer gewordene Rubrik) entfernen
  function nachlaufPruefen() {
    const jetztS = jetzt().getTime() / 1000;
    document.querySelectorAll("#listen li.nachlauf").forEach((li) => {
      const rest = Number(li.dataset.bis) - jetztS;
      if (!(rest > 0)) {
        const ul = li.parentElement;
        li.remove();
        if (ul && !ul.querySelector("li")) {
          const r = ul.previousElementSibling;
          if (r && r.classList.contains("rubrik")) r.remove();
          ul.remove();
        }
      } else if (rest <= VERBLASSEN_S && !li.classList.contains("verblasst") && !wenigBewegung()) {
        // 3175: eine neu gezeichnete Zeile (Listen aendern sich) setzt dort an, wo das Verblassen jetzt stehen muss (linear
        // von .92 auf 0 ueber VERBLASSEN_S), statt bei voller Deckkraft neu zu beginnen
        li.style.transitionDuration = "0s";
        li.style.opacity = (0.92 * Math.min(1, rest / VERBLASSEN_S)).toFixed(3);
        void li.offsetWidth;
        li.style.opacity = "";
        li.style.transitionDuration = rest.toFixed(1) + "s";
        li.classList.add("verblasst");
      }
    });
  }

  function listenZeichnen(z) {
    const box = $("listen");
    // 3175: nur bei geaenderten Listen neu bauen (der Zustand kommt oft); das zeitabhaengige Verblassen und Entfernen
    // erledigt nachlaufPruefen an den vorhandenen Zeilen, es braucht keinen neuen Zustand
    const marke = JSON.stringify(z.listen || []);
    if (box.dataset.marke === marke) return;
    box.dataset.marke = marke;
    leeren(box);
    const listen = z.listen || [];
    if (!listen.length) {
      const k = el("div", "karte liste");
      k.appendChild(el("div", "titel", "Listen"));
      k.appendChild(el("p", "leer", "Keine Liste freigegeben. Freigeben in Saga unter Einstellungen › Verbindungen › Raumdisplays."));
      box.appendChild(k);
      return;
    }
    for (const l of listen) {
      const k = el("div", "karte liste");
      const kopf = el("div", "kopfzeile");
      kopf.appendChild(el("div", "titel", (l.icon ? l.icon + " " : "") + (l.titel || "Liste")));
      if (l.bearbeiten) {
        const plus = el("button", "knopf klein", "+ Eintrag");
        plus.type = "button";
        plus.dataset.liste = String(l.id);
        plus.addEventListener("click", () => eintragOeffnen(l));
        kopf.appendChild(plus);
      }
      k.appendChild(kopf);
      if (!l.eintraege.length) k.appendChild(el("p", "leer", "Alles erledigt."));
      // 3044: Checklisten-Seite nach Rubriken (Überschriften der Seite); sonst flach wie bisher
      const gruppen = l.gruppen && l.gruppen.length ? l.gruppen : [{ titel: "", eintraege: l.eintraege }];
      for (const g of rubrikenMitErledigten(l, gruppen)) {
        if (g.titel) k.appendChild(el("div", "rubrik", g.titel));
        const ul = el("ul", "zeilen");
        for (const e of g.eintraege) {
          const li = el("li", "eintrag");
          if (l.bearbeiten) {
            const b = el("button", "haken");
            b.type = "button";
            b.setAttribute("aria-label", "Abhaken: " + e.text);
            b.addEventListener("click", () => abhaken(l, e, li));
            li.appendChild(b);
          }
          li.appendChild(el("span", "text", e.text));
          ul.appendChild(li);
        }
        for (const e of g.erledigt) ul.appendChild(erledigtZeile(l, e));
        k.appendChild(ul);
      }
      if (l.mehr) k.appendChild(el("p", "leise", "… weitere Einträge"));
      box.appendChild(k);
    }
    nachlaufPruefen();
  }

  // --- Raster des Ruhezustands (3027) -------------------------------------------------------------------------
  // Saga liefert in /zustand "layout": {version, spalten, zeilen, standard, kacheln: [{typ, x, y, w, h}]} (x/y ab 0 in
  // Feldern). Aeltere Server liefern nichts: dann der Standard. Unbekannte Typen (neuere Server) werden uebersprungen;
  // kaputte Lage (ausserhalb, Ueberlappung, doppelter Typ) -> Standard. Leere Felder bleiben leer.
  const RASTER_TYPEN = ["uhr", "termine", "liste", "zuhause", "timer", "zuletzt"];
  const RASTER_STANDARD = { spalten: 4, zeilen: 3, kacheln: [{ typ: "uhr", x: 0, y: 0, w: 2, h: 1 }, { typ: "termine", x: 0, y: 1, w: 2, h: 2 },
    { typ: "liste", x: 2, y: 0, w: 2, h: 2 }, { typ: "zuhause", x: 2, y: 2, w: 2, h: 1 }] };
  function rasterLayout(l) {
    const ganz = (v, lo, hi) => Number.isInteger(v) && v >= lo && v <= hi;
    if (!l || typeof l !== "object" || !ganz(l.spalten, 1, 8) || !ganz(l.zeilen, 1, 8) || !Array.isArray(l.kacheln)) return RASTER_STANDARD;
    const belegt = new Set(), typen = new Set(), out = [];
    for (const k of l.kacheln) {
      if (!k || typeof k !== "object" || !RASTER_TYPEN.includes(k.typ)) continue;     // unbekannter Typ: ueberspringen
      if (typen.has(k.typ) || !ganz(k.x, 0, l.spalten - 1) || !ganz(k.y, 0, l.zeilen - 1) || !ganz(k.w, 1, l.spalten - k.x)
        || !ganz(k.h, 1, l.zeilen - k.y)) return RASTER_STANDARD;
      for (let x = k.x; x < k.x + k.w; x++) {
        for (let y = k.y; y < k.y + k.h; y++) {
          if (belegt.has(x + "," + y)) return RASTER_STANDARD;
          belegt.add(x + "," + y);
        }
      }
      typen.add(k.typ);
      out.push({ typ: k.typ, x: k.x, y: k.y, w: k.w, h: k.h });
    }
    return out.length ? { spalten: l.spalten, zeilen: l.zeilen, kacheln: out } : RASTER_STANDARD;
  }
  // Leere Zuhause-Kachel (kein HA, nichts freigegeben, aelterer Server): nicht als leere Flaeche stehen lassen - ein Nachbar
  // waechst hinein: zuerst der direkt darueber mit gleicher Spaltenspanne (Listen und Termine profitieren am meisten von
  // Hoehe), sonst der darunter, sonst links/rechts mit gleicher Zeilenspanne. Ohne solchen Nachbarn bleibt sie mit Hinweis.
  // 3193: Gibt es keinen solchen Nachbarn, wachsen mehrere hinein, die buendig an einer Seite liegen und zusammen genau ihre
  // Spanne abdecken (z. B. Zuhause ueber die ganze Breite unten, darueber Termine und Liste) - in derselben Reihenfolge der Seiten.
  function rasterOhneLeeres(kacheln, leer) {
    const z = kacheln.find((k) => k.typ === "zuhause");
    if (!z || !leer) return { kacheln, hinweis: !!z };
    const rest = kacheln.filter((k) => k !== z);
    const n = rest.find((k) => k.x === z.x && k.w === z.w && k.y + k.h === z.y)
      || rest.find((k) => k.x === z.x && k.w === z.w && k.y === z.y + z.h)
      || rest.find((k) => k.y === z.y && k.h === z.h && k.x + k.w === z.x)
      || rest.find((k) => k.y === z.y && k.h === z.h && k.x === z.x + z.w);
    if (n) {
      const g = n.x === z.x ? { y: Math.min(n.y, z.y), h: n.h + z.h } : { x: Math.min(n.x, z.x), w: n.w + z.w };
      return { kacheln: rest.map((k) => (k === n ? Object.assign({}, k, g) : k)), hinweis: false };
    }
    const innenX = (k) => k.x >= z.x && k.x + k.w <= z.x + z.w, innenY = (k) => k.y >= z.y && k.y + k.h <= z.y + z.h;
    const seiten = [
      [rest.filter((k) => innenX(k) && k.y + k.h === z.y), (k) => k.w, z.w, (k) => ({ h: k.h + z.h })],
      [rest.filter((k) => innenX(k) && k.y === z.y + z.h), (k) => k.w, z.w, (k) => ({ y: z.y, h: k.h + z.h })],
      [rest.filter((k) => innenY(k) && k.x + k.w === z.x), (k) => k.h, z.h, (k) => ({ w: k.w + z.w })],
      [rest.filter((k) => innenY(k) && k.x === z.x + z.w), (k) => k.h, z.h, (k) => ({ x: z.x, w: k.w + z.w })],
    ];
    for (const [gruppe, mass, soll, neu] of seiten) {       // Ueberlappung schliesst rasterLayout aus: Summe = Spanne heisst lueckenlos
      if (!gruppe.length || gruppe.reduce((a, k) => a + mass(k), 0) !== soll) continue;
      return { kacheln: rest.map((k) => (gruppe.includes(k) ? Object.assign({}, k, neu(k)) : k)), hinweis: false };
    }
    return { kacheln, hinweis: true };
  }
  // 3051: Spielt oder pausiert ein Player und die Kachel "Zuhause" ist nur ein Feld hoch, nimmt sie dem direkt darueber
  // liegenden Nachbarn mit gleicher Spaltenspanne (Liste, Termine) ein Feld ab - fuer Cover, Fortschritt und Knoepfe. Ohne
  // solchen Nachbarn (eigene Lage) bleibt alles, wie es ist; die Kachel zeigt den Player dann in der kleinen Form.
  function rasterMitMedien(kacheln) {
    const z = kacheln.find((k) => k.typ === "zuhause");
    if (!z || z.h !== 1) return kacheln;
    const n = kacheln.find((k) => k !== z && k.x === z.x && k.w === z.w && k.y + k.h === z.y && k.h >= 2);
    if (!n) return kacheln;
    return kacheln.map((k) => (k === n ? Object.assign({}, k, { h: k.h - 1 }) : k === z ? Object.assign({}, k, { y: k.y - 1, h: 2 }) : k));
  }
  const MEDIEN_HALTEN_MS = 10000;
  let mWachsBis = 0, mWachsTimer = 0;
  let rasterMarke = "";
  // 3193: Noten-Schalter in der Kopfzeile - Player-Karte ausgeblendet (gemerkt im Dienst, einstellungen.json). Ausgeblendet
  // zaehlen die Player fuer das Raster nicht: ohne HA wird Zuhause leer (ein Nachbar waechst hinein, die Liste bekommt den Platz),
  // mit HA bleibt Zuhause ohne Player, und die Kachel waechst nie fuer Musik. Bis der Dienst den neuen Wert meldet, gilt der lokale.
  let playerAusLokal = null;
  function playerAus() {
    if (playerAusLokal !== null) return playerAusLokal;
    return !!(S && S.anzeige && S.anzeige.player_aus === true);
  }
  function rasterAnwenden(z) {
    const l = rasterLayout(z.layout);
    const medien = playerAus() ? [] : (z.medien || []);
    const leer = !(z.aktionen || []).length && !(z.ha_anzeigen || []).length && !medien.length;
    const ohne = rasterOhneLeeres(l.kacheln, leer);
    const hinweis = ohne.hinweis;
    // 3051: die zusaetzliche Zeile gibt es nur, solange wirklich etwas spielt (oder Saga den Player fuers Ducking pausiert hat) - nicht bei
    // pausiert/bereit; Zurueckschrumpfen erst nach MEDIEN_HALTEN_MS ohne Spieler (kein Flattern bei kurzen Pausen)
    const spielt = medien.some((m) => m.zustand === "playing" || m.zustand === "buffering" || m.geduckt === true);
    if (spielt) mWachsBis = Date.now() + MEDIEN_HALTEN_MS;
    const wachsen = spielt || Date.now() < mWachsBis;
    clearTimeout(mWachsTimer);
    if (!spielt && wachsen) mWachsTimer = setTimeout(() => { if (S && S.zustand && S.ansicht === "ruhe") rasterAnwenden(S.zustand); }, mWachsBis - Date.now() + 50);
    const kacheln = wachsen && medien.length ? rasterMitMedien(ohne.kacheln) : ohne.kacheln;
    // 3227 (Nebenpunkt): leer nur, weil der Nutzer die Player ausgeblendet hat - das sagen, nicht "Keine Geraete freigegeben"
    const leerText = playerAus() && (z.medien || []).length ? "Player ausgeblendet" : "Keine Geräte freigegeben";
    const marke = JSON.stringify([l.spalten, l.zeilen, kacheln, hinweis && leer, leerText]);
    if (marke === rasterMarke) return;
    rasterMarke = marke;
    const r = $("raster");
    r.style.setProperty("--spalten", String(l.spalten));
    r.style.setProperty("--zeilen", String(l.zeilen));
    const nach = new Map(kacheln.map((k) => [k.typ, k]));
    r.querySelectorAll(".kachel").forEach((e) => {
      const k = nach.get(e.dataset.typ);
      e.hidden = !k;
      if (!k) return;
      for (const [v, w] of [["--gx", k.x + 1], ["--gy", k.y + 1], ["--gw", k.w], ["--gh", k.h], ["--folge", k.y * l.spalten + k.x]]) e.style.setProperty(v, String(w));
    });
    // HA-Kacheln je Reihe = Breite der Kachel in Feldern (bei 1 Feld 1, bei 2 zwei, bei 4 vier)
    const zh = nach.get("zuhause");
    $("ha-raster").style.setProperty("--ha-spalten", String(zh ? zh.w : 2));
    setText("ha-leer", leerText);
    zeigen("ha-leer", !!zh && leer);
    haReihenMarke = "";
    // Timer: eigene Kachel, sonst oben in der Liste, sonst bei der Uhr (laufende Timer verschwinden nie)
    const tk = $("ruhe-timer");
    const ziel = nach.has("timer") ? "timer" : nach.has("liste") ? "liste" : nach.has("uhr") ? "uhr" : (kacheln[0] || {}).typ;
    const box = r.querySelector('.kachel[data-typ="' + ziel + '"]') || r.querySelector(".k-liste");
    tk.classList.toggle("fest", ziel === "timer");
    if (tk.parentElement !== box || box.firstElementChild !== tk) box.insertBefore(tk, box.firstElementChild);
    timerZeichnen();
  }

  // 3089: In der Kachel "Zuhause" sind nur ganze Reihen sichtbar - kein angeschnittener Streifen der naechsten Reihe.
  // Die Reihenhoehe wird so gesetzt, dass die Reihen, die bei mind. 72 px passen, den Platz genau fuellen (passt alles,
  // bleibt die Hoehe aus style.css). Was darunter liegt, steht als "+N weitere" im Kopf (genaue Zahl, ruhig, und keine
  // halb ausgeblendete Kachel, die wie gesperrt aussieht). Gemessen nur bei anderer Lage, Anzahl, Fenstergroesse oder Hoehe
  // des Rasters (3216: die Player-Karte darueber nimmt ihm Platz, ohne dass sich die Lage aendert). Passt nicht einmal eine
  // Reihe (kleine Kachel mit Player), ist das Raster ganz ausgeblendet (.ha-nichts) und alle Kacheln zaehlen zu "+N weitere" -
  // nie ein angeschnittener Knopf.
  const HA_MIN_PX = 72;
  let haReihenMarke = "";
  function haReihenAnpassen(neu) {
    const g = $("ha-raster");
    const n = g.children.length, cs = getComputedStyle(g);
    const sp = Math.max(1, parseInt(cs.getPropertyValue("--ha-spalten"), 10) || 2);
    const marke = [n, sp, rasterMarke, innerWidth, innerHeight, g.clientHeight].join("|");
    if (!neu && marke === haReihenMarke) return;
    g.style.removeProperty("--kachel-h");
    g.classList.remove("ha-nichts");
    if (!g.clientHeight || !n || cs.overflowY !== "auto") { haReihenMarke = g.clientHeight || !n ? marke : ""; return haMehrZeigen(); }
    const pad = parseFloat(cs.paddingTop) + parseFloat(cs.paddingBottom), gap = parseFloat(cs.rowGap) || 0;
    const platz = g.clientHeight - pad, reihen = Math.ceil(n / sp);
    if (g.scrollHeight - pad > platz + 1) {                          // passt nicht alles: ganze Reihen, Platz genau fuellen
      const ganze = Math.min(reihen, Math.floor((platz + gap) / (HA_MIN_PX + gap)));
      if (ganze < 1) g.classList.add("ha-nichts");
      else g.style.setProperty("--kachel-h", Math.max(HA_MIN_PX, Math.floor((platz - (ganze - 1) * gap) / ganze)) + "px");
    }
    haReihenMarke = marke;
    haMehrZeigen();
  }
  function haMehrZeigen() {
    const g = $("ha-raster"), unten = g.getBoundingClientRect().bottom;
    let weitere = 0;
    if (g.classList.contains("ha-nichts")) weitere = g.children.length;
    else if (g.clientHeight) for (const k of g.children) if (k.getBoundingClientRect().bottom > unten + 1) weitere++;
    const t = weitere ? "+" + weitere + " weitere" : "";
    setText("ha-mehr", t);
    zeigen("ha-mehr", !!t);
  }
  // Liste laeuft unten ueber: Ausblendverlauf (style.css .ueberlauf), am Ende der Liste wieder weg
  function listenUeberlauf() {
    const b = $("listen");
    b.classList.toggle("ueberlauf", !!b.clientHeight && b.scrollTop + b.clientHeight < b.scrollHeight - 2);
  }

  // --- Zuletzt gesagt (3027): letzte erkannte Frage und Antwort, die das Display in der Phase "antwort" gezeigt hat. Nur
  // im Speicher der Seite (kein Speichern, kein neuer Weg zum Server), nach 60 Minuten wieder weg. Texte nur als Text.
  const ZULETZT_MS = 60 * 60 * 1000;
  let zuletzt = null;            // { frage, antwort, zeit }
  let zuletztMarke = null;
  let zuletztPhase = "";
  function zuletztMerken(sp) {
    const phase = (sp && sp.phase) || "";
    const neu = phase === "antwort" && zuletztPhase !== "antwort";      // je Antwort einmal (Zeit = als sie kam)
    zuletztPhase = phase;
    if (phase !== "antwort" || !(sp.erkannt || sp.sagen)) return;
    const frage = String(sp.erkannt || ""), antwort = String(sp.sagen || "");
    if (!neu && zuletzt && zuletzt.frage === frage && zuletzt.antwort === antwort) return;
    zuletzt = { frage, antwort, zeit: Date.now() };
  }
  function zuletztZeichnen() {
    if (zuletzt && Date.now() - zuletzt.zeit > ZULETZT_MS) zuletzt = null;
    const box = $("zuletzt");
    if (!box || zuletztMarke === zuletzt) return;
    zuletztMarke = zuletzt;
    leeren(box);
    if (!zuletzt) { box.appendChild(el("p", "leer", "Noch nichts gesagt")); return; }
    const f = uhrFormat ? uhrFormat.zeit : new Intl.DateTimeFormat("de-DE", { hour: "2-digit", minute: "2-digit" });
    box.appendChild(el("p", "zuletzt-zeit", f.format(new Date(zuletzt.zeit + versatz))));
    if (zuletzt.frage) box.appendChild(el("p", "zuletzt-frage", "„" + zuletzt.frage + "“"));
    if (zuletzt.antwort) box.appendChild(el("p", "zuletzt-antwort", zuletzt.antwort));
  }

  // --- Home Assistant (3082, Leiste 3086): freigegebene Aktionen als Knopf-Kachel, Anzeigen als Wert-Kachel in einem
  // Raster unter beiden Spalten. Ids sind Kennungen der Freigabe in Saga, nie Entitaeten; art ist nur die Domain (fuer das
  // Symbol), zustand der Rohwert aus HA. Aeltere Server liefern art/zustand nicht: dann Symbol neutral und wie bisher die
  // Wirkung als zweite Zeile. Kacheln werden nur neu gebaut, wenn sich die Liste aendert; Zustand, Sperre, Haken und
  // erwarteter Zustand je id ueberleben das.
  const HA_ZUSTAND = { on: "An", off: "Aus", playing: "Spielt", paused: "Pausiert", idle: "Bereit", standby: "Standby",
    buffering: "Lädt", open: "Offen", closed: "Geschlossen", opening: "Öffnet", closing: "Schließt", home: "Zuhause",
    not_home: "Unterwegs", heat: "Heizen", cool: "Kühlen", auto: "Automatisch", cleaning: "Reinigt", docked: "In der Station",
    returning: "Fährt zurück", unavailable: "Nicht verfügbar", unknown: "Unbekannt" };
  // media_player ehrlich: eingeschaltet ohne Wiedergabe ist nicht "Aus"
  const HA_MEDIEN = { off: "Aus", on: "Nichts läuft", idle: "Nichts läuft", standby: "Nichts läuft", playing: "Spielt",
    paused: "Pausiert", buffering: "Lädt" };
  const HA_AN = new Set(["on", "playing", "buffering", "open", "opening", "heat", "cool", "heat_cool", "auto", "dry", "fan_only", "cleaning"]);
  // erwarteter Zustand nach einem Tipp: aus der Wirkung (Saga: raum_ki.WIRKUNG), umschalten aus dem bisherigen Zustand
  const HA_ZIEL = { einschalten: "on", ausschalten: "off", "öffnen": "open", "schließen": "closed", abspielen: "playing",
    pausieren: "paused" };
  const HA_GEGENTEIL = { on: "off", off: "on", playing: "paused", paused: "playing", open: "closed", closed: "open" };
  const HA_OK_MS = 2500;        // so lange steht der Haken; so lange bleibt der Knopf auch gesperrt (Doppeltipp, "toggle")
  const HA_FEHLER_MS = 1000;    // nach einem Fehler kurz gesperrt (der Dienst sperrt dieselbe Aktion ebenfalls 1 s)
  const HA_ERWARTET_MS = 10000; // so lange steht der erwartete Zustand hoechstens, solange HA ihn nicht bestaetigt
  const haLaeuft = new Set();
  const haOk = new Map();       // id -> Zeitpunkt, bis zu dem der Haken steht
  const haSperre = new Map();   // id -> Zeitpunkt, bis zu dem der Knopf gesperrt bleibt
  const haErwartet = new Map(); // id -> { z: erwarteter Rohzustand, bis }
  const haZahl = new Intl.NumberFormat("de-DE", { maximumFractionDigits: 2 });
  // Linien-Symbole (24er-Raster wie im Entwurf), nur Pfade; Farbe ueber currentColor
  const HA_SYMBOLE = {
    light: ["M9 18h6", "M10 22h4", "M12 2a7 7 0 0 0-4 12.7V17h8v-2.3A7 7 0 0 0 12 2z"],
    scene: ["M10 3l1.6 4.4L16 9l-4.4 1.6L10 15l-1.6-4.4L4 9l4.4-1.6z", "M18 14l.9 2.1 2.1.9-2.1.9-.9 2.1-.9-2.1-2.1-.9 2.1-.9z",
      "M18 3v3M16.5 4.5h3"],
    media_player: ["M9 18V5l11-2v13", "M3 18a3 3 0 1 0 6 0a3 3 0 1 0-6 0", "M14 16a3 3 0 1 0 6 0a3 3 0 1 0-6 0"],
    switch: ["M7 7h10a5 5 0 0 1 0 10H7a5 5 0 0 1 0-10z", "M13 12a3 3 0 1 0 6 0a3 3 0 1 0-6 0"],
    power: ["M18.4 6.6a9 9 0 1 1-12.8 0", "M12 2v10"],
    thermometer: ["M14 14.8V4a2 2 0 0 0-4 0v10.8a4 4 0 1 0 4 0z"],
    haus: ["M3 11l9-7 9 7", "M5 10v10h14V10"],
  };
  function haSymbolName(x, anzeige) {
    const a = x.art || "";
    if (a === "light" || a === "scene" || a === "media_player") return a;
    if (a === "switch" || a === "input_boolean") return "switch";
    if (anzeige) return /^°|^K$/.test(x.einheit || "") ? "thermometer" : "haus";
    return "power";
  }
  function haSymbol(name) {
    const NS = "http://www.w3.org/2000/svg", s = document.createElementNS(NS, "svg");
    for (const [k, v] of [["viewBox", "0 0 24 24"], ["aria-hidden", "true"], ["focusable", "false"], ["class", "ha-symbol"],
      ["fill", "none"], ["stroke", "currentColor"], ["stroke-width", "1.8"], ["data-symbol", name]]) s.setAttribute(k, v);
    for (const d of HA_SYMBOLE[name]) { const p = document.createElementNS(NS, "path"); p.setAttribute("d", d); s.appendChild(p); }
    return s;
  }
  function haZustandText(art, z) {
    if (art === "media_player" && HA_MEDIEN[z]) return HA_MEDIEN[z];
    return HA_ZUSTAND[z] || "";
  }
  // leuchtet im Akzent: eingeschaltet bzw. spielt; ein media_player, der an ist, aber nichts abspielt, nicht
  const haLeuchtet = (z, text) => !!text && HA_AN.has(z) && text !== HA_MEDIEN.idle;
  function haWert(x) {
    if (!x.erreichbar) return "";
    const z = x.zustand || "";
    const t = /^-?\d+(\.\d+)?$/.test(z) ? haZahl.format(Number(z)) : (haZustandText(x.art, z) || z);
    return t && x.einheit ? t + " " + x.einheit : t;
  }
  // Erwarteter Zustand nach einem Tipp: steht, bis /zustand ihn bestaetigt oder HA_ERWARTET_MS um sind. Ein anderer Wert
  // in dieser Zeit ueberschreibt ihn nicht (der Dienst fragt sofort nach dem Tipp neu ab, HA meldet dann oft noch den
  // alten Zustand). "on" (Saga: zustand_erwartet) heisst eingeschaltet: bestaetigt durch alles ausser aus/nicht verfuegbar.
  function haBestaetigt(e, z) {
    return e === "on" ? !!z && !["off", "unavailable", "unknown"].includes(z) : z === e;
  }
  function haErwartetAktiv(x) {
    const e = haErwartet.get(x.id);
    if (!e) return null;
    if (e.bis > Date.now() && !haBestaetigt(e.z, x.zustand || "")) return e;
    haErwartet.delete(x.id);
    return null;
  }
  // Zustand einer Aktion: nur bekannte Werte (Szenen melden in HA einen Zeitstempel - nie anzeigen)
  function haAktionZustand(x) {
    if (x.art === "scene") return "";
    const e = haErwartetAktiv(x);
    return e ? e.z : x.zustand || "";
  }
  function haAktionText(x, z) {
    return z === "on" && haErwartet.has(x.id) ? "An" : haZustandText(x.art, z);   // erwartet "on": eingeschaltet
  }
  function haKnopfStand(b) {
    const id = b.dataset.id, x = b._x, jetztMs = Date.now(), laeuft = haLaeuft.has(id);
    const z = haAktionZustand(x), zt = haAktionText(x, z);
    const ok = !zt && (haOk.get(id) || 0) > jetztMs;
    b.disabled = laeuft || (haSperre.get(id) || 0) > jetztMs;
    b.setAttribute("aria-busy", laeuft ? "true" : "false");
    b.classList.toggle("ok", ok && !laeuft);
    b.classList.toggle("an", !laeuft && haLeuchtet(z, zt));
    const unter = laeuft ? "schaltet …" : ok ? "✓" : zt || (x.art === "scene" ? "" : x.wirkung || "");
    const u = b.querySelector(".ha-unter");
    if (u.textContent !== unter) u.textContent = unter;
    u.hidden = !unter;
    b.classList.toggle("mit-unter", !!unter);
    b.setAttribute("aria-label", x.name + (laeuft ? ", schaltet" : zt ? ", " + zt.toLowerCase() : ok ? ", erledigt"
      : x.wirkung && x.art !== "scene" ? ": " + x.wirkung : ""));
    // aria-pressed nur, wo der Knopf wirklich umschaltet und der Zustand an/aus bekannt ist
    if (x.wirkung === "umschalten" && (z === "on" || z === "off") && !laeuft) b.setAttribute("aria-pressed", z === "on" ? "true" : "false");
    else b.removeAttribute("aria-pressed");
  }
  function haAnzeigeStand(k) {
    const x = k._x, t = haWert(x), w = k.querySelector(".ha-wert");
    if (w.textContent !== (t || "–")) w.textContent = t || "–";
    k.classList.toggle("weg", !t);
    k.classList.toggle("textwert", !!t && !/^-?\d+(\.\d+)?$/.test(x.zustand || ""));   // Text statt Zahl: kleiner, darf umbrechen
    k.classList.toggle("an", !!t && haLeuchtet(x.zustand || "", t));
    k.setAttribute("aria-label", x.name + ", " + (t || (x.erreichbar ? "kein Wert" : "nicht erreichbar")));
    if (t) w.removeAttribute("aria-label"); else w.setAttribute("aria-label", x.erreichbar ? "kein Wert" : "nicht erreichbar");
  }
  const HA_KNOEPFE = "#ha-raster .ha-aktion, #ha-alle-raster .ha-aktion";
  function haStaende() {
    document.querySelectorAll(HA_KNOEPFE).forEach(haKnopfStand);
  }
  function leisteZeichnen(z) {
    const a = z.aktionen || [], w = z.ha_anzeigen || [];
    // 3027: leer -> die Kachel verbirgt rasterAnwenden (Nachbar waechst hinein) oder zeigt den Hinweis
    haFuellen($("ha-raster"), a, w);
    if (haAlleOffen) haFuellen($("ha-alle-raster"), a, w);      // dieselben Kacheln, dieselbe Bedienung
  }
  function haFuellen(box, a, w) {
    const marke = JSON.stringify([a.map((x) => [x.id, x.name, x.wirkung, x.art || ""]), w.map((x) => [x.id, x.name, x.art || "", x.einheit || ""])]);
    if (box.dataset.marke !== marke) {
      box.dataset.marke = marke;
      leeren(box);
      for (const x of a) {
        const b = el("button", "karte ha-kachel ha-aktion");
        b.type = "button";
        b.dataset.id = x.id;
        b.appendChild(haSymbol(haSymbolName(x, false)));
        const t = el("span", "ha-text");
        t.appendChild(el("span", "ha-name", x.name));
        t.appendChild(el("span", "ha-unter"));
        b.appendChild(t);
        b.addEventListener("click", () => haAusloesen(b));
        box.appendChild(b);
      }
      for (const x of w) {                       // Anzeige: kein Knopf, nur Symbol, Name (klein) und Wert (deutlich)
        const k = el("div", "karte ha-kachel ha-anzeige");
        k.dataset.id = x.id;
        k.setAttribute("role", "group");
        k.appendChild(haSymbol(haSymbolName(x, true)));
        const t = el("span", "ha-text");
        t.appendChild(el("span", "ha-name", x.name));
        t.appendChild(el("span", "ha-wert"));
        k.appendChild(t);
        box.appendChild(k);
      }
    }
    const ax = new Map(a.map((x) => [x.id, x])), wx = new Map(w.map((x) => [x.id, x]));
    box.querySelectorAll(".ha-aktion").forEach((b) => { b._x = ax.get(b.dataset.id); haKnopfStand(b); });
    box.querySelectorAll(".ha-anzeige").forEach((k) => { k._x = wx.get(k.dataset.id); haAnzeigeStand(k); });
  }
  // Tipp auf "+N weitere": alle Geraete in einer Ansicht ueber dem Ruhezustand (wie die anderen Dialoge). Zu per Schliessen,
  // Tipp daneben oder Escape; ohne Beruehrung nach HA_ALLE_RUHE_MS, bei anderer Ansicht, Karte zum Nachlesen oder Gespraech.
  const HA_ALLE_RUHE_MS = 60000;
  let haAlleOffen = false, haAlleBeruehrt = 0;
  function haAlleAuf() {
    if (!S || !S.zustand || S.ansicht !== "ruhe") return;
    haAlleOffen = true;
    haAlleBeruehrt = Date.now();
    leisteZeichnen(S.zustand);
    $("ha-alle-raster").scrollTop = 0;
    zeigen("ha-alle", true);
  }
  function haAlleZu() {
    if (!haAlleOffen) return;
    haAlleOffen = false;
    zeigen("ha-alle", false);
    leeren($("ha-alle-raster"));
    delete $("ha-alle-raster").dataset.marke;
  }
  function haAlleKontrolle() {
    if (!haAlleOffen) return;
    const sp = S && S.sprache;
    if (!S || S.ansicht !== "ruhe" || !S.zustand || nachlesenSichtbar(S) || (sp && sp.phase && sp.phase !== "ruhe")
      || Date.now() - haAlleBeruehrt > HA_ALLE_RUHE_MS) haAlleZu();
  }
  function haZiel(x, alt, erwartet) {
    if (!x.art || x.art === "scene") return "";              // aeltere Server ohne Zustand: wie bisher nur der Haken
    const z = typeof erwartet === "string" && erwartet ? erwartet
      : x.wirkung === "umschalten" || x.wirkung === "abspielen oder pausieren" ? HA_GEGENTEIL[alt] || "" : HA_ZIEL[x.wirkung] || "";
    return z === "on" || haZustandText(x.art, z) ? z : "";
  }
  async function haAusloesen(b) {
    const id = b.dataset.id;
    if (haLaeuft.has(id) || (haSperre.get(id) || 0) > Date.now()) return;
    const alt = haAktionZustand(b._x);        // angezeigter Zustand (fuer umschalten)
    haErwartet.delete(id);
    haLaeuft.add(id);
    haKnopfStand(b);
    const r = await post("/api/aktion", { id });
    const ms = r.ok ? HA_OK_MS : HA_FEHLER_MS;
    haSperre.set(id, Date.now() + ms);       // erst danach loest der Knopf wieder aus
    haLaeuft.delete(id);
    const x = (document.querySelector(HA_KNOEPFE.replace(/\.ha-aktion/g, '.ha-aktion[data-id="' + CSS.escape(id) + '"]')) || b)._x;
    if (r.ok) {
      // erwarteten Zustand zeigen, bis HA ihn bestaetigt (hoechstens HA_ERWARTET_MS); ohne Zustand der Haken
      const ziel = haZiel(x, alt, r.d.zustand_erwartet);
      if (ziel) {
        haErwartet.set(id, { z: ziel, bis: Date.now() + HA_ERWARTET_MS });
        setTimeout(haStaende, HA_ERWARTET_MS + 50);
      } else {
        haOk.set(id, Date.now() + HA_OK_MS);
      }
      // Rueckgaengig wie bei den Listen, wenn Saga die Gegen-Aktion freigegeben hat (sonst nur die Ansage)
      if (r.d.undo) toast(r.d.sagen || "Erledigt.", r.d.undo); else setText("ha-ansage", r.d.sagen || "Erledigt.");
    } else {
      haOk.delete(id);
      toast(r.d.fehler || "Nicht möglich.");
    }
    setTimeout(haStaende, ms + 50);
    haStaende();                              // b kann inzwischen neu gebaut sein
  }

  // --- Jetzt laeuft (3051) --------------------------------------------------------------------------------------
  // Saga liefert in /zustand "medien": die freigegebenen media_player dieses Displays (id = Kennung der Freigabe, nie die
  // Entitaet) mit Titel, Kuenstler bzw. Serie/Folge, App, Fortschritt, Cover-Kennung und "funktionen" - nur diese Knoepfe gibt
  // es, genau das, was der Player laut Home Assistant kann. 3191: EINE Player-Kachel als Karussell (player.js karussell): je Player
  // eine Karte, man wischt zum naechsten; welcher vorne steht, entscheidet player.js (Vorrang, eigene Wahl, offenes Vollbild).
  // Aktive Player und der eigene Lautsprecher (eigen) zeigen den vollwertigen Player, aus/bereit ruhig (Tipp oeffnet das Vollbild),
  // nicht verfuegbar ausgegraut. Passt die Karte nicht in die Kachel, blendet style.css Cover, Fortschritt und Lautstaerke aus
  // (Container-Abfrage). Das Cover kommt ueber den lokalen Dienst von Saga (nie direkt von Home Assistant).
  const M_AKTIV = ["playing", "paused", "buffering"];
  const M_ZUSTAND = { playing: "Spielt", buffering: "Lädt", paused: "Pausiert", on: "Nichts läuft", idle: "Nichts läuft",
    standby: "Nichts läuft", off: "Aus", unavailable: "Nicht verfügbar", unknown: "Nicht verfügbar" };
  const M_SYMBOLE = {
    note: ["M9 18V5l11-2v13", "M3 18a3 3 0 1 0 6 0a3 3 0 1 0-6 0", "M14 16a3 3 0 1 0 6 0a3 3 0 1 0-6 0"],
    play: ["M7 4.5v15l12-7.5z"], pause: ["M8 5v14", "M16 5v14"],
    vor: ["M6 5v14l9-7z", "M18 5v14"], zurueck: ["M18 5v14l-9-7z", "M6 5v14"],
    lauter: ["M4 9v6h4l5 4V5L8 9z", "M16.5 8.5a5 5 0 0 1 0 7", "M19 6a8.5 8.5 0 0 1 0 12"],
    leiser: ["M4 9v6h4l5 4V5L8 9z", "M16.5 8.5a5 5 0 0 1 0 7"],
    // 3128: vollwertiger Player
    zufall: ["M16 3h5v5", "M4 20L21 3", "M21 16v5h-5", "M15 15l6 6", "M4 4l5 5"],
    wiederholen: ["M17 1l4 4-4 4", "M3 11V9a4 4 0 0 1 4-4h14", "M7 23l-4-4 4-4", "M21 13v2a4 4 0 0 1-4 4H3"],
    zu: ["M6 6l12 12", "M18 6L6 18"],
    // 3191: Karussell
    links: ["M15 5l-7 7 7 7"], rechts: ["M9 5l7 7-7 7"],
    mikro: ["M9 3h6v11H9z", "M6 11a6 6 0 0 0 12 0", "M12 17v4", "M9 21h6"],
    nadel: ["M15 4l5 5-3 1-3 3 .5 4.5-1.5 1.5-4-4-5 5", "M14 4l-3 3-4 1 9 9 1-4 3-3z"],
    // 3192: Bibliothek
    liste: ["M8 6h12", "M8 12h12", "M8 18h12", "M4 6h.01", "M4 12h.01", "M4 18h.01"],
    suche: ["M4 11a7 7 0 1 0 14 0a7 7 0 1 0-14 0", "M16 16l5 5"],
  };
  const M_ERWARTET_MS = 8000;
  const mErwartet = new Map();   // id -> { z, bis }: nach Abspielen/Pause der erwartete Zustand, bis Home Assistant ihn meldet
  const mLaeuft = new Set();     // "id:befehl" waehrend die Anfrage laeuft
  const mStand = new Map();      // id -> { pos, dauer, z, seit }: Fortschritt, am Client weitergezaehlt, solange der Player spielt
  let mMarke = "";
  function mSymbol(name) {
    const NS = "http://www.w3.org/2000/svg", s = document.createElementNS(NS, "svg");
    for (const [k, v] of [["viewBox", "0 0 24 24"], ["aria-hidden", "true"], ["focusable", "false"], ["class", "m-symbol"], ["fill", "none"],
      ["stroke", "currentColor"], ["stroke-width", "1.9"], ["stroke-linecap", "round"], ["stroke-linejoin", "round"]]) s.setAttribute(k, v);
    for (const d of M_SYMBOLE[name]) { const p = document.createElementNS(NS, "path"); p.setAttribute("d", d); s.appendChild(p); }
    return s;
  }
  function mZeit(sek) {
    sek = Math.max(0, Math.floor(sek));
    const h = Math.floor(sek / 3600), m = Math.floor(sek % 3600 / 60), s = sek % 60;
    return (h ? h + ":" + String(m).padStart(2, "0") : String(m)) + ":" + String(s).padStart(2, "0");
  }
  // Zustand mit Erwartung: nach einem Tipp auf Abspielen/Pause gilt der erwartete, bis Home Assistant ihn meldet oder die Zeit um ist
  function mZ(m) {
    const e = mErwartet.get(m.id);
    if (!e) return m.zustand;
    if (e.bis > Date.now() && m.zustand !== e.z) return e.z;
    mErwartet.delete(m.id);
    return m.zustand;
  }
  function mUnter(m) {
    if (m.serie) return m.serie + (m.staffel != null && m.folge != null ? " · Staffel " + m.staffel + ", Folge " + m.folge
      : m.folge != null ? " · Folge " + m.folge : "");
    return m.kuenstler || m.album || "";
  }
  // 3191: Reihenfolge stabil - der eigene Lautsprecher zuerst, dann wie Saga sie liefert (Freigabe-Liste); nie nach Zustand umsortiert
  function mOrdnen(l) { return l.filter((m) => m.eigen === true).concat(l.filter((m) => m.eigen !== true)); }
  function mKarte(m) {
    const z = mZ(m), weg = !m.erreichbar || z === "unavailable" || z === "unknown";
    // vollwertiger Player (player.js): spielt/pausiert, und der eigene Lautsprecher auch im Leerlauf (letzter Stand, Play setzt fort)
    if (window.RaumPlayer && !weg && (M_AKTIV.includes(z) || m.eigen === true)) return window.RaumPlayer.kachel(m, z);
    const k = el(weg ? "section" : "button", "medium " + (weg ? "weg" : "ruhig"));   // aus, bereit, nicht verfuegbar: ruhig, nur der Name
    k.dataset.id = m.id;
    k.setAttribute("aria-label", m.name + ", " + (weg ? "nicht verfügbar" : (M_ZUSTAND[z] || "").toLowerCase()) + (weg ? "" : " – Player öffnen"));
    if (!weg) {                                             // 3191: jeder sichtbare (erreichbare) Player oeffnet per Tipp das Vollbild
      k.type = "button";
      k.classList.add("m-tipp");
      k.addEventListener("click", () => { if (window.RaumPlayer) window.RaumPlayer.oeffnen(m.id); });
    }
    k.appendChild(mSymbol("note"));
    const t = el("span", "m-text");
    t.appendChild(el("span", "m-name", m.name));
    t.appendChild(el("span", "m-unter", weg ? "Nicht verfügbar" : M_ZUSTAND[z] || ""));
    k.appendChild(t);
    return k;
  }
  function medienZeichnen(z) {
    const box = $("medien"), liste = mOrdnen(z.medien || []), aus = playerAus();
    box.hidden = !liste.length || aus;
    const hatHa = !!((z.aktionen || []).length || (z.ha_anzeigen || []).length);
    box.classList.toggle("mit-ha", hatHa);
    setText("ha-titel", !hatHa && liste.length && !aus ? "Jetzt läuft" : "Zuhause");
    // Lautstaerke, Zufall, Wiederholen und "Als Naechstes" stehen nicht in der Marke: player.js setzt sie in place (ein Regler, der gerade
    // gezogen wird, darf nie neu gebaut werden). 3193: ausgeblendet steht keine Karte im DOM (nichts Verborgenes zum Antippen); player.js
    // kennt die Player trotzdem (patch), damit "Zeig den Player" das Vollbild wie bisher oeffnet.
    const marke = aus ? "aus" : JSON.stringify(liste.map((m) => [m.id, m.name, mZ(m), m.erreichbar, m.titel, m.kuenstler, m.album, m.serie, m.staffel, m.folge,
      m.app, m.funktionen, m.cover, m.dauer != null, m.lautstaerke != null, m.kann, m.deckel, m.eigen === true]));
    const jetzt = performance.now();
    for (const m of liste) {                                  // Fortschritt: Wert der Antwort, danach am Client weitergezaehlt
      const alt = mStand.get(m.id);
      if (m.position != null && m.dauer) {
        // nur bei neuen Werten neu ansetzen (jede Neuzeichnung mit demselben /zustand darf den Zaehler nicht zuruecksetzen)
        if (!alt || alt.roh !== m.position + "|" + m.dauer + "|" + m.zustand) mStand.set(m.id, { pos: m.position, dauer: m.dauer, z: m.zustand, seit: jetzt, roh: m.position + "|" + m.dauer + "|" + m.zustand });
      } else if (alt) mStand.delete(m.id);
    }
    for (const id of [...mStand.keys()]) if (!liste.some((m) => m.id === id)) mStand.delete(id);
    if (marke !== mMarke && !(window.RaumPlayer && window.RaumPlayer.haelt())) {
      mMarke = marke;
      const karten = aus ? [] : liste;
      if (window.RaumPlayer) window.RaumPlayer.karussell(box, karten, mKarte);
      else { leeren(box); karten.forEach((m) => box.appendChild(mKarte(m))); }
      for (const [id, e] of [...mErwartet]) if (!liste.some((m) => m.id === id) || e.bis <= Date.now()) mErwartet.delete(id);
    }
    medienTick();
    medienUeberlauf();
    if (window.RaumPlayer) window.RaumPlayer.patch(liste);
  }
  // Liste der Player laeuft unten ueber: sanft ausblenden statt harter Kante (wie die Listen), am Ende wieder weg
  function medienUeberlauf() {
    const b = $("medien");
    b.classList.toggle("ueberlauf", !b.hidden && b.scrollHeight > b.clientHeight + 2 && b.scrollTop + b.clientHeight < b.scrollHeight - 2);
  }
  function medienTick() {
    if (window.RaumPlayer) window.RaumPlayer.tick();       // Fortschritt der Karten (player.js) und Haltezeit des Karussells
  }
  // 3128: aktuelle Position eines Players (am Client weitergezaehlt) -> { pos, dauer, laeuft } oder null
  function mPosition(id) {
    const st = mStand.get(id);
    if (!st) return null;
    const m = ((S && S.zustand && S.zustand.medien) || []).find((x) => x.id === id);
    const laeuft = !!m && mZ(m) === "playing" && st.z === "playing";
    return { pos: Math.min(st.dauer, st.pos + (laeuft ? (performance.now() - st.seit) / 1000 : 0)), dauer: st.dauer, laeuft };
  }
  function mPositionSetzen(id, pos) {      // nach dem Spulen: sofort der neue Wert, bis Saga ihn meldet
    const st = mStand.get(id);
    if (st) mStand.set(id, { pos: Math.max(0, Math.min(st.dauer, pos)), dauer: st.dauer, z: st.z, seit: performance.now(), roh: "spulen" });
  }
  async function medienBefehl(id, befehl, wert) {
    const key = id + ":" + befehl;
    if (mLaeuft.has(key)) return { ok: false, d: {}, laeuft: true };
    mLaeuft.add(key);
    const r = await post("/api/medien_befehl", { id, befehl, wert });
    mLaeuft.delete(key);
    if (r.ok) {
      if (befehl === "abspielen" || befehl === "pausieren") {
        mErwartet.set(id, { z: befehl === "abspielen" ? "playing" : "paused", bis: Date.now() + M_ERWARTET_MS });
        setTimeout(() => { if (S && S.zustand) medienZeichnen(S.zustand); }, M_ERWARTET_MS + 50);
        if (S && S.zustand) medienZeichnen(S.zustand);
      }
    } else {
      toast(r.d.fehler || "Nicht möglich.");
    }
    return r;
  }

  function timerZeichnen() {
    const tl = (S && S.timer) || [];
    const t = jetzt().getTime() / 1000;
    const marke = tl.map((x) => x.id).join(",");
    document.querySelectorAll(".js-timer").forEach((k) => {
      const fest = k.classList.contains("fest");       // 3027: eigene Kachel "timer" bleibt stehen, ohne Timer mit Hinweis
      k.hidden = !tl.length && !fest;
      const leer = k.querySelector(".js-timer-leer");
      if (leer) leer.hidden = !!tl.length;
      const box = k.querySelector(".js-timer-liste");
      if (box.dataset.marke !== marke) {          // nur bei neuen/entfernten Timern neu aufbauen (Knöpfe bleiben stehen)
        box.dataset.marke = marke;
        leeren(box);
        for (const x of tl) {
          const r = el("div", "timer");
          r.dataset.id = x.id || "";
          r.appendChild(el("span", "zeit"));
          r.appendChild(el("span", "leise name", x.name || "Timer"));
          const b = el("button", "knopf klein timer-stopp", "Stopp");
          b.type = "button";
          b.setAttribute("aria-label", "Timer stoppen: " + (x.name || "Timer"));
          b.addEventListener("click", async () => {
            const r2 = await post("/api/timer_stopp", { id: x.id });
            if (!r2.ok) toast(r2.d.fehler || "Nicht möglich.");
          });
          r.appendChild(b);
          box.appendChild(r);
        }
      }
      box.querySelectorAll(".timer").forEach((r) => {
        const x = tl.find((y) => y.id === r.dataset.id);
        if (x) { const z = r.querySelector(".zeit"); const v = mmss((x.ende || 0) - t); if (z.textContent !== v) z.textContent = v; }
      });
    });
  }

  // --- Sprache (Ticket 2966): hört zu, denkt, Antwort mit Karten ----------------------------------------------
  const MIKRO_TEXT = { bereit: "Mikrofon bereit", hoert: "Hört zu", aus: "Mikrofon aus" };

  function karteZeichnen(k) {
    const box = el("div", "karte sprache-karte");
    if (k.art === "eintrag" || k.art === "abgehakt") {
      const zeile = el("div", "kopfzeile");
      const txt = el("div", "text");
      txt.appendChild(el("span", "zeichen", k.art === "eintrag" ? "+" : "✓"));
      txt.appendChild(el("span", "", " " + (k.text || "")));
      if (k.liste) txt.appendChild(el("span", "leise", " · " + k.liste));
      zeile.appendChild(txt);
      if (k.undo) {
        const b = el("button", "knopf klein", "Rückgängig");
        b.type = "button";
        b.addEventListener("click", async () => {
          b.disabled = true;
          const r = await post("/api/rueckgaengig", { undo: k.undo });
          if (r.ok) { b.textContent = "Rückgängig gemacht"; k.undo = null; zeile.classList.add("erledigt"); }
          else { b.disabled = false; toast(r.d.fehler || "Rückgängig nicht möglich."); }
        });
        zeile.appendChild(b);
      }
      box.appendChild(zeile);
    } else if (k.art === "liste") {
      box.appendChild(el("div", "titel", k.liste || "Liste"));
      const ul = el("ul", "zeilen");
      for (const e of k.eintraege || []) ul.appendChild(el("li", "", e));
      if (!(k.eintraege || []).length) box.appendChild(el("p", "leer", "Nichts offen."));
      box.appendChild(ul);
      if (k.mehr) box.appendChild(el("p", "leise", "… weitere Einträge"));
    } else if (k.art === "termine") {
      box.appendChild(el("div", "titel", "Termine"));
      const ul = el("ul", "zeilen");
      const tz = zeitzone();
      for (const t of k.termine || []) {
        const li = el("li", "termin");
        let zeit = "ganztägig";
        if (!t.ganztag) {
          const d = new Date(t.start);
          if (!isNaN(d)) zeit = new Intl.DateTimeFormat("de-DE", { weekday: "short", hour: "2-digit", minute: "2-digit", timeZone: tz }).format(d);
        } else if (t.start) {
          zeit = new Intl.DateTimeFormat("de-DE", { weekday: "short", day: "numeric", month: "numeric", timeZone: "UTC" }).format(new Date(t.start.slice(0, 10) + "T00:00:00Z"));
        }
        li.appendChild(el("span", "zeit", zeit));
        li.appendChild(el("span", "text", t.titel || "Ohne Titel"));
        ul.appendChild(li);
      }
      if (!(k.termine || []).length) box.appendChild(el("p", "leer", "Keine Termine."));
      box.appendChild(ul);
    } else if (k.art === "aktion") {
      box.appendChild(el("div", "text", "Szene: " + (k.name || "")));
    }
    return box;
  }

  // Folgemodus (3045): Ring laeuft ab (CSS-Animation, Dauer und Fortschritt aus dem Zustand); neu gestartet nur bei neuem Zuhoeren
  let folgeMarke = "";
  function folgeRing(o, sp, aktiv) {
    const an = aktiv && sp.phase === "hoert" && sp.folge === true && sp.folge_s > 0;
    o.dataset.folge = an ? "1" : "0";
    o.dataset.stimme = an && sp.stimme === true ? "1" : "0";
    const marke = an ? String(sp.folge_seit) : "";
    if (marke === folgeMarke) return;
    folgeMarke = marke;
    if (!an) return;
    const vor = Math.min(sp.folge_s, Math.max(0, (Date.now() / 1000) - (sp.folge_seit || 0)));
    o.style.setProperty("--folge-s", sp.folge_s + "s");
    o.style.setProperty("--folge-vor", "-" + vor.toFixed(2) + "s");
    const l = o.querySelector(".folge-lauf");           // Animation neu starten
    l.style.animation = "none"; void l.getBoundingClientRect(); l.style.animation = "";
  }

  // Karte zum Nachlesen (3053): eigene Ansicht ueber Ruhezustand und offline; Beschriftungen kommen vom Server in der Sprache
  // der Antwort (Rueckfall Deutsch). Neu aufgebaut nur bei einer neuen Karte (id), damit die Scrollposition bleibt.
  const NL_ANSICHTEN = ["ruhe", "offline"];
  function nachlesenSichtbar(s) {
    const k = s.sprache && s.sprache.nachlesen;
    return !!(k && typeof k === "object" && NL_ANSICHTEN.includes(s.ansicht));
  }
  function nachlesenZeichnen(s) {
    const k = nachlesenSichtbar(s) ? s.sprache.nachlesen : null;
    const v = $("v-nachlesen");
    const id = k ? String(k.id || "") : "";
    if (v.dataset.id === id) return;
    v.dataset.id = id;
    if (!k) return;
    const tx = k.texte || {};
    v.lang = /^[a-z]{2}$/.test(k.lang || "") ? k.lang : "de";
    setText("nl-titel", k.titel || "");
    // 3207: ohne Zutaten UND Schritte (aeltere Server) steht der Hinweis gross im Inhalt statt leise im Kopf ueber einem leeren Feld
    const nurHinweis = !(k.zutaten || []).length && !(k.schritte || []).length && !!k.hinweis;
    setText("nl-hinweis", nurHinweis ? "" : k.hinweis || "");
    zeigen("nl-hinweis", !!k.hinweis && !nurHinweis);
    setText("nl-hinweis-gross", nurHinweis ? k.hinweis : "");
    zeigen("nl-hinweis-karte", nurHinweis);
    setText("nl-zu", tx.schliessen || "Schließen");
    setText("nl-zutaten-titel", tx.zutaten || "Zutaten");
    setText("nl-schritte-titel", tx.schritte || "Zubereitung");
    const zu = $("nl-zutaten"), sc = $("nl-schritte");
    leeren(zu); leeren(sc);
    for (const z of k.zutaten || []) zu.appendChild(el("li", "", z));
    for (const x of k.schritte || []) sc.appendChild(el("li", "", x));
    zeigen("nl-zutaten-karte", !!(k.zutaten || []).length);
    zeigen("nl-schritte-karte", !!(k.schritte || []).length);
    $("nl-inhalt").classList.toggle("eine-spalte", !(k.zutaten || []).length || !(k.schritte || []).length);
    $("nl-inhalt").scrollTop = 0;
  }

  function spracheZeichnen(s) {
    const sp = s.sprache || { mikro: "aus", phase: "ruhe" };
    const o = $("sprache");
    // 3053: bringt die Antwort eine Karte zum Nachlesen, ist die Karte die Anzeige (kein Schleier darueber)
    const aktiv = sp.phase && sp.phase !== "ruhe" && ["ruhe", "offline", "gekoppelt"].includes(s.ansicht)
      && !(sp.phase === "antwort" && sp.karte_antwort === true && nachlesenSichtbar(s));
    o.hidden = !aktiv;
    o.dataset.phase = sp.phase || "ruhe";
    $("sprache-ring").style.setProperty("--pegel", String(sp.pegel || 0));
    folgeRing(o, sp, aktiv);
    if (!aktiv) { o.dataset.marke = ""; return; }
    const titel = sp.phase === "hoert" ? (sp.folge ? "Ich höre weiter zu …" : "Ich höre zu …")
      : sp.phase === "denkt" ? "Einen Moment …" : "";
    setText("sprache-titel", titel);
    zeigen("sprache-titel", !!titel);
    setText("sprache-frage", sp.phase === "hoert" && sp.folge ? (sp.sagen || "") : "");
    zeigen("sprache-frage", sp.phase === "hoert" && sp.folge && !!sp.sagen);
    setText("sprache-erkannt", sp.erkannt ? "„" + sp.erkannt + "“" : "");
    zeigen("sprache-erkannt", !!sp.erkannt && sp.phase !== "hoert");
    // 3022: Sprache der Antwort als lang (Schrift, Zeilenumbruch z. B. fuer Thai), nur_text = keine Stimme dafuer
    for (const id of ["sprache-frage", "sprache-sagen"]) $(id).lang = /^[a-z]{2}$/.test(sp.sagen_sprache || "") ? sp.sagen_sprache : "de";
    $("sprache-sagen").classList.toggle("nur-text", !!sp.nur_text);
    setText("sprache-sagen", sp.phase === "antwort" ? (sp.sagen || "") : "");
    zeigen("sprache-sagen", sp.phase === "antwort" && !!sp.sagen);
    const marke = sp.phase === "antwort" ? JSON.stringify(sp.karten || []) : "";
    if (o.dataset.marke !== marke) {               // Karten nur bei Änderung neu (Rückgängig-Knöpfe behalten ihren Zustand)
      o.dataset.marke = marke;
      const box = $("sprache-karten");
      leeren(box);
      if (sp.phase === "antwort") for (const k of sp.karten || []) box.appendChild(karteZeichnen(k));
    }
  }

  async function oeffnen(l, e, li) {
    li.classList.remove("erledigt", "nachlauf");
    const r = await post("/api/oeffnen", { liste: l.id, eintrag: e.id });
    if (!r.ok) { li.classList.add("erledigt", "nachlauf"); toast(r.d.fehler || "Aufhaken nicht möglich."); return; }
  }

  async function abhaken(l, e, li) {
    li.classList.add("erledigt");
    const r = await post("/api/abhaken", { liste: l.id, eintrag: e.id });
    if (!r.ok) { li.classList.remove("erledigt"); toast(r.d.fehler || "Abhaken nicht möglich."); return; }
    toast("„" + e.text + "“ abgehakt", r.d.undo || null);
  }

  function eintragOeffnen(l) {
    eintragListe = l;
    setText("eintrag-titel", "Neuer Eintrag – " + (l.titel || "Liste"));
    setText("eintrag-fehler", "");
    $("eintrag").hidden = false;
    Tastatur.oeffnen(Tastatur.registrieren($("feld-eintrag")));
  }

  function dialogZu(id, felder) {
    Tastatur.schliessen();
    for (const f of felder) Tastatur.registrieren($(f)).leeren();
    $(id).hidden = true;
  }

  function kopfZeichnen() {
    const k = S.konto;
    const teile = [];
    if (k && k.raum) teile.push(k.raum);
    if (k && k.name) teile.push(k.name);
    setText("ort", teile.length ? teile.join(" · ") : "Raumdisplay");
    const a = S.ansicht;
    const pille = a === "offline" ? "Saga nicht erreichbar" : a === "gesperrt" ? "Gesperrt"
      : (a === "ruhe" || a === "gekoppelt") && k ? "Konto: " + (k.besitzer_name || "–") : a === "koppeln" ? "Nicht gekoppelt" : "";
    setText("pille-text", pille);
    $("pille").hidden = !pille;
    const sp = S.sprache || { mikro: "aus" };
    const mikro = ["bereit", "hoert"].includes(sp.mikro) ? sp.mikro : "aus";
    const punkt = $("punkt");
    punkt.dataset.mikro = (a === "ruhe" || a === "gekoppelt" || a === "offline") ? mikro : "";
    const mt = mikro === "aus" && sp.grund_text ? "Mikrofon aus: " + sp.grund_text : MIKRO_TEXT[mikro];
    punkt.setAttribute("aria-label", mt);
    punkt.title = mt;
    // 3193: Mikrofon-Knopf auch, wenn es am Display aus ist (zum Einschalten halten), waehrend des Haltens und kurz nach dem Umschalten
    // (bis der Rechner "bereit" meldet, soll er nicht verschwinden); aus = rot mit Strich, daneben "Mikrofon aus"
    const stumm = sp.stumm === true, kopfOk = a === "ruhe" || a === "offline";
    const mk = $("mikro-knopf");
    zeigen("mikro-knopf", kopfOk && (mikro === "bereit" || stumm || MK.id !== null || Date.now() < MK.nachBis));
    mk.classList.toggle("stumm", stumm);
    // 3227: aus, aber nicht in einstellungen.json gelandet - nach einem Neustart kann es wieder an sein
    const ungemerkt = stumm && !!(S.anzeige && Array.isArray(S.anzeige.nicht_gemerkt) && S.anzeige.nicht_gemerkt.includes("mikro_aus"));
    mk.setAttribute("aria-label", stumm ? "Mikrofon ist aus" + (ungemerkt ? ", aber nicht dauerhaft gespeichert" : "") + ". 3 Sekunden halten schaltet es ein."
      : "Sprechen. 3 Sekunden halten schaltet das Mikrofon aus.");
    setText("mikro-aus-text", ungemerkt ? "Mikrofon aus – nicht dauerhaft gespeichert" : "Mikrofon aus");
    zeigen("mikro-aus-text", kopfOk && stumm);
    zeigen("m-mikro", kopfOk && (stumm || sp.grund !== "aus"));
    setText("m-mikro", stumm ? "Mikrofon einschalten" : "Mikrofon ausschalten");
    // 3193: Noten-Schalter nur im Ruhezustand und nur, wenn Saga Player liefert; Punkt = Musik laeuft, waehrend der Player aus ist
    const z = S.zustand || {}, ml = z.medien || [], aus = playerAus();
    zeigen("noten-knopf", a === "ruhe" && ml.length > 0);
    const laeuft = aus && ml.some((m) => m.erreichbar && (m.geduckt === true || mZ(m) === "playing" || mZ(m) === "buffering"));
    zeigen("noten-punkt", laeuft);
    const nk = $("noten-knopf");
    nk.setAttribute("aria-pressed", aus ? "false" : "true");
    nk.setAttribute("aria-label", "Player anzeigen" + (laeuft ? " – Musik läuft" : ""));
    $("pille").classList.toggle("warnung", a === "offline" || a === "gesperrt");
    const mOrt = k && (k.name || k.raum);           // 3077: ohne eigenen Namen (Saga ab 3056 schickt "") der Raum
    setText("m-konto", k ? (k.besitzer_name || "–") + (mOrt ? " · " + mOrt : "") : "Nicht gekoppelt");
    setText("m-adresse", S.einrichtung.adresse || "–");
    setText("m-version", S.version || "–");
    zeigen("m-trennen", !!k && ["ruhe", "gekoppelt", "gesperrt", "offline"].includes(a));
    zeigen("m-wlan", !!S.einrichtung.wlan);
  }

  // Theme (3027): aus /zustand "theme"; "hell"/fehlend = style.css unveraendert. Nur Ruhezustand, offline, gesperrt
  // und Zuhoeren - Einrichtung und Kopplung bleiben im Standard. Ohne neuen Zustand (offline) bleibt das letzte Theme.
  const THEMES = ["dunkel", "saga", "sayuri", "pergament"];
  const THEMA_ANSICHTEN = ["ruhe", "offline", "gesperrt"];
  let thema = "";
  let pgSchluessel = null;
  function pergamentAufbauen() {
    // Pergament baut sich nur beim Aufwachen und bei Aenderungen auf: Klasse neu setzen startet die Animation einmal
    const h = document.documentElement;
    h.classList.remove("pg-bau");
    void h.offsetWidth;
    h.classList.add("pg-bau");
    clearTimeout(pergamentAufbauen.t);
    pergamentAufbauen.t = setTimeout(() => h.classList.remove("pg-bau"), 3600);
  }
  // Impulse (3039): Dauer-Animationen halten den Browser im Dauerlauf (jede laufende Animation kostet ein Neuzeichnen oder
  // Compositing je Bild, ohne GPU viel). Die Themes animieren deshalb nichts endlos: Einmal pro Sekunde prueft impulse(), ob
  // eine "Szene" dran ist, und setzt dann fuer alle Effekte des Themes gleichzeitig die Klasse "an" (themes.css) fuer je einen
  // Durchlauf (endet mit animationend). alle/ab in Sekunden; anzahl = so viele Elemente der Auswahl gleichzeitig, reihum
  // bei jeder Szene die naechsten (schritt); drehen = Winkel je Szene (Uebergang in themes.css).
  const IMPULSE = [
    { theme: "saga", sel: ".uhr-block > .uhr", alle: 120, ab: 8 },
    { theme: "saga", sel: ".deko-saga > span", alle: 120, ab: 8, anzahl: 3, schritt: 3 },
    { theme: "saga", sel: ".uhr-runen", alle: 120, ab: 8, drehen: 15 },
    { theme: "sayuri", sel: ".uhr-block", alle: 120, ab: 8 },
    { theme: "sayuri", sel: ".punkt[data-mikro=\"bereit\"]", alle: 120, ab: 8 },
    { theme: "sayuri", sel: ".deko-sayuri > .nebel", alle: 120, ab: 8, anzahl: 1 },
    { theme: "sayuri", sel: ".deko-sayuri > .blatt", alle: 120, ab: 8, anzahl: 1 },
  ];
  let impulsZaehler = 0;
  function impulse() {
    const t = document.documentElement.dataset.theme || "";
    impulsZaehler++;
    if (!t || document.hidden || wenigBewegung()) return;
    IMPULSE.forEach((im) => {
      if (im.theme !== t || impulsZaehler < im.ab || (impulsZaehler - im.ab) % im.alle !== 0) return;
      const liste = document.querySelectorAll(im.sel);
      if (!liste.length) return;
      const n = Math.floor((impulsZaehler - im.ab) / im.alle);
      if (im.drehen) { liste[0].style.setProperty("--winkel", (n + 1) * im.drehen + "deg"); return; }
      for (let k = 0; k < (im.anzahl || 1); k++) {
        const e = im.anzahl ? liste[(n * (im.schritt || im.anzahl) + k) % liste.length] : liste[0];
        if (e.classList.contains("an")) continue;
        e.classList.add("an");
        e.addEventListener("animationend", () => e.classList.remove("an"), { once: true });
        e.addEventListener("animationcancel", () => e.classList.remove("an"), { once: true });
      }
    });
  }

  // Darstellung aus /zustand: Theme und "Bewegung reduzieren" (ruhig). Bis zum ersten /zustand gilt der Wert, den der Dienst
  // vom letzten Lauf gemerkt hat (s.darstellung), damit beim Start nicht kurz Hell erscheint.
  function themaSetzen(s, a) {
    const dz = s.zustand || s.darstellung;
    if (dz && typeof dz.theme === "string") thema = THEMES.includes(dz.theme) ? dz.theme : "";
    const h = document.documentElement;
    if (dz && dz.ruhig === true) h.setAttribute("data-ruhig", ""); else h.removeAttribute("data-ruhig");
    const t = THEMA_ANSICHTEN.includes(a) || (a === "start" && !s.zustand && s.darstellung && s.darstellung.theme) ? thema : "";
    const vorher = h.dataset.theme || "";
    if (t) h.dataset.theme = t; else delete h.dataset.theme;
    if (t !== "pergament") { h.classList.remove("pg-bau"); pgSchluessel = null; return; }
    const z = s.zustand || {};
    const offen = !!(s.sprache && s.sprache.phase && s.sprache.phase !== "ruhe");
    const schluessel = JSON.stringify([a, offen, z.termine, z.listen]);
    if (vorher !== t || schluessel !== pgSchluessel) pergamentAufbauen();
    pgSchluessel = schluessel;
  }

  function zeichnen(s) {
    const vorher = S && S.ansicht;
    S = s;
    if (playerAusLokal !== null && s.anzeige && s.anzeige.player_aus === playerAusLokal) playerAusLokal = null;
    if (typeof s.jetzt === "number") versatz = s.jetzt * 1000 - Date.now();
    const a = ANSICHTEN.includes(s.ansicht) ? s.ansicht : "start";
    $("seite").dataset.ansicht = a;
    const nl = nachlesenSichtbar(s);
    for (const v of ANSICHTEN) zeigen("v-" + v, v === a && !nl);
    zeigen("v-nachlesen", nl);
    if (vorher && vorher !== a && Tastatur.feld && Tastatur.feld.el.closest(".ansicht")) Tastatur.schliessen();
    kopfZeichnen();
    if (a === "start") setText("start-text", s.start_hinweis || "Raumdisplay startet …");
    if (a === "einrichten") einrichtenZeichnen();
    if (a === "koppeln") koppelnZeichnen();
    if (a === "gekoppelt") {
      setText("besitzer", (s.konto && s.konto.besitzer_name) || "–");
      setText("geraet-name", s.konto ? [s.konto.name, s.konto.raum].filter(Boolean).join(" · ") : "");
    }
    if (a === "gesperrt" && s.sperre) {
      setText("sperre-titel", s.sperre.code === "anmeldung" ? "Anmeldung abgelehnt" : s.sperre.code === "raum_gesperrt" ? "Display gesperrt" : "Nicht verfügbar");
      setText("sperre-text", s.sperre.text || "");
    }
    zuletztMerken(s.sprache);
    if (a === "ruhe") rasterAnwenden(s.zustand || {});
    if (a === "ruhe" && s.zustand) {
      termineZeichnen(s.zustand); listenZeichnen(s.zustand); leisteZeichnen(s.zustand); medienZeichnen(s.zustand);
      haReihenAnpassen(); listenUeberlauf();
    }
    zuletztZeichnen();
    themaSetzen(s, a);
    nachlesenZeichnen(s);
    spracheZeichnen(s);
    if (window.RaumPlayer) window.RaumPlayer.zeichnen(s);
    if (s.hinweis && s.hinweis !== zeichnen.hinweis) toast(s.hinweis);
    zeichnen.hinweis = s.hinweis;
    uhr();
    haAlleKontrolle();
  }

  // --- Neu laden nach einem Update (3086) --------------------------------------------------------------------
  // Nach einem Update startet nur der Dienst neu; der WebSocket verbindet sich wieder, die Seite bliebe aber die alte.
  // Der Dienst setzt seine Version beim Ausliefern in index.html (meta saga-raum-version) und schickt sie mit jedem
  // Zustand. Weicht sie ab, laedt sich die Seite neu, sobald niemand bedient: keine Beruehrung seit NEU_RUHE_MS, keine
  // Bildschirmtastatur, kein Dialog, kein Gespraech, keine Karte zum Nachlesen, keine laufende Aktion, kein offenes
  // Rueckgaengig. Vorher fragt sie die Seite einmal ab: nur wenn der Dienst wirklich die neue Version ausliefert (sonst
  // drohten eine Fehlerseite ohne Rueckweg oder eine Schleife). Hoechstens einmal je Zielversion (sessionStorage).
  const NEU_SCHLUESSEL = "saga-raum-neu-geladen";
  const NEU_RUHE_MS = 15000;
  const NEU_PAUSE_MS = 60000;   // nach einem vergeblichen Versuch so lange nicht erneut abfragen
  const versionAus = (doc) => { const m = doc.querySelector('meta[name="saga-raum-version"]'); return (m && m.getAttribute("content")) || ""; };
  let seitenVersion = versionAus(document);
  let dienstVersion = "";
  let wsOffen = false;
  let bedientZuletzt = 0;
  let neuVersuch = 0;
  function versionMerken(s) {
    if (typeof s.version !== "string" || !s.version) return;
    if (!seitenVersion) seitenVersion = s.version;      // Seite ohne Angabe (nicht vom Dienst ausgeliefert): erste Meldung
    dienstVersion = s.version;
  }
  function wirdBedient() {
    if (Date.now() - bedientZuletzt < NEU_RUHE_MS || haLaeuft.size) return true;
    if (!$("tastatur").hidden || ["menue", "wlan", "eintrag", "ha-alle"].some((id) => !$(id).hidden)) return true;
    if (!$("toast").hidden && !$("toast-knopf").hidden) return true;
    if (!S) return false;
    if (S.sprache && S.sprache.phase && S.sprache.phase !== "ruhe") return true;
    if (nachlesenSichtbar(S)) return true;
    return S.ansicht === "einrichten" && !!Tastatur.registrieren($("feld-adresse")).wert;
  }
  async function neuLadenPruefen() {
    if (!wsOffen || !dienstVersion || dienstVersion === seitenVersion || Date.now() < neuVersuch || wirdBedient()) return;
    try { if (sessionStorage.getItem(NEU_SCHLUESSEL) === dienstVersion) return; } catch (e) { return; }
    neuVersuch = Date.now() + NEU_PAUSE_MS;
    try {
      const r = await fetch("/", { cache: "no-store" });
      const neu = r.ok ? versionAus(new DOMParser().parseFromString(await r.text(), "text/html")) : "";
      if (neu !== dienstVersion || wirdBedient()) return;
      sessionStorage.setItem(NEU_SCHLUESSEL, dienstVersion);
    } catch (e) {
      return;                                             // Dienst gerade weg oder kein sessionStorage: nicht neu laden
    }
    location.reload();
  }

  // --- Wiedergabe (3128) ------------------------------------------------------------------------------------
  // Der Dienst gibt den Sollzustand vor (Schnappschuss "wiedergabe": gen, src, soll, lautstaerke, stumm); die Oberflaeche setzt ihn auf
  // dem <audio>-Element um und meldet Ereignisse ueber den WebSocket zurueck. Die Quelle ist ein lokaler, kurzlebiger Pfad
  // (/strom/<zufall>) - Token und Adressen von Saga kennt diese Seite nie. "gen" zaehlt jede neue Quelle.
  const audio = $("wiedergabe");
  let audioGen = -1;
  let wsAktuell = null;
  let audioZeit = 0;
  const AUDIO_ZEIT_MS = 5000;
  function audioSenden(e) {
    if (!wsAktuell || wsAktuell.readyState !== 1) return;
    const d = audio.duration;
    wsAktuell.send(JSON.stringify({
      t: "audio", gen: audioGen, e,
      pos: Number.isFinite(audio.currentTime) ? audio.currentTime : null, dauer: Number.isFinite(d) ? d : null,
      code: e === "error" && audio.error ? audio.error.code : undefined      // MediaError.code (1-4), nur fuers Journal
    }));
  }
  function audioStart() {
    const p = audio.play();
    if (p && p.catch) p.catch((err) => { if (err && err.name === "NotAllowedError") audioSenden("blockiert"); });
  }
  function audioAbgleich(w) {
    if (!w || typeof w !== "object" || !audio) return;
    const lv = typeof w.lautstaerke === "number" ? Math.min(1, Math.max(0, w.lautstaerke)) : 0;
    if (audio.volume !== lv) audio.volume = lv;
    audio.muted = w.stumm === true;
    if (w.gen !== audioGen) {
      audioGen = w.gen;
      audio.pause();
      if (typeof w.src !== "string" || !w.src.startsWith("/strom/")) { audio.removeAttribute("src"); audio.load(); return; }
      audio.src = w.src;
      if (w.soll === "play") audioStart();
      return;
    }
    if (!audio.getAttribute("src")) return;
    if (w.soll === "play" && audio.paused) audioStart();
    else if (w.soll === "pause" && !audio.paused) audio.pause();
  }
  if (audio) {
    audio.addEventListener("playing", () => audioSenden("playing"));
    audio.addEventListener("pause", () => audioSenden("pause"));
    audio.addEventListener("waiting", () => audioSenden("waiting"));
    audio.addEventListener("ended", () => audioSenden("ended"));
    audio.addEventListener("error", () => { if (audio.getAttribute("src")) audioSenden("error"); });
    audio.addEventListener("timeupdate", () => {
      const jetzt = Date.now();
      if (jetzt - audioZeit < AUDIO_ZEIT_MS) return;     // gedrosselt: Position nur alle paar Sekunden
      audioZeit = jetzt;
      audioSenden("time");
    });
  }

  // --- Verbindung zum Dienst ---------------------------------------------------------------------------------
  let wsWarte = 1000;
  function verbinden() {
    const ws = new WebSocket("ws://" + location.host + "/ws");
    wsAktuell = ws;
    ws.onopen = () => { wsOffen = true; };
    ws.onmessage = (ev) => {
      wsWarte = 1000;
      let s = null;
      try { s = JSON.parse(ev.data); zeichnen(s); } catch (e) { /* unlesbar: ignorieren */ }
      if (s && typeof s === "object") { versionMerken(s); try { audioAbgleich(s.wiedergabe); } catch (e) { /* kein Ton: nicht die Anzeige stoeren */ } }
    };
    ws.onclose = () => {
      wsOffen = false;
      if (wsAktuell === ws) wsAktuell = null;
      setText("start-text", "Verbindung zum Dienst unterbrochen …");
      if (S) { $("seite").dataset.ansicht = "start"; for (const v of ANSICHTEN) zeigen("v-" + v, v === "start"); zeigen("v-nachlesen", false); }
      setTimeout(verbinden, wsWarte);
      wsWarte = Math.min(15000, wsWarte * 2);
    };
  }

  // --- Knöpfe ------------------------------------------------------------------------------------------------
  function knoepfe() {
    $("einrichten-weiter").addEventListener("click", async () => {
      const f = Tastatur.registrieren($("feld-adresse"));
      Tastatur.schliessen();
      setText("einrichten-fehler", "");
      const r = await post("/api/einrichtung", { adresse: f.wert });
      if (!r.ok) { setText("einrichten-fehler", r.d.fehler || "Nicht möglich."); return; }
      f.leeren();
      f.vorbelegt = false;
      einrichtenZurueck = false;
    });
    $("einrichten-zurueck").addEventListener("click", async () => {
      Tastatur.schliessen();
      einrichtenZurueck = false;
      await post("/api/adresse_behalten", {});
    });
    $("koppeln-adresse").addEventListener("click", async () => {
      einrichtenZurueck = true;
      const f = Tastatur.registrieren($("feld-adresse"));
      f.leeren();
      f.vorbelegt = false;
      const r = await post("/api/adresse_aendern", {});
      if (!r.ok) toast(r.d.fehler || "Nicht möglich.");
    });
    $("koppeln-neu").addEventListener("click", () => post("/api/neu_koppeln", {}));
    $("gekoppelt-weiter").addEventListener("click", () => post("/api/weiter", {}));
    $("gekoppelt-trennen").addEventListener("click", () => post("/api/trennen", {}));
    mikroKnopfBinden($("mikro-knopf"));
    $("m-mikro").addEventListener("click", () => { $("menue").hidden = true; mikroSchalten(!mikroStumm()); });
    $("noten-knopf").addEventListener("click", async () => {
      const neu = !playerAus();
      playerAusLokal = neu;
      if (S) zeichnen(S);
      const r = await post("/api/player_anzeige", { aus: neu });
      if (!r.ok) { playerAusLokal = null; if (S) zeichnen(S); toast(r.d.fehler || "Nicht möglich."); }
      else if (r.d.gemerkt === false) toast("Nicht dauerhaft gespeichert – nach einem Neustart gilt wieder der alte Stand.");
    });
    $("sprache-zu").addEventListener("click", () => post("/api/sprache_zu", {}));
    $("nl-zu").addEventListener("click", () => post("/api/nachlesen_zu", { id: $("v-nachlesen").dataset.id || "" }));
    $("menue-knopf").addEventListener("click", () => { $("m-trennen-frage").hidden = true; $("menue").hidden = false; });
    $("m-schliessen").addEventListener("click", () => { $("menue").hidden = true; });
    $("m-trennen").addEventListener("click", () => { $("m-trennen-frage").hidden = false; });
    $("m-trennen-nein").addEventListener("click", () => { $("m-trennen-frage").hidden = true; });
    $("m-trennen-ja").addEventListener("click", async () => {
      $("menue").hidden = true;
      $("m-trennen-frage").hidden = true;
      const r = await post("/api/trennen", {});
      if (!r.ok) toast(r.d.fehler || "Trennen nicht möglich.");
    });
    const wlanAuf = () => { $("menue").hidden = true; setText("wlan-fehler", ""); $("wlan").hidden = false; };
    $("m-wlan").addEventListener("click", wlanAuf);
    $("einrichten-wlan").addEventListener("click", wlanAuf);
    $("wlan-abbrechen").addEventListener("click", () => dialogZu("wlan", ["feld-ssid", "feld-passwort"]));
    $("wlan-verbinden").addEventListener("click", async () => {
      const ssid = Tastatur.registrieren($("feld-ssid")).wert;
      const passwort = Tastatur.registrieren($("feld-passwort")).wert;
      Tastatur.schliessen();
      setText("wlan-fehler", "Verbinde …");
      const r = await post("/api/wlan", { ssid, passwort });
      if (!r.ok) { setText("wlan-fehler", r.d.fehler || "Nicht möglich."); return; }
      dialogZu("wlan", ["feld-ssid", "feld-passwort"]);
      toast("WLAN verbunden.");
    });
    $("eintrag-abbrechen").addEventListener("click", () => { eintragListe = null; dialogZu("eintrag", ["feld-eintrag"]); });
    $("eintrag-ok").addEventListener("click", async () => {
      const f = Tastatur.registrieren($("feld-eintrag"));
      const l = eintragListe;
      if (!l || !f.wert.trim()) { setText("eintrag-fehler", "Bitte einen Text eingeben."); return; }
      const r = await post("/api/eintrag", { liste: l.id, text: f.wert });
      if (!r.ok) { setText("eintrag-fehler", r.d.fehler || "Nicht möglich."); return; }
      const text = f.wert;
      eintragListe = null;
      dialogZu("eintrag", ["feld-eintrag"]);
      toast("„" + text.trim() + "“ hinzugefügt", r.d.undo || null);
    });
  }

  // --- Mikrofon-Knopf (3193): kurz tippen = zuhoeren, HALTEN_MS halten = Mikrofon aus bzw. wieder an ------------------------
  // Waehrend des Haltens fuellt sich ein Ring (ab RING_AB_MS, damit ein Tipp nicht flackert); bei "Bewegung reduzieren" in vier
  // Stufen statt fliessend. Loslassen nach TIPP_MS, aber vor HALTEN_MS: nichts (auch kein Zuhoeren). Tastatur und Vorleser:
  // Enter/Leertaste = tippen; Aus/An ueber das Menue (Zahnrad, "Mikrofon ausschalten"). Abgeschaltet wird im Dienst (/api/mikro):
  // der Rechner schliesst die Aufnahme, das Wake Word ruht - die Oberflaeche zeigt nur den Zustand.
  const HALTEN_MS = 3000, TIPP_MS = 500, RING_AB_MS = 150, NACH_MS = 4000;
  const MK = { id: null, t0: 0, fertig: false, takt: 0, nachBis: 0, stand: -1, touch: null };   // touch: Kennung des Fingers
  function ruhigeBewegung() {
    return document.documentElement.hasAttribute("data-ruhig") || (!!window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches);
  }
  function mikroStumm() { return !!(S && S.sprache && S.sprache.stumm === true); }
  function ringSetzen(f) {                       // f: 0..1, null = Ring weg (SVG kennt die Eigenschaft hidden nicht: Attribut setzen)
    const r = $("halte-ring"), mk = $("mikro-knopf");
    if (f === null) { r.setAttribute("hidden", ""); mk.classList.remove("haelt"); MK.stand = -1; return; }
    const st = ruhigeBewegung() ? Math.floor(f * 4 + 1e-6) / 4 : f;
    r.removeAttribute("hidden");
    mk.classList.add("haelt");
    if (st === MK.stand) return;
    MK.stand = st;
    $("halte-lauf").style.strokeDashoffset = String(100 - 100 * st);
    r.dataset.stand = String(Math.round(st * 100));
  }
  function halteStopp() {
    clearTimeout(MK.takt);
    if (window.cancelAnimationFrame) cancelAnimationFrame(MK.takt);
    MK.takt = 0;
  }
  function halteTakt() {
    if (MK.id === null || MK.fertig) return;
    const t = performance.now() - MK.t0;
    if (t >= HALTEN_MS) { halteFertig(); return; }
    if (t >= RING_AB_MS) ringSetzen(t / HALTEN_MS);
    MK.takt = ruhigeBewegung() || !window.requestAnimationFrame ? setTimeout(halteTakt, 100) : requestAnimationFrame(halteTakt);
  }
  function halteFertig() {
    MK.fertig = true;
    halteStopp();
    ringSetzen(1);
    mikroSchalten(!mikroStumm());
  }
  async function mikroSchalten(aus) {
    MK.nachBis = Date.now() + NACH_MS;
    setTimeout(() => { if (S) kopfZeichnen(); }, NACH_MS + 50);
    const r = await post("/api/mikro", { aus });
    if (!r.ok) { toast(r.d.fehler || "Nicht möglich."); return r; }
    // 3227: Schreiben gescheitert - der Wert gilt nur bis zum naechsten Neustart; das sagt die Oberflaeche ehrlich
    if (r.d.gemerkt === false) toast(aus ? "Mikrofon aus – aber nicht dauerhaft gespeichert. Nach einem Neustart kann es wieder an sein."
      : "Mikrofon an – aber nicht dauerhaft gespeichert.");
    else toast(aus ? "Mikrofon aus – das Display hört nicht mehr zu." : "Mikrofon an.");
    return r;
  }
  async function mikroTippen() {
    if (mikroStumm()) { toast("Mikrofon ist aus – zum Einschalten 3 Sekunden halten."); return; }
    const r = await post("/api/zuhoeren", {});
    if (!r.ok) toast(r.d.fehler || "Nicht möglich.");
  }
  // Zeiger (Maus, Stift, Finger) und Touch-Ereignisse: Ein Finger beginnt mit pointerdown, gleich danach kommt touchstart und
  // uebernimmt den Zug (MK.touch). Ab dann zaehlen fuer diesen Finger nur touchend/touchcancel: Firefox und Chromium schicken
  // bei Touch frueh pointercancel/lostpointercapture (Gesten-Erkennung, langes Druecken), das darf das Halten nicht abbrechen.
  // touchstart mit preventDefault: kein Kontextmenue, keine Auswahl, kein nachgeschobener Mausklick. Ohne Touch-Ereignisse
  // (Browser schaltet sie ab) bleibt der Weg ueber die Zeiger-Ereignisse.
  function mikroKnopfBinden(mk) {
    const beginnen = (id) => {
      MK.id = id;
      MK.t0 = performance.now();
      MK.fertig = false;
      halteTakt();
    };
    const beenden = (abbruch) => {
      const dauer = performance.now() - MK.t0, fertig = MK.fertig;
      MK.id = null;
      MK.touch = null;
      halteStopp();
      if (fertig) { setTimeout(() => { if (MK.id === null) ringSetzen(null); }, 400); return; }
      ringSetzen(null);
      if (!abbruch && dauer < TIPP_MS) mikroTippen();
      if (S) kopfZeichnen();
    };
    mk.addEventListener("pointerdown", (e) => {
      if (e.button > 0 || MK.id !== null) return;
      beginnen(e.pointerId);
      if (e.pointerType !== "touch") {
        try { mk.setPointerCapture(e.pointerId); } catch (x) { /* ohne Capture: Verlassen bricht ab (pointercancel) */ }
      }
    });
    const zeigerLos = (e, abbruch) => {
      if (MK.id === null || MK.touch !== null || e.pointerId !== MK.id) return;
      beenden(abbruch);
    };
    mk.addEventListener("pointerup", (e) => zeigerLos(e, false));
    mk.addEventListener("pointercancel", (e) => zeigerLos(e, true));
    mk.addEventListener("lostpointercapture", (e) => zeigerLos(e, true));     // nach pointerup schon erledigt
    mk.addEventListener("touchstart", (e) => {
      if (e.cancelable) e.preventDefault();
      const t = e.changedTouches[0];
      if (!t || MK.touch !== null) return;
      if (MK.id === null) beginnen("t" + t.identifier);           // Touch ohne Zeiger-Ereignis: selbst beginnen
      else if (MK.fertig) return;                                 // anderer Zug schon fertig: nicht uebernehmen
      MK.touch = t.identifier;                                    // Zug gehoert ab jetzt diesem Finger (t0 bleibt)
    }, { passive: false });
    const touchLos = (e, abbruch) => {
      if (MK.touch === null) return;
      if (![...e.changedTouches].some((t) => t.identifier === MK.touch)) return;
      if (e.cancelable) e.preventDefault();                       // kein nachgeschobener Klick
      beenden(abbruch);
    };
    mk.addEventListener("touchend", (e) => touchLos(e, false), { passive: false });
    mk.addEventListener("touchcancel", (e) => touchLos(e, true), { passive: false });
    mk.addEventListener("click", (e) => { if (e.detail === 0) mikroTippen(); });    // Tastatur (Enter/Leertaste); Zeiger: pointerup
    mk.addEventListener("contextmenu", (e) => e.preventDefault());                  // langes Druecken: kein Kontextmenue
  }

  // 3054: Beruehrung meldet der Dienst der Helligkeit (kurz heller); gedrosselt, Antwort egal
  let beruehrtZuletzt = 0;
  function beruehrt() {
    const t = Date.now();
    if (t - beruehrtZuletzt < 5000) return;
    beruehrtZuletzt = t;
    post("/api/beruehrt", {});
  }

  async function start() {
    document.addEventListener("pointerdown", beruehrt, { capture: true, passive: true });
    for (const ev of ["pointerdown", "keydown"]) document.addEventListener(ev, () => { bedientZuletzt = Date.now(); }, { capture: true, passive: true });
    knoepfe();
    await Tastatur.init($("tastatur"));
    uhr();
    setInterval(() => { uhr(); impulse(); neuLadenPruefen(); medienTick(); haAlleKontrolle(); }, 1000);
    // 3027: Termine nach Groesse der Kachel kuerzen - neu bei anderer Fenstergroesse und nachgeladenen Schriften
    const termineNeu = () => {
      if (S && S.zustand && S.ansicht === "ruhe") { termineZeichnen(S.zustand, true); haReihenAnpassen(true); listenUeberlauf(); medienUeberlauf(); }
    };
    $("ha-raster").addEventListener("scroll", haMehrZeigen, { passive: true });
    $("ha-mehr").addEventListener("click", haAlleAuf);
    $("ha-alle-zu").addEventListener("click", haAlleZu);
    $("ha-alle").addEventListener("click", (e) => { if (e.target === $("ha-alle")) haAlleZu(); });     // Tipp neben die Karte
    for (const ev of ["pointerdown", "keydown", "scroll"]) $("ha-alle").addEventListener(ev, () => { haAlleBeruehrt = Date.now(); }, { capture: true, passive: true });
    document.addEventListener("keydown", (e) => { if (e.key === "Escape" && haAlleOffen) haAlleZu(); });
    $("listen").addEventListener("scroll", listenUeberlauf, { passive: true });
    $("medien").addEventListener("scroll", medienUeberlauf, { passive: true });
    window.addEventListener("resize", termineNeu);
    if (document.fonts && document.fonts.addEventListener) document.fonts.addEventListener("loadingdone", termineNeu);
    verbinden();
  }

  // 3128: Brücke zu player.js (Vollbild-Player, Regler): nur das, was dort gebraucht wird
  window.RaumApp = {
    zustand: () => S, el, leeren, post, toast, symbol: mSymbol, zeit: mZeit, zustandVon: mZ, unter: mUnter, befehl: medienBefehl,
    zustandText: (z) => M_ZUSTAND[z] || "",
    position: mPosition, positionSetzen: mPositionSetzen, medienNeu: () => { if (S && S.zustand) medienZeichnen(S.zustand); },
    nachlesen: () => !!S && nachlesenSichtbar(S), sprachePhase: () => (S && S.sprache && S.sprache.phase) || "ruhe",
    ueberlagert: () => ["menue", "wlan", "eintrag", "ha-alle"].some((id) => !$(id).hidden) || !$("tastatur").hidden,
    jetzt, mikro: async () => { const r = await post("/api/zuhoeren", {}); if (!r.ok) toast(r.d.fehler || "Nicht möglich."); return r; },
    mikroBereit: () => !!(S && S.sprache && S.sprache.mikro === "bereit"),
  };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();
