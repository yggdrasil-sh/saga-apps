#!/bin/sh
# RPM fuer saga-raum (Raumdisplay-Dienst) bauen - NIE auf dem Raumdisplay selbst (Bugs-DB 3011).
# Auf einem Bau-Rechner mit podman oder docker: baut in einem Wegwerf-Container (fedora:45, "--rm"), installiert dort
# rpm-build und legt nur das fertige RPM nach dist/. Auf dem Rechner selbst wird nichts installiert.
#   sh build-rpm.sh                    -> dist/saga-raum-<version>-<release>.noarch.rpm
#   RAUM_RELEASE=2 sh build-rpm.sh     -> Release-Nummer erzwingen
# Laeuft das Skript schon in einem Container (CI-Job mit "container:"), baut es direkt dort
# (Voraussetzung: dnf install -y rpm-build python3 systemd-rpm-macros).
# Version und Release wie die Linux-App (../tools/version-label.sh): offizielles Release x.y.z-1, sonst x.y.z-0.rcN.
set -eu
cd "$(dirname "$0")"
. ./tools/bau-container.sh
if ! im_container; then
  container_bau build-rpm.sh "rpm-build python3 systemd-rpm-macros"
  ls -1t dist/saga-raum-[0-9]*.noarch.rpm | head -n 1
  exit 0
fi
command -v rpmbuild >/dev/null || { echo "rpmbuild fehlt: dnf install -y rpm-build python3 systemd-rpm-macros" >&2; exit 1; }
V=$(sed -n 's/^VERSION = "\([^"]*\)".*/\1/p' saga_raum/__init__.py)
[ -n "$V" ] || { echo "VERSION in saga_raum/__init__.py nicht gefunden" >&2; exit 1; }
VL=../tools/version-label.sh
LABEL=$(sh "$VL")
R=${RAUM_RELEASE:-$(sh "$VL" --rpm-release)}
PV=$(sh "$VL" --base)
echo "saga-raum $LABEL (RPM $PV-$R)"
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
# eigener Bau-Ordner im Temp-Ordner (nie ~/rpmbuild anfassen)
TOP=${RAUM_RPM_TOPDIR:-$T/rpmbuild}
DIST=${RAUM_DIST:-dist}
S="$T/saga-raum-$PV"
mkdir -p "$S" "$TOP/SOURCES" "$TOP/RPMS" "$TOP/BUILD" "$TOP/SPECS" "$TOP/SRPMS"
cp -a saga_raum data README.md "$S/"
cp ../LICENSE "$S/LICENSE"
printf '%s\n' '"""Erzeugt von build-rpm.sh beim Paketbau."""' "VERSION_LABEL = \"$LABEL\"" > "$S/saga_raum/_buildinfo.py"
find "$T" -name __pycache__ -prune -exec rm -rf {} +
tar -C "$T" -czf "$TOP/SOURCES/saga-raum-$PV.tar.gz" "saga-raum-$PV"
rpmbuild -bb --define "_topdir $TOP" --define "raum_version $PV" --define "raum_release $R" saga-raum.spec
RPM=$(ls -1t "$TOP"/RPMS/noarch/saga-raum-"$PV"-"$R"*.noarch.rpm 2>/dev/null | head -n 1)
[ -n "$RPM" ] || { echo "RPM nicht gefunden" >&2; exit 1; }
mkdir -p "$DIST"
cp -f "$RPM" "$DIST/saga-raum-$PV-$R.noarch.rpm"
echo "$(cd "$DIST" && pwd)/saga-raum-$PV-$R.noarch.rpm"
