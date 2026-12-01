#!/bin/sh
# RPM fuer saga-raum (Raumdisplay-Dienst) bauen - Fedora / AlmaLinux 10, lokal oder in CI.
# Voraussetzung: dnf install -y rpm-build python3 systemd-rpm-macros
#   sh build-rpm.sh                    -> dist/saga-raum-<version>-<release>.noarch.rpm (+ ~/rpmbuild/RPMS/noarch/)
#   RAUM_RELEASE=2 sh build-rpm.sh     -> Release-Nummer erzwingen
# Version und Release wie die Linux-App (../tools/version-label.sh): offizielles Release x.y.z-1, sonst x.y.z-0.rcN.
set -eu
cd "$(dirname "$0")"
command -v rpmbuild >/dev/null || { echo "rpmbuild fehlt: dnf install -y rpm-build python3 systemd-rpm-macros" >&2; exit 1; }
V=$(sed -n 's/^VERSION = "\([^"]*\)".*/\1/p' saga_raum/__init__.py)
[ -n "$V" ] || { echo "VERSION in saga_raum/__init__.py nicht gefunden" >&2; exit 1; }
VL=../tools/version-label.sh
LABEL=$(sh "$VL")
R=${RAUM_RELEASE:-$(sh "$VL" --rpm-release)}
PV=$(sh "$VL" --base)
echo "saga-raum $LABEL (RPM $PV-$R)"
TOP=${RAUM_RPM_TOPDIR:-$HOME/rpmbuild}
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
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
mkdir -p dist
cp -f "$RPM" "dist/saga-raum-$PV-$R.noarch.rpm"
echo "$(pwd)/dist/saga-raum-$PV-$R.noarch.rpm"
