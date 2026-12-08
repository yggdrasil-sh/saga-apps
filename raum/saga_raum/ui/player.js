/* Vollwertiger Player des Raumdisplays (Bugs-DB 3128): die grosse Karte "Jetzt laeuft" in der Kachel (Cover, Titel, Spulbalken,
 * Zurueck/Play/Weiter, Lautstaerke) und der Vollbild-Player (grosses Cover, Zufall/Wiederholen, "Als Naechstes").
 * Haelt keine Tokens und keine Adressen: alles kommt aus dem Zustand von app.js (window.RaumApp), Befehle gehen ueber dessen
 * medienBefehl an den lokalen Dienst. Nur Knoepfe, die der Player laut "kann" wirklich hat. Alle Texte aus Saga als Text
 * (textContent), nie als HTML. Sprung zu einem Titel der Warteschlange gibt es nicht (ueber Home Assistant nicht moeglich). */
"use strict";
(function () {
  const R = () => window.RaumApp;
  const el = (t, c, x) => R().el(t, c, x);

  // Zeiten (ms) - veraenderbar, damit die Tests sie kuerzen koennen; im Betrieb unveraendert.
  const Z = {
    spielt: 60000,      // ohne Beruehrung zurueck, wenn Musik laeuft
    ruhe: 20000,        // ... wenn nichts laeuft
    stoebern: 120000,   // 3192: wer in der Bibliothek blaettert, hat so lange Zeit bis zur Rueckkehr (statt spielt/ruhe)
    dimm: 600000,       // festgehalten: nach so langer Ruhe auf 50 % abdunkeln
    versatz: 60000,     // festgehalten: so oft ein Schritt gegen das Einbrennen
    ende: 8000,         // festgehalten: so lange darf nichts spielen (Wechsel zwischen Titeln), dann endet das Festhalten
    pause: 600000,      // festgehalten: so lange darf die Musik pausiert sein, dann endet das Festhalten
    lang: 700,          // langes Druecken auf die Stecknadel
    erwartet: 8000,     // Zufall/Wiederholen: erwarteter Wert, bis Saga ihn meldet
    eingabe: 4000,      // Lautstaerke: nach einer Eingabe so lange keinen Wert von Saga uebernehmen
    halten: 30000,      // Karussell (3191): eigene Wahl (Wischen/Tippen) gilt so lange nach der letzten Beruehrung
    gleiten: 320,       // Karussell: Dauer des Gleitens (style.css), danach werden die verdeckten Karten unsichtbar
  };
  const VERSATZ_MAX = 8, SCHRITT_MIN = 2, SCHRITT_MAX = 4, WISCH_PX = 140, QUER_PX = 12, QUER_MIN = 48;
  const FEST_KEY = "saga-raum-player-fest";
  const AKTIV = ["playing", "paused", "buffering"];
  const SPIELT = ["playing", "buffering"];
  const WIEDERHOLEN = ["aus", "alle", "titel"];
  const WIEDERHOLEN_TEXT = { aus: "aus", alle: "alle Titel", titel: "dieser Titel" };

  const lebend = new Set();            // Bausteine (Karte in der Kachel, Vollbild), die patch() aktualisiert
  let zuege = 0;                       // laufende Ziehbewegungen (Regler, Spulbalken): dann baut nichts neu, kein Auto-Zurueck
  const erwartet = new Map();          // id -> { zufall, wiederholen, bis }

  const kannVon = (m) => {             // neue Saga: "kann"; aeltere: nur Zurueck/Weiter aus "funktionen"
    if (Array.isArray(m.kann)) return new Set(m.kann);
    const f = m.funktionen || [], s = new Set();
    if (f.includes("vorherige")) s.add("zurueck");
    if (f.includes("naechste")) s.add("weiter");
    return s;
  };
  const prozent = (v) => Math.round(v * 100) + " %";
  const klemme = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
  function setText(e, t) { if (e.textContent !== t) e.textContent = t; }

  // Stell-Befehle (spulen, lautstaerke) laufen je Player und Befehl nacheinander; kommt waehrend einer Anfrage ein neuer Wert, geht nach ihrem
  // Ende nur der letzte Wert hinaus (der Dienst lehnt sonst einen zweiten gleichzeitigen Befehl ab, und der letzte Wert zaehlt).
  const flug = new Map();
  async function stell(id, befehl, wert) {
    const k = id + ":" + befehl;
    const f = flug.get(k) || { laeuft: false, wartet: null };
    flug.set(k, f);
    if (f.laeuft) { f.wartet = { wert }; return { ok: true, d: {}, wartet: true }; }
    f.laeuft = true;
    let r = { ok: false, d: {} };
    try { r = await R().befehl(id, befehl, wert); } finally { f.laeuft = false; }
    if (f.wartet) { const w = f.wartet; f.wartet = null; stell(id, befehl, w.wert); }
    return r;
  }

  // --- Regler (Spulbalken, Lautstaerke) -----------------------------------------------------------------------------
  // Duenn gezeichnet, aber die ganze Hoehe (>= 64 px) ist Trefferflaeche. Tippen springt, Ziehen verschiebt; geschickt wird erst beim
  // Loslassen. o: label, cls, max() (hoechster Bruchteil), aktiv() (bedienbar), beim(v, zieht), fertig(v), schritt, text(v).
  function regler(o) {
    const w = el("div", "p-regler" + (o.cls ? " " + o.cls : ""));
    w.setAttribute("role", "slider");
    w.tabIndex = 0;
    w.setAttribute("aria-label", o.label);
    w.setAttribute("aria-valuemin", "0");
    w.setAttribute("aria-valuemax", "100");
    const spur = el("div", "p-spur"), fuell = el("div", "p-fuell"), griff = el("div", "p-griff");
    spur.appendChild(fuell);
    spur.appendChild(griff);
    w.appendChild(spur);
    const max = () => (o.max ? klemme(o.max(), 0, 1) : 1);
    const aktiv = () => (o.aktiv ? o.aktiv() : true);
    let wert = 0, zieht = false, tastenTimer = 0;
    const anzeigen = () => {
      const p = (wert * 100).toFixed(1) + "%";
      if (fuell.style.width !== p) { fuell.style.width = p; griff.style.left = p; }
      w.setAttribute("aria-valuenow", String(Math.round(wert * 100)));
      w.setAttribute("aria-valuetext", o.text ? o.text(wert) : prozent(wert));
      w.setAttribute("aria-disabled", aktiv() ? "false" : "true");
      w.classList.toggle("nur-lesen", !aktiv());
    };
    const bruchteil = (e) => {
      const r = spur.getBoundingClientRect();
      return r.width > 0 ? klemme((e.clientX - r.left) / r.width, 0, 1) : 0;
    };
    const setze = (v) => { wert = klemme(v, 0, max()); anzeigen(); };
    const ende = (senden) => {
      if (!zieht) return;
      zieht = false;
      zuege = Math.max(0, zuege - 1);
      w.classList.remove("zieht");
      if (o.beim) o.beim(wert, false);
      if (senden && o.fertig) o.fertig(wert);
      else anzeigen();
    };
    w.addEventListener("pointerdown", (e) => {
      if (e.button > 0 || !aktiv() || zieht) return;
      // 3224: waehrend eines Wischens im Karussell nimmt kein Regler einen zweiten Finger an - die Spur ist dann unter dem Finger
      // verschoben, und ein Tipp schickte z. B. Lautstaerke 100 %. Gesendet wird so beim Loslassen auch nichts (zieht bleibt aus).
      if (K.wischt) return;
      zieht = true;
      zuege++;
      w.classList.add("zieht");
      try { w.setPointerCapture(e.pointerId); } catch (x) { /* ohne Capture: Bewegung ausserhalb geht verloren, Loslassen sendet trotzdem */ }
      setze(bruchteil(e));
      if (o.beim) o.beim(wert, true);
      e.preventDefault();
    });
    w.addEventListener("pointermove", (e) => {
      if (!zieht) return;
      setze(bruchteil(e));
      if (o.beim) o.beim(wert, true);
    });
    w.addEventListener("pointerup", () => ende(true));
    w.addEventListener("pointercancel", () => ende(false));
    w.addEventListener("lostpointercapture", () => ende(true));
    w.addEventListener("keydown", (e) => {
      if (!aktiv()) return;
      const s = o.schritt || 0.05;
      const d = e.key === "ArrowLeft" || e.key === "ArrowDown" ? -s : e.key === "ArrowRight" || e.key === "ArrowUp" ? s
        : e.key === "PageDown" ? -4 * s : e.key === "PageUp" ? 4 * s : null;
      if (e.key === "Home") setze(0);
      else if (e.key === "End") setze(1);
      else if (d === null) return;
      else setze(wert + d);
      e.preventDefault();
      if (o.beim) o.beim(wert, false);
      clearTimeout(tastenTimer);
      tastenTimer = setTimeout(() => { if (o.fertig) o.fertig(wert); }, 400);
    });
    anzeigen();
    return { el: w, spur, wert: () => wert, zieht: () => zieht, setzen: (v) => { if (!zieht) setze(v); }, neuAnzeigen: anzeigen };
  }

  // --- Spulbalken: vergangene Zeit, Balken, gesamte Zeit; beim Ziehen steht die Zeit gross da -------------------------------
  function spulbalken(id, voll) {
    const box = el("div", "p-spulen" + (voll ? " voll" : ""));
    const gross = el("div", "p-ziehzeit");
    gross.hidden = true;
    gross.setAttribute("aria-hidden", "true");
    const links = el("span", "p-zeit links", "0:00"), rechts = el("span", "p-zeit rechts", "0:00");
    let kann = false;
    const info = () => R().position(id);
    const reg = regler({
      label: "Position im Titel", cls: "p-spul", aktiv: () => kann,
      text: (v) => { const p = info(); return p ? R().zeit(v * p.dauer) + " von " + R().zeit(p.dauer) : ""; },
      beim: (v, z) => {
        const p = info();
        gross.hidden = !z;
        if (p) { const t = R().zeit(v * p.dauer); setText(gross, t); setText(links, t); }
      },
      fertig: (v) => {
        const p = info();
        if (!p) return;
        const sek = Math.round(v * p.dauer * 10) / 10;
        R().positionSetzen(id, sek);
        stell(id, "spulen", sek);
      },
    });
    box.appendChild(gross);
    box.appendChild(links);
    box.appendChild(reg.el);
    box.appendChild(rechts);
    const baustein = {
      el: box,
      update(m) {
        const k = kannVon(m);
        kann = k.has("spulen");
        box.hidden = !m.dauer;
        reg.neuAnzeigen();
        baustein.tick();
      },
      tick() {
        if (box.hidden || reg.zieht()) return;
        const p = info();
        if (!p) return;
        reg.setzen(p.dauer ? p.pos / p.dauer : 0);
        setText(links, R().zeit(p.pos));
        setText(rechts, R().zeit(p.dauer));
      },
    };
    return baustein;
  }

  // --- Lautstaerke: Schieber, Wert, Marke "nachts max. 25 %" --------------------------------------------------------------
  function lautstaerke(id, voll) {
    const box = el("div", "p-laut" + (voll ? " voll" : ""));
    const sym = R().symbol("lauter");
    sym.classList.add("p-laut-symbol");
    const wertText = el("span", "p-lautwert", "");
    let deckel = null, eingabe = 0;
    const reg = regler({
      label: "Lautstärke", cls: "p-lautregler", max: () => (deckel !== null ? deckel : 1), schritt: 0.05,
      beim: (v) => setText(wertText, prozent(v)),
      fertig: async (v) => {
        eingabe = Date.now();
        const r = await stell(id, "lautstaerke", Math.round(v * 100) / 100);
        eingabe = Date.now();
        if (r.ok && r.d.gedeckelt === true) {
          if (typeof r.d.lautstaerke === "number") { reg.setzen(r.d.lautstaerke); setText(wertText, prozent(r.d.lautstaerke)); }
          R().toast("Nachts höchstens " + prozent(r.d.lautstaerke != null ? r.d.lautstaerke : (deckel || 0)) + ".");
        } else if (!r.ok && !r.laeuft && !r.wartet) {
          eingabe = 0;
          R().medienNeu();
        }
      },
    });
    const marke = el("span", "p-marke");
    marke.hidden = true;
    marke.setAttribute("aria-hidden", "true");
    reg.spur.appendChild(marke);
    const hinweis = el("div", "p-marketext", "");
    hinweis.hidden = true;
    const zeile = el("div", "p-laut-zeile");
    zeile.appendChild(sym);
    zeile.appendChild(reg.el);
    zeile.appendChild(wertText);
    box.appendChild(zeile);
    box.appendChild(hinweis);
    return {
      el: box,
      update(m) {
        const k = kannVon(m);
        box.hidden = !(k.has("lautstaerke") && m.lautstaerke != null);
        deckel = typeof m.deckel === "number" ? m.deckel : null;
        marke.hidden = deckel === null;
        hinweis.hidden = deckel === null;
        if (deckel !== null) {
          marke.style.left = (deckel * 100).toFixed(1) + "%";
          setText(hinweis, "nachts max. " + prozent(deckel));
        }
        box.classList.toggle("nachts", deckel !== null);
        if (!reg.zieht() && Date.now() - eingabe > Z.eingabe && m.lautstaerke != null) {
          reg.setzen(m.lautstaerke);
          setText(wertText, prozent(m.lautstaerke));
        }
      },
    };
  }

  // --- Knoepfe ---------------------------------------------------------------------------------------------------------
  function knopf(befehl, symbol, label, cls) {
    const b = el("button", "m-knopf p-knopf " + (cls || ""));
    b.type = "button";
    b.dataset.befehl = befehl;
    b.setAttribute("aria-label", label);
    b.appendChild(R().symbol(symbol));
    return b;
  }
  function setSymbol(b, name) {
    if (b.dataset.symbol === name) return;
    b.dataset.symbol = name;
    const alt = b.querySelector("svg");
    const neu = R().symbol(name);
    if (alt) b.replaceChild(neu, alt); else b.appendChild(neu);
  }
  function gesetzt(id) {
    const e = erwartet.get(id);
    if (e && e.bis <= Date.now()) { erwartet.delete(id); return null; }
    return e || null;
  }

  // Zurueck, Play/Pause, Weiter - in der Kachel; im Vollbild dazu Zufall und Wiederholen
  function transport(id, voll) {
    const box = el("div", "m-knoepfe p-transport" + (voll ? " voll" : ""));
    const zu = voll ? knopf("zufall", "zufall", "Zufall", "p-schalter") : null;
    const zur = knopf("vorherige", "zurueck", "Vorheriger Titel", "p-seite");
    const pp = knopf("abspielen", "play", "Abspielen", "m-pp p-pp");
    const vor = knopf("naechste", "vor", "Nächster Titel", "p-seite");
    const wi = voll ? knopf("wiederholen", "wiederholen", "Wiederholen", "p-schalter") : null;
    let eins = null;
    if (wi) { eins = el("span", "p-eins", "1"); eins.setAttribute("aria-hidden", "true"); eins.hidden = true; wi.appendChild(eins); }
    for (const b of [zu, zur, pp, vor, wi]) if (b) box.appendChild(b);
    let cur = { id, z: "", m: null };
    const senden = (befehl, wert) => { R().befehl(id, befehl, wert).then((r) => { if (r && !r.laeuft) R().medienNeu(); }); };
    zur.addEventListener("click", () => senden("vorherige"));
    vor.addEventListener("click", () => senden("naechste"));
    pp.addEventListener("click", () => senden(pp.dataset.befehl));
    if (zu) zu.addEventListener("click", () => {
      const jetzt = zufallWert(cur.m);
      erwartet.set(id, Object.assign({}, gesetzt(id) || {}, { zufall: !jetzt, bis: Date.now() + Z.erwartet }));
      senden("zufall", !jetzt);
      baustein.update(cur.m, cur.z);
    });
    if (wi) wi.addEventListener("click", () => {
      const jetzt = wiederholenWert(cur.m) || "aus";
      const neu = WIEDERHOLEN[(WIEDERHOLEN.indexOf(jetzt) + 1) % WIEDERHOLEN.length];
      erwartet.set(id, Object.assign({}, gesetzt(id) || {}, { wiederholen: neu, bis: Date.now() + Z.erwartet }));
      senden("wiederholen", neu);
      baustein.update(cur.m, cur.z);
    });
    const baustein = {
      el: box,
      update(m, z) {
        cur = { id, z, m };
        const k = kannVon(m), f = m.funktionen || [];
        const spielt = SPIELT.includes(z);
        const ppBefehl = spielt ? "pausieren" : "abspielen";
        pp.dataset.befehl = ppBefehl;
        pp.setAttribute("aria-label", spielt ? "Pause" : "Abspielen");
        setSymbol(pp, spielt ? "pause" : "play");
        pp.hidden = !(f.includes("abspielen") || f.includes("pausieren"));
        pp.disabled = !f.includes(ppBefehl);               // z. B. nur Pause moeglich, der Player ist pausiert
        zur.hidden = !k.has("zurueck");
        vor.hidden = !k.has("weiter");
        if (zu) {
          zu.hidden = !k.has("zufall");
          const an = zufallWert(m) === true;
          zu.classList.toggle("an", an);
          zu.setAttribute("aria-pressed", an ? "true" : "false");
          zu.setAttribute("aria-label", "Zufall: " + (an ? "an" : "aus"));
        }
        if (wi) {
          wi.hidden = !k.has("wiederholen");
          const mo = wiederholenWert(m) || "aus";
          wi.dataset.modus = mo;
          wi.classList.toggle("an", mo !== "aus");
          wi.setAttribute("aria-label", "Wiederholen: " + WIEDERHOLEN_TEXT[mo]);
          eins.hidden = mo !== "titel";
        }
      },
    };
    return baustein;
  }
  const zufallWert = (m) => { const e = m && gesetzt(m.id); return e && typeof e.zufall === "boolean" ? e.zufall : (m ? m.zufall : null); };
  const wiederholenWert = (m) => { const e = m && gesetzt(m.id); return e && e.wiederholen ? e.wiederholen : (m ? m.wiederholen : null); };

  // --- Cover ---------------------------------------------------------------------------------------------------------------
  function cover(tag) {
    const c = el(tag || "div", "m-cover");
    c.appendChild(R().symbol("note"));
    let v = "";
    return {
      el: c,
      update(m) {
        if ((m.cover || "") === v) return;
        v = m.cover || "";
        const alt = c.querySelector(".m-bild");
        if (alt) alt.remove();
        if (!v) return;
        const img = el("img", "m-bild");
        img.alt = "";
        img.draggable = false;                              // 3191: kein Ziehen des Bildes (wuerde das Wischen abbrechen)
        img.decoding = "async";
        img.addEventListener("error", () => img.remove());
        img.src = "/api/medien/" + encodeURIComponent(m.id) + "/cover?v=" + v;
        c.appendChild(img);
      },
    };
  }

  // --- Karte in der Kachel -------------------------------------------------------------------------------------------------
  // 3191: auch fuer den eigenen Lautsprecher, wenn nichts laeuft (letzter Stand, Play setzt fort); ein Tipp oeffnet genau diesen Player
  const artVon = (z) => (z === "paused" ? "pausiert" : AKTIV.includes(z) ? "spielt" : "ruhig");
  function kachel(m, z) {
    const k = el("section", "medium gross p-kachel " + artVon(z));
    k.dataset.id = m.id;
    const cv = cover("button");
    cv.el.type = "button";
    cv.el.classList.add("p-oeffnen");
    cv.el.setAttribute("aria-label", "Player öffnen");
    cv.el.addEventListener("click", () => oeffnen("tipp", m.id));
    k.appendChild(cv.el);
    const info = el("div", "m-info");
    const kopf = el("div", "m-kopf");
    const name = el("span", "m-name", m.name), app = el("span", "m-app", "");
    kopf.appendChild(name);
    kopf.appendChild(app);
    info.appendChild(kopf);
    const texte = el("button", "m-texte p-oeffnen p-texte");
    texte.type = "button";
    texte.setAttribute("aria-label", "Player öffnen");
    const titel = el("div", "m-titel", ""), unter = el("div", "m-unter", "");
    texte.appendChild(titel);
    texte.appendChild(unter);
    texte.addEventListener("click", () => oeffnen("tipp", m.id));
    info.appendChild(texte);
    const sp = spulbalken(m.id, false), tr = transport(m.id, false), la = lautstaerke(m.id, false);
    info.appendChild(sp.el);
    info.appendChild(tr.el);
    info.appendChild(la.el);
    k.appendChild(info);
    const b = {
      el: k, id: m.id,
      update(mm, zz) {
        zz = zz || R().zustandVon(mm);
        const art = artVon(zz);
        for (const c of ["pausiert", "spielt", "ruhig"]) k.classList.toggle(c, c === art);
        k.setAttribute("aria-label", mm.name + ", " + (art === "ruhig" ? (R().zustandText(zz) || "bereit").toLowerCase() : art) + (mm.titel ? ", " + mm.titel : ""));
        cv.update(mm);
        setText(name, mm.name + (mm.eigen === true ? " · Dieses Display" : ""));   // 3191: der eigene Lautsprecher (Kopf wie im Entwurf)
        setText(app, mm.app || "");
        // aktiv ohne Titel: die App (z. B. Netflix); im Leerlauf ohne letzten Titel der Zustand ("Nichts läuft"), nicht die App
        setText(titel, mm.titel || (AKTIV.includes(zz) ? mm.app || (zz === "paused" ? "Pausiert" : "Läuft") : R().zustandText(zz) || "Nichts läuft"));
        const u = R().unter(mm);
        setText(unter, u);
        unter.hidden = !u;
        sp.update(mm);
        tr.update(mm, zz);
        la.update(mm);
      },
      tick: () => sp.tick(),
    };
    lebend.add(b);
    b.update(m, z);
    return k;
  }

  // --- Vollbild --------------------------------------------------------------------------------------------------------------
  const P = {
    offen: false, fest: false, id: "", beruehrt: Date.now(), gedimmt: false, versatz: [0, 0], richtung: [1, 1], naechster: 0,
    befehlN: null, inaktivSeit: 0, pauseSeit: 0, wischen: null, listeBewegt: 0, nadelLang: false, nadelTimer: 0, liste: "",
    stoebert: false, mitBib: false,
  };
  let V = null;     // DOM des Vollbilds

  function bauen() {
    const w = el("div", "player-voll");
    w.id = "player-voll";
    w.hidden = true;
    w.setAttribute("role", "dialog");
    w.setAttribute("aria-label", "Player");
    const innen = el("div", "pv-innen");
    const kopf = el("div", "pv-kopf");
    const ort = el("span", "pv-ort", "");
    const timer = el("span", "pv-timer", "");
    timer.hidden = true;
    const mikro = el("button", "p-mikro");
    mikro.type = "button";
    mikro.setAttribute("aria-label", "Sprechen");
    mikro.appendChild(R().symbol("mikro"));
    mikro.addEventListener("click", () => R().mikro());
    const nadel = el("button", "p-nadel");
    nadel.type = "button";
    nadel.appendChild(R().symbol("nadel"));
    nadel.appendChild(el("span", "p-nadel-text", "Fest"));
    const zu = el("button", "p-zu");
    zu.type = "button";
    zu.setAttribute("aria-label", "Player schließen");
    zu.appendChild(R().symbol("zu"));
    zu.appendChild(el("span", "p-zu-text", "Schließen"));
    kopf.appendChild(ort);
    kopf.appendChild(timer);
    kopf.appendChild(mikro);
    kopf.appendChild(nadel);
    kopf.appendChild(zu);
    innen.appendChild(kopf);
    const haupt = el("div", "pv-haupt");
    const cv = cover("div");
    cv.el.classList.add("pv-cover");
    const mitte = el("div", "pv-mitte");
    const titel = el("h2", "pv-titel", ""), kuenstler = el("div", "pv-kuenstler", ""), album = el("div", "pv-album", "");
    mitte.appendChild(titel);
    mitte.appendChild(kuenstler);
    mitte.appendChild(album);
    const sp = spulbalken("", true), tr = transport("", true), la = lautstaerke("", true);
    mitte.appendChild(sp.el);
    mitte.appendChild(tr.el);
    mitte.appendChild(la.el);
    const liste = el("aside", "pv-liste");
    liste.setAttribute("aria-label", "Als Nächstes");
    liste.appendChild(el("div", "titel pv-liste-titel", "Als Nächstes"));
    const zeilen = el("ul", "pv-zeilen");
    liste.appendChild(zeilen);
    // 3192: links "Jetzt laeuft" (Cover, Titel, Regler), rechts die Bibliothek; ohne Bibliothek (aelterer Server, Player ohne Music Assistant)
    // bleibt es bei Cover | Mitte | "Als Naechstes" (.pv-links ist dann display: contents)
    const links = el("div", "pv-links");
    links.appendChild(cv.el);
    links.appendChild(mitte);
    haupt.appendChild(links);
    haupt.appendChild(liste);
    const bib = window.RaumBib ? window.RaumBib.bauen() : null;
    if (bib) haupt.appendChild(bib.el);
    innen.appendChild(haupt);
    w.appendChild(innen);
    document.body.appendChild(w);
    if (bib) bib.bereit();                                                   // 3192: Suchfeld bei der Bildschirmtastatur anmelden (erst jetzt im Dokument)
    V = { w, innen, ort, timer, mikro, nadel, zu, cv, titel, kuenstler, album, mitte, liste, zeilen, sp, tr, la, bib, bausteine: null };
    // die Bausteine tragen die id des Players, den das Vollbild gerade zeigt: neu bauen, wenn sie wechselt
    V.bausteine = { id: "" };
    zu.addEventListener("click", () => schliessen("knopf"));
    nadelBinden(nadel);
    // jede Beruehrung (auch Scrollen und Tasten) setzt die Zeit zurueck und hebt das Abdunkeln auf
    for (const ev of ["pointerdown", "pointermove", "wheel", "keydown", "touchstart"]) w.addEventListener(ev, beruehrt, { passive: true, capture: true });
    keinMenue(w);                                                    // u. a. langes Druecken auf die Stecknadel (3219)
    liste.addEventListener("scroll", () => { P.listeBewegt = Date.now(); beruehrt(); }, { passive: true });
    wischenBinden(innen);
  }

  // 3219: Firefox meldet langes Druecken mit dem Finger (0,5 s still) als contextmenu und bricht den Finger danach ab (pointercancel,
  // touchcancel), wenn die Seite das Menue nicht verhindert. Dann kam das Festhalten der Stecknadel (0,7 s) nie, und wer vor dem
  // Wischen oder am Regler kurz verweilt, verlor den Zug. Ein Kontextmenue braucht der Player nirgends.
  function keinMenue(e) { e.addEventListener("contextmenu", (ev) => ev.preventDefault()); }

  function nadelBinden(nadel) {
    const fertig = () => { clearTimeout(P.nadelTimer); };
    nadel.addEventListener("pointerdown", () => {
      P.nadelLang = false;
      clearTimeout(P.nadelTimer);
      P.nadelTimer = setTimeout(() => { P.nadelLang = true; festSetzen(true); }, Z.lang);
    });
    for (const ev of ["pointerup", "pointerleave", "pointercancel"]) nadel.addEventListener(ev, fertig);
    nadel.addEventListener("click", (e) => {
      if (P.nadelLang) { P.nadelLang = false; return; }                // das lange Druecken hat schon festgehalten
      if (e.detail === 0) { festSetzen(!P.fest); return; }             // Tastatur: Enter/Leertaste schaltet um
      if (P.fest) festSetzen(false);                                    // Tipp loest
      else R().toast("Zum Festhalten lange auf die Stecknadel drücken.");
    });
  }

  // Wischen nach unten schliesst (nicht auf Reglern und nicht in der Liste, die selbst scrollt)
  function wischenBinden(innen) {
    innen.addEventListener("pointerdown", (e) => {
      if (e.button > 0 || e.target.closest(".p-regler, .pv-liste, .pv-bib, button")) { P.wischen = null; return; }
      P.wischen = { x: e.clientX, y: e.clientY, t: Date.now(), id: e.pointerId };
    });
    innen.addEventListener("pointerup", (e) => {
      const s = P.wischen;
      P.wischen = null;
      if (!s || s.id !== e.pointerId) return;
      const dx = e.clientX - s.x, dy = e.clientY - s.y;
      if (dy > WISCH_PX && dy > 1.5 * Math.abs(dx) && Date.now() - s.t < 1500) schliessen("wischen");
    });
    innen.addEventListener("pointercancel", () => { P.wischen = null; });
  }

  function beruehrt() {
    P.beruehrt = Date.now();
    if (P.gedimmt) { P.gedimmt = false; anwenden(); }
  }

  function festSetzen(an) {
    if (P.fest === an) return;
    P.fest = an;
    P.beruehrt = Date.now();
    P.pauseSeit = 0;
    P.gedimmt = false;
    if (!an) { P.versatz = [0, 0]; P.richtung = [1, 1]; }
    P.naechster = Date.now() + Z.versatz;
    try { if (an) sessionStorage.setItem(FEST_KEY, "1"); else sessionStorage.removeItem(FEST_KEY); } catch (e) { /* ohne Speicher: nach einem Neuladen nicht festgehalten */ }
    anwenden();
  }

  // id: dieser Player (Tipp auf seine Karte) - er wird zugleich der sichtbare im Karussell; ohne id der gerade sichtbare
  function oeffnen(grund, id) {
    if (id && letzte.some((m) => m.id === id)) { K.wahl = id; K.bis = Date.now() + Z.halten; }
    const m = aktuell();
    if (!m || !ansichtOk()) return false;                  // nichts zu zeigen: nicht oeffnen (und nichts festhalten)
    if (!P.offen) { P.offen = true; P.beruehrt = Date.now(); P.inaktivSeit = 0; P.pauseSeit = 0; P.stoebert = false; }
    K.wahl = m.id;                                         // offenes Vollbild haelt den Player fest (zaehlt wie Beruehrung)
    K.bis = Date.now() + Z.halten;
    anwenden();
    karussellAnwenden();
    return true;
  }
  function schliessen(grund) {
    const war = P.offen;
    P.offen = false;
    P.stoebert = false;
    if (window.RaumBib) window.RaumBib.zuruecksetzen();                     // 3192: Suche, Tastatur und Listen weg
    if (war && K.wahl) K.bis = Date.now() + Z.halten;      // danach noch Z.halten wie nach einer Beruehrung
    festSetzen(false);
    P.gedimmt = false;
    anwenden();
    return war && grund;
  }

  // --- Karussell (3191): EINE Quelle fuer den sichtbaren Player ------------------------------------------------------------
  // sichtbarId() bestimmt, welcher Player in der Kachel vorne steht; aktuell() (Vollbild, "Zeig den Player") nimmt genau ihn.
  // Reihenfolge stabil (app.js mOrdnen: eigener Lautsprecher zuerst, dann wie Saga sie liefert). Vorne steht nach vorrang(), ausser
  // man hat selbst gewischt/getippt (bis Z.halten nach der letzten Beruehrung) oder das Vollbild ist offen (dann nie ein Wechsel).
  let letzte = [];
  const K = { wahl: "", bis: 0, sichtbar: "", dom: null, zug: null, sperreKlick: 0, wischt: false, ausTimer: 0 };
  const spieltM = (m) => !!m && m.erreichbar && (SPIELT.includes(R().zustandVon(m)) || m.geduckt === true);
  // Vorrang: lokal spielt -> lokal (auch wenn andere spielen); sonst ein anderer, der spielt; sonst lokal (letzter Stand, Play
  // setzt fort). Ohne eigenen Lautsprecher (aeltere Saga ohne "eigen"): spielt vor pausiert vor dem ersten erreichbaren.
  function vorrang(liste) {
    const da = liste.filter((m) => m.erreichbar);
    const lokal = da.find((m) => m.eigen === true) || null;
    if (lokal && spieltM(lokal)) return lokal.id;
    const anderer = da.find((m) => m !== lokal && spieltM(m));
    if (anderer) return anderer.id;
    if (lokal) return lokal.id;
    const pause = da.find((m) => R().zustandVon(m) === "paused");
    const m = pause || da[0] || liste[0];
    return m ? m.id : "";
  }
  function sichtbarId() {
    const da = (id) => !!id && letzte.some((m) => m.id === id);
    if (P.offen) {                                         // offenes Vollbild: der Player bleibt stehen (auch nach einem Neuladen)
      if (!da(K.wahl)) K.wahl = da(K.sichtbar) ? K.sichtbar : vorrang(letzte);
      K.bis = Date.now() + Z.halten;
      return K.wahl;
    }
    if (da(K.wahl) && Date.now() < K.bis) return K.wahl;
    K.wahl = "";
    return vorrang(letzte);
  }
  // Der Player, den das Vollbild zeigt: der sichtbare der Kachel (nur, wenn er erreichbar ist), sonst keiner
  function aktuell() {
    const id = sichtbarId();
    const m = letzte.find((x) => x.id === id) || null;
    return m && m.erreichbar ? m : null;
  }

  function ansichtOk() { const s = R().zustand(); return !!s && s.ansicht === "ruhe"; }

  function anwenden() {
    if (!V) return;
    const m = aktuell();
    const sichtbar = P.offen && ansichtOk() && !!m && !R().nachlesen();
    V.w.hidden = !P.offen || !ansichtOk() || !m;
    V.w.classList.toggle("pv-verdeckt", P.offen && !sichtbar);
    V.w.classList.toggle("fest", P.fest);
    V.w.classList.toggle("gedimmt", P.gedimmt);
    V.w.dataset.fest = P.fest ? "1" : "0";
    V.innen.style.transform = P.fest && (P.versatz[0] || P.versatz[1]) ? "translate(" + P.versatz[0] + "px," + P.versatz[1] + "px)" : "";
    V.mikro.hidden = !R().mikroBereit();
    V.nadel.classList.toggle("an", P.fest);
    V.nadel.setAttribute("aria-pressed", P.fest ? "true" : "false");
    V.nadel.setAttribute("aria-label", P.fest ? "Vollbild festgehalten – tippen zum Lösen" : "Vollbild festhalten – lange drücken");
    if (m && P.offen) vollAktualisieren(m);
  }

  function vollAktualisieren(m) {
    const z = R().zustandVon(m);
    if (V.bausteine.id !== m.id && zuege > 0) return;   // nie einen Regler unter dem Finger austauschen (sein Loslassen ginge verloren)
    if (V.bausteine.id !== m.id) {                   // anderer Player: Reglern und Knoepfen die neue id geben
      V.bausteine.id = m.id;
      const alt = { sp: V.sp, tr: V.tr, la: V.la };
      V.sp = spulbalken(m.id, true);
      V.tr = transport(m.id, true);
      V.la = lautstaerke(m.id, true);
      V.mitte.replaceChild(V.sp.el, alt.sp.el);
      V.mitte.replaceChild(V.tr.el, alt.tr.el);
      V.mitte.replaceChild(V.la.el, alt.la.el);
    }
    V.cv.update(m);
    setText(V.ort, m.name + (m.app ? " · " + m.app : ""));
    setText(V.titel, m.titel || m.app || (SPIELT.includes(z) ? "Läuft" : AKTIV.includes(z) ? "Pausiert" : "Nichts läuft"));
    const u = R().unter(m);
    setText(V.kuenstler, u);
    V.kuenstler.hidden = !u;
    const alb = m.serie ? "" : (m.album && m.album !== u ? m.album : "");
    setText(V.album, alb);
    V.album.hidden = !alb;
    V.sp.update(m);
    V.tr.update(m, z);
    V.la.update(m);
    V.w.classList.toggle("pausiert", z === "paused");
    V.w.classList.toggle("leer", !AKTIV.includes(z));
    P.mitBib = !!(V.bib && window.RaumBib && window.RaumBib.zeigen(m));      // 3192: Bibliothek statt der "Als Naechstes"-Spalte
    V.w.classList.toggle("mit-bib", P.mitBib);
    listeZeichnen(m);
    timerZeichnen();
  }

  // "Als Naechstes": nur lesen (kein Sprung - ueber Home Assistant gibt es ihn nicht); leer -> ganze Spalte weg
  function listeZeichnen(m) {
    const l = Array.isArray(m.als_naechstes) ? m.als_naechstes : [];
    V.liste.hidden = !l.length || P.mitBib;
    V.w.classList.toggle("ohne-liste", !l.length);
    const marke = JSON.stringify(l);
    if (marke === P.liste || Date.now() - P.listeBewegt < 600) return;      // nicht unter dem Finger neu bauen
    P.liste = marke;
    R().leeren(V.zeilen);
    for (const x of l) {
      const li = el("li", "pv-zeile");
      const kachel = el("span", "pv-zeile-bild");
      kachel.appendChild(R().symbol("note"));
      const t = el("span", "pv-zeile-text");
      t.appendChild(el("span", "pv-zeile-titel", x.titel));
      if (x.kuenstler) t.appendChild(el("span", "pv-zeile-kuenstler", x.kuenstler));
      li.appendChild(kachel);
      li.appendChild(t);
      V.zeilen.appendChild(li);
    }
  }

  function timerZeichnen() {
    const s = R().zustand(), tl = (s && s.timer) || [];
    const t = R().jetzt().getTime() / 1000;
    const text = tl.length ? "Timer " + tl.map((x) => { const r = Math.max(0, Math.round((x.ende || 0) - t)); return Math.floor(r / 60) + ":" + String(r % 60).padStart(2, "0"); }).join(" · ") : "";
    V.timer.hidden = !tl.length;
    setText(V.timer, text);
  }

  // --- Takt: Auto-Zurueck, Festhalten, Einbrennschutz ---------------------------------------------------------------
  function tick() {
    if (zuege > 0 && !document.querySelector(".p-regler.zieht")) zuege = 0;   // Regler beim Ziehen entfernt: kein ewiges "zieht" (Auto-Zurueck)
    for (const b of lebend) { if (!b.el.isConnected) lebend.delete(b); else if (b.tick) b.tick(); }
    karussellAnwenden();                                          // Haltezeit abgelaufen: wieder nach Vorrang
    if (!V || !P.offen) return;
    if (V.sp) V.sp.tick();
    if (window.RaumBib) window.RaumBib.tick();
    const jetzt = Date.now(), m = aktuell();
    const bedeckt = R().nachlesen() || R().sprachePhase() !== "ruhe" || R().ueberlagert();
    const gescrollt = jetzt - P.listeBewegt < 600;
    // Wake Word, Timer-Ansage, Rezept und Menues liegen drueber: waehrenddessen laeuft keine Zeit, danach beginnt sie neu
    if (bedeckt || zuege > 0 || gescrollt) P.beruehrt = jetzt;
    V.w.classList.toggle("pv-verdeckt", R().nachlesen());
    if (!m || !ansichtOk()) { schliessen("ansicht"); return; }
    const spielt = AKTIV.includes(R().zustandVon(m));
    if (!P.fest) {
      // 3192: wer in der Bibliothek blaettert (Tippen, Scrollen, Suchen), hat mehr Zeit; ohne Blaettern gilt wie bisher spielt/ruhe
      const grenze = SPIELT.includes(R().zustandVon(m)) ? Z.spielt : Z.ruhe;
      if (jetzt - P.beruehrt > (P.stoebert ? Math.max(grenze, Z.stoebern) : grenze)) schliessen("zeit");
      return;
    }
    // festgehalten: endet, wenn die Musik endet (weder spielt noch pausiert, laenger als Z.ende)
    if (spielt) P.inaktivSeit = 0;
    else if (!P.inaktivSeit) P.inaktivSeit = jetzt;
    else if (jetzt - P.inaktivSeit > Z.ende) { schliessen("ende"); return; }
    // ... und nach langer Pause (Z.pause am Stueck; jedes Weiterspielen setzt die Zeit zurueck)
    if (R().zustandVon(m) !== "paused") P.pauseSeit = 0;
    else if (!P.pauseSeit) P.pauseSeit = jetzt;
    else if (jetzt - P.pauseSeit > Z.pause) { schliessen("pause"); return; }
    let neu = false;
    if (jetzt >= P.naechster) {                                   // Einbrennschutz: kleiner Schritt, hoechstens +-VERSATZ_MAX
      P.naechster = jetzt + Z.versatz;
      for (const a of [0, 1]) {
        const schritt = SCHRITT_MIN + Math.floor(Math.random() * (SCHRITT_MAX - SCHRITT_MIN + 1));
        let v = P.versatz[a] + P.richtung[a] * schritt;
        if (Math.abs(v) > VERSATZ_MAX) { P.richtung[a] *= -1; v = P.versatz[a] + P.richtung[a] * schritt; }
        P.versatz[a] = klemme(v, -VERSATZ_MAX, VERSATZ_MAX);
      }
      neu = true;
    }
    if (!P.gedimmt && jetzt - P.beruehrt > Z.dimm) { P.gedimmt = true; neu = true; }
    if (neu) anwenden();
    timerZeichnen();
  }

  // --- Karussell: Aufbau, Wischen, Pfeile, Punkte (3191) --------------------------------------------------------------------
  // Alle Player nebeneinander auf einer Bahn, das Fenster zeigt genau einen. Verdeckte Karten sind unsichtbar (nicht fokussierbar,
  // nicht vorgelesen); beim Ziehen und Gleiten sieht man die Nachbarn. Mit einem Player: keine Punkte, keine Pfeile.
  function karussell(box, liste, karte) {
    R().leeren(box);
    clearTimeout(K.ausTimer);
    if (!liste.length) { K.dom = null; K.wischt = false; K.zug = null; return; }     // keine Player: nichts bauen (Kachel ist verborgen)
    const fenster = el("div", "p-fenster");
    fenster.setAttribute("role", "region");
    fenster.setAttribute("aria-roledescription", "Karussell");
    fenster.setAttribute("aria-label", "Player");
    const bahn = el("div", "p-bahn ohne-anim");
    const folien = liste.map((m, i) => {
      const f = el("div", "p-folie");
      f.dataset.id = m.id;
      f.setAttribute("role", "group");
      f.setAttribute("aria-roledescription", "Player");
      f.setAttribute("aria-label", (i + 1) + " von " + liste.length + ": " + m.name);
      f.appendChild(karte(m));
      bahn.appendChild(f);
      return f;
    });
    fenster.appendChild(bahn);
    box.appendChild(fenster);
    const d = { fenster, bahn, folien, ids: liste.map((m) => m.id), namen: liste.map((m) => m.name), index: -1, nav: null };
    if (liste.length > 1) {
      const nav = el("div", "p-nav");
      const pfeil = (richtung, symbol) => {
        const b = el("button", "p-pfeil");
        b.type = "button";
        b.dataset.richtung = String(richtung);
        b.appendChild(R().symbol(symbol));
        b.addEventListener("click", () => { beruehrtK(); wechseln(richtung); });
        return b;
      };
      d.zur = pfeil(-1, "links");
      d.vor = pfeil(1, "rechts");
      const mitte = el("div", "p-mitte");
      d.punkte = el("div", "p-punkte");
      d.punkte.setAttribute("role", "img");
      for (let i = 0; i < liste.length; i++) { const p = el("span", "p-punkt"); p.setAttribute("aria-hidden", "true"); d.punkte.appendChild(p); }
      d.hinweis = el("span", "p-hinweis", "");
      d.hinweis.hidden = true;
      mitte.appendChild(d.punkte);
      mitte.appendChild(d.hinweis);
      // Vorleser: nur ein Wechsel der Karte wird angesagt (Wischen, Pfeil, Ablauf der Haltezeit) - nicht jeder neue /zustand
      d.ansage = el("span", "nur-sr", "");
      d.ansage.setAttribute("aria-live", "polite");
      mitte.appendChild(d.ansage);
      nav.appendChild(d.zur);
      nav.appendChild(mitte);
      nav.appendChild(d.vor);
      nav.addEventListener("pointerdown", beruehrtK, { passive: true });
      keinMenue(nav);
      box.appendChild(nav);
      d.nav = nav;
    }
    wischBinden(d);                                          // auch mit einem Player: ein Zug federt zurueck und loest keinen Tipp aus
    fenster.addEventListener("pointerdown", beruehrtK, { passive: true, capture: true });
    keinMenue(fenster);                                      // 3219: Verweilen vor dem Wischen bzw. am Regler bricht nichts ab
    K.dom = d;
    K.wischt = false;
    K.zug = null;
    karussellAnwenden(true);
  }

  // jede Beruehrung im Karussell haelt den sichtbaren Player fest (Z.halten ab jetzt) - nichts springt unter dem Finger weg
  function beruehrtK() {
    if (K.sichtbar && !P.offen) { K.wahl = K.sichtbar; K.bis = Date.now() + Z.halten; }
  }
  function wechseln(schritt) {
    const d = K.dom;
    if (!d || d.ids.length < 2) return;
    const n = d.ids.length, i = Math.max(0, d.ids.indexOf(K.sichtbar));
    K.wahl = d.ids[(i + schritt + n) % n];
    K.bis = Date.now() + Z.halten;
    karussellAnwenden();
  }
  function bahnSetzen(d, i, dx, sofort) {
    d.bahn.classList.toggle("ohne-anim", !!sofort);
    d.bahn.style.transform = dx ? "translateX(calc(" + (-100 * i) + "% + " + Math.round(dx) + "px))" : "translateX(" + (-100 * i) + "%)";
    // nach einem Sprung ohne Gleiten (Aufbau) gilt fuer die naechste Bewegung wieder das Gleiten aus style.css
    if (sofort && !K.wischt) requestAnimationFrame(() => requestAnimationFrame(() => { if (!K.wischt) d.bahn.classList.remove("ohne-anim"); }));
  }
  // nur die sichtbare Karte bleibt sichtbar; beim Ziehen und waehrend des Gleitens (Z.gleiten) alle, danach nur noch sie
  function folienZeigen(d, i, sofort) {
    clearTimeout(K.ausTimer);
    d.folien.forEach((f, j) => f.classList.toggle("p-aus", sofort && j !== i));
    if (!sofort && !K.wischt) K.ausTimer = setTimeout(() => { if (K.dom === d && !K.wischt) d.folien.forEach((f, j) => f.classList.toggle("p-aus", j !== d.index)); }, Z.gleiten + 60);
  }
  function karussellAnwenden(sofort) {
    const d = K.dom;
    if (!d || !d.fenster.isConnected) return;
    // Zug ohne Ende (Fenster neu gebaut, Loslassen verpasst): nie dauerhaft "wischt" - und die Bahn zurueck an ihre Stelle
    const zurueck = K.wischt && !K.zug;
    if (zurueck) K.wischt = false;
    const id = sichtbarId();
    let i = d.ids.indexOf(id);
    if (i < 0) i = Math.max(0, d.ids.indexOf(K.sichtbar));
    K.sichtbar = d.ids[i] || "";
    if (K.wischt) return;                                    // unter dem Finger: erst nach dem Loslassen
    if (i !== d.index || sofort || zurueck) {
      const ohne = sofort || d.index < 0;
      d.index = i;
      bahnSetzen(d, i, 0, ohne);
      folienZeigen(d, i, ohne);
      if (d.nav) {
        const n = d.ids.length;
        [...d.punkte.children].forEach((p, j) => p.classList.toggle("an", j === i));
        d.punkte.setAttribute("aria-label", "Player " + (i + 1) + " von " + n + ": " + d.namen[i]);
        d.zur.setAttribute("aria-label", "Vorheriger Player: " + d.namen[(i - 1 + n) % n]);
        d.vor.setAttribute("aria-label", "Nächster Player: " + d.namen[(i + 1) % n]);
        if (!ohne) setText(d.ansage, "Player " + (i + 1) + " von " + n + ": " + d.namen[i]);
      }
    }
    if (d.nav) {                                             // ein anderer spielt, ist aber nicht vorne: kurzer Hinweis neben den Punkten
      const auch = letzte.find((m) => m.id !== K.sichtbar && d.ids.includes(m.id) && spieltM(m));
      const t = auch ? auch.name + " läuft auch" : "";
      setText(d.hinweis, t);
      d.hinweis.hidden = !t;
    }
  }
  // Wischen nach links/rechts: die Bahn folgt dem Finger; ab QUER_MIN px (bzw. 15 % der Breite) der naechste Player. Senkrecht
  // scrollt der Browser (touch-action: pan-y). Nicht auf Reglern (die ziehen selbst). Nach einem Wisch kein Klick (Cover/Titel).
  function wischBinden(d) {
    const f = d.fenster;
    f.addEventListener("pointerdown", (e) => {
      if (K.zug && K.zug.quer && !e.isPrimary) return;       // zweiter Finger waehrend des Wischens: es zaehlt der erste Zug
      if (e.button > 0 || e.target.closest(".p-regler")) { K.zug = null; return; }
      if (zuege > 0) return;                                 // 3224: ein Regler wird gezogen - ein zweiter Finger wischt nicht (Wert bliebe sonst nicht stehen)
      K.zug = { x: e.clientX, y: e.clientY, id: e.pointerId, quer: false, dx: 0 };
    });
    f.addEventListener("pointermove", (e) => {
      const z = K.zug;
      if (!z || z.id !== e.pointerId || K.dom !== d) return;
      const dx = e.clientX - z.x, dy = e.clientY - z.y;
      if (!z.quer) {
        if (Math.abs(dx) > QUER_PX && Math.abs(dx) > Math.abs(dy)) {
          z.quer = true;
          K.wischt = true;
          try { f.setPointerCapture(e.pointerId); } catch (x) { /* ohne Capture: Loslassen ausserhalb bricht ab (pointercancel/leave) */ }
          folienZeigen(d, d.index, false);
        } else if (Math.abs(dy) > QUER_PX) { K.zug = null; return; } else return;
      }
      z.dx = dx;
      // ohne Nachbarn auf dieser Seite (Rand, ein Player) federt die Bahn nur ein Stueck mit
      const rand = d.ids.length < 2 || (d.index === 0 && dx > 0) || (d.index === d.ids.length - 1 && dx < 0);
      bahnSetzen(d, d.index, rand ? dx * 0.3 : dx, true);
    });
    const ende = (e, abbruch) => {
      const z = K.zug;
      if (!z || z.id !== e.pointerId) return;
      K.zug = null;
      if (!z.quer) return;
      K.wischt = false;
      K.sperreKlick = Date.now() + 400;
      beruehrtK();
      const ziel = d.index + (z.dx < 0 ? 1 : -1);                // Wischen geht nicht rundum (die Pfeile schon)
      if (!abbruch && ziel >= 0 && ziel < d.ids.length && Math.abs(z.dx) >= Math.max(QUER_MIN, f.clientWidth * 0.15)) wechseln(z.dx < 0 ? 1 : -1);
      else if (K.dom === d && d.index >= 0) {                 // zu kurz: zurueck an die Stelle (mit Gleiten)
        bahnSetzen(d, d.index, 0, false);
        folienZeigen(d, d.index, false);
      }
    };
    f.addEventListener("pointerup", (e) => ende(e, false));
    f.addEventListener("pointercancel", (e) => ende(e, true));
    // 3219: nur wenn das Fenster selbst den Finger verliert (nach pointerup schon erledigt: K.zug ist leer). Bei Touch haelt der Browser
    // den Finger zuerst implizit am getroffenen Element (Titel, Cover, Knopf); setPointerCapture(f) nimmt ihn diesem ab, und dessen
    // lostpointercapture steigt bis zum Fenster auf - das ist kein Abbruch (sonst blieb jedes echte Wischen nach dem ersten Schritt stehen).
    f.addEventListener("lostpointercapture", (e) => { if (e.target === f) ende(e, true); });
    f.addEventListener("dragstart", (e) => e.preventDefault());              // kein Ziehen von Bild oder Text statt des Wischens
    f.addEventListener("click", (e) => { if (Date.now() < K.sperreKlick) { e.stopPropagation(); e.preventDefault(); } }, true);
  }

  // --- Anbindung an app.js ---------------------------------------------------------------------------------------------
  function patch(liste) {
    letzte = liste;
    for (const b of [...lebend]) {
      if (!b.el.isConnected) { lebend.delete(b); continue; }
      const m = liste.find((x) => x.id === b.id);
      if (m) b.update(m);
    }
    if (P.offen) {
      // der Player des Vollbilds ist weg (nicht mehr freigegeben) oder nicht erreichbar: zu, nie still auf einen anderen wechseln
      if ((K.wahl && !liste.some((x) => x.id === K.wahl)) || !aktuell()) schliessen("leer"); else anwenden();
    }
    karussellAnwenden();
  }

  function zeichnen(s) {
    if (!V) return;
    const n = s.player_befehl && typeof s.player_befehl.n === "number" ? s.player_befehl.n : 0;
    if (P.befehlN === null) {
      P.befehlN = n;
      try {                                                       // nach einem Neuladen (Update) das Festhalten wiederherstellen
        if (sessionStorage.getItem(FEST_KEY) === "1" && s.ansicht === "ruhe") { P.offen = true; P.fest = true; P.beruehrt = Date.now(); P.naechster = Date.now() + Z.versatz; }
      } catch (e) { /* nichts gemerkt */ }
    } else if (n !== P.befehlN) {
      P.befehlN = n;
      const a = s.player_befehl.aktion;
      if (a === "zeigen") oeffnen("sprache");
      else if (a === "schliessen") schliessen("sprache");
      else if (a === "festhalten") { if (oeffnen("sprache")) festSetzen(true); }
    }
    if (P.offen && s.ansicht !== "ruhe") schliessen("ansicht");
    else anwenden();
  }

  function start() { bauen(); }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start); else start();

  window.RaumPlayer = {
    kachel, karussell, patch, zeichnen, tick, vorrang,
    oeffnen: (id) => oeffnen("tipp", id),
    haelt: () => zuege > 0 || K.wischt,
    // 3192: die Bibliothek wird bedient (Tippen, Scrollen, Suchen): Zeit bis zur Rueckkehr verlaengern, Abdunkeln aufheben
    stoebern: () => { P.stoebert = true; beruehrt(); },
    neuZeichnen: () => { if (P.offen) anwenden(); },
    zeiten: Z,
    stand: () => ({ offen: P.offen, mitBib: P.mitBib, stoebert: P.stoebert, fest: P.fest, gedimmt: P.gedimmt, versatz: P.versatz.slice(), zuege, sichtbar: K.sichtbar,
      wahl: K.wahl, halten: K.wahl ? Math.max(0, K.bis - Date.now()) : 0, klickSperre: Math.max(0, K.sperreKlick - Date.now()), vollbild: P.offen && V ? V.bausteine.id : "" }),
  };
})();
