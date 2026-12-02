"""Satzteilung fuer die Sprachausgabe (Ticket 3050): Die Antwort wird in Saetze geteilt, der erste wird sofort
synthetisiert und abgespielt, die weiteren waehrend der Wiedergabe vorbereitet.

Reine Textfunktion ohne Abhaengigkeiten (gut testbar). Regeln:
- Satzende: . ! ? ... und CJK-Zeichen, gefolgt von Leerraum oder Textende (Anfuehrungszeichen/Klammern danach gehoeren
  noch zum Satz). Kein Ende bei Abkuerzungen ("z. B.", "ca.", "Nr."), Einzelbuchstaben, Zahlen ("3.5", "10.30 Uhr"),
  Ordnungszahlen und Datum ("am 3. Mai", "2.12. morgen") und wenn danach klein weitergeht.
- Sehr kurze Saetze werden mit dem naechsten zusammengefasst (kein Stottern bei "Ja. Gern.").
- Zu lange Saetze werden an Komma/Semikolon/Doppelpunkt, sonst an Leerraum geteilt; Thai ohne Satzpunkt nach Leerraum
  bzw. Laenge (ohne ein Zeichen vom Wort abzureissen). Der erste Teil ist kuerzer, damit der erste Ton frueher kommt."""

ENDE = ".!?…。！？"
CJK_ENDE = "。！？"
SCHLIESS = "\"'”’»)]“„«"
KLAUSEL = ",;:–—"

# Woerter, nach denen ein Punkt nie ein Satzende ist (klein geschrieben, ohne Punkt)
ABKUERZUNGEN = frozenset((
    "z", "b", "ca", "nr", "bzw", "ggf", "evtl", "vgl", "inkl", "dr", "prof", "hr", "fr", "str", "tel", "abb", "bd",
    "no", "mr", "mrs", "ms", "st", "vs", "approx", "sr", "sra", "ud", "uds", "dpto", "pag", "ej", "tel", "mind", "max",
    "min", "std", "sek", "jh", "jhd", "geb", "gest", "ev", "zzgl", "exkl", "anm", "fa", "ing", "dipl", "mio", "mrd",
    "kap", "abs", "ggfs", "ua", "da", "sog", "usf", "ff", "ct", "dt", "tsd",
))
MONATE = frozenset((
    "januar", "jaenner", "jänner", "februar", "märz", "maerz", "april", "mai", "juni", "juli", "august",
    "september", "oktober", "november", "dezember",
    "january", "february", "march", "june", "july", "october", "december",
    "enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre",
    "diciembre",
    "января", "февраля", "марта",
    "апреля", "мая", "июня", "июля",
    "августа", "сентября",
    "октября", "ноября",
    "декабря",
))

# Grenzen in Zeichen: (kleinste Laenge eines Teils, groesste Laenge, groesste Laenge des ersten Teils)
GRENZEN = {"th": (25, 110, 70)}
STANDARD_GRENZEN = (24, 220, 110)
MIN_TEIL = 30                       # kein Schnitt, der einen Teil kuerzer als das macht (ausser Thai: halbe Mindestlaenge)


def _wort_vor(text, i):
    """Wort unmittelbar vor Index i (ohne fuehrende Klammern/Anfuehrungszeichen)."""
    j = i
    while j > 0 and not text[j - 1].isspace():
        j -= 1
    return text[j:i].lstrip("\"'“„«([")


def _wort_nach(text, k):
    """(naechstes Zeichen, naechstes Wort kleingeschrieben) hinter Index k, Leerraum uebersprungen."""
    n = len(text)
    j = k + 1
    while j < n and text[j].isspace():
        j += 1
    if j >= n:
        return "", ""
    e = j
    while e < n and not text[e].isspace():
        e += 1
    wort = text[j:e].strip("\"'“„»«()[].,;:!?…").lower()
    return text[j], wort


def _kein_ende(text, i, k):
    """True, wenn der einzelne Punkt bei Index i (Schluss-Zeichen bis k) kein Satzende ist."""
    wort = _wort_vor(text, i)
    nx, nwort = _wort_nach(text, k)
    if not nx:
        return False
    w = wort.lower()
    if len(wort) == 1 and wort.isalpha():
        return True                    # "z. B.", "J. Smith"
    if w in ABKUERZUNGEN:
        return True
    if "." in wort and all(len(t) <= 2 and t.isalpha() for t in wort.split(".")):
        return True                    # "d.h", "z.B"
    if nx.islower():
        return True                    # klein weiter: "ca. fuenf", "3. mai"
    if wort.isdigit() and len(wort) <= 2 and nwort in MONATE:
        return True                    # "am 3. Mai"
    return False


