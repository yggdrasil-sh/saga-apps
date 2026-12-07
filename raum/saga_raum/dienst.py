"""Ablauf des Displays: Einrichtung -> Kopplung -> Betrieb (Ruhezustand, gesperrt, offline).

Kopplung (Spezifikation v1, Server saga/raum_koppeln.py):
  start {pubkey} -> pid, code, abhol_geheimnis, challenge, link. Die 4 Symbole berechnet das Display SELBST aus dem
  eigenen Schluessel und dem Code (siegel.symbole). Danach status alle poll_s Sekunden, signiert ueber
  "saga-raum-koppeln|v1|<pid>|<challenge>"; jede Antwort bringt eine neue challenge. 401 raum_koppeln_abgelehnt: einmal
  mit der neuen challenge wiederholen, erneut abgelehnt -> neu starten.
  "gekoppelt" bringt das Token: sofort speichern, dann hallo. Token-Rotation (Vertrag Server): ging die Antwort mit dem
  Token verloren, liefert das naechste status (solange sich das Geraet nie mit hallo/zustand gemeldet hat) wieder
  "gekoppelt" mit einem NEUEN Token - der Client uebernimmt jedes gelieferte Token (auch ein zweites). status-Abfragen
  laufen strikt seriell (eine Schleife, nie zwei gleichzeitig); sobald ein Token gespeichert ist, gibt es fuer diese
  Sitzung keine weitere (auch nicht die Wiederholung nach raum_koppeln_abgelehnt), sondern sofort hallo. Erst nach dem
  ersten erfolgreichen hallo ist die Kopplung abgeschlossen. 401 raum_entkoppelt beim ersten hallo: Token loeschen und
  neu koppeln (kein weiteres status - das koennte ein gerade entferntes Geraet zurueckholen).

Betrieb: hallo mit App-Version beim Start, /zustand alle zustand_s Sekunden und sofort nach jeder eigenen Aktion
(bringt seit 3018 die wirksame Sprache des Displays -> Sprachkette.server_sprache, raum.toml nur als Rueckfall).
Nur 401 raum_entkoppelt loescht das Token (-> neue Kopplung). raum_gesperrt/raum_konto_gesperrt/raum_nicht_erlaubt,
raum_anmeldung_fehlt und unbekannte 401 behalten es: Anzeige "gesperrt" bzw. Hinweis, neue Pruefung mit wachsenden
Abstaenden und Zufallsanteil (Deckel SPERRE_DECKEL_S). Netzfehler: Anzeige "offline", Uhr und Timer laufen weiter."""
import asyncio
import base64
import re
import secrets
import subprocess
import time
from urllib.parse import urlsplit

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from saga_raum import geheim, helligkeit, qr, siegel
from saga_raum.backoff import Backoff
from saga_raum.konfig import KonfigFehler, adresse_pruefen
from saga_raum.saga_api import (Abgelehnt, Entkoppelt, Gesperrt, HaFehler, NichtAngemeldet, Offline, SagaClient,
                                SagaFehler, ZuViele)
from saga_raum.sprache import SPRACHEN, Sprachkette
from saga_raum.wiedergabe import Wiedergabe

SIG_PREFIX = "saga-raum-koppeln|v1|"
TOKEN_RX = re.compile(r"sgr_[A-Za-z0-9_-]{16,96}")
ABHOL_TTL_S = 300
BESTAETIGUNG_S = 120            # "Gekoppelt mit ..." so lange zeigen (oder bis "Weiter")
AUTO_NEUSTARTS = 3              # abgelaufene Codes automatisch erneuern, danach auf Tipp warten
OFFLINE_BASIS_S, OFFLINE_DECKEL_S = 5, 120
SPERRE_BASIS_S, SPERRE_DECKEL_S = 30, 600
TEXT_MAX = 200
UNDO_MAX = 50
WLAN_TIMEOUT_S = 90
SSID_MAX, PASSWORT_MAX = 32, 128
UNLESBAR_BASIS_S, UNLESBAR_DECKEL_S = 30, 600   # Token vorhanden, aber nicht lesbar: wachsender Abstand beim erneuten Lesen
UNLESBAR_HINWEIS_AB = 3         # ab dem so vielten Fehlversuch steht ein Hinweis in der Startansicht
TEXT_UNLESBAR = "Das Token ist gerade nicht lesbar. Bitte gleich noch einmal versuchen."
TEXT_START_UNLESBAR = ("Das gespeicherte Token ist nicht lesbar. Das Display koppelt sich nicht neu und versucht es weiter. "
                       "Dauert es an: Display in Saga entfernen, die Token-Datei löschen und neu koppeln (README, "
                       "„Token vorhanden, aber nicht lesbar“).")

TEXT_HA_UNBEKANNT = "Diese Aktion ist hier nicht mehr freigegeben."
TEXT_MEDIEN_UNBEKANNT = "Dieser Player ist hier nicht mehr freigegeben."
TEXT_HA_FEHLER = "Home Assistant hat die Aktion nicht ausgeführt."

TEXTE_SPERRE = {
    "raum_gesperrt": "Entsperren in Saga unter Einstellungen › Verbindungen › Raumdisplays.",
    "raum_konto_gesperrt": "Das Saga-Konto dieses Displays ist gesperrt.",
    "raum_nicht_erlaubt": "Raumdisplays sind für dieses Konto gerade nicht freigegeben.",
    "anmeldung": "Saga nimmt die Anmeldung dieses Displays gerade nicht an. Die Kopplung bleibt erhalten.",
}


def _b64(raw):
    return base64.b64encode(raw).decode("ascii")


def _s(v, n):
    return v.strip()[:n] if isinstance(v, str) else ""


def _int(v):
    return v if isinstance(v, int) and not isinstance(v, bool) and 0 < v < 2 ** 63 else None


THEMES = ("hell", "dunkel", "saga", "sayuri", "pergament")
LISTEN_MAX = 20                 # 10 Datenbank-Listen + 10 Checklisten-Seiten (3044)
GRUPPEN_MAX = 40


def _gruppen(roh, eintraege):
    """3044: Checklisten-Seite -> Rubriken [{titel, eintraege}] nur mit Eintraegen aus der flachen Liste (die bleibt
    massgeblich: abhaken und zaehlen laufen darueber). Eintraege ohne Rubrik der Antwort (z. B. aelterer Stand der
    Attrappe) kommen in eine Gruppe ohne Titel am Ende - nichts geht verloren."""
    nach_id = {e["id"]: e for e in eintraege}
    out, gesehen = [], set()
    for g in roh if isinstance(roh, list) else []:
        if not isinstance(g, dict) or len(out) >= GRUPPEN_MAX:
            continue
        es = []
        for e in g.get("eintraege") if isinstance(g.get("eintraege"), list) else []:
            i = e.get("id") if isinstance(e, dict) else None
            if _int(i) is not None and i in nach_id and i not in gesehen:
                gesehen.add(i)
                es.append(nach_id[i])
        if es:
            out.append({"titel": _s(g.get("titel"), 120), "eintraege": es})
    rest = [e for e in eintraege if e["id"] not in gesehen]
    if rest:
        out.append({"titel": "", "eintraege": rest})
    return out


ERLEDIGT_MAX = 30
ERLEDIGT_RUCKEL_S = 5.0     # bis eines Punkts nur neu setzen, wenn es um mehr als das abweicht (Laufzeit/Rundung je Abfrage)
_erledigt_bis = {}          # (Liste, Punkt) -> zuletzt gemeldetes bis: haelt bis ueber die Abfragen stabil


def _erledigt(roh, lid=None):
    """3044 (Nachtrag): abgehakte Punkte einer Checklisten-Seite, die noch gezeigt werden: [{id, text, rubrik, bis}] mit
    bis = Ende der Anzeige in der Uhr dieses Geraets (der Server liefert die Restzeit rest_s; die Oberflaeche und dieser
    Dienst laufen auf demselben Geraet, so gibt es keinen Versatz). Aeltere Server liefern das Feld nicht -> leer.
    bis bleibt je Punkt stabil, solange es um hoechstens ERLEDIGT_RUCKEL_S abweicht: jetzt + rest_s schwankt je Abfrage um
    Bruchteile einer Sekunde, und die Oberflaeche baut bei jeder Aenderung der Listen neu auf (Pergament: mit Animation)."""
    jetzt = time.time()
    for k in [k for k, b in _erledigt_bis.items() if b < jetzt]:
        del _erledigt_bis[k]
    out = []
    for e in roh if isinstance(roh, list) else []:
        if not isinstance(e, dict) or _int(e.get("id")) is None or len(out) >= ERLEDIGT_MAX:
            continue
        r = e.get("rest_s")
        if isinstance(r, bool) or not isinstance(r, (int, float)) or not 0 < r <= 86400:
            continue
        bis, k = round(jetzt + r, 1), (lid, e["id"])
        if k in _erledigt_bis and abs(_erledigt_bis[k] - bis) <= ERLEDIGT_RUCKEL_S:
            bis = _erledigt_bis[k]
        _erledigt_bis[k] = bis
        out.append({"id": e["id"], "text": _s(e.get("text"), TEXT_MAX), "rubrik": _s(e.get("rubrik"), 120), "bis": bis})
    return out


HA_AKTIONEN_MAX = 20            # 3082: wie Saga (raum_ki.HA_MAX bzw. raum_ha.AKTIONEN_MAX)
HA_ANZEIGEN_MAX = 12            # wie Saga (raum_ha.ANZEIGEN_MAX)
HA_SPERRE_S = 1.0               # dieselbe Aktion nach einer Anfrage so lange nicht erneut (Doppeltipp, zweites Fenster)
HA_NAME_MAX = 60
HA_ID_RX = re.compile(r"[A-Za-z0-9_.:-]{1,64}")
HA_ART_RX = re.compile(r"[a-z_]{1,32}")          # 3086: Domain der Entitaet ("light", "scene", ...), nie die Entitaet selbst
HA_NACHFRAGE_S = 3.0            # 3086: nach einem Knopf noch einmal /zustand (HA meldet den neuen Zustand oft erst spaeter)


