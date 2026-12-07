/* Bibliothek in der Vollansicht des Players (Bugs-DB 3192): Reiter Playlists, Alben, Kuenstler, Titel und "Als Naechstes", Suche, Drill-down
 * (Kuenstler -> Alben -> Titel, mit Zurueck). Alles kommt ueber den lokalen Dienst von Saga (POST /api/bibliothek, /api/bibliothek_suche,
 * /api/bibliothek_spielen, GET /api/bibliothek/<id>/bild): die Seite kennt nur Kennungen (k) aus Antworten von Saga, nie eine Adresse,
 * eine Entitaet oder eine id von Home Assistant. Alle Texte kommen als Text (textContent), nie als HTML.
 *
 * Touch (Firefox-Kiosk, Finger): Scrollen darf nie abspielen. Es gibt kein eigenes Wischen und kein Pointer-Capture: die Liste scrollt
 * der Browser (touch-action: pan-y), gespielt wird nur ueber "click" - und nur, wenn der Finger zwischen Aufsetzen und Loslassen nicht
 * gewandert ist, die Liste dabei nicht gescrollt hat und der Finger nicht eine auslaufende Scrollbewegung angehalten hat. Das Menue nach
 * 0,5 s Stillhalten (contextmenu) wird verhindert (3219). Lange Listen: nur die sichtbaren Zeilen (plus Puffer) stehen im DOM, Cover
 * werden erst nach kurzer Verzoegerung geladen und nur, wenn die Zeile dann noch da ist. */
