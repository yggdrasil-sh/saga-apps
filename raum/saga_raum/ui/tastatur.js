/* Bildschirmtastatur des Raumdisplays (Ticket 2965).
 *
 * - Alle Eingabefelder sind eigene Felder (div.feld), keine <input>: das System zeigt keine eigene Tastatur, der Browser
 *   bietet keine Vorschlaege, Autokorrektur, Passwort-Speicherung oder einen Verlauf an.
 * - Der Wert liegt nur in JS (Feld.wert). Passwortfelder zeigen im DOM nur "•" je Zeichen (auch das zuletzt getippte
 *   Zeichen wird nie kurz eingeblendet); "Anzeigen" (Auge) schaltet um, Standard ist verborgen. Schliessen der Tastatur
 *   verbirgt wieder, Feld.leeren() entfernt den Inhalt aus JS und DOM.
 * - Nichts wird geloggt oder gesendet: Tastendruecke bleiben in diesem Fenster.
 * - Layouts sind Daten (tastatur/<sprache>.json, Liste in tastatur/sprachen.json). Jede Taste fuegt ihren Text ein;
 *   Cursor und Ruecktaste arbeiten auf Graphemen (Intl.Segmenter): "e" + U+0301 oder Thai-Konsonant + Vokalzeichen
 *   sind ein Zeichen. So ist z. B. Thai (Kedmanee) spaeter nur ein weiteres Layout.
 */
