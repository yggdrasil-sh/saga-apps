#!/bin/sh
# pytest-Gesamtlauf der Linux-App (linux/tests) mit einem Befehl - serielle Ausfuehrung unter Xvfb mit eigenem D-Bus.
#   tools/linux-pytest.sh                      -> Gesamtlauf auf dem Testrechner (HK_TEST_HOST aus Umgebung oder tools/local.env)
#   tools/linux-pytest.sh tests/test_live.py -k bell   -> Argumente gehen unveraendert an pytest
#   tools/linux-pytest.sh --inside [Argumente] -> direkt hier laufen (Fedora-Rechner mit gtk4, libadwaita, python3-gobject,
#                                                 python3-pytest, python3-pynacl, python3-pillow, Xvfb, dbus-daemon)
# WICHTIG: Der Bildschirm muss mindestens 1400x900 gross sein. Der Standard von xvfb-run (640x480x8) ist zu klein: Fenster
# werden gestaucht, und ~15 Tests (Seitenleiste, Tabs, Galerie-Spalten, Glocke ...) schlagen scheinbar grundlos fehl (Bugs-DB 2801).
# Dieses Skript startet Xvfb daher mit 1400x900x24 wie tests/run-container.sh.
# Testrechner: HK_TEST_HOST (z. B. root@testrechner.example.org) aus Umgebung oder tools/local.env (Vorlage tools/local.env.example).
set -e
cd "$(dirname "$0")/.."
SCREEN="-screen 0 1400x900x24 -nolisten tcp"

if [ "${1:-}" = "--inside" ]; then
  shift
  cd linux
  if command -v msgfmt >/dev/null && [ -f po/build-mo.sh ]; then sh po/build-mo.sh build/locale >/dev/null 2>&1 || true; fi
  # Rauschen von Portal/a11y-Diensten im privaten D-Bus ausblenden; Exit-Code von pytest bleibt erhalten
  R=$(mktemp); export R
  dbus-run-session -- sh -c 'xvfb-run -a -s "$0" python3 -m pytest -p no:cacheprovider -W ignore::DeprecationWarning \
      -W ignore::gi.PyGIDeprecationWarning --tb=short -q -rfx "$@"; echo $? > "$R"' "$SCREEN" "$@" 2>&1 \
    | grep -a -v -E "dbus-daemon\[|xdg-desktop-portal|Gtk-WARNING|^$|bus can.t be made" || true
  RC=$(cat "$R" 2>/dev/null || echo 1); rm -f "$R"
  exit "$RC"
fi

H=${HK_TEST_HOST:-}
if [ -z "$H" ] && [ -f tools/local.env ]; then . ./tools/local.env; H=${HK_TEST_HOST:-}; fi
if [ -z "$H" ]; then
  echo "Kein Testrechner angegeben: HK_TEST_HOST setzen oder tools/local.env anlegen (Vorlage: tools/local.env.example)," >&2
  echo "oder mit --inside direkt auf einem Fedora-Rechner laufen lassen." >&2
  exit 2
fi
T=/tmp/hk-pytest-$$.tgz
# Einige Tests lesen auch Dateien ausserhalb von linux/ (tools/, VERSION, docs/, android/, ios/): alle versionierten Dateien (inkl. Index)
git ls-files -z | COPYFILE_DISABLE=1 tar -czf "$T" --null -T -
scp -q -o BatchMode=yes "$T" "$H:$T"
rm -f "$T"
ARGS=""
for a in "$@"; do ARGS="$ARGS '$(printf %s "$a" | sed "s/'/'\\\\''/g")'"; done
ssh -o BatchMode=yes "$H" "D=\$(mktemp -d /tmp/hk-pytest.XXXXXX) && tar -C \$D -xzf $T && rm -f $T && cd \$D && sh tools/linux-pytest.sh --inside $ARGS; R=\$?; rm -rf \$D; exit \$R"