def _ha_liste(roh, n):
    """3082: Eintraege aus "aktionen" bzw. "ha_anzeigen" mit gueltiger, eindeutiger id und Namen, hoechstens n.
    Die id ist die Kennung der Freigabe in Saga (nie eine Entitaet), Zahlen werden zu Text."""
    out, ids = [], set()
    for a in roh if isinstance(roh, list) else []:
        if len(out) >= n:
            break
        if not isinstance(a, dict) or isinstance(a.get("id"), bool) or not isinstance(a.get("id"), (str, int)):
            continue
        i = str(a["id"])
        if not HA_ID_RX.fullmatch(i) or i in ids or not _s(a.get("name") or a.get("titel"), HA_NAME_MAX):
            continue
        ids.add(i)
        out.append(dict(a, id=i))
    return out


def _ha_art(v):
    return v if isinstance(v, str) and HA_ART_RX.fullmatch(v) else ""


LAYOUT_KACHELN_MAX = 24          # 3027: Layout-Raster des Ruhezustands (Saga: 4x3, jeder Typ hoechstens einmal)
LAYOUT_TYP_RX = re.compile(r"[a-z_]{1,32}")


def _layout(roh):
    """3027: "layout" aus /zustand -> {version, spalten, zeilen, standard, kacheln: [{typ, x, y, w, h}]} oder None (aeltere
    Server: fehlt -> die Oberflaeche zeigt den Standard). Nur Form und Groessen werden hier geprueft; unbekannte Typen
    bleiben stehen (die Oberflaeche ueberspringt sie), Ueberlappung und Grenzen prueft die Oberflaeche und faellt dann auf
    den Standard zurueck."""
    if not isinstance(roh, dict):
        return None
    zahl = lambda v, lo, hi: v if isinstance(v, int) and not isinstance(v, bool) and lo <= v <= hi else None  # noqa: E731
    spalten, zeilen = zahl(roh.get("spalten"), 1, 8), zahl(roh.get("zeilen"), 1, 8)
    kacheln = roh.get("kacheln")
    if spalten is None or zeilen is None or not isinstance(kacheln, list):
        return None
    out = []
    for k in kacheln[:LAYOUT_KACHELN_MAX]:
        if not isinstance(k, dict) or not isinstance(k.get("typ"), str) or not LAYOUT_TYP_RX.fullmatch(k["typ"]):
            return None
        x, y, w, h = zahl(k.get("x"), 0, 7), zahl(k.get("y"), 0, 7), zahl(k.get("w"), 1, 8), zahl(k.get("h"), 1, 8)
        if None in (x, y, w, h):
            return None
        out.append({"typ": k["typ"], "x": x, "y": y, "w": w, "h": h})
    return {"version": zahl(roh.get("version"), 0, 1000) or 0, "spalten": spalten, "zeilen": zeilen,
            "standard": roh.get("standard") is True, "kacheln": out}


MEDIEN_MAX = 8                  # 3051: wie Saga (raum_ki.MEDIEN_MAX)
MEDIEN_FUNKTIONEN = ("abspielen", "pausieren", "naechste", "vorherige", "lauter", "leiser")
# 3128: Faehigkeiten des vollwertigen Players ("kann" aus /zustand) und die Befehle mit Wert; alles andere weist der Dienst ab
MEDIEN_KANN = ("zurueck", "weiter", "spulen", "zufall", "wiederholen", "lautstaerke")
MEDIEN_STELL = {"spulen": "spulen", "zufall": "zufall", "wiederholen": "wiederholen", "lautstaerke": "lautstaerke"}   # Befehl -> Faehigkeit
MEDIEN_WIEDERHOLEN = ("aus", "alle", "titel")
NAECHSTES_MAX = 8               # Titel in "Als Naechstes"
MEDIEN_COVER_RX = re.compile(r"[0-9a-f]{12}")
MEDIEN_AKTIV = ("playing", "paused", "buffering")      # diese Player zeigt die Kachel gross und fragt /zustand oefter ab
MEDIEN_TAKT_S = 10.0            # /zustand so oft, solange ein Player spielt oder pausiert (Saga: 30 Abrufe je Minute erlaubt)
MEDIEN_SPERRE_S = 0.3           # derselbe Befehl an denselben Player nach einer Anfrage so lange nicht erneut (Doppeltipp)
MEDIEN_NACHFRAGE_S = 1.2        # HA meldet den neuen Zustand oft erst spaeter: nach einem Befehl noch einmal /zustand
COVER_CACHE_MAX = 6
# 3192: Bibliothek in der Vollansicht (Saga: saga/raum_bibliothek.py). Nur Kennungen (16 Hex) aus Antworten von Saga, nie eine Adresse.
BIB_K_RX = re.compile(r"[0-9a-f]{16}")
BIB_ARTEN = ("playlist", "album", "artist", "track")
BIB_ORDNER = ("playlists", "albums", "artists", "tracks")
BIB_LISTE_MAX = 500             # Eintraege je Liste (Saga kuerzt ebenfalls)
BIB_SUCHE_MIN, BIB_SUCHE_LAENGE = 2, 80
BIB_ENQUEUE = ("play", "next")
BIB_SPERRE_S = 0.6              # derselbe Eintrag nach einem Tipp so lange nicht erneut (Doppeltipp)
BIB_BILD_N = 90                 # Bilder im Arbeitsspeicher (hoechstens) ...
BIB_BILD_BYTES = 12 * 1024 * 1024   # ... und so viele Bytes
BIB_BILD_PARALLEL = 3           # gleichzeitige Bildabrufe bei Saga
BIB_BILD_FEHL_S = 60.0          # ein Bild, das Saga nicht liefert, so lange nicht erneut fragen
TEXT_BIB_ABGELAUFEN = "Diese Liste ist abgelaufen – bitte noch einmal öffnen."


def _zahl(v, lo, hi, stellen=1):
    return round(float(v), stellen) if isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and lo <= v <= hi else None


def _medien(roh):
    """3051: "medien" aus /zustand - nur bekannte Felder mit Grenzen; die id ist die Kennung der Freigabe in Saga (nie eine Entitaet)."""
    out, ids = [], set()
    for m in roh if isinstance(roh, list) else []:
        if len(out) >= MEDIEN_MAX:
            break
        if not isinstance(m, dict) or not isinstance(m.get("id"), str) or not HA_ID_RX.fullmatch(m["id"]) or m["id"] in ids \
                or not _s(m.get("name"), HA_NAME_MAX):
            continue
        ids.add(m["id"])
        ganz = lambda v, hi: v if isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= hi else None  # noqa: E731
        dauer, pos = _zahl(m.get("dauer"), 1, 1e7), _zahl(m.get("position"), 0, 1e7)
        out.append({"id": m["id"], "name": _s(m.get("name"), HA_NAME_MAX), "erreichbar": m.get("erreichbar") is True,
                    "zustand": re.sub(r"[^a-z_]", "", m["zustand"])[:20] if isinstance(m.get("zustand"), str) else "",
                    "titel": _s(m.get("titel"), 120), "kuenstler": _s(m.get("kuenstler"), 120), "album": _s(m.get("album"), 120),
                    "serie": _s(m.get("serie"), 120), "staffel": ganz(m.get("staffel"), 999), "folge": ganz(m.get("folge"), 9999),
                    "app": _s(m.get("app"), 60),
                    "funktionen": [f for f in MEDIEN_FUNKTIONEN if isinstance(m.get("funktionen"), list) and f in m["funktionen"]],
                    "lautstaerke": _zahl(m.get("lautstaerke"), 0, 1, 2), "stumm": m.get("stumm") is True, "geduckt": m.get("geduckt") is True,
                    "position": pos if dauer is not None else None, "dauer": dauer if pos is not None else None,
                    "cover": m["cover"] if isinstance(m.get("cover"), str) and MEDIEN_COVER_RX.fullmatch(m["cover"]) else "",
                    # 3128: vollwertiger Player; aeltere Server: kann fehlt -> None (die Kachel nimmt dann "funktionen")
                    "kann": [k for k in MEDIEN_KANN if k in m["kann"]] if isinstance(m.get("kann"), list) else None,
                    "zufall": m["zufall"] if isinstance(m.get("zufall"), bool) else None,
                    "wiederholen": m["wiederholen"] if m.get("wiederholen") in MEDIEN_WIEDERHOLEN else None,
                    "position_zeit": _zahl(m.get("position_zeit"), 0, 1e11),
                    "deckel": _zahl(m.get("deckel"), 0, 1, 2),
                    # 3191: eigener Lautsprecher dieses Displays (Vorrang im Karussell); aeltere Server: fehlt -> False
                    "eigen": m.get("eigen") is True,
                    # 3192: der Player hat eine Bibliothek (nur mit kann=bibliothek und neuem Saga; sonst False)
                    "bibliothek": m.get("bibliothek") is True,
                    "als_naechstes": [{"titel": _s(x.get("titel"), 120), "kuenstler": _s(x.get("kuenstler"), 120)}
                                      for x in (m.get("als_naechstes") if isinstance(m.get("als_naechstes"), list) else [])
                                      if isinstance(x, dict) and _s(x.get("titel"), 120)][:NAECHSTES_MAX]})
    return out


STIMME_RATEN_MAX = 8


def stimme_bereinigen(roh):
    """3172: "stimme" aus /zustand (nur mit ?kann=stimme) -> {anbieter: "elevenlabs"|"lokal", raten: [int]}. Fehlt das Feld
    (aelterer Server) oder ist es unbrauchbar: lokal. raten nur ganze Zahlen (keine bool) zwischen 8000 und 48000."""
    d = roh if isinstance(roh, dict) else {}
    raten = []
    for r in d.get("raten") if isinstance(d.get("raten"), list) else []:
        if isinstance(r, int) and not isinstance(r, bool) and 8000 <= r <= 48000 and r not in raten:
            raten.append(r)
        if len(raten) >= STIMME_RATEN_MAX:
            break
    return {"anbieter": "elevenlabs" if d.get("anbieter") == "elevenlabs" else "lokal", "raten": raten}


