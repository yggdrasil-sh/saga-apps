#!/bin/sh
# RPM saga-raum-rechner (x86_64) bauen - in einem Fedora-Container, nie auf dem Display.
# Voraussetzung: dnf install -y rpm-build systemd-rpm-macros python3.13
#   sh build-rechner-rpm.sh     -> dist/saga-raum-rechner-<version>-<release>.x86_64.rpm
# Laedt die Wheels aus rechner-requirements.txt (nur mit passender SHA-256) und baut daraus das Paket.
set -eu
cd "$(dirname "$0")"
command -v rpmbuild >/dev/null || { echo "rpmbuild fehlt" >&2; exit 1; }
command -v python3.13 >/dev/null || { echo "python3.13 fehlt" >&2; exit 1; }
VL=../tools/version-label.sh
R=${RAUM_RELEASE:-$(sh "$VL" --rpm-release)}
PV=$(sh "$VL" --base)
TOP=${RAUM_RPM_TOPDIR:-$HOME/rpmbuild}
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
mkdir -p "$TOP/SOURCES" "$TOP/RPMS" "$TOP/BUILD" "$TOP/SPECS" "$TOP/SRPMS" "$T/w/wheels" "$T/d/data"
python3.13 -m venv "$T/venv"
"$T/venv/bin/pip" -q download --no-deps --only-binary :all: --require-hashes -d "$T/w/wheels" -r rechner-requirements.txt
tar -C "$T/w" -cf "$TOP/SOURCES/saga-raum-rechner-wheels-$PV.tar" wheels
cp data/saga-raum-rechner data/saga-raum-rechner.service data/saga-raum-rechner-audio.socket \
   data/saga-raum-rechner-steuer.socket data/saga-raum-rechner.sysusers rechner-requirements.txt "$T/d/data/"
tar -C "$T/d" -czf "$TOP/SOURCES/saga-raum-rechner-data-$PV.tar.gz" data
rpmbuild -bb --define "_topdir $TOP" --define "raum_version $PV" --define "raum_release $R" saga-raum-rechner.spec
RPM=$(ls -1t "$TOP"/RPMS/x86_64/saga-raum-rechner-"$PV"-"$R"*.x86_64.rpm 2>/dev/null | head -n 1)
[ -n "$RPM" ] || { echo "RPM nicht gefunden" >&2; exit 1; }
mkdir -p dist
cp -f "$RPM" "dist/saga-raum-rechner-$PV-$R.x86_64.rpm"
echo "$(pwd)/dist/saga-raum-rechner-$PV-$R.x86_64.rpm"
