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

  function grapheme(s) {
    return SEG ? Array.from(SEG.segment(s), (x) => x.segment) : Array.from(s);
  }

  const ATTR = { role: "textbox", tabindex: "0", "aria-multiline": "false", autocomplete: "off", autocorrect: "off",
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
      return true;
    }

    ruecktaste() {
      if (this.pos <= 0) return;
      const g = grapheme(this.wert);
      g.splice(this.pos - 1, 1);
      this.wert = g.join("");
      this.pos = Math.min(grapheme(g.slice(0, this.pos - 1).join("")).length, this.laenge());
      this.render();
    }

    links() { this.pos = Math.max(0, this.pos - 1); this.render(); }
    rechts() { this.pos = Math.min(this.laenge(), this.pos + 1); this.render(); }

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

    async init(el) {
      this.el = el;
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
      // Ansichten mit overflow:hidden (Ruhezustand): notfalls den Inhalt anheben
      const r2 = this.feld.el.getBoundingClientRect();
      if (r2.bottom > frei - 8) {
        const box = this.feld.el.closest(".dialog") || this.feld.el.closest(".ansicht");
        if (box) box.style.transform = "translateY(" + Math.round(frei - 16 - r2.bottom) + "px)";
      }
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
      if (!this.feld && this.el.hidden) return;
      const f = this.feld;
      this.feldWeg();
      this.feld = null;
      this.el.hidden = true;
      while (this.el.firstChild) this.el.removeChild(this.el.firstChild);
      document.body.classList.remove("tastatur-offen");
      document.documentElement.style.setProperty("--tastatur-h", "0px");
      for (const fn of this.beimSchliessen) { try { fn(f); } catch (e) { /* weiter */ } }
    },

    gross() { return this.umschalt || this.feststell; },

    reihen() {
      const lay = this.layouts[this.sprache] || { ebenen: { klein: [], gross: [], zeichen: [] } };
      if (this.ebene === "zeichen") return lay.ebenen.zeichen || [];
      return (this.gross() ? lay.ebenen.gross : lay.ebenen.klein) || [];
    },

    knopf(text, aktion, cls, label) {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "taste" + (cls ? " " + cls : "");
      b.textContent = text;
      b.dataset.aktion = aktion;
      if (label) b.setAttribute("aria-label", label);
      b.tabIndex = -1;
      return b;
    },

    bauen() {
      const el = this.el;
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
      u.appendChild(this.knopf("🌐 " + (lay ? lay.kurz : ""), "sprache", "steuer", "Sprache der Tastatur"));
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
      if (!el.dataset.bereit) {
        el.dataset.bereit = "1";
        el.addEventListener("pointerdown", (ev) => { if (ev.target.closest(".taste")) ev.preventDefault(); });
        el.addEventListener("click", (ev) => {
          const b = ev.target.closest(".taste");
          if (b) this.taste(b);
        });
      }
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

    physisch(ev) {
      // angesteckte Tastatur (z. B. Type Cover): nur solange ein Feld offen ist; nichts wird gespeichert
      const f = this.feld;
      if (!f || ev.ctrlKey || ev.metaKey || ev.altKey) return;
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