"use strict";
(function () {
  const SEG = (typeof Intl !== "undefined" && Intl.Segmenter) ? new Intl.Segmenter(undefined, { granularity: "grapheme" }) : null;

  const WDH_START_MS = 400;        // Ruecktaste: so lange halten, dann wiederholen ...
  const WDH_MS = 70;               // ... in diesem Takt

  function grapheme(s) {
    return SEG ? Array.from(SEG.segment(s), (x) => x.segment) : Array.from(s);
  }

  // Aussprache fuer Screenreader: Satzzeichen als Wort (Deutsch), sonst bleibt der Tastentext
  const NAMEN = { " ": "Leerzeichen", ".": "Punkt", ",": "Komma", ":": "Doppelpunkt", ";": "Strichpunkt", "-": "Bindestrich",
    "_": "Unterstrich", "@": "At-Zeichen", "/": "Schrägstrich", "\\": "Umgekehrter Schrägstrich", "!": "Ausrufezeichen",
    "?": "Fragezeichen", "#": "Raute", "+": "Plus", "*": "Stern", "=": "Gleichheitszeichen", "(": "Klammer auf",
    ")": "Klammer zu", "\"": "Anführungszeichen", "'": "Apostroph", "&": "Und-Zeichen", "%": "Prozent", "$": "Dollar",
    "€": "Euro", "~": "Tilde", "^": "Zirkumflex", "<": "Kleiner-als", ">": "Größer-als", "|": "senkrechter Strich",
    "[": "eckige Klammer auf", "]": "eckige Klammer zu", "{": "geschweifte Klammer auf", "}": "geschweifte Klammer zu",
    "`": "Gravis", "§": "Paragraph", "°": "Grad" };

  function sprechen(z) {
    if (NAMEN[z]) return NAMEN[z];
    if (z.length === 1 && z !== z.toLowerCase() && z === z.toUpperCase() && /\p{L}/u.test(z)) return "Großbuchstabe " + z;
    return z;
  }

  // Ansage fuer Screenreader (unsichtbar, hoeflich): Wert und Cursor, beim Passwort nie der Klartext
  function ansagen(text) {
    const a = T.ansage;
    if (!a || !text) return;
    a.dataset.n = a.dataset.n === "1" ? "0" : "1";
    a.textContent = text + (a.dataset.n === "1" ? "\u200b" : "");
  }

  const ATTR = { role: "textbox", tabindex: "0", "aria-multiline": "false", "aria-readonly": "false", autocomplete: "off", autocorrect: "off",
    autocapitalize: "off", spellcheck: "false", inputmode: "none", translate: "no", "data-form-type": "other",
    "data-lpignore": "true", "data-1p-ignore": "true" };

  class Feld {
    constructor(el) {
      this.el = el;
      this.passwort = el.dataset.art === "passwort";
      this.max = parseInt(el.dataset.max || "0", 10) || 0;
      this.wert = "";
      this.pos = 0;
      this.sichtbar = false;
      this.aktiv = false;
      for (const [k, v] of Object.entries(ATTR)) el.setAttribute(k, v);
      if (this.passwort) el.setAttribute("aria-roledescription", "Passwortfeld");
      // Fehlertext des Dialogs: als Beschreibung verknuepfen, bei Text ist das Feld ungueltig
      const fe = el.dataset.fehler && document.getElementById(el.dataset.fehler);
      if (fe) {
        el.setAttribute("aria-describedby", fe.id);
        const pruefen = () => { if (fe.textContent.trim()) el.setAttribute("aria-invalid", "true"); else el.removeAttribute("aria-invalid"); };
        new MutationObserver(pruefen).observe(fe, { childList: true, characterData: true, subtree: true });
        pruefen();
      }
      el.addEventListener("focus", () => {
        // nur beim Wechsel mit der Tastatur (Tab): per Touch nicht, sonst verschiebt sich das Layout mitten im Tippen
        if (T.feld && T.feld !== this && !T.el.hidden && el.matches(":focus-visible")) { this.pos = this.laenge(); T.oeffnen(this); }
      });
      el.addEventListener("keydown", (ev) => {
        if (ev.ctrlKey || ev.metaKey || ev.altKey) return;
        if (!this.aktiv && (ev.key === "Enter" || ev.key === " " || ev.key === "ArrowDown")) {
          this.pos = this.laenge();
          T.oeffnen(this);
        } else if (this.aktiv && ev.key === "ArrowDown" && !T.el.hidden) {
          T.fokusTaste();
        } else {
          return;
        }
        ev.preventDefault();
        ev.stopPropagation();
      });
      el.addEventListener("click", (ev) => {
        const z = ev.target.closest && ev.target.closest(".z");
        if (z && el.contains(z)) {
          const r = z.getBoundingClientRect();
          this.pos = parseInt(z.dataset.i, 10) + (ev.clientX > r.left + r.width / 2 ? 1 : 0);
        } else {
          this.pos = grapheme(this.wert).length;
        }
        Tastatur.oeffnen(this);
      });
      this.render();
    }

    laenge() { return grapheme(this.wert).length; }

    setzen(w) {
      this.wert = String(w || "");
      this.pos = this.laenge();
      this.render();
    }

    einfuegen(s) {
      const g = grapheme(this.wert);
      const vor = g.slice(0, this.pos).join("");
      const neu = vor + s + g.slice(this.pos).join("");
      const n = grapheme(neu).length;
      if (this.max && n > this.max) return false;
      this.wert = neu;
      this.pos = Math.min(grapheme(vor + s).length, n);
      this.render();
      ansagen(this.passwort && !this.sichtbar ? "Zeichen " + this.laenge() : sprechen(s));
      return true;
    }

    ruecktaste() {
      if (this.pos <= 0) return;
      const g = grapheme(this.wert);
      const weg = g.splice(this.pos - 1, 1)[0];
      this.wert = g.join("");
      this.pos = Math.min(grapheme(g.slice(0, this.pos - 1).join("")).length, this.laenge());
      this.render();
      ansagen("Gelöscht" + (this.passwort && !this.sichtbar ? "" : " " + sprechen(weg)) + ", " + this.laenge() + " Zeichen");
    }

    links() { this.pos = Math.max(0, this.pos - 1); this.render(); this.cursorAnsagen(); }
    rechts() { this.pos = Math.min(this.laenge(), this.pos + 1); this.render(); this.cursorAnsagen(); }

    cursorAnsagen() {
      const g = grapheme(this.wert);
      const vorn = this.pos >= g.length ? "Ende" : (this.passwort && !this.sichtbar ? "Zeichen " + (this.pos + 1) : sprechen(g[this.pos]));
      ansagen("Cursor " + (this.pos >= g.length ? "am Ende" : "vor " + vorn));
    }

    leeren() {
      this.wert = "";
      this.pos = 0;
      this.sichtbar = false;
      this.render();
    }

    render() {
      const el = this.el;
      while (el.firstChild) el.removeChild(el.firstChild);
      const g = grapheme(this.wert);
      el.classList.toggle("leer", g.length === 0);
      el.classList.toggle("aktiv", this.aktiv);
      el.classList.toggle("verborgen", this.passwort && !this.sichtbar);
      if (!g.length && !this.aktiv && el.dataset.platzhalter) {
        const p = document.createElement("span");
        p.className = "platzhalter";
        p.textContent = el.dataset.platzhalter;
        el.appendChild(p);
        return;
      }
      const caret = () => { const c = document.createElement("span"); c.className = "caret"; c.setAttribute("aria-hidden", "true"); return c; };
      g.forEach((z, i) => {
        if (this.aktiv && i === this.pos) el.appendChild(caret());
        const s = document.createElement("span");
        s.className = "z";
        s.dataset.i = String(i);
        s.textContent = this.passwort && !this.sichtbar ? "•" : z;
        el.appendChild(s);
      });
      if (this.aktiv && this.pos >= g.length) el.appendChild(caret());
      // langer Text: waagrecht so verschieben, dass der Cursor sichtbar bleibt
      const c = el.querySelector(".caret");
      if (c) {
        const er = el.getBoundingClientRect(), cr = c.getBoundingClientRect();
        if (cr.right > er.right - 24) el.scrollLeft += cr.right - er.right + 48;
        else if (cr.left < er.left + 24) el.scrollLeft -= er.left + 48 - cr.left;
      } else {
        el.scrollLeft = 0;
      }
    }
  }

  const T = {
    el: null,
    layouts: {},
    sprachen: [],
    sprache: "",
    ebene: "klein",          // klein | zeichen (gross ergibt sich aus Umschalt/Feststell)
    umschalt: false,
    feststell: false,
    feld: null,
    beimSchliessen: [],
    ansage: null,
    wdhTimer: null,          // Wiederholung der Ruecktaste (3028)
    wdhIntervall: null,
    wdhFrist: null,
    wdhHat: false,
    rove: "",                // Roving Tabindex: Schluessel (Aktion|Zeichen) der Taste mit tabindex=0

    async init(el) {
      this.el = el;
      el.setAttribute("role", "toolbar");
      el.setAttribute("aria-label", "Bildschirmtastatur");
      // unsichtbare, hoefliche Ansage fuer Screenreader (Wert und Cursor, Passwort nie im Klartext)
      const a = document.createElement("div");
      a.id = "tastatur-ansage";
      a.className = "nur-sr";
      a.setAttribute("role", "status");
      a.setAttribute("aria-live", "polite");
      a.setAttribute("aria-atomic", "true");
      document.body.appendChild(a);
      this.ansage = a;
      let liste = ["de"];
      try {
        const r = await fetch("/tastatur/sprachen.json", { cache: "no-store" });
        if (r.ok) liste = await r.json();
      } catch (e) { /* Standard */ }
      for (const s of liste) {
        try {
          const r = await fetch("/tastatur/" + encodeURIComponent(s) + ".json", { cache: "no-store" });
          if (r.ok) { this.layouts[s] = await r.json(); this.sprachen.push(s); }
        } catch (e) { /* Layout fehlt: auslassen */ }
      }
      this.sprache = this.sprachen[0] || "";
      document.querySelectorAll(".feld").forEach((f) => this.registrieren(f));
      document.addEventListener("keydown", (ev) => this.physisch(ev));
      // 3064: Fenster verliert den Fokus oder wird verdeckt, waehrend die Ruecktaste gehalten wird: pointerup kommt dann
      // evtl. nie an, die Wiederholung wuerde das Feld bis zum Anfang leeren. Deshalb hier ebenfalls stoppen.
      window.addEventListener("blur", () => this.wdhStopp());
      document.addEventListener("visibilitychange", () => { if (document.hidden) this.wdhStopp(); });
    },

    registrieren(el) {
      if (!el.feld) el.feld = new Feld(el);
      return el.feld;
    },

    oeffnen(feld) {
      if (this.feld && this.feld !== feld) this.feldWeg();
      this.feld = feld;
      feld.aktiv = true;
      feld.render();
      // vom Programm geoeffnet (z. B. Dialog "+ Eintrag"): Fokus ins Feld, sonst gehoeren Enter/Leertaste der
      // angesteckten Tastatur dem zuletzt angetippten Knopf statt dem Feld
      const ae = document.activeElement;
      if (ae !== feld.el && !this.el.contains(ae)) feld.el.focus({ preventScroll: true });
      if (this.el.hidden) { this.ebene = "klein"; this.umschalt = false; this.feststell = false; }
      this.bauen();
      this.el.hidden = false;
      document.body.classList.add("tastatur-offen");
      document.documentElement.style.setProperty("--tastatur-h", this.el.offsetHeight + "px");
      requestAnimationFrame(() => this.sichtbarMachen());
    },

    sichtbarMachen() {
      if (!this.feld) return;
      const r = this.feld.el.getBoundingClientRect();
      const frei = window.innerHeight - this.el.offsetHeight;
      if (r.bottom > frei - 8 || r.top < 0) this.feld.el.scrollIntoView({ block: "center", inline: "nearest" });
      this.knopfreiheZeigen(frei);
      // Ansichten mit overflow:hidden (Ruhezustand): notfalls den Inhalt anheben
      const r2 = this.feld.el.getBoundingClientRect();
      if (r2.bottom > frei - 8) {
        const box = this.feld.el.closest(".dialog") || this.feld.el.closest(".ansicht");
        if (box) box.style.transform = "translateY(" + Math.round(frei - 16 - r2.bottom) + "px)";
      }
    },

    // 3064: die Knopfreihe unter dem Feld ("Weiter", "Verbinden") mit ins Bild scrollen, soweit das Feld dabei ganz
    // sichtbar bleibt. Nur in scrollbaren Ansichten und Dialogen; "Fertig" bleibt "Tastatur schliessen" (kein Absenden).
    knopfreiheZeigen(frei) {
      const fe = this.feld.el;
      const box = fe.closest(".dialog, .assistent, .karte");
      const sc = fe.closest(".ueber, .ansicht");
      if (!box || !sc || sc.scrollHeight <= sc.clientHeight) return;
      const reihe = Array.from(box.querySelectorAll(".knopfreihe"))
        .find((k) => !k.hidden && (fe.compareDocumentPosition(k) & Node.DOCUMENT_POSITION_FOLLOWING));
      if (!reihe) return;
      const fehlt = reihe.getBoundingClientRect().bottom + 8 - frei;
      const luft = fe.getBoundingClientRect().top - Math.max(0, sc.getBoundingClientRect().top) - 8;
      if (fehlt > 0 && luft > 0) sc.scrollTop += Math.min(fehlt, luft);
    },

    feldWeg() {
      const f = this.feld;
      if (!f) return;
      f.aktiv = false;
      f.sichtbar = false;
      f.render();
      const box = f.el.closest(".dialog") || f.el.closest(".ansicht");
      if (box) box.style.transform = "";
    },

    schliessen() {
      this.wdhStopp();
      this.wdhHat = false;
      if (!this.feld && this.el.hidden) return;
      const f = this.feld;
      const hatteFokus = this.el.contains(document.activeElement);
      this.feldWeg();
      this.feld = null;
      this.el.hidden = true;
      if (this.ansage) this.ansage.textContent = "";
      while (this.el.firstChild) this.el.removeChild(this.el.firstChild);
      document.body.classList.remove("tastatur-offen");
      document.documentElement.style.setProperty("--tastatur-h", "0px");
      // Fokus nicht verlieren, wenn er in der Tastatur lag (Bedienung per Tastatur): zurueck ins Feld
      if (hatteFokus && f) f.el.focus({ preventScroll: true });
      for (const fn of this.beimSchliessen) { try { fn(f); } catch (e) { /* weiter */ } }
    },

    gross() { return this.umschalt || this.feststell; },

    reihen() {
      const lay = this.layouts[this.sprache] || { ebenen: { klein: [], gross: [], zeichen: [] } };
      if (this.ebene === "zeichen") return lay.ebenen.zeichen || [];
      return (this.gross() ? lay.ebenen.gross : lay.ebenen.klein) || [];
    },

    schluessel(b) { return b.dataset.aktion + "|" + (b.dataset.z || ""); },

    tasten() { return Array.from(this.el.querySelectorAll(".taste")); },

    // genau eine Taste ist per Tab erreichbar (tabindex=0), alle anderen nur per Pfeiltasten
    roveSetzen(b) {
      for (const t of this.tasten()) t.tabIndex = t === b ? 0 : -1;
      if (b) this.rove = this.schluessel(b);
    },

    fokusTaste() {
      const t = this.tasten();
      const b = t.find((x) => x.tabIndex === 0) || t[0];
      if (b) b.focus();
    },

    knopf(text, aktion, cls, label) {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "taste" + (cls ? " " + cls : "");
      b.textContent = text;
      b.dataset.aktion = aktion;
      if (label) b.setAttribute("aria-label", label);
      b.tabIndex = -1;
      if (aktion === "umschalt" || aktion === "feststell") b.setAttribute("aria-pressed", /\ban\b/.test(cls) ? "true" : "false");
      if (aktion === "zeichen") b.setAttribute("aria-label", sprechen(text));
      return b;
    },

    bauen() {
      const el = this.el;
      // Fokus (nur bei Bedienung per Tastatur/Schalter in der Tastatur) ueber den Neuaufbau retten
      const ae = document.activeElement;
      const hatFokus = !!(ae && ae !== el && el.contains(ae) && ae.classList.contains("taste"));
      if (hatFokus) this.rove = this.schluessel(ae);
      while (el.firstChild) el.removeChild(el.firstChild);
      const reihen = this.reihen();
      const buchstaben = this.ebene !== "zeichen";
      reihen.forEach((reihe, i) => {
        const r = document.createElement("div");
        r.className = "reihe";
        if (buchstaben && i === 2) r.appendChild(this.knopf("⇧", "umschalt", "steuer breit" + (this.umschalt ? " an" : ""), "Umschalt"));
        if (buchstaben && i === 1) r.appendChild(this.knopf("⇪", "feststell", "steuer" + (this.feststell ? " an" : ""), "Feststelltaste"));
        for (const z of reihe) {
          const b = this.knopf(z, "zeichen", "", null);
          b.dataset.z = z;
          r.appendChild(b);
        }
        if (i === 0) r.appendChild(this.knopf("⌫", "ruecktaste", "steuer breit", "Rücktaste"));
        if (buchstaben && i === 2) r.appendChild(this.knopf("⇧", "umschalt", "steuer breit" + (this.umschalt ? " an" : ""), "Umschalt"));
        el.appendChild(r);
      });
      const u = document.createElement("div");
      u.className = "reihe unten";
      u.appendChild(this.knopf(buchstaben ? "?123" : "ABC", "ebene", "steuer breit", buchstaben ? "Ziffern und Zeichen" : "Buchstaben"));
      const lay = this.layouts[this.sprache];
      u.appendChild(this.knopf(lay ? lay.kurz : "", "sprache", "steuer", "Sprache der Tastatur wechseln" + (lay ? ", aktuell " + (lay.name || lay.kurz) : "")));
      u.appendChild(this.knopf("←", "links", "steuer", "Cursor nach links"));
      u.appendChild(this.knopf("Leertaste", "leer", "leertaste", "Leertaste"));
      u.appendChild(this.knopf("→", "rechts", "steuer", "Cursor nach rechts"));
      if (this.feld && this.feld.passwort) {
        const auge = this.knopf(this.feld.sichtbar ? "🙈" : "👁", "auge", "steuer" + (this.feld.sichtbar ? " an" : ""),
          this.feld.sichtbar ? "Passwort verbergen" : "Passwort anzeigen");
        auge.setAttribute("aria-pressed", this.feld.sichtbar ? "true" : "false");
        u.appendChild(auge);
      }
      u.appendChild(this.knopf("Fertig", "fertig", "steuer fertig breit", "Fertig"));
      el.appendChild(u);
      const alle = this.tasten();
      const merk = alle.find((x) => this.schluessel(x) === this.rove) || alle[0];
      this.roveSetzen(merk);
      if (hatFokus && merk) merk.focus();
      if (!el.dataset.bereit) {
        el.dataset.bereit = "1";
        el.addEventListener("focusin", (ev) => { const b = ev.target.closest && ev.target.closest(".taste"); if (b && b.tabIndex !== 0) this.roveSetzen(b); });
        el.addEventListener("pointerdown", (ev) => {
          const b = ev.target.closest(".taste");
          if (!b) return;
          ev.preventDefault();
          if (b.dataset.aktion === "ruecktaste" && ev.isPrimary !== false && ev.button === 0) this.wdhStart(b);
        });
        for (const art of ["pointerup", "pointercancel"]) el.addEventListener(art, () => this.wdhStopp());
        el.addEventListener("pointerout", (ev) => {       // Maus gleitet von der Taste weg: Wiederholung stoppt
          const b = ev.target.closest && ev.target.closest(".taste");
          if (b && b.dataset.aktion === "ruecktaste" && !b.contains(ev.relatedTarget)) this.wdhStopp();
        });
        el.addEventListener("contextmenu", (ev) => { if (ev.target.closest(".taste")) ev.preventDefault(); });
        el.addEventListener("click", (ev) => {
          const b = ev.target.closest(".taste");
          if (!b) return;
          if (this.wdhHat && b.dataset.aktion === "ruecktaste") {       // Klick nach einer Wiederholung: schon erledigt
            this.wdhHat = false;
            if (this.wdhFrist) { clearTimeout(this.wdhFrist); this.wdhFrist = null; }
            return;
          }
          this.taste(b);
        });
      }
    },

    // 3028: Ruecktaste gedrueckt halten wiederholt (nach WDH_START_MS alle WDH_MS); ein kurzer Tipp bleibt ein Klick.
    // Hat die Wiederholung begonnen, wird der Klick nach dem Loslassen verschluckt (sonst ein Zeichen zu viel).
    wdhStart(b) {
      this.wdhStopp();
      this.wdhTimer = setTimeout(() => {
        this.wdhTimer = null;
        this.wdhHat = true;
        const schritt = () => {
          const f = this.feld;
          if (!f || f.pos <= 0 || !b.isConnected) { this.wdhStopp(); return false; }
          f.ruecktaste();
          return true;
        };
        if (schritt()) this.wdhIntervall = setInterval(schritt, WDH_MS);
      }, WDH_START_MS);
    },

    wdhStopp() {
      if (this.wdhTimer) { clearTimeout(this.wdhTimer); this.wdhTimer = null; }
      if (this.wdhIntervall) { clearInterval(this.wdhIntervall); this.wdhIntervall = null; }
      // Hat die Wiederholung begonnen, schluckt der Klick nach dem Loslassen ein Zeichen zu viel; kommt er nie (Finger
      // woanders losgelassen), verfaellt das Merkzeichen nach kurzer Zeit.
      if (this.wdhHat && !this.wdhFrist) this.wdhFrist = setTimeout(() => { this.wdhHat = false; this.wdhFrist = null; }, 400);
    },

    taste(b) {
      const f = this.feld;
      if (!f) return;
      switch (b.dataset.aktion) {
        case "zeichen":
          f.einfuegen(b.dataset.z);
          if (this.umschalt && !this.feststell) { this.umschalt = false; this.bauen(); }
          break;
        case "leer": f.einfuegen(" "); break;
        case "ruecktaste": f.ruecktaste(); break;
        case "links": f.links(); break;
        case "rechts": f.rechts(); break;
        case "umschalt": this.umschalt = !this.umschalt; this.feststell = false; this.bauen(); break;
        case "feststell": this.feststell = !this.feststell; this.umschalt = false; this.bauen(); break;
        case "ebene": this.ebene = this.ebene === "zeichen" ? "klein" : "zeichen"; this.bauen(); break;
        case "sprache": {
          const i = this.sprachen.indexOf(this.sprache);
          this.sprache = this.sprachen[(i + 1) % Math.max(1, this.sprachen.length)] || this.sprache;
          this.bauen();
          break;
        }
        case "auge": f.sichtbar = !f.sichtbar; f.render(); this.bauen(); break;
        case "fertig": this.schliessen(); break;
        default: break;
      }
    },

    // Bedienung der Tasten per Tastatur/Schalter: Pfeile bewegen den Fokus (Roving Tabindex), Enter/Leertaste druecken die
    // Taste (Klick des Knopfes), Escape schliesst. true = erledigt, nicht ins Feld tippen.
    taste_nav(ev) {
      const b = ev.target.closest && ev.target.closest(".taste");
      if (ev.key === "Escape") { this.schliessen(); ev.preventDefault(); return true; }
      if (!b) return false;
      if (ev.key === "Enter" || ev.key === " ") return true;      // natives Klick-Ereignis des Knopfes
      const reihen = Array.from(this.el.querySelectorAll(".reihe"));
      const r = reihen.indexOf(b.parentElement);
      const reihe = Array.from(b.parentElement.querySelectorAll(".taste"));
      const i = reihe.indexOf(b);
      let ziel = null;
      if (ev.key === "ArrowRight") ziel = reihe[Math.min(reihe.length - 1, i + 1)];
      else if (ev.key === "ArrowLeft") ziel = reihe[Math.max(0, i - 1)];
      else if (ev.key === "Home") ziel = reihe[0];
      else if (ev.key === "End") ziel = reihe[reihe.length - 1];
      else if (ev.key === "ArrowUp" || ev.key === "ArrowDown") {
        const nach = reihen[r + (ev.key === "ArrowUp" ? -1 : 1)];
        if (!nach) { if (ev.key === "ArrowUp" && this.feld) this.feld.el.focus({ preventScroll: true }); ev.preventDefault(); return true; }
        const mitte = b.getBoundingClientRect().left + b.offsetWidth / 2;
        let best = 1e9;
        for (const t of nach.querySelectorAll(".taste")) {
          const d = Math.abs(t.getBoundingClientRect().left + t.offsetWidth / 2 - mitte);
          if (d < best) { best = d; ziel = t; }
        }
      } else return false;
      if (ziel) ziel.focus();
      ev.preventDefault();
      return true;
    },

    physisch(ev) {
      // angesteckte Tastatur (z. B. Type Cover): nur solange ein Feld offen ist; nichts wird gespeichert
      const f = this.feld;
      if (!f || ev.ctrlKey || ev.metaKey || ev.altKey) return;
      const ziel = ev.target;
      if (ziel && this.el.contains(ziel) && this.taste_nav(ev)) return;
      // Fokus auf einem Knopf ausserhalb der Tastatur (z. B. "Verbinden"): Enter und Leertaste gehoeren dem Knopf
      if (ziel && ziel.closest && ziel.closest("button, a[href]") && !this.el.contains(ziel) && (ev.key === "Enter" || ev.key === " ")) return;
      if (ev.key === "Backspace") f.ruecktaste();
      else if (ev.key === "ArrowLeft") f.links();
      else if (ev.key === "ArrowRight") f.rechts();
      else if (ev.key === "Enter" || ev.key === "Escape") this.schliessen();
      else if (ev.key && grapheme(ev.key).length === 1) f.einfuegen(ev.key);
      else return;
      ev.preventDefault();
    },
  };

  T.Feld = Feld;
  T.grapheme = grapheme;
  window.Tastatur = T;
})();