"use strict";
(function () {
  const R = () => window.RaumApp;
  const el = (t, c, x) => R().el(t, c, x);

  // Zeiten und Grenzen - veraenderbar, damit die Tests sie kuerzen koennen; im Betrieb unveraendert.
  const Z = {
    suche: 450,         // so lange nach der letzten Eingabe wird gesucht
    tippPx: 12,         // Finger weiter als das gewandert: kein Tipp
    tippMs: 1500,       // laenger gedrueckt: kein Tipp
    scrollPx: 4,        // Liste dabei weiter gescrollt: kein Tipp
    fling: 160,         // der Finger setzt auf, waehrend die Liste noch scrollt (letztes Scrollen so kurz her): er bremst nur
    cache: 60000,       // eine geladene Liste so lange wiederverwenden
    neu: 15000,         // nicht erreichbar: so lange bis zum naechsten Versuch (solange das Vollbild offen ist)
    tastatur: 90000,    // Bildschirmtastatur ohne Eingabe: so lange offen
    bild: 120,          // Cover erst nach so langer Zeit laden (schnelles Scrollen laedt nichts)
    gesperrt: 700,      // derselbe Eintrag nach einem Tipp so lange nicht erneut
  };
  // ZEILE_H: Mindesthoehe einer Zeile; ZEILE_LUECKE: Abstand zwischen Zeilen; ZEILE_LUFT: Platz ueber und unter dem Text einer Zeile.
  // Die Hoehe von Titel (zwei Zeilen) und Untertitel wird gemessen (Messkachel .pb-mass), sie haengt von Theme, Schrift und Bildhoehe ab (3245).
  const KACHEL_MIN = 220, LUECKE = 16, ZEILE_H = 92, ZEILE_LUECKE = 8, ZEILE_LUFT = 6, PUFFER = 2, CACHE_MAX = 30;
  const MESS_TEXT = "Mg ".repeat(80);
  const ARTEN = { playlist: "Playlist", album: "Album", artist: "Künstler", track: "Titel" };
  const TAB_TEXT = { playlists: "Playlists", albums: "Alben", artists: "Künstler", tracks: "Titel", next: "Als Nächstes" };
  const SUCHE_MIN = 2;

  let S = null;          // Zustand des Players, dessen Bibliothek gerade offen ist
  let V = null;          // DOM
  let virt = null;       // die laufende virtuelle Liste
  let gesperrt = new Map();

  const neu = (id) => ({ id, status: "leer", ordner: [], tab: "", stack: [], q: "", seq: 0, fehler: "", fehlerAm: 0, naechste: [],
    naechsteMarke: "", cache: new Map(), eingabe: 0, suchTimer: 0, marke: "", ansichtMarke: "" });
  function setText(e, t) { if (e.textContent !== t) e.textContent = t; }
  const stoebern = () => { if (window.RaumPlayer && window.RaumPlayer.stoebern) window.RaumPlayer.stoebern(); };

  // --- Anfragen --------------------------------------------------------------------------------------------------------------
  async function holen(k) {
    const hit = S.cache.get(k);
    if (hit && Date.now() - hit.t < Z.cache) return { ok: true, d: hit.d };
    const r = await R().post("/api/bibliothek", { id: S.id, k });
    if (r.ok && r.d && Array.isArray(r.d.eintraege)) {
      if (S.cache.size >= CACHE_MAX) S.cache.delete(S.cache.keys().next().value);
      S.cache.set(k, { t: Date.now(), d: r.d });
      return { ok: true, d: r.d };
    }
    return { ok: false, status: r.status, d: r.d || {} };
  }

  async function ordnerLaden() {
    const s = S, n = ++s.seq;
    s.status = "laedt";
    zeichnen();
    const r = await R().post("/api/bibliothek", { id: s.id });
    if (S !== s || n !== s.seq) return;
    if (r.ok && r.d && Array.isArray(r.d.ordner)) {
      s.ordner = r.d.ordner;
      s.status = "ok";
      if (!s.tab || (s.tab !== "next" && !s.ordner.some((o) => o.art === s.tab))) {
        s.tab = s.ordner.length ? s.ordner[0].art : "next";
        s.stack = [];
      }
      zeichnen();
      if (!s.stack.length) tabAnzeigen();
      return;
    }
    if (r.status === 404 && r.d && r.d.keine) s.status = "keine";           // aelterer Server o. ae.: still ausblenden, keine Meldung
    else { s.status = "fehler"; s.fehler = (r.d && r.d.fehler) || "Die Bibliothek ist gerade nicht erreichbar."; s.fehlerAm = Date.now(); }
    zeichnen();
    if (window.RaumPlayer && window.RaumPlayer.neuZeichnen) window.RaumPlayer.neuZeichnen();
  }

  // Eine Ansicht (Eintrag des Stapels) laden: { art: "k"|"suche"|"next", k, titel, q, status, d, text, scroll }
  async function ansichtLaden(v) {
    const s = S, n = ++s.seq;
    if (v.art === "next") { v.status = "ok"; zeichnen(); return; }
    v.status = "laedt";
    zeichnen();
    let r;
    if (v.art === "suche") {
      const x = await R().post("/api/bibliothek_suche", { id: s.id, q: v.q });
      r = x.ok && x.d && Array.isArray(x.d.eintraege) ? { ok: true, d: x.d } : { ok: false, status: x.status, d: x.d || {} };
    } else {
      r = await holen(v.k);
    }
    if (S !== s || n !== s.seq) return;
    if (r.ok) { v.status = "ok"; v.d = r.d; zeichnen(); return; }
    if (r.status === 410) {                                               // die Erlaubnis bei Saga ist abgelaufen: Reiter neu laden
      s.cache.clear();
      R().toast("Die Liste war abgelaufen – ich lade sie neu.");
      s.stack = [];
      ordnerLaden();
      return;
    }
    if (r.status === 404 && r.d && r.d.keine) { s.status = "keine"; zeichnen(); if (window.RaumPlayer && window.RaumPlayer.neuZeichnen) window.RaumPlayer.neuZeichnen(); return; }
    v.status = "fehler";
    v.text = r.status === 429 ? "Zu viele Anfragen – bitte kurz warten." : (r.d && r.d.fehler) || "Das hat nicht geklappt.";
    zeichnen();
  }

  const aktuell = () => (S && S.stack.length ? S.stack[S.stack.length - 1] : null);

  function tabAnzeigen() {
    S.stack = [];
    if (S.tab === "next") { S.stack = [{ art: "next", titel: TAB_TEXT.next, status: "ok" }]; zeichnen(); return; }
    const o = S.ordner.find((x) => x.art === S.tab);
    if (!o) { zeichnen(); return; }
    const v = { art: "k", k: o.k, titel: o.titel, status: "laedt", wurzel: true };
    S.stack = [v];
    ansichtLaden(v);
  }

  function tabWaehlen(art) {
    if (!S) return;
    suchfeldLeeren();
    S.q = "";
    S.tab = art;
    tabAnzeigen();
  }

  function oeffnenE(e) {
    const v = aktuell();
    if (v) v.scroll = V.fenster.scrollTop;
    const neuV = { art: "k", k: e.k, titel: e.titel, status: "laedt", unter: e.art };
    S.stack.push(neuV);
    ansichtLaden(neuV);
  }

  function zurueck() {
    if (!S || S.stack.length < 2) return;
    S.stack.pop();
    const v = aktuell();
    if (v.art === "k" && (v.status !== "ok" || !S.cache.has(v.k) || Date.now() - S.cache.get(v.k).t >= Z.cache)) ansichtLaden(v);
    else zeichnen();
  }

  // --- Suche -----------------------------------------------------------------------------------------------------------------
  const sucheText = () => (V && V.feld ? V.feld.wert.replace(/\s+/g, " ").trim() : "");
  function suchfeldLeeren() { if (V && V.feld && V.feld.wert) V.feld.leeren(); }
  function sucheGeaendert() {
    if (!S) return;
    S.eingabe = Date.now();
    const q = sucheText();
    V.leer.hidden = !V.feld.wert;
    if (q === S.q) return;
    S.q = q;
    clearTimeout(S.suchTimer);
    S.suchTimer = setTimeout(suchen, Z.suche);
    stoebern();
  }
  function suchen() {
    if (!S) return;
    clearTimeout(S.suchTimer);
    const q = sucheText();
    if (q.length < SUCHE_MIN) {
      if (S.stack.length && S.stack[0].art === "suche") { S.stack = []; tabAnzeigen(); }
      return;
    }
    const alt = S.stack[0];
    if (alt && alt.art === "suche" && alt.q === q && alt.status !== "fehler") return;      // dieselbe Suche steht schon da (z. B. "Fertig" nach der Pause)
    const v = { art: "suche", titel: "Suche", q, status: "laedt" };
    S.stack = [v];
    ansichtLaden(v);
  }

  // --- Spielen ---------------------------------------------------------------------------------------------------------------
  async function spielen(e, enqueue) {
    const key = e.k + ":" + enqueue, jetzt = Date.now();
    if ((gesperrt.get(key) || 0) > jetzt) return;
    gesperrt.set(key, jetzt + Z.gesperrt);
    stoebern();
    const s = S;
    const r = await R().post("/api/bibliothek_spielen", { id: s.id, k: e.k, enqueue });
    if (r.ok) { R().toast((enqueue === "next" ? "Als Nächstes: " : "Spielt: ") + e.titel); return; }
    if (r.status === 410) {
      R().toast("Die Liste war abgelaufen – bitte noch einmal tippen.");
      if (S === s) { s.cache.clear(); s.stack = []; ordnerLaden(); }
      return;
    }
    if (r.status === 409 && r.d && r.d.fehler === "Läuft schon.") return;
    R().toast((r.d && r.d.fehler) || "Nicht möglich.");
  }

  // --- Tipp: nur ein sauberer Tipp ist eine Eingabe ----------------------------------------------------------------------------
  // pointerdown merkt Ort, Zeit und Scrollstand; click zaehlt nur, wenn nichts davon auf Scrollen deutet.
  let finger = null, letztesScrollen = 0, ohneScrollen = 0, tippLog = "";   // ohneScrollen: bis dahin zaehlt ein scroll-Ereignis nicht (wir haben selbst gescrollt)
  function tippBinden(box) {
    box.addEventListener("pointerdown", (ev) => {
      if (ev.button > 0) return;
      finger = { x: ev.clientX, y: ev.clientY, t: Date.now(), st: V.fenster.scrollTop, id: ev.pointerId, weg: 0,
        bremst: !!ev.target.closest(".pb-fenster") && Date.now() - letztesScrollen < Z.fling };
      stoebern();
    }, true);
    box.addEventListener("pointermove", (ev) => {
      if (!finger || finger.id !== ev.pointerId) return;
      finger.weg = Math.max(finger.weg, Math.hypot(ev.clientX - finger.x, ev.clientY - finger.y));
    }, true);
    box.addEventListener("pointercancel", () => { finger = null; }, true);       // der Browser hat den Finger zum Scrollen uebernommen
    box.addEventListener("click", (ev) => {
      const ziel = ev.target.closest && ev.target.closest("[data-aktion]");
      if (!ziel || !box.contains(ziel)) return;
      const f = finger;
      finger = null;
      if (f) {
        const grund = Math.hypot(ev.clientX - f.x, ev.clientY - f.y) > Z.tippPx ? "ort" : f.weg > Z.tippPx ? "weg" : Math.abs(V.fenster.scrollTop - f.st) > Z.scrollPx ? "scroll"
          : Date.now() - f.t > Z.tippMs ? "lang" : f.bremst ? "bremst" : Date.now() - letztesScrollen < 60 ? "scrollt" : "";
        tippLog = grund || "tipp";
        if (grund) { ev.preventDefault(); ev.stopPropagation(); return; }
      } else if (ev.detail !== 0) {
        tippLog = "ohne-finger";
        return;                                                                   // ein Klick ohne Finger davor (kein Tastendruck): nichts tun
      }
      const e = ziel._e;
      if (!e && ziel.dataset.aktion !== "zurueck" && ziel.dataset.aktion !== "neu") return;
      const a = ziel.dataset.aktion;
      if (a === "spielen") spielen(e, "play");
      else if (a === "naechste") spielen(e, "next");
      else if (a === "oeffnen") oeffnenE(e);
      else if (a === "zurueck") zurueck();
      else if (a === "neu") { if (S) { S.cache.clear(); if (S.status === "ok") tabAnzeigen(); else ordnerLaden(); } }
    });
    box.addEventListener("contextmenu", (ev) => ev.preventDefault());         // 3219: kein Menue nach 0,5 s Stillhalten
    box.addEventListener("dragstart", (ev) => ev.preventDefault());
  }

  // --- Virtuelle Liste ----------------------------------------------------------------------------------------------------------
  function virtuellBauen(box, n, o) {
    leeren();
    const innen = el("div", "pb-innen");
    box.appendChild(innen);
    const mass = massBauen(o.kachel);
    box.appendChild(mass);
    const gebaut = new Map();
    let breite = 0, zeilen = 0, spalten = 1, kw = 0, textH = 0, raf = 0, zu = false;
    const berechnen = () => {
      breite = box.clientWidth;
      if (!breite) return false;
      spalten = o.kachel ? Math.max(2, Math.floor((breite + LUECKE) / (Math.max(KACHEL_MIN, window.innerHeight * 0.17) + LUECKE))) : 1;
      kw = (breite - (spalten - 1) * LUECKE) / spalten;
      mass.style.width = kw + "px";
      // Kachel: Cover (quadratisch, kw) + Abstand + zwei Titelzeilen + Abstand + Untertitel; Zeile: zwei Titelzeilen + Untertitel, mindestens ZEILE_H
      textH = mass.firstChild.getBoundingClientRect().height;
      o.zeile = o.kachel ? Math.ceil(kw + textH) + LUECKE : Math.max(ZEILE_H, Math.ceil(textH) + 2 * ZEILE_LUFT + ZEILE_LUECKE);
      zeilen = Math.ceil(n / spalten);
      innen.style.height = zeilen * o.zeile + "px";
      return true;
    };
    const platzieren = (e, i) => {
      const z = Math.floor(i / spalten), sp = i % spalten;
      e.style.width = kw + "px";
      e.style.height = (o.zeile - (o.kachel ? LUECKE : ZEILE_LUECKE)) + "px";
      e.style.transform = "translate(" + Math.round(sp * (kw + LUECKE)) + "px," + z * o.zeile + "px)";
    };
    const aktualisieren = () => {
      raf = 0;
      if (zu || !breite) return;
      const top = box.scrollTop, h = box.clientHeight;
      const z0 = Math.max(0, Math.floor(top / o.zeile) - PUFFER), z1 = Math.min(zeilen - 1, Math.ceil((top + h) / o.zeile) + PUFFER);
      const i0 = z0 * spalten, i1 = Math.min(n - 1, (z1 + 1) * spalten - 1);
      for (const [i, e] of gebaut) if (i < i0 || i > i1) { e.remove(); gebaut.delete(i); }
      for (let i = i0; i <= i1; i++) {
        if (gebaut.has(i)) continue;
        const e = o.item(i);
        platzieren(e, i);
        innen.appendChild(e);
        gebaut.set(i, e);
      }
    };
    const plan = () => { if (!raf) raf = requestAnimationFrame(aktualisieren); };
    const beiScroll = () => { if (Date.now() > ohneScrollen) { letztesScrollen = Date.now(); stoebern(); } plan(); };
    box.addEventListener("scroll", beiScroll, { passive: true });
    let ro = null;
    const neuBerechnen = () => {
      if (zu) return;
      const alt = breite, altZeile = o.zeile;
      if (!berechnen()) return;
      if (alt !== breite || altZeile !== o.zeile || !gebaut.size) { for (const e of gebaut.values()) e.remove(); gebaut.clear(); }
      aktualisieren();
    };
    // auch die Messkachel beobachten: eine spaet geladene Schrift oder ein anderes Theme aendert die Texthoehe, nicht die Breite
    if (typeof ResizeObserver === "function") { ro = new ResizeObserver(neuBerechnen); ro.observe(box); ro.observe(mass.firstChild); }
    neuBerechnen();
    return {
      n, el: box, anzahl: () => gebaut.size,
      stand: () => ({ n, gebaut: gebaut.size, spalten, zeile: o.zeile, hoehe: zeilen * o.zeile, text: textH }),
      zerstoeren() {
        zu = true;
        box.removeEventListener("scroll", beiScroll);
        if (ro) ro.disconnect();
        if (raf) cancelAnimationFrame(raf);
        gebaut.clear();
      },
    };
  }

  // Messkachel: unsichtbar, gleiche Klassen wie Kachel bzw. Zeile, mit einem Titel, der sicher zwei Zeilen fuellt (line-clamp)
  function massBauen(kachel) {
    const m = el("div", "pb-mass");
    m.setAttribute("aria-hidden", "true");
    const t = el("div", kachel ? "pb-kachel-knopf" : "pb-zeilentext");
    if (kachel) t.appendChild(el("span", "pb-mass-deckel"));          // steht fuer das Cover (Hoehe 0): der Abstand darunter zaehlt mit
    t.appendChild(el("span", "pb-titel", MESS_TEXT));
    t.appendChild(el("span", "pb-unter", "Mg"));
    m.appendChild(t);
    return m;
  }

  function leeren() {
    if (virt) { virt.zerstoeren(); virt = null; }
    if (V) R().leeren(V.fenster);
  }

  // --- Eintraege (Kachel und Zeile) ------------------------------------------------------------------------------------------------
  function bildLaden(host, e) {
    if (!e.bild) return;
    setTimeout(() => {
      if (!host.isConnected || !S) return;
      const img = el("img", "pb-bild");
      img.alt = "";
      img.draggable = false;
      img.decoding = "async";
      img.addEventListener("error", () => img.remove());
      img.addEventListener("load", () => host.classList.add("mit-bild"));
      img.src = "/api/bibliothek/" + encodeURIComponent(S.id) + "/bild?k=" + encodeURIComponent(e.k);
      host.appendChild(img);
    }, Z.bild);
  }
  function knopf(cls, aktion, label, e, kind) {
    const b = el("button", cls);
    b.type = "button";
    b.dataset.aktion = aktion;
    b.setAttribute("aria-label", label);
    b._e = e;
    if (kind) for (const k of kind) b.appendChild(k);
    return b;
  }
  function deckel(e) {
    const c = el("span", "pb-cover");
    c.appendChild(R().symbol("note"));
    bildLaden(c, e);
    return c;
  }
  // Beschriftung (3245): Music Assistant liefert Alben und Titel als "Kuenstler - Name" (ohne eigenen Kuenstler). Am ERSTEN " - " getrennt:
  // der Name wird Titel, der Kuenstler Untertitel (der Name selbst darf " - " enthalten). Sonst bleibt der Untertitel der Kuenstler vom
  // Server oder die Art ("Playlist", "Album" ...). Die Art steht auch im Reiter Playlists unter jeder Kachel: Suche und Drill-down mischen
  // Arten, und die Zeile ist ohnehin reserviert. Ansagen (aria-label) und der Toast nennen weiter den vollen Namen (e.titel).
  function beschriftung(e) {
    const t = e.titel || "", u = e.unter || "";
    if (e.art === "album" || e.art === "track") {
      const i = t.indexOf(" - ");
      if (i > 0) {
        const x = t.slice(0, i).trim(), y = t.slice(i + 3).trim();
        if (x && y && (!u || u.toLocaleLowerCase() === x.toLocaleLowerCase())) return { titel: y, unter: x };
      }
    }
    return { titel: t, unter: u || ARTEN[e.art] || "" };
  }

  function kachelBauen(e) {
    const k = el("div", "pb-kachel");
    k.dataset.art = e.art;
    const hauptAktion = e.spielbar ? "spielen" : "oeffnen", b0 = beschriftung(e);
    const b = knopf("pb-kachel-knopf", hauptAktion, (hauptAktion === "spielen" ? "Spielen: " : "Öffnen: ") + e.titel, e,
      [deckel(e), el("span", "pb-titel", b0.titel), el("span", "pb-unter", b0.unter)]);
    k.appendChild(b);
    if (e.oeffnen && e.spielbar) {
      const o = knopf("pb-oeffnen", "oeffnen", "Titel von " + e.titel + " anzeigen", e, [R().symbol("liste")]);
      k.appendChild(o);
    }
    return k;
  }

  function zeileBauen(e) {
    const z = el("div", "pb-zeile");
    z.dataset.art = e.art;
    const b0 = beschriftung(e);
    const text = () => [deckel(e), (() => { const t = el("span", "pb-zeilentext"); t.appendChild(el("span", "pb-titel", b0.titel)); t.appendChild(el("span", "pb-unter", b0.unter)); return t; })()];
    if (e.art === "track") {
      const t = el("div", "pb-zeilenkopf");
      for (const x of text()) t.appendChild(x);
      z.appendChild(t);
      z.appendChild(knopf("pb-text-knopf", "naechste", "Als Nächstes: " + e.titel, e, [el("span", "", "Als Nächstes")]));
      z.appendChild(knopf("pb-rund", "spielen", "Jetzt spielen: " + e.titel, e, [R().symbol("play")]));
    } else if (e.art === "artist") {
      z.appendChild(knopf("pb-zeilenkopf pb-flach", e.oeffnen ? "oeffnen" : "spielen", (e.oeffnen ? "Öffnen: " : "Spielen: ") + e.titel, e, text()));
      if (e.spielbar && e.oeffnen) z.appendChild(knopf("pb-rund", "spielen", "Alles von " + e.titel + " spielen", e, [R().symbol("play")]));
    } else {
      z.appendChild(knopf("pb-zeilenkopf pb-flach", e.spielbar ? "spielen" : "oeffnen", (e.spielbar ? "Spielen: " : "Öffnen: ") + e.titel, e, text()));
      if (e.oeffnen && e.spielbar) z.appendChild(knopf("pb-rund pb-oeffnen-zeile", "oeffnen", "Titel von " + e.titel + " anzeigen", e, [R().symbol("liste")]));
    }
    return z;
  }

  function naechsteZeile(x) {
    const z = el("div", "pb-zeile pb-nur");
    const c = el("span", "pb-cover");
    c.appendChild(R().symbol("note"));
    const t = el("span", "pb-zeilentext");
    t.appendChild(el("span", "pb-titel", x.titel));
    if (x.kuenstler) t.appendChild(el("span", "pb-unter", x.kuenstler));
    const k = el("div", "pb-zeilenkopf");
    k.appendChild(c);
    k.appendChild(t);
    z.appendChild(k);
    return z;
  }

  // --- Zeichnen ----------------------------------------------------------------------------------------------------------------------
  function tabsZeichnen() {
    const arten = S.ordner.map((o) => o.art).concat("next");
    const marke = arten.join(",");
    if (V.tabsMarke !== marke) {
      V.tabsMarke = marke;
      R().leeren(V.tabs);
      for (const a of arten) {
        const b = el("button", "pb-tab", TAB_TEXT[a] || a);
        b.type = "button";
        b.setAttribute("role", "tab");
        b.dataset.tab = a;
        b.addEventListener("click", () => { if (!S || (b._f && (Date.now() - b._f.t > Z.tippMs || b._f.weg > Z.tippPx))) return; stoebern(); tabWaehlen(a); });
        b.addEventListener("pointerdown", (ev) => { b._f = { t: Date.now(), x: ev.clientX, y: ev.clientY, weg: 0 }; stoebern(); });
        b.addEventListener("pointermove", (ev) => { if (b._f) b._f.weg = Math.max(b._f.weg, Math.hypot(ev.clientX - b._f.x, ev.clientY - b._f.y)); });
        V.tabs.appendChild(b);
      }
    }
    const such = S.stack.length && S.stack[0].art === "suche";
    for (const b of V.tabs.children) {
      const an = !such && b.dataset.tab === S.tab;
      b.setAttribute("aria-selected", an ? "true" : "false");
      b.classList.toggle("an", an);
    }
  }

  function kopfZeichnen(v) {
    const tief = S.stack.length > 1;
    V.zurueck.hidden = !tief;
    let t = "";
    if (v) {
      if (v.art === "suche") t = "SUCHE „" + v.q + "“";
      else t = S.stack.map((x) => x.titel).join(" › ");
    }
    setText(V.ueber, t.toUpperCase());
  }

  function textZeigen(text, knopfText) {
    leeren();
    const t = el("div", "pb-text");
    t.appendChild(el("p", "", text));
    if (knopfText) {
      const b = knopf("pb-text-knopf pb-neu", "neu", knopfText, null, [el("span", "", knopfText)]);
      t.appendChild(b);
    }
    V.fenster.appendChild(t);
  }

  function zeichnen() {
    if (!S || !V) return;
    V.leer.hidden = !(V.feld && V.feld.wert);
    tabsZeichnen();
    const v = aktuell();
    kopfZeichnen(v);
    V.hinweis.hidden = true;
    if (S.status === "laedt" && !S.ordner.length) { V.marke = ""; textZeigen("Bibliothek lädt …"); return; }
    if (S.status === "fehler") { V.marke = ""; textZeigen(S.fehler, "Neu laden"); return; }
    if (!v) { V.marke = ""; if (S.tab === "next") return; textZeigen(S.ordner.length ? "" : "In der Bibliothek ist nichts."); return; }
    if (v.art === "next") { naechsteZeigen(); return; }
    if (v.status === "laedt") { if (V.marke !== "laedt:" + (v.k || v.q)) { V.marke = "laedt:" + (v.k || v.q); textZeigen("Lädt …"); } return; }
    if (v.status === "fehler") { V.marke = ""; textZeigen(v.text || "Das hat nicht geklappt.", "Neu laden"); return; }
    const l = (v.d && v.d.eintraege) || [];
    const marke = (v.art === "suche" ? "s:" + v.q : v.k) + ":" + l.length + ":" + (l[0] ? l[0].k : "") + ":" + S.stack.length;
    if (marke === V.marke && virt) return;                              // dieselbe Liste: nicht neu bauen (Scrollstand bleibt)
    V.marke = marke;
    if (!l.length) { textZeigen(v.art === "suche" ? "Nichts gefunden." : "Hier ist nichts."); return; }
    const kachel = l.every((e) => e.art === "album" || e.art === "playlist");
    leeren();
    virt = virtuellBauen(V.fenster, l.length, { kachel, item: (i) => (kachel ? kachelBauen(l[i]) : zeileBauen(l[i])) });
    ohneScrollen = Date.now() + 150;                                    // unser eigenes Scrollen (Stand wiederherstellen) ist kein Finger
    V.fenster.scrollTop = v.scroll || 0;
    if (v.d && v.d.gekappt) {
      V.hinweis.hidden = false;
      setText(V.hinweis, v.art === "suche" ? "Es gibt mehr Treffer – bitte genauer suchen." : "Nur die ersten " + l.length + " Einträge – die Suche findet alles.");
    }
  }

  function naechsteZeigen() {
    const l = S.naechste || [];
    const marke = "next:" + JSON.stringify(l);
    if (V.marke === marke) return;
    V.marke = marke;
    leeren();
    if (!l.length) { textZeigen("Die Warteschlange ist leer."); V.marke = marke; return; }
    const innen = el("div", "pb-liste-einfach");
    for (const x of l) innen.appendChild(naechsteZeile(x));
    V.fenster.appendChild(innen);
  }

  // --- Aufbau und Anbindung an player.js -------------------------------------------------------------------------------------------
  function bauen() {
    const box = el("section", "pv-bib");
    box.setAttribute("aria-label", "Bibliothek");
    const tabs = el("div", "pb-tabs");
    tabs.setAttribute("role", "tablist");
    box.appendChild(tabs);
    const suchzeile = el("div", "pb-suchzeile");
    const lupe = R().symbol("suche");
    lupe.classList.add("pb-lupe");
    suchzeile.appendChild(lupe);
    const feld = el("div", "feld pb-suche");
    feld.id = "pb-suche";
    feld.dataset.art = "text";
    feld.dataset.max = "80";
    feld.dataset.platzhalter = "In der Bibliothek suchen";
    // wie alle Felder (app.js/tastatur.js): Name ueber aria-labelledby, Fehlerbeschreibung ueber data-fehler (hier nie ein Text: die Suche kennt keinen Fehler)
    feld.setAttribute("aria-labelledby", "pb-suche-name");
    feld.dataset.fehler = "pb-suche-fehler";
    suchzeile.appendChild(feld);
    suchzeile.appendChild(el("span", "nur-sr", "In der Bibliothek suchen")).id = "pb-suche-name";
    const fehlerZeile = el("span", "nur-sr", "");
    fehlerZeile.id = "pb-suche-fehler";
    suchzeile.appendChild(fehlerZeile);
    const leer = el("button", "pb-leer");
    leer.type = "button";
    leer.setAttribute("aria-label", "Suche leeren");
    leer.appendChild(R().symbol("zu"));
    leer.hidden = true;
    leer.addEventListener("click", () => { suchfeldLeeren(); if (S) { S.q = ""; suchen(); } stoebern(); });
    suchzeile.appendChild(leer);
    box.appendChild(suchzeile);
    const kopf = el("div", "pb-kopf");
    const zur = knopf("pb-zurueck", "zurueck", "Zurück", null, [R().symbol("links"), el("span", "", "Zurück")]);
    zur.hidden = true;
    kopf.appendChild(zur);
    const ueber = el("div", "pb-ueber", "");
    kopf.appendChild(ueber);
    box.appendChild(kopf);
    const fenster = el("div", "pb-fenster");
    fenster.tabIndex = -1;
    box.appendChild(fenster);
    const hinweis = el("div", "pb-hinweis", "");
    hinweis.hidden = true;
    box.appendChild(hinweis);
    tippBinden(box);
    V = { box, tabs, feld: null, leer, zurueck: zur, ueber, fenster, hinweis, marke: "", tabsMarke: "" };
    feld.addEventListener("pointerdown", () => { stoebern(); if (S) S.eingabe = Date.now(); });
    return { el: box, feld, bereit };
  }

  // erst nach dem Einhaengen ins Dokument: das Feld verknuepft Name und Fehlerbeschreibung ueber ids (tastatur.js Feld)
  function bereit() {
    if (!V || V.feld || !window.Tastatur) return;
    const feld = V.box.querySelector("#pb-suche");
    V.feld = window.Tastatur.registrieren(feld);
    new MutationObserver(sucheGeaendert).observe(feld, { childList: true, subtree: true });
    window.Tastatur.beimSchliessen.push((f) => { if (f === V.feld && S) { stoebern(); suchen(); } });
  }

  function zuruecksetzen() {
    if (S) clearTimeout(S.suchTimer);
    if (V && V.feld) {
      if (window.Tastatur && window.Tastatur.feld === V.feld) window.Tastatur.schliessen();
      V.feld.leeren();
    }
    if (virt || V) leeren();
    if (V) { V.marke = ""; V.tabsMarke = ""; R().leeren(V.tabs); V.hinweis.hidden = true; V.zurueck.hidden = true; setText(V.ueber, ""); V.leer.hidden = true; }
    S = null;
    gesperrt = new Map();
  }

  // m: der Player des Vollbilds. -> true, wenn er eine Bibliothek zeigt (player.js legt dann das Raster mit Bibliothek an)
  function zeigen(m) {
    if (!V) return false;
    if (S && S.id !== m.id) zuruecksetzen();
    if (m.bibliothek !== true) return false;
    if (!S) S = neu(m.id);
    if (S.status === "keine") return false;
    S.naechste = Array.isArray(m.als_naechstes) ? m.als_naechstes : [];
    if (S.status === "leer") ordnerLaden();
    else if (S.status === "fehler" && Date.now() - S.fehlerAm > Z.neu) ordnerLaden();
    else if (S.tab === "next") zeichnen();
    return true;
  }

  function tick() {
    // Bildschirmtastatur ohne Eingabe: nach Z.tastatur zu, damit das Vollbild danach zurueckkehren kann
    if (S && V && V.feld && window.Tastatur && window.Tastatur.feld === V.feld && Date.now() - (S.eingabe || 0) > Z.tastatur) window.Tastatur.schliessen();
  }

  window.RaumBib = {
    bauen, zeigen, zuruecksetzen, tick, zeiten: Z,
    stand: () => ({ id: S ? S.id : "", status: S ? S.status : "", tab: S ? S.tab : "", tiefe: S ? S.stack.length : 0, q: S ? S.q : "",
      virtuell: virt ? virt.stand() : null, tipp: tippLog, ordner: S ? S.ordner.map((o) => o.art) : [] }),
  };
})();
