"""Vergleichssymbole der Kopplung (Spezifikation v1, Server saga/raum_koppeln.py).

PFLICHT: Die Symbole werden hier aus dem EIGENEN oeffentlichen Schluessel und dem Code berechnet - nie vom Server
uebernommen. Nur so faellt am Handy auf, wenn unterwegs ein anderer Schluessel eingesetzt wurde."""
import hashlib

ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"
CODE_LEN = 6
SYM_PREFIX = b"saga-raum-siegel|v1|"
FARBE = "smaragd"
# feste Reihenfolge wie saga.siegel.MOTIV_IDS (Server) - nie umsortieren
MOTIV_IDS = ("yggdrasil", "rabe", "drachenboot", "horn", "rune", "buch", "feder", "schriftrolle", "kerze", "laterne", "mond",
             "sonne", "nordlicht", "berg", "wald", "welle", "kompass", "karte", "schluessel", "schild", "hammer", "axt", "krone",
             "kristall", "trank", "feuer", "stern", "herz", "brief", "sanduhr", "zahnrad", "truhe", "server", "terminal", "katze",
             "teetasse")
NAMEN = {"yggdrasil": "Yggdrasil", "rabe": "Rabe", "drachenboot": "Drachenboot", "horn": "Horn", "rune": "Rune", "buch": "Buch",
         "feder": "Feder", "schriftrolle": "Schriftrolle", "kerze": "Kerze", "laterne": "Laterne", "mond": "Mond", "sonne": "Sonne",
         "nordlicht": "Nordlicht", "berg": "Berg", "wald": "Wald", "welle": "Welle", "kompass": "Kompass", "karte": "Karte",
         "schluessel": "Schlüssel", "schild": "Schild", "hammer": "Hammer", "axt": "Axt", "krone": "Krone", "kristall": "Kristall",
         "trank": "Trank", "feuer": "Feuer", "stern": "Stern", "herz": "Herz", "brief": "Brief", "sanduhr": "Sanduhr",
         "zahnrad": "Zahnrad", "truhe": "Truhe", "server": "Server", "terminal": "Terminal", "katze": "Katze",
         "teetasse": "Teetasse"}


def code_gueltig(code):
    """Code aus der Antwort von start: genau 6 Zeichen aus ALPHABET (ohne Bindestrich)."""
    return isinstance(code, str) and len(code) == CODE_LEN and all(ch in ALPHABET for ch in code)


def anzeige(code):
    """'K7Q4MX' -> 'K7Q-4MX' (nur Anzeige)."""
    return code[:3] + "-" + code[3:]


def symbole(pub_raw, code):
    """pubkey (32 Byte, roh) + Code -> 4 verschiedene Motiv-IDs in Reihenfolge."""
    if not isinstance(pub_raw, (bytes, bytearray)) or len(pub_raw) != 32 or not code_gueltig(code):
        raise ValueError("pubkey oder Code ungueltig")
    d = hashlib.sha256(SYM_PREFIX + bytes(pub_raw) + code.encode("ascii")).digest()
    n = int.from_bytes(d, "big")
    rest = list(MOTIV_IDS)
    out = []
    for _ in range(4):
        n, i = divmod(n, len(rest))
        out.append(rest.pop(i))
    return out
