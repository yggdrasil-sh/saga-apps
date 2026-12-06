#!/bin/sh
# Browser-Tests der Oberflaeche: Buehne (Attrappe + saga-raum) starten, Playwright-Test, Buehne beenden.
#   PYTHONPATH=<aiohttp, qrcode> SHOTS=<ordner> sh tests/browser/lauf.sh
#   SKRIPT=cpu_mess.js statt des Tests: CPU-Messung der Themes
#   SKRIPT=firefox_neuladen.js: Neuladen nach einem Update in Firefox (3086)
#   SKRIPT=raster.js: Raster des Ruhezustands (3027) und Kachel Zuhause (3089), mit Bildern in SHOTS
#   SKRIPT=karussell.js: Player-Karussell (3191) - Vorrang, Haltezeit (gefaelschte Uhr), Vollbild = sichtbarer Player
#   SKRIPT=kopfzeile.js: Kopfzeile (3193) - Noten-Schalter (Player aus, Liste bekommt den Platz), Mikrofon tippen/halten, Neustart
# Ports (nur 127.0.0.1): RAUM_ATT_PORT 9024, RAUM_UI_PORT 9025, RAUM_CTL_PORT 9026
set -u
cd "$(dirname "$0")"
export RAUM_ATT_PORT=${RAUM_ATT_PORT:-9024} RAUM_UI_PORT=${RAUM_UI_PORT:-9025} RAUM_CTL_PORT=${RAUM_CTL_PORT:-9026}
CTL=http://127.0.0.1:$RAUM_CTL_PORT
python3 buehne.py &
P=$!
i=0
until curl -fs "$CTL/status" >/dev/null 2>&1; do
  i=$((i + 1)); [ $i -gt 100 ] && { echo "Buehne startet nicht"; kill $P; exit 1; }
  sleep 0.2
done
RAUM_UI=http://127.0.0.1:$RAUM_UI_PORT RAUM_CTL=$CTL node ${SKRIPT:-raum_ui.js}
RC=$?
curl -fs -X POST "$CTL/ende" >/dev/null 2>&1 || kill $P
wait $P
exit $RC
