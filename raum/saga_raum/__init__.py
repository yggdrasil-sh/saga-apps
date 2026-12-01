"""saga-raum: Dienst fuer das Saga-Raumdisplay (Ticket 2965, Plan "Raumdisplay Stufe 1").

Einziger Traeger von Geheimnissen auf dem Geraet (Ed25519-Schluessel der Kopplung, sgr_-Token). Spricht HTTPS nur mit
der konfigurierten Saga-Adresse und liefert die Oberflaeche (HTML/JS) unter http://127.0.0.1:<port> aus; der Browser
haelt nie ein Token."""
VERSION = "2.5.0"


def version_label():
    """Angezeigte Version: beim Paketbau gestempeltes Label (_buildinfo.py), sonst VERSION."""
    try:
        from saga_raum._buildinfo import VERSION_LABEL  # erzeugt von build-rpm.sh
        return VERSION_LABEL
    except ImportError:
        return VERSION