def _stellwert(befehl, wert):
    """Wert eines Stell-Befehls (3128) -> Zusatzdaten fuer Saga oder None (ungueltig): spulen {sek}, zufall {an}, wiederholen {modus},
    lautstaerke {wert} (0..1)."""
    zahl = lambda v, hi: float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and 0 <= v <= hi else None  # noqa: E731
    if befehl == "spulen":
        z = zahl(wert, 1e7)
        return {"sek": round(z, 1)} if z is not None else None
    if befehl == "zufall":
        return {"an": wert} if isinstance(wert, bool) else None
    if befehl == "wiederholen":
        return {"modus": wert} if wert in MEDIEN_WIEDERHOLEN else None
    z = zahl(wert, 1.0)
    return {"wert": round(z, 2)} if z is not None else None


def zustand_bereinigen(z):
    """Antwort von /zustand -> nur bekannte Felder, Laengen begrenzt (die Oberflaeche zeigt alles als Text)."""
    tz = _s(z.get("zeitzone"), 64)
    if not re.fullmatch(r"[A-Za-z0-9_+\-/]{1,64}", tz or ""):
        tz = ""
    termine = []
    for t in z.get("termine") if isinstance(z.get("termine"), list) else []:
        if isinstance(t, dict) and len(termine) < 40:
            termine.append({"titel": _s(t.get("titel"), 120), "start": _s(t.get("start"), 40), "ende": _s(t.get("ende"), 40),
                            "ganztag": t.get("ganztag") is True})
    listen = []
    for li in z.get("listen") if isinstance(z.get("listen"), list) else []:
        if not isinstance(li, dict) or _int(li.get("id")) is None or len(listen) >= LISTEN_MAX:
            continue
        eintraege = [{"id": e["id"], "text": _s(e.get("text"), TEXT_MAX)}
                     for e in (li.get("eintraege") if isinstance(li.get("eintraege"), list) else [])
                     if isinstance(e, dict) and _int(e.get("id")) is not None][:50]
        x = {"id": li["id"], "titel": _s(li.get("titel"), 120), "icon": _s(li.get("icon"), 16),
             "bearbeiten": li.get("bearbeiten") is True, "eintraege": eintraege, "mehr": li.get("mehr") is True}
        if li.get("art") == "seite":
            x["art"] = "seite"
            x["gruppen"] = _gruppen(li.get("gruppen"), eintraege)
            x["erledigt"] = _erledigt(li.get("erledigt"), li.get("id"))
            x["rubriken_folge"] = [_s(r, 120) for r in (li.get("rubriken_folge") if isinstance(li.get("rubriken_folge"), list) else [])
                                   if isinstance(r, str)][:GRUPPEN_MAX + ERLEDIGT_MAX]
        listen.append(x)
    # 3086: art (Domain), zustand (Rohwert aus HA) und erreichbar auch fuer Aktionen; aeltere Server: fehlen -> "", "", False
    aktionen = []
    for a in _ha_liste(z.get("aktionen"), HA_AKTIONEN_MAX):
        aktionen.append({"id": a["id"], "name": _s(a.get("name") or a.get("titel"), HA_NAME_MAX),
                         "wirkung": _s(a.get("wirkung"), 40), "art": _ha_art(a.get("art")), "zustand": _s(a.get("zustand"), 60),
                         "erreichbar": a.get("erreichbar") is True})
    # 3082: Anzeigen aus Home Assistant (nur mit ?kann=ha; aeltere Server: fehlt oder leer). zustand ist der Rohwert aus HA
    anzeigen = [{"id": a["id"], "name": _s(a.get("name"), HA_NAME_MAX), "zustand": _s(a.get("zustand"), 60),
                 "einheit": _s(a.get("einheit"), 20), "erreichbar": a.get("erreichbar") is True, "art": _ha_art(a.get("art"))}
                for a in _ha_liste(z.get("ha_anzeigen"), HA_ANZEIGEN_MAX)]
    zeit = z.get("zeit")
    sp = z.get("sprache")
    return {"zeitzone": tz, "heute": _s(z.get("heute"), 10), "zeit": zeit if isinstance(zeit, (int, float)) else None,
            "termine": termine, "termine_mehr": z.get("termine_mehr") is True, "listen": listen, "aktionen": aktionen,
            "ha_anzeigen": anzeigen,
            # 3018: wirksame Sprache und Name des Assistenten (aeltere Server: fehlen -> "" bzw. raum.toml)
            "sprache": sp if sp in SPRACHEN else "", "assistent": " ".join(_s(z.get("assistent"), 60).split())[:30],
            # 3027: Theme des Displays (aeltere Server: fehlt -> "" = Hell wie bisher)
            "theme": z.get("theme") if z.get("theme") in THEMES else "",
            # 3039: "Bewegung reduzieren" je Display (aeltere Server: fehlt -> aus, es gilt nur die Systemvorgabe)
            "ruhig": z.get("ruhig") is True,
            # 3188: Aktivierungswort (Text, "" = Standard); aeltere Server: fehlt -> None, der Rechner bleibt beim Standard-Modell
            "wake_word": " ".join(_s(z["wake_word"], 200).split())[:80] if isinstance(z.get("wake_word"), str) else None,
            # 3045: Folgemodus (aeltere Server: fehlt -> an)
            "folgemodus": z["folgemodus"] if isinstance(z.get("folgemodus"), bool) else True,
            # 3046: Freigabe "Spracherkennung ueber Saga" (aeltere Server: fehlt -> None, dann GET /hoeren alle 10 Minuten)
            "hoeren": z["hoeren"] if isinstance(z.get("hoeren"), bool) else None,
            # 3054: Helligkeit automatisch (aeltere Server: fehlt -> aus)
            "helligkeit": helligkeit.bereinigen(z.get("helligkeit")),
            # 3027: Layout-Raster des Ruhezustands (aeltere Server: fehlt -> None, die Oberflaeche zeigt den Standard)
            "layout": _layout(z.get("layout")),
            # 3051: Player dieses Displays ("Jetzt laeuft"; aeltere Server: fehlt -> keine Kachel, Knoepfe wie bisher) und
            # "Musik beim Sprechen leiser" (aeltere Server: fehlt -> an; Saga entscheidet ohnehin selbst)
            "medien": _medien(z.get("medien")), "ducking": z["ducking"] if isinstance(z.get("ducking"), bool) else True,
            # 3051: "Player ohne Lautstaerkeregelung pausieren" (aeltere Server: fehlt -> an)
            "ducking_pause": z["ducking_pause"] if isinstance(z.get("ducking_pause"), bool) else True,
            # 3172: Stimme der Sprachausgabe (aeltere Server: fehlt -> lokal)
            "stimme": stimme_bereinigen(z.get("stimme"))}


async def _thread_ganz(fn, *args):
    """fn im Thread ausfuehren. Wird der aufrufende Task waehrenddessen abgebrochen (z. B. lokales /api/trennen), wartet
    der Helfer, bis der Thread fertig ist, und gibt den Abbruch dann weiter - sonst laeuft der Thread weiter und setzt
    z. B. das Token nachtraeglich doch noch."""
    fut = asyncio.ensure_future(asyncio.to_thread(fn, *args))
    fut.add_done_callback(lambda f: f.cancelled() or f.exception())       # Fehler nach einem Abbruch nicht als unbeachtet melden
    try:
        return await asyncio.shield(fut)
    except asyncio.CancelledError:
        while not fut.done():
            try:
                await asyncio.wait({fut})
            except asyncio.CancelledError:
                pass
        raise


