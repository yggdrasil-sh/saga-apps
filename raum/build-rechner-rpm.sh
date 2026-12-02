#!/bin/sh
# RPM saga-raum-rechner (x86_64) bauen - in einem Wegwerf-Container (fedora:45, "--rm"), nie auf dem Display (3011).
# Auf einem Bau-Rechner mit podman oder docker startet das Skript den Container selbst; nur das RPM landet in dist/.
#   sh build-rechner-rpm.sh     -> dist/saga-raum-rechner-<version>-<release>.x86_64.rpm
# Laeuft es schon in einem Container (CI), baut es direkt (dnf install -y rpm-build systemd-rpm-macros python3.13).
# Laedt die Wheels aus rechner-requirements.txt (nur mit passender SHA-256) und baut daraus das Paket.
set -eu
cd "$(dirname "$0")"
. ./tools/bau-container.sh
if ! im_container; then
  container_bau build-rechner-rpm.sh "rpm-build systemd-rpm-macros python3.13"
  ls -1t dist/saga-raum-rechner-[0-9]*.x86_64.rpm | head -n 1
  exit 0
fi
command -v rpmbuild >/dev/null || { echo "rpmbuild fehlt" >&2; exit 1; }
command -v python3.13 >/dev/null || { echo "python3.13 fehlt" >&2; exit 1; }
VL=../tools/version-label.sh
R=${RAUM_RELEASE:-$(sh "$VL" --rpm-release)}
PV=$(sh "$VL" --base)
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
TOP=${RAUM_RPM_TOPDIR:-$T/rpmbuild}
DIST=${RAUM_DIST:-dist}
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
mkdir -p "$DIST"
cp -f "$RPM" "$DIST/saga-raum-rechner-$PV-$R.x86_64.rpm"
echo "$(cd "$DIST" && pwd)/saga-raum-rechner-$PV-$R.x86_64.rpm"