def _satzweise(text):
    """Text -> Liste von Saetzen (ohne Laengen-Regeln)."""
    out, start, i, n = [], 0, 0, len(text)
    while i < n:
        c = text[i]
        if c not in ENDE:
            i += 1
            continue
        j = i
        while j + 1 < n and text[j + 1] in ENDE:
            j += 1
        k = j
        while k + 1 < n and text[k + 1] in SCHLIESS:
            k += 1
        grenze = k + 1 >= n or text[k + 1].isspace() or c in CJK_ENDE
        if c == "\u2026" or (c == "." and j > i):
            ende = not _klein_danach(text, k)         # Auslassungspunkte: nur vor Grossschreibung ein Ende
        elif c == ".":
            ende = not _kein_ende(text, i, k)
        else:
            ende = True
        if grenze and ende:
            teil = text[start:k + 1].strip()
            if teil:
                out.append(teil)
            start = k + 1
        i = k + 1
    rest = text[start:].strip()
    if rest:
        out.append(rest)
    return out


def _klein_danach(text, k):
    nx, _ = _wort_nach(text, k)
    return bool(nx) and nx.islower()


def _thai_sicher(text, pos):
    """Schnittstelle fuer Thai ohne Leerraum: pos so verschieben (nach links), dass kein Wort zerrissen wird:
    nicht vor Vokal-/Tonzeichen, nicht hinter ein Vordervokal-Zeichen."""
    def kombi(ch):
        o = ord(ch)
        return o == 0x0E31 or 0x0E34 <= o <= 0x0E3A or 0x0E47 <= o <= 0x0E4E

    def vorn(ch):
        return 0x0E40 <= ord(ch) <= 0x0E44
    while pos > 1 and (kombi(text[pos]) or vorn(text[pos - 1])):
        pos -= 1
    return pos


def _schnitt(text, grenze, mindest, klausel_nur):
    """Schnittstelle (Index, ab dem der Rest beginnt) fuer einen Teil <= grenze, oder None."""
    fenster = text[:grenze + 1]
    best = -1
    for i in range(len(fenster) - 1, mindest - 1, -1):
        if fenster[i] in KLAUSEL and i + 1 < len(text) and text[i + 1] == " ":
            best = i + 1
            break
    if best < 0 and not klausel_nur:
        sp = fenster.rfind(" ", mindest)
        if sp >= 0:
            best = sp
    if best < 0 and not klausel_nur:
        best = _thai_sicher(text, grenze)
    return best if best > 0 else None


def _lang_teilen(satz, grenze, mindest, klausel_nur=False):
    out = []
    while len(satz) > grenze:
        pos = _schnitt(satz, grenze, mindest, klausel_nur)
        if pos is None:
            break
        out.append(satz[:pos].strip())
        satz = satz[pos:].strip()
        klausel_nur = False
    if satz:
        out.append(satz)
    return out


def teilen(text, sprache="de"):
    """Antworttext -> Liste von Teilen fuer die Sprachausgabe (nie leer ausser bei leerem Text)."""
    text = " ".join(text.split()) if isinstance(text, str) else ""
    if not text:
        return []
    mini, maxi, erster = GRENZEN.get(sprache, STANDARD_GRENZEN)
    mindest = mini if sprache == "th" else MIN_TEIL
    saetze = _satzweise(text)
    # kurze Saetze mit dem naechsten zusammenfassen (solange das Ergebnis nicht zu lang wird)
    teile, puffer = [], ""
    for s in saetze:
        if puffer and len(puffer) + 1 + len(s) > maxi:
            teile.append(puffer)
            puffer = ""
        puffer = f"{puffer} {s}" if puffer else s
        if len(puffer) >= mini:
            teile.append(puffer)
            puffer = ""
    if puffer:
        if teile and len(puffer) < mini and len(teile[-1]) + 1 + len(puffer) <= maxi:
            teile[-1] += " " + puffer
        else:
            teile.append(puffer)
    # den ersten Teil kurz halten (frueher erster Ton), alle zu langen teilen
    if teile and len(teile[0]) > erster:
        pos = _schnitt(teile[0], erster, mindest // 2 if sprache == "th" else MIN_TEIL, sprache != "th")
        if pos:
            teile[0:1] = [teile[0][:pos].strip(), teile[0][pos:].strip()]
    out = []
    for t in teile:
        out.extend(_lang_teilen(t, maxi, mindest))
    return [t for t in out if t]