class Dienst:
    def __init__(self, konfig, speicher, einstellungen, version, ssl_kontext=None, log=print, rng=None):
        self.k = konfig
        self.speicher = speicher
        self.einst = einstellungen
        self.version = version
        self.ssl_kontext = ssl_kontext
        self.log = log
        self.rng = rng
        # Zeiten (Tests verkuerzen sie)
        self.min_poll_s = 1.0
        self.zustand_s = float(konfig.zustand_s)
        self.offline = (OFFLINE_BASIS_S, OFFLINE_DECKEL_S)
        self.sperre_zeiten = (SPERRE_BASIS_S, SPERRE_DECKEL_S)
        self.unlesbar_zeiten = None   # Tests: (Basis, Deckel) statt UNLESBAR_*
        self.bestaetigung_s = BESTAETIGUNG_S
        # Zustand fuer die Oberflaeche
        self.phase = "start"
        self.kopplung = None          # Anzeige der laufenden Kopplung
        self.qr_svg = ""
        self.konto = None             # {besitzer_name, name, raum}
        self.zustand = None
        self.sperre = None            # {code, text, naechste}
        self.offline_info = None      # {seit, naechste}
        self.bestaetigung_bis = 0.0
        self.hinweis = ""
        self.start_hinweis = ""       # Startansicht: dauerhaft unlesbares Token
        self.timer = []               # Timer aus der Sprachkette (client_actions): [{id, name, ende, dauer}]
        self.player_befehl = {"n": 0, "aktion": ""}   # 3128: letzter Player-Befehl der Sprache (zeigen|schliessen|festhalten), n zaehlt hoch
        self._undo = {}               # lokale id -> (rg-token, ablauf)
        self._beobachter = set()
        self._jetzt = asyncio.Event()
        self._weiter_koppeln = asyncio.Event()
        self._adresse_da = asyncio.Event()
        self._task = None
        self._aktion_lock = asyncio.Lock()
        self._ha_laeuft = {}          # 3082: id der HA-Aktion -> gesperrt bis (monotonic; inf solange die Anfrage laeuft)
        self.ha_sperre_s = HA_SPERRE_S
        self.ha_nachfrage_s = HA_NACHFRAGE_S
        self._ha_nachfrage = None     # 3086: geplante zweite Abfrage nach einem Knopf (eine fuer alle Tipps in kurzer Folge)
        self._medien_laeuft = {}      # 3051: (id, befehl) -> gesperrt bis (monotonic; inf solange die Anfrage laeuft)
        self.medien_takt_s = MEDIEN_TAKT_S
        self.medien_sperre_s = MEDIEN_SPERRE_S
        self.medien_nachfrage_s = MEDIEN_NACHFRAGE_S
        self._medien_nachfrage = None
        self._cover = {}              # 3051: (id, Kennung) -> (Typ, Bytes), die letzten COVER_CACHE_MAX (Saga hat es auch zwischengespeichert)
        self._bib_bilder = {}         # 3192: (id, k) -> (Typ, Bytes), in Reihenfolge des Abrufs (aelteste zuerst raus)
        self._bib_bytes = 0
        self._bib_fehl = {}           # (id, k) -> Zeitpunkt (monotonic) des letzten Fehlschlags
        self._bib_sem = asyncio.Semaphore(BIB_BILD_PARALLEL)
        self._bib_laeuft = {}         # (id, k, enqueue) -> gesperrt bis (monotonic; inf solange die Anfrage laeuft)
        self._bib_nachfrage = None
        self.client = None
        self.zaehler = {"hallo": 0}
        self._hallo_ok = None         # Token, fuer das hallo zuletzt geklappt hat (danach nicht bei jeder Runde)
        self._tok = None              # Token im Arbeitsspeicher: None = noch nicht gelesen, "" = keins
        self.bei_abbruch = None       # wird aufgerufen, wenn der Ablauf unerwartet abbricht (__main__: Dienst beenden)
        self.sprachkette = Sprachkette(self, getattr(konfig, "sprache_socket", ""), getattr(konfig, "sprache", "de"),
                                       an=bool(getattr(konfig, "sprache_an", False)), log=log,
                                       stumm=self.einst.get("mikro_aus") is True)     # 3193: gilt ab dem Start
        if getattr(self.einst, "unlesbar", False):
            self.log("saga-raum: einstellungen.json unlesbar - Mikrofon bleibt aus, bis es am Display eingeschaltet wird")
        # 3128: Wiedergabe auf dem Display selbst (Saga-Bruecke); das Ducking der Sprachkette senkt dort die Lautstaerke lokal
        self.wiedergabe = Wiedergabe(self, log=log, rng=rng)
        self.sprachkette.lokales_ducking = self.wiedergabe.ducking
        # 3054: Helligkeit - gemerkte Einstellung gilt schon vor dem ersten /zustand (auch offline)
        self.licht = helligkeit.Regler(log=log, vertrauen_bis=self.einst.get("helligkeit_sensor_bis"),
                                       merken=lambda bis: self.einst.setzen(helligkeit_sensor_bis=bis))
        self.licht.einstellen(self.einst.get("helligkeit"), self.einst.get("ruhig") is True)
        self._licht_hinweis = ""

    # --- Adresse ------------------------------------------------------------------------------------------------
    @property
    def adresse(self):
        return self.k.saga_adresse or self.einst.get("saga_adresse") or ""

    def _client(self):
        a = self.adresse
        if self.client is None or self.client.adresse != a:
            if self.client is not None:
                asyncio.ensure_future(self.client.schliessen())
            self.client = SagaClient(a, self.version, ssl_kontext=self.ssl_kontext)
        return self.client

    def _backoff(self, zeiten):
        return Backoff(zeiten[0], zeiten[1], rng=self.rng)

    # --- Oberflaeche --------------------------------------------------------------------------------------------
    def ansicht(self):
        if self.phase in ("start", "einrichten", "koppeln"):
            return self.phase
        if self.bestaetigung_bis > time.time() and self.sperre is None:
            return "gekoppelt"
        if self.sperre is not None:
            return "gesperrt"
        if self.offline_info is not None:
            return "offline"
        return "ruhe"

    def darstellung(self):
        """3039: Theme und "Bewegung reduzieren": aus dem letzten /zustand, davor aus dem gemerkten Wert (einstellungen.json),
        damit die Oberflaeche beim Start nicht kurz Hell zeigt. Hell steht als leerer Text."""
        z = self.zustand if self.zustand is not None else self.einst.werte
        t = z.get("theme")
        return {"theme": t if t in THEMES and t != "hell" else "", "ruhig": z.get("ruhig") is True}

    def _darstellung_merken(self, z):
        neu = {"theme": z.get("theme") if z.get("theme") in THEMES and z.get("theme") != "hell" else "", "ruhig": z.get("ruhig") is True}
        if neu == {"theme": self.einst.get("theme", ""), "ruhig": self.einst.get("ruhig", False)}:
            return
        try:
            self.einst.setzen(**neu)
        except OSError as ex:
            self.log(f"saga-raum: Darstellung nicht gemerkt ({type(ex).__name__})")

    def wachwoerter_geaendert(self):
        """3188: Der Rechner meldet andere Wake-Word-Modelle (oder ein anderes aktives) - beim naechsten Abruf hallo erneut
        schicken, damit Saga die Auswahl kennt (aeltere Server ignorieren die Felder)."""
        self._hallo_ok = None

    def anzeige(self):
        """3193: Schalter am Display selbst (einstellungen.json, auch ohne Saga): player_aus = Player-Karte ausgeblendet.
        3227: nicht_gemerkt = Schalter, deren Wert nur im Speicher steht (Schreiben gescheitert, nach einem Neustart weg)."""
        offen = getattr(self.einst, "ungespeichert", ())
        return {"player_aus": self.einst.get("player_aus") is True,
                "nicht_gemerkt": [n for n in ("mikro_aus", "player_aus") if n in offen]}

    def _schalter_merken(self, name, wert):
        """3193: Schalter am Display (mikro_aus, player_aus) in einstellungen.json. Der Wert gilt sofort (auch wenn das
        Schreiben scheitert, steht er im Speicher); -> gemerkt (bool)."""
        try:
            self.einst.setzen(**{name: wert})
            return True
        except OSError as ex:
            self.einst.werte[name] = wert
            self.log(f"saga-raum: {name} nicht gemerkt ({type(ex).__name__})")
            return False

    async def mikro_schalten(self, aus):
        """3193: Mikrofon am Display aus (aus=True) oder wieder an. Wirkt im Dienst: der Rechner bekommt aktiv=false und
        schliesst die Aufnahme; gemerkt fuer den naechsten Start."""
        if not isinstance(aus, bool):
            return 400, {"fehler": "ungültige Anfrage"}
        gemerkt = self._schalter_merken("mikro_aus", aus)
        self.sprachkette.stumm_setzen(aus)
        return 200, {"ok": True, "aus": aus, "gemerkt": gemerkt}

    async def player_anzeigen(self, aus):
        """3193: Player-Karte in der Kachel Zuhause ausblenden (aus=True) oder wieder einblenden; nur Anzeige, die Player
        und die Wiedergabe laufen unveraendert weiter."""
        if not isinstance(aus, bool):
            return 400, {"fehler": "ungültige Anfrage"}
        gemerkt = self._schalter_merken("player_aus", aus)
        self.melden()
        return 200, {"ok": True, "aus": aus, "gemerkt": gemerkt}

    def schnappschuss(self):
        return {"v": 1, "version": self.version, "ansicht": self.ansicht(), "jetzt": time.time(),
                "einrichtung": {"adresse": self.adresse, "fest": bool(self.k.saga_adresse), "wlan": bool(self.k.wlan_befehl)},
                "kopplung": self.kopplung, "konto": self.konto, "zustand": self.zustand, "sperre": self.sperre,
                "offline": self.offline_info, "timer": self.timer, "hinweis": self.hinweis, "player_befehl": self.player_befehl,
                "start_hinweis": self.start_hinweis, "darstellung": self.darstellung(), "anzeige": self.anzeige(),
                "sprache": self.sprachkette.schnappschuss(), "wiedergabe": self.wiedergabe.schnappschuss()}

    def beobachten(self, fn):
        self._beobachter.add(fn)

    def vergessen(self, fn):
        self._beobachter.discard(fn)

    def _licht_aktivitaet(self):
        """3054: Aktivierung (Sprachkette nicht in Ruhe) oder ein neuer Hinweis (z. B. Timer abgelaufen): kurz heller."""
        if self.sprachkette.phase != "ruhe":
            self.licht.aktivitaet()
        if self.hinweis != self._licht_hinweis:
            self._licht_hinweis = self.hinweis
            if self.hinweis:
                self.licht.aktivitaet()

    def _licht_merken(self, z):
        self.licht.einstellen(z["helligkeit"], z["ruhig"], z["zeitzone"])
        if self.einst.get("helligkeit") != z["helligkeit"]:
            try:
                self.einst.setzen(helligkeit=z["helligkeit"])
            except OSError as ex:
                self.log(f"saga-raum: Helligkeit nicht gemerkt ({type(ex).__name__})")

    async def beruehrt(self):
        """3054: Beruehrung der Oberflaeche (gedrosselt von app.js): kurz heller."""
        self.licht.aktivitaet()
        return 200, {"ok": True}

    def melden(self):
        self.sprachkette.lage()
        self._licht_aktivitaet()
        s = self.schnappschuss()
        for fn in list(self._beobachter):
            try:
                fn(s)
            except Exception as ex:  # noqa: BLE001 - eine kaputte Verbindung darf den Dienst nicht stoppen
                self.log(f"saga-raum: Beobachter {type(ex).__name__}")
                self._beobachter.discard(fn)

    # --- Lebenszyklus --------------------------------------------------------------------------------------------
    def starten(self):
        if self._task is None or self._task.done():
            self._task = asyncio.ensure_future(self._lauf())
        self.sprachkette.starten()
        self.licht.starten()
        self.wiedergabe.starten()
        return self._task

    async def anhalten(self):
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass
            self._task = None

    async def beenden(self):
        if self._ha_nachfrage is not None:
            self._ha_nachfrage.cancel()
        await self.anhalten()
        await self.sprachkette.beenden()
        await self.wiedergabe.beenden()
        await self.licht.beenden()
        if self.client is not None:
            await self.client.schliessen()

    async def _lauf(self):
        unlesbar = 0
        unlesbar_backoff = Backoff(UNLESBAR_BASIS_S, UNLESBAR_DECKEL_S, rng=self.rng)
        if self.unlesbar_zeiten is not None:
            unlesbar_backoff = Backoff(*self.unlesbar_zeiten, rng=self.rng)
        try:
            while True:
                if not self.adresse:
                    self.phase = "einrichten"
                    self.melden()
                    self._adresse_da.clear()
                    await self._adresse_da.wait()
                    continue
                try:
                    token = await asyncio.to_thread(self._token)
                    if token is None:
                        await self._koppeln()
                except geheim.Unlesbar:
                    # nicht neu koppeln - das wuerde das vorhandene Token ersetzen; spaeter erneut lesen, mit wachsendem
                    # Abstand (dauerhaft unlesbar: kein Log-Fluss alle 30 s) und ab dem dritten Versuch mit Hinweis
                    unlesbar += 1
                    w = unlesbar_backoff.naechste()
                    self.log(f"saga-raum: Token gerade nicht lesbar (Versuch {unlesbar}) - naechster Versuch in {w:.0f} s")
                    self.phase = "start"
                    if unlesbar >= UNLESBAR_HINWEIS_AB:
                        self.start_hinweis = TEXT_START_UNLESBAR
                    self.melden()
                    await self._warten(w)
                    continue
                unlesbar, self.start_hinweis = 0, ""
                unlesbar_backoff.zuruecksetzen()
                if token is not None:
                    await self._betrieb(token)
        except asyncio.CancelledError:
            raise
        except Exception as ex:  # noqa: BLE001 - systemd startet neu
            self.log(f"saga-raum: Ablauf abgebrochen ({type(ex).__name__})")
            if self.bei_abbruch is not None:
                self.bei_abbruch()
            raise

    async def _warten(self, s, ereignis=None):
        ereignis = ereignis or self._jetzt
        try:
            await asyncio.wait_for(ereignis.wait(), timeout=max(0.0, s))
        except asyncio.TimeoutError:
            pass
        ereignis.clear()

    # --- Geheimnisse ---------------------------------------------------------------------------------------------
    def _token(self):
        """Token aus dem Speicher (einmal gelesen, danach aus dem Arbeitsspeicher - Entschluesseln per TPM ist langsam)."""
        if self._tok is None:
            raw = self.speicher.lesen(geheim.TOKEN)
            if raw is None and self.speicher.vorhanden(geheim.TOKEN):
                raise geheim.Unlesbar("token")                # nicht als "keins" merken
            try:
                t = raw.decode("ascii").strip() if raw is not None else ""
            except UnicodeDecodeError:
                t = ""
            self._tok = t if TOKEN_RX.fullmatch(t) else ""
        return self._tok or None

    async def _token_speichern(self, t):
        """Nur das Schreiben laeuft im Thread (und wird bei Abbruch abgewartet); der Zwischenspeicher wird in der
        Ereignisschleife gesetzt. Waehrend des Schreibens bleibt der alte Stand (sonst liest ein paralleles _token() die
        Datei mitten im Wechsel und setzt danach einen veralteten Wert); nach einem Fehler oder Abbruch gilt er als
        ungelesen."""
        try:
            await _thread_ganz(self.speicher.schreiben, geheim.TOKEN, t)
        except BaseException:
            self._tok = None
            raise
        self._tok = t

    async def _token_weg(self):
        try:
            await _thread_ganz(self.speicher.loeschen, geheim.TOKEN)
        except BaseException:
            self._tok = None
            raise
        self._tok = ""

    def _schluessel(self):
        raw = self.speicher.lesen(geheim.SCHLUESSEL)
        if raw is not None and len(raw) == 32:
            return Ed25519PrivateKey.from_private_bytes(raw)
        k = Ed25519PrivateKey.generate()
        self.speicher.schreiben(geheim.SCHLUESSEL, k.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw,
                                                                  serialization.NoEncryption()))
        return k

    async def _token_loeschen(self):
        self.wiedergabe.stoppen("entkoppelt")                 # 3128: nichts spielt ohne Kopplung weiter
        await self._token_weg()
        self.konto = None
        self.zustand = None
        self.sperre = None
        self.offline_info = None
        self.bestaetigung_bis = 0.0
        self._undo.clear()
        self._darstellung_merken({"theme": "", "ruhig": False})       # 3039: ohne Konto kein gemerktes Theme
        self._licht_merken({"helligkeit": helligkeit.bereinigen(None), "ruhig": False, "zeitzone": ""})   # 3054: aus

    # --- Kopplung ------------------------------------------------------------------------------------------------
    def _link(self, r, code):
        """QR-Link: immer zur konfigurierten Saga-Adresse. Den Link des Servers (BASE_URL) uebernimmt das Display nicht,
        es prueft ihn nur und meldet eine Abweichung im Log (ohne Link und Code) - ein falsch eingestelltes oder
        untergeschobenes BASE_URL kann so keinen fremden Host in den QR-Code bringen."""
        eigen = f"{self.adresse}/raum/koppeln?c={code}"
        link = r.get("link")
        if link is not None and not _link_passt(link, self.adresse, code):
            self.log("saga-raum: Kopplungs-Link des Servers passt nicht zur konfigurierten Saga-Adresse "
                     "- QR-Code nutzt die konfigurierte Adresse (Saga-Adresse des Displays oder BASE_URL des Servers pruefen)")
        return eigen

    def _kopplung_setzen(self, **kw):
        self.kopplung = dict(kw)
        self.melden()

    async def _koppeln(self):
        self.phase = "koppeln"
        self.kopplung = {"status": "starte"}
        self.qr_svg = ""
        self.melden()
        key = await asyncio.to_thread(self._schluessel)
        pub = key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        off, sperre = self._backoff(self.offline), self._backoff(self.sperre_zeiten)
        neustarts = 0
        while await asyncio.to_thread(self._token) is None:
            api = self._client()
            try:
                r = await api.koppeln_start(_b64(pub))
            except Offline:
                w = off.naechste()
                self._kopplung_setzen(status="offline", naechste=time.time() + w)
                await self._warten(w, self._weiter_koppeln)
                continue
            except ZuViele as ex:
                self._kopplung_setzen(status="zu_viele", naechste=time.time() + ex.retry_s)
                await self._warten(ex.retry_s, self._weiter_koppeln)
                continue
            except SagaFehler as ex:
                w = sperre.naechste()
                self._kopplung_setzen(status="nicht_moeglich", text=_s(ex.text, 200), naechste=time.time() + w)
                await self._warten(w, self._weiter_koppeln)
                continue
            off.zuruecksetzen()
            sperre.zuruecksetzen()
            code = r.get("code")
            sitzung = {k: r.get(k) for k in ("pid", "abhol_geheimnis", "challenge")}
            if not siegel.code_gueltig(code) or not all(isinstance(v, str) and 0 < len(v) <= 200 for v in sitzung.values()):
                w = sperre.naechste()
                self._kopplung_setzen(status="fehler", naechste=time.time() + w)
                await self._warten(w, self._weiter_koppeln)
                continue
            link = self._link(r, code)
            self.qr_svg = qr.svg(link)
            ttl = r.get("expires_in") if isinstance(r.get("expires_in"), (int, float)) else 600
            poll = r.get("poll_s") if isinstance(r.get("poll_s"), (int, float)) else 3
            self.kopplung = {"status": "wartet", "code": code, "code_anzeige": siegel.anzeige(code), "link": link,
                             "qr": secrets.token_hex(4),
                             "symbole": [{"id": m, "name": siegel.NAMEN[m]} for m in siegel.symbole(pub, code)],
                             "ablauf": time.time() + float(ttl)}
            self.melden()
            ergebnis = await self._abholen(key, sitzung, float(ttl), float(poll))
            if ergebnis == "fertig":
                return
            if ergebnis == "abgelehnt":
                self._kopplung_setzen(status="konto_abgelehnt")
                await self._warten(3600, self._weiter_koppeln)
                neustarts = 0
                continue
            neustarts += 1
            if neustarts >= AUTO_NEUSTARTS:
                self._kopplung_setzen(status="pausiert")
                await self._warten(24 * 3600, self._weiter_koppeln)
                neustarts = 0

    async def _abholen(self, key, sitzung, ttl, poll):
        """Status abfragen bis gekoppelt -> 'fertig' | 'neu' | 'abgelaufen' | 'abgelehnt'."""
        pid, geheimnis, challenge = sitzung["pid"], sitzung["abhol_geheimnis"], sitzung["challenge"]
        poll = min(30.0, max(self.min_poll_s, poll))
        ende = time.monotonic() + ttl + ABHOL_TTL_S + 30
        ablehnungen, sofort = 0, False
        while True:
            if time.monotonic() > ende:
                return "abgelaufen"
            if not sofort:
                await self._warten(poll, self._weiter_koppeln)
            sofort = False
            sig = key.sign((SIG_PREFIX + pid + "|" + challenge).encode("utf-8"))
            try:
                s = await self._client().koppeln_status(pid, geheimnis, challenge, _b64(sig))
            except (Offline, ZuViele) as ex:
                # Antwort verloren (auch die Wiederholung nach einer Ablehnung): die Ablehnungen zaehlen nur direkt
                # hintereinander - sonst wuerde eine verlorene "gekoppelt"-Antwort zwischen zwei Ablehnungen die Sitzung
                # verwerfen, obwohl status beim naechsten Mal das (neue) Token liefert
                ablehnungen = 0
                if isinstance(ex, ZuViele):
                    await self._warten(ex.retry_s, self._weiter_koppeln)
                continue
            except Abgelehnt as ex:
                neu = ex.daten.get("challenge")
                ablehnungen += 1
                if ex.status != 401 or ablehnungen >= 2 or not isinstance(neu, str) or not 0 < len(neu) <= 200:
                    return "neu"
                challenge, sofort = neu, True          # einmal mit der neuen Herausforderung wiederholen
                continue
            except SagaFehler:
                continue
            ablehnungen = 0
            if isinstance(s.get("challenge"), str) and 0 < len(s["challenge"]) <= 200:
                challenge = s["challenge"]
            st = s.get("status")
            if st == "wartet":
                continue
            if st == "abgelaufen":
                return "abgelaufen"
            if st == "abgelehnt":
                return "abgelehnt"
            if st == "abgeholt":                       # Token ging verloren und kommt nicht wieder: neu koppeln
                self.hinweis = "Die Kopplung wurde schon abgeholt. Bitte neu koppeln."
                return "neu"
            if st != "gekoppelt":
                continue
            token = s.get("token")
            if not isinstance(token, str) or not TOKEN_RX.fullmatch(token):
                continue
            await self._token_speichern(token)                      # zuerst sichern, dann melden
            self.konto = {"besitzer_name": _s(s.get("besitzer_name"), 80), "name": _s(s.get("name"), 60),
                          "raum": _s(s.get("raum"), 60)}
            self._kopplung_setzen(status="abschluss")
            # Ab hier nie wieder status fuer diese Sitzung (Pruefer-Auflage zur Token-Rotation): Abfragen laufen strikt
            # seriell in dieser Schleife, eine spaete Antwort kann also kein neueres Token ueberschreiben. Lehnt Saga das
            # gerade gespeicherte Token beim ersten hallo ab (z. B. am Handy sofort entfernt), wird NICHT erneut status
            # gefragt - das koennte ein eben entferntes Geraet zurueckholen -, sondern neu gekoppelt (neuer Code).
            if await self._erstes_hallo(token) == "entkoppelt":
                await self._token_weg()
                self.konto = None
                self.hinweis = "Saga hat die Kopplung nicht angenommen. Bitte neu koppeln."
                return "neu"
            return "fertig"

    async def _erstes_hallo(self, token):
        off = self._backoff(self.offline)
        while True:
            try:
                d = await self._client().hallo(token, self.sprachkette.wachwoerter())
            except Entkoppelt:
                return "entkoppelt"
            except (Gesperrt, NichtAngemeldet):
                self.phase = "betrieb"
                return "ok"                                   # Betrieb zeigt "gesperrt" und prueft weiter
            except ZuViele as ex:
                await asyncio.sleep(ex.retry_s)
                continue
            except SagaFehler:
                await asyncio.sleep(off.naechste())
                continue
            self.zaehler["hallo"] += 1
            self._hallo_ok = token
            self._konto_aus(d)
            self.phase = "betrieb"
            self.kopplung = None
            self.qr_svg = ""
            self.hinweis = ""
            self.bestaetigung_bis = time.time() + self.bestaetigung_s
            self.melden()
            return "ok"

    def _konto_aus(self, d):
        k = dict(self.konto or {})
        for f, n in (("besitzer_name", 80), ("name", 60), ("raum", 60)):
            if isinstance(d.get(f), str):
                k[f] = _s(d[f], n)
        self.konto = k

    # --- Betrieb -------------------------------------------------------------------------------------------------
    async def _betrieb(self, token):
        self.phase = "betrieb"
        self.kopplung = None
        self.melden()
        off, sperre = self._backoff(self.offline), self._backoff(self.sperre_zeiten)
        while True:
            api = self._client()
            try:
                if self._hallo_ok != token:
                    d = await api.hallo(token, self.sprachkette.wachwoerter())
                    self.zaehler["hallo"] += 1
                    self._hallo_ok = token
                    self._konto_aus(d)
                z = await api.zustand(token)
            except Entkoppelt:
                self.log("saga-raum: Display entkoppelt - Token geloescht")
                await self._token_loeschen()
                self.hinweis = "Dieses Display ist nicht mehr gekoppelt."
                return
            except (Gesperrt, NichtAngemeldet) as ex:
                w = sperre.naechste()
                self.wiedergabe.stoppen("gesperrt")           # 3128
                code = ex.code if isinstance(ex, Gesperrt) else "anmeldung"
                self.sperre = {"code": code, "text": TEXTE_SPERRE.get(code, TEXTE_SPERRE["raum_gesperrt"]),
                               "naechste": time.time() + w}
                self.offline_info = None
                self.melden()
                await self._warten(w)
                continue
            except ZuViele as ex:
                await self._warten(ex.retry_s)
                continue
            except SagaFehler:                                   # Offline und unerwartete Antworten
                w = off.naechste()
                self.offline_info = {"seit": (self.offline_info or {}).get("seit") or time.time(), "naechste": time.time() + w}
                self.melden()
                await self._warten(w)
                continue
            off.zuruecksetzen()
            sperre.zuruecksetzen()
            self.sperre = None
            self.offline_info = None
            self.zustand = zustand_bereinigen(z)
            jetzt_cover = {(m["id"], m["cover"]) for m in self.zustand["medien"] if m["cover"]}
            for k in [k for k in self._cover if k not in jetzt_cover]:
                del self._cover[k]                              # 3051: nur die Bilder der gerade gezeigten Player behalten
            ids = {m["id"] for m in self.zustand["medien"] if m["bibliothek"]}
            for k in [k for k in self._bib_bilder if k[0] not in ids]:
                self._bib_bytes -= len(self._bib_bilder.pop(k)[1])      # 3192: Bilder eines Players ohne Bibliothek weg
            self._darstellung_merken(self.zustand)
            self._licht_merken(self.zustand)
            self.sprachkette.server_sprache(self.zustand["sprache"])
            self.sprachkette.server_folgemodus(self.zustand["folgemodus"])
            self.sprachkette.server_hoeren(self.zustand["hoeren"])
            self.sprachkette.server_wachwort(self.zustand["wake_word"])
            self.melden()
            await self._warten(self._takt())

    def _takt(self):
        """Abstand bis zum naechsten /zustand: kuerzer, solange ein Player spielt oder pausiert (Titel, Fortschritt)."""
        z = self.zustand or {}
        if any(m["zustand"] in MEDIEN_AKTIV for m in z.get("medien") or []):
            return min(self.zustand_s, self.medien_takt_s)
        return self.zustand_s

    def jetzt_abfragen(self):
        self._jetzt.set()

    # --- Aktionen der Oberflaeche --------------------------------------------------------------------------------
    async def einrichten(self, adresse):
        if self.k.saga_adresse:
            return 409, {"fehler": "Die Saga-Adresse ist fest eingestellt."}
        try:
            vorhanden = await asyncio.to_thread(self._token) is not None
        except geheim.Unlesbar:
            return 503, {"fehler": TEXT_UNLESBAR}
        if vorhanden:
            return 409, {"fehler": "Erst trennen, dann eine andere Adresse einstellen."}
        try:
            a = adresse_pruefen(adresse)
        except KonfigFehler as ex:
            return 400, {"fehler": str(ex)}
        async with self._aktion_lock:
            await self.anhalten()
            self.einst.setzen(saga_adresse=a)
            self.hinweis = ""
            self.starten()
            self._adresse_da.set()
        return 200, {"ok": True, "adresse": a}

    async def adresse_aendern(self):
        """Zurueck zum Assistenten (nur ohne Kopplung und ohne feste Adresse)."""
        try:
            gekoppelt = bool(self.k.saga_adresse) or await asyncio.to_thread(self._token) is not None
        except geheim.Unlesbar:
            return 503, {"fehler": TEXT_UNLESBAR}
        if gekoppelt:
            return 409, {"fehler": "Nicht möglich, solange das Display gekoppelt ist."}
        async with self._aktion_lock:
            await self.anhalten()
            self.phase = "einrichten"
            self.kopplung = None
            self.melden()
        return 200, {"ok": True}

    async def adresse_behalten(self):
        if self.phase == "einrichten" and self.adresse:
            self.starten()
        return 200, {"ok": True}

    async def neu_koppeln(self):
        self._weiter_koppeln.set()
        return 200, {"ok": True}

    async def weiter(self):
        self.bestaetigung_bis = 0.0
        self.melden()
        return 200, {"ok": True}

    async def trennen(self):
        """"Das bin ich nicht - trennen": entkoppeln am Server, Token loeschen, neu koppeln. Das lokale Token wird
        auch dann geloescht, wenn Saga nicht erreichbar ist (der Hinweis nennt das)."""
        async with self._aktion_lock:
            await self.anhalten()
            try:
                token = await asyncio.to_thread(self._token)
            except geheim.Unlesbar:
                self.starten()
                return 503, {"fehler": TEXT_UNLESBAR}
            am_server = True
            if token is not None:
                try:
                    await self._client().entkoppeln(token)
                except Entkoppelt:
                    pass
                except SagaFehler as ex:                      # auch 401 raum_anmeldung_fehlt (Proxy): am Server unbestaetigt
                    am_server = False
                    self.log(f"saga-raum: entkoppeln am Server nicht moeglich ({type(ex).__name__})")
            await self._token_loeschen()
            self.hinweis = "" if am_server else ("Getrennt. Saga war nicht erreichbar – das Display steht dort evtl. noch "
                                                 "unter Einstellungen › Verbindungen › Raumdisplays und kann dort entfernt werden.")
            self.starten()
        return 200, {"ok": True, "am_server": am_server}

    async def _mit_token(self, fn):
        try:
            token = await asyncio.to_thread(self._token)
        except geheim.Unlesbar:
            return 503, {"fehler": TEXT_UNLESBAR}
        if token is None or self.phase != "betrieb":
            return 409, {"fehler": "Nicht gekoppelt."}
        try:
            return 200, await fn(self._client(), token)
        except Entkoppelt:
            await self.anhalten()
            await self._token_loeschen()
            self.starten()
            return 409, {"fehler": "Dieses Display ist nicht mehr gekoppelt."}
        except (Gesperrt, NichtAngemeldet):
            self.jetzt_abfragen()
            return 403, {"fehler": "Das Display ist gesperrt."}
        except ZuViele:
            return 429, {"fehler": "Zu viele Anfragen – bitte kurz warten."}
        except HaFehler as ex:                                   # 3082: ehrlicher Satz von Saga statt "nicht erreichbar"
            return 502, {"fehler": _s(ex.text, 200) or _s(ex.daten.get("sagen"), 200) or TEXT_HA_FEHLER}
        except Offline:
            return 503, {"fehler": "Saga ist nicht erreichbar."}
        except Abgelehnt as ex:
            self.jetzt_abfragen()
            return 400 if ex.status < 500 else 503, {"fehler": _s(ex.text, 200) or "Nicht möglich.", "code": ex.code}

    def _undo_merken(self, d):
        rg = d.get("rueckgaengig")
        if not isinstance(rg, str) or not rg.startswith("rg_") or len(rg) > 64:
            return None
        jetzt = time.time()
        for k in [k for k, v in self._undo.items() if v[1] <= jetzt]:
            del self._undo[k]
        while len(self._undo) >= UNDO_MAX:
            self._undo.pop(next(iter(self._undo)))
        lid = secrets.token_urlsafe(9)
        gueltig = d.get("gueltig") if isinstance(d.get("gueltig"), (int, float)) else 60
        self._undo[lid] = (rg, jetzt + min(float(gueltig), 600))
        return lid

    async def abhaken(self, liste, eintrag):
        if _int(liste) is None or _int(eintrag) is None:
            return 400, {"fehler": "ungültige Anfrage"}
        st, d = await self._mit_token(lambda api, t: api.abhaken(t, liste, eintrag))
        if st != 200:
            return st, d
        self.jetzt_abfragen()
        return 200, {"ok": True, "undo": self._undo_merken(d)}

    async def oeffnen(self, liste, eintrag):
        """3044 (Nachtrag): abgehakten Punkt einer Checklisten-Seite wieder aufhaken."""
        if _int(liste) is None or _int(eintrag) is None:
            return 400, {"fehler": "ungültige Anfrage"}
        st, d = await self._mit_token(lambda api, t: api.oeffnen(t, liste, eintrag))
        if st != 200:
            return st, d
        self.jetzt_abfragen()
        return 200, {"ok": True}

    async def eintrag(self, liste, text):
        text = " ".join(text.split()) if isinstance(text, str) else ""
        if _int(liste) is None or not text or len(text) > TEXT_MAX:
            return 400, {"fehler": "Text fehlt oder ist zu lang."}
        st, d = await self._mit_token(lambda api, t: api.eintrag(t, liste, text))
        if st != 200:
            return st, d
        self.jetzt_abfragen()
        return 200, {"ok": True, "undo": self._undo_merken(d)}

    async def rueckgaengig(self, lid):
        v = self._undo.pop(lid, None) if isinstance(lid, str) else None
        if v is None or v[1] <= time.time():
            return 410, {"fehler": "Rückgängig ist nicht mehr möglich."}
        st, d = await self._mit_token(lambda api, t: api.rueckgaengig(t, v[0]))
        self.jetzt_abfragen()
        return st, ({"ok": True} if st == 200 else d)

    async def zuhoeren(self):
        if self.phase != "betrieb" or self.sperre is not None:
            return 409, {"fehler": "Nicht gekoppelt."}
        return await self.sprachkette.zuhoeren()

    async def sprache_schliessen(self):
        return await self.sprachkette.schliessen()

    async def nachlesen_schliessen(self, kid):
        """3053: Karte zum Nachlesen schliessen (kid = id der gezeigten Karte)."""
        return await self.sprachkette.nachlesen_schliessen(kid if isinstance(kid, str) and len(kid) <= 20 else None)

    async def timer_stoppen(self, tid):
        if not isinstance(tid, str) or not self.sprachkette.timer_stoppen(tid):
            return 404, {"fehler": "Timer nicht gefunden."}
        return 200, {"ok": True}

    async def aktion(self, aid):
        """3082: Knopf einer Home-Assistant-Aktion. Nur eine id aus den zuletzt von Saga gelieferten "aktionen" geht an
        POST /ha/aktion (Saga prueft die Freigabe erneut). Dieselbe Aktion laeuft nie zweimal gleichzeitig und ist nach
        jeder Anfrage noch ha_sperre_s gesperrt (zwei schnelle Tipps, zweites Fenster: ein "toggle" schaltet nicht hin und
        zurueck). Rueckgaengig (nur wenn Saga die Gegen-Aktion freigegeben hat) laeuft ueber /api/rueckgaengig."""
        bekannt = {a["id"] for a in (self.zustand or {}).get("aktionen") or []}
        if not isinstance(aid, str) or aid not in bekannt:
            return 404, {"fehler": TEXT_HA_UNBEKANNT}
        jetzt = time.monotonic()
        for k in [k for k, bis in self._ha_laeuft.items() if bis <= jetzt]:
            del self._ha_laeuft[k]
        if aid in self._ha_laeuft:
            return 409, {"fehler": "Läuft schon."}
        self._ha_laeuft[aid] = float("inf")
        try:
            st, d = await self._mit_token(lambda api, t: api.ha_aktion(t, aid))
        finally:
            self._ha_laeuft[aid] = time.monotonic() + self.ha_sperre_s
        if st == 400 and d.get("code") == "raum_nicht_gefunden":       # inzwischen nicht mehr freigegeben
            return 404, {"fehler": TEXT_HA_UNBEKANNT}
        if st != 200:
            return st, d
        self.jetzt_abfragen()                                           # Anzeigen und Knoepfe gleich neu holen ...
        if self._ha_nachfrage is not None:                              # ... und 3086: kurz danach noch einmal (Geraete
            self._ha_nachfrage.cancel()                                 # melden den neuen Zustand oft erst nach dem Aufruf)
        self._ha_nachfrage = asyncio.get_running_loop().call_later(self.ha_nachfrage_s, self.jetzt_abfragen)
        # 3086: zustand_erwartet (neuere Server) zeigt die Oberflaeche, bis HA den neuen Zustand meldet
        return 200, {"ok": True, "sagen": _s(d.get("sagen"), 200), "undo": self._undo_merken(d),
                     "zustand_erwartet": _s(d.get("zustand_erwartet"), 60)}

    async def medien_befehl(self, mid, befehl, wert=None):
        """3051: Knopf der Kachel "Jetzt laeuft". Nur eine id aus dem letzten /zustand und nur ein Befehl aus den "funktionen" dieses
        Players gehen an POST /medien/{id}/befehl (Saga prueft Freigabe und supported_features erneut). Derselbe Befehl laeuft nie
        zweimal gleichzeitig und ist danach kurz gesperrt (Doppeltipp).
        3128: dazu spulen (wert = Sekunden), zufall (bool), wiederholen (aus|alle|titel), lautstaerke (0..1) - nur, wenn "kann" des
        Players sie nennt, mit geprueftem Wert; sie sind nach der Anfrage nicht gesperrt (der Regler schickt mehrere Werte; die Oberflaeche
        fasst zusammen). Die Antwort der Lautstaerke nennt den gesetzten Wert und ob der Nachtdeckel gegriffen hat (gedeckelt)."""
        m = next((x for x in (self.zustand or {}).get("medien") or [] if x["id"] == mid), None) if isinstance(mid, str) else None
        if m is None or not m["erreichbar"]:
            return 404, {"fehler": TEXT_MEDIEN_UNBEKANNT}
        stell = isinstance(befehl, str) and befehl in MEDIEN_STELL
        if stell:
            daten = _stellwert(befehl, wert)
            if daten is None:
                return 400, {"fehler": "Ungültiger Wert."}
            if MEDIEN_STELL[befehl] not in (m.get("kann") or []):
                return 400, {"fehler": "Das kann dieser Player nicht."}
        elif befehl not in MEDIEN_FUNKTIONEN or befehl not in m["funktionen"]:
            return 400, {"fehler": "Das kann dieser Player nicht."}
        else:
            daten = {}
        key, jetzt = (mid, befehl), time.monotonic()
        for k in [k for k, bis in self._medien_laeuft.items() if bis <= jetzt]:
            del self._medien_laeuft[k]
        if key in self._medien_laeuft:
            return 409, {"fehler": "Läuft schon."}
        self._medien_laeuft[key] = float("inf")
        try:
            st, d = await self._mit_token(lambda api, t: api.medien_befehl(t, mid, befehl, daten))
        finally:
            self._medien_laeuft[key] = time.monotonic() + (0.0 if stell else self.medien_sperre_s)
        if st == 400 and d.get("code") == "raum_nicht_gefunden":
            return 404, {"fehler": TEXT_MEDIEN_UNBEKANNT}
        if st != 200:
            return st, d
        self.jetzt_abfragen()
        if self._medien_nachfrage is not None:
            self._medien_nachfrage.cancel()
        self._medien_nachfrage = asyncio.get_running_loop().call_later(self.medien_nachfrage_s, self.jetzt_abfragen)
        out = {"ok": True}
        if stell and befehl == "lautstaerke":
            out["gedeckelt"] = d.get("gedeckelt") is True
            gesetzt = _zahl(d.get("lautstaerke"), 0, 1, 2)
            if gesetzt is not None:
                out["lautstaerke"] = gesetzt
        return 200, out

    async def medien_cover(self, mid, v):
        """3051: Cover eines Players der letzten /zustand-Antwort (Kennung muss passen) -> (Typ, Bytes) oder None. Saga holt das
        Bild von Home Assistant; hier landet es nur im Arbeitsspeicher (die letzten COVER_CACHE_MAX)."""
        m = next((x for x in (self.zustand or {}).get("medien") or [] if x["id"] == mid), None) if isinstance(mid, str) else None
        if m is None or not m["cover"] or v != m["cover"]:
            return None
        key = (mid, v)
        if key in self._cover:
            return self._cover[key]
        try:
            token = await asyncio.to_thread(self._token)
            if token is None or self.phase != "betrieb":
                return None
            typ, roh = await self._client().medien_cover(token, mid, v)
        except (SagaFehler, ValueError, geheim.Unlesbar):
            return None
        for k in [k for k in self._cover if k[0] == mid]:
            del self._cover[k]
        while len(self._cover) >= COVER_CACHE_MAX:
            del self._cover[next(iter(self._cover))]
        self._cover[key] = (typ, roh)
        return typ, roh

    # --- Bibliothek (3192) ---------------------------------------------------------------------------------------------
    def _bib_spieler(self, mid):
        """Nur ein Player des letzten /zustand, der laut Saga eine Bibliothek hat."""
        if not isinstance(mid, str):
            return None
        return next((x for x in (self.zustand or {}).get("medien") or [] if x["id"] == mid and x["bibliothek"]), None)

    async def _bib(self, fn):
        """Aufruf bei Saga -> (Status, Daten). Abgelaufene Kennung -> 410 (neu: true), kein Player/keine Bibliothek (auch ein
        aelterer Saga-Server ohne die Endpunkte) -> 404 (keine: true) - die Oberflaeche blendet das ohne Meldung aus."""
        st, d = await self._mit_token(fn)
        if st != 400:
            return st, d
        code = d.get("code") or ""
        if code == "raum_bibliothek_unbekannt":
            return 410, {"fehler": TEXT_BIB_ABGELAUFEN, "neu": True}
        if code in ("raum_keine_bibliothek", "raum_nicht_gefunden", ""):
            return 404, {"fehler": TEXT_MEDIEN_UNBEKANNT, "keine": True}
        return 400, {"fehler": d.get("fehler") or "Nicht möglich."}

    @staticmethod
    def _bib_eintraege(roh):
        out, ks = [], set()
        for e in roh if isinstance(roh, list) else []:
            if len(out) >= BIB_LISTE_MAX:
                break
            if not isinstance(e, dict) or not isinstance(e.get("k"), str) or not BIB_K_RX.fullmatch(e["k"]) or e["k"] in ks \
                    or e.get("art") not in BIB_ARTEN or not _s(e.get("titel"), 120):
                continue
            ks.add(e["k"])
            out.append({"k": e["k"], "titel": _s(e.get("titel"), 120), "unter": _s(e.get("unter"), 80), "art": e["art"],
                        "spielbar": e.get("spielbar") is True, "oeffnen": e.get("oeffnen") is True, "bild": e.get("bild") is True})
        return out

    async def bibliothek(self, mid, k=None):
        """Ordner der Bibliothek (ohne k: die Reiter) bzw. Inhalt eines Eintrags (k aus einer frueheren Antwort) -> (Status, Daten)."""
        if self._bib_spieler(mid) is None:
            return 404, {"fehler": TEXT_MEDIEN_UNBEKANNT, "keine": True}
        if k is not None and not (isinstance(k, str) and BIB_K_RX.fullmatch(k)):
            return 400, {"fehler": "ungültige Anfrage"}
        st, d = await self._bib(lambda api, t: api.bibliothek(t, mid, k))
        if st != 200:
            return st, d
        if k is None:
            ordner, arten = [], set()
            for o in d.get("ordner") if isinstance(d.get("ordner"), list) else []:
                if isinstance(o, dict) and o.get("art") in BIB_ORDNER and o["art"] not in arten and isinstance(o.get("k"), str) \
                        and BIB_K_RX.fullmatch(o["k"]) and _s(o.get("titel"), 40):
                    arten.add(o["art"])
                    ordner.append({"k": o["k"], "art": o["art"], "titel": _s(o["titel"], 40)})
            return 200, {"ordner": ordner}
        return 200, {"titel": _s(d.get("titel"), 120), "art": d.get("art") if d.get("art") in BIB_ARTEN else "",
                     "eintraege": self._bib_eintraege(d.get("eintraege")), "gekappt": d.get("gekappt") is True}

    async def bibliothek_suche(self, mid, q):
        if self._bib_spieler(mid) is None:
            return 404, {"fehler": TEXT_MEDIEN_UNBEKANNT, "keine": True}
        q = " ".join(q.split()) if isinstance(q, str) else ""
        if not BIB_SUCHE_MIN <= len(q) <= BIB_SUCHE_LAENGE or not q.isprintable():
            return 400, {"fehler": "ungültige Anfrage"}
        st, d = await self._bib(lambda api, t: api.bibliothek_suche(t, mid, q))
        if st != 200:
            return st, d
        return 200, {"eintraege": self._bib_eintraege(d.get("eintraege")), "gekappt": d.get("gekappt") is True}

    async def bibliothek_spielen(self, mid, k, enqueue):
        """Einen Eintrag der Bibliothek spielen (play = jetzt, next = als Naechstes). Nur eine Kennung aus einer Antwort von Saga
        (Saga prueft sie erneut gegen die Erlaubnisliste dieses Displays). Derselbe Eintrag ist danach kurz gesperrt (Doppeltipp)."""
        if self._bib_spieler(mid) is None:
            return 404, {"fehler": TEXT_MEDIEN_UNBEKANNT, "keine": True}
        if not (isinstance(k, str) and BIB_K_RX.fullmatch(k)) or enqueue not in BIB_ENQUEUE:
            return 400, {"fehler": "ungültige Anfrage"}
        key, jetzt = (mid, k, enqueue), time.monotonic()
        for x in [x for x, bis in self._bib_laeuft.items() if bis <= jetzt]:
            del self._bib_laeuft[x]
        if key in self._bib_laeuft:
            return 409, {"fehler": "Läuft schon."}
        self._bib_laeuft[key] = float("inf")
        try:
            st, d = await self._bib(lambda api, t: api.bibliothek_spielen(t, mid, k, enqueue))
        finally:
            self._bib_laeuft[key] = time.monotonic() + BIB_SPERRE_S
        if st != 200:
            return st, d
        self.jetzt_abfragen()
        if self._bib_nachfrage is not None:
            self._bib_nachfrage.cancel()
        self._bib_nachfrage = asyncio.get_running_loop().call_later(self.medien_nachfrage_s, self.jetzt_abfragen)
        return 200, {"ok": True}

    async def bibliothek_bild(self, mid, k):
        """Cover eines Eintrags -> (Typ, Bytes) oder None. Saga holt das Bild vom Music-Assistant-Rechner des Kontos; hier landet es nur
        im Arbeitsspeicher (BIB_BILD_N Bilder, BIB_BILD_BYTES gesamt, hoechstens BIB_BILD_PARALLEL Abrufe gleichzeitig)."""
        if self._bib_spieler(mid) is None or not (isinstance(k, str) and BIB_K_RX.fullmatch(k)):
            return None
        key = (mid, k)
        if key in self._bib_bilder:
            return self._bib_bilder[key]
        if time.monotonic() - self._bib_fehl.get(key, -1e9) < BIB_BILD_FEHL_S:
            return None
        async with self._bib_sem:
            if key in self._bib_bilder:
                return self._bib_bilder[key]
            try:
                token = await asyncio.to_thread(self._token)
                if token is None or self.phase != "betrieb":
                    return None
                typ, roh = await self._client().bibliothek_bild(token, mid, k)
            except (SagaFehler, ValueError, geheim.Unlesbar):
                if len(self._bib_fehl) > 500:
                    self._bib_fehl.clear()
                self._bib_fehl[key] = time.monotonic()
                return None
        self._bib_bilder[key] = (typ, roh)
        self._bib_bytes += len(roh)
        while self._bib_bilder and (len(self._bib_bilder) > BIB_BILD_N or self._bib_bytes > BIB_BILD_BYTES):
            self._bib_bytes -= len(self._bib_bilder.pop(next(iter(self._bib_bilder)))[1])
        return typ, roh

    async def wlan(self, ssid, passwort):
        """Andockstelle WLAN (Ticket 13): wlan.befehl bekommt die SSID als Argument und das Passwort (UTF-8, ohne
        Zeilenende) auf stdin - nie auf der Befehlszeile, nie im Log."""
        if not self.k.wlan_befehl:
            return 404, {"fehler": "WLAN-Einrichtung ist hier nicht vorgesehen."}
        if not isinstance(ssid, str) or not 0 < len(ssid.encode("utf-8")) <= SSID_MAX or "\x00" in ssid:
            return 400, {"fehler": "SSID ungültig"}
        if not isinstance(passwort, str) or len(passwort) > PASSWORT_MAX or "\x00" in passwort:
            return 400, {"fehler": "Passwort ungültig"}

        def lauf():
            return subprocess.run([self.k.wlan_befehl, ssid], input=passwort.encode("utf-8"), capture_output=True,
                                  timeout=WLAN_TIMEOUT_S, env={"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"}).returncode
        try:
            rc = await asyncio.get_running_loop().run_in_executor(None, lauf)
        except (OSError, subprocess.SubprocessError) as ex:
            self.log(f"saga-raum: WLAN-Befehl {type(ex).__name__}")
            return 500, {"fehler": "WLAN-Einrichtung fehlgeschlagen."}
        self.log(f"saga-raum: WLAN-Befehl rc={rc}")
        if rc != 0:
            return 502, {"fehler": "Verbindung mit dem WLAN fehlgeschlagen."}
        return 200, {"ok": True}


def _link_passt(link, adresse, code):
    """True, wenn link == <adresse>/raum/koppeln?c=<code> (Host ohne Gross-/Kleinschreibung, Port 443 implizit)."""
    if not isinstance(link, str) or len(link) > 400 or any(c.isspace() for c in link):
        return False
    try:
        u = urlsplit(link)
        if u.scheme.lower() != "https" or u.fragment or u.query != f"c={code}" or not u.path.endswith("/raum/koppeln"):
            return False
        return _norm(adresse_pruefen(f"https://{u.netloc}{u.path[:-len('/raum/koppeln')]}")) == _norm(adresse)
    except (ValueError, KonfigFehler):
        return False


def _norm(adresse):
    """Host mit Umlauten (IDN) und Punycode-Schreibweise vergleichbar machen (beide -> Punycode)."""
    u = urlsplit(adresse)
    host = u.hostname or ""
    try:
        host = host.encode("idna").decode("ascii")
    except UnicodeError:
        pass
    host = f"[{host}]" if ":" in host else host
    return f"{u.scheme}://{host}{f':{u.port}' if u.port else ''}{u.path}"
