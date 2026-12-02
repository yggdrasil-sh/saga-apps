# Gemeinsamer Teil von build-rpm.sh und build-rechner-rpm.sh (wird mit "." eingelesen, Ticket 3011).
# RPMs entstehen nur in einem Wegwerf-Container, nie auf dem Raumdisplay: rpm-build zieht dort Dutzende Pakete nach
# (darunter yama-ptrace-enable, das kernel.yama.ptrace_scope auf 0 setzt).
#   im_container                -> wahr, wenn dieser Prozess schon in einem Container laeuft (podman, docker, CI-Job)
#   container_bau SKRIPT PAKETE -> startet SKRIPT in einem frischen Container (podman, sonst docker) mit "--rm":
#                                  Quellen nur lesbar unter /src, Ergebnis nach raum/dist, nichts sonst auf dem Rechner.
# Einstellbar: RAUM_BAU_IMAGE (Standard registry.fedoraproject.org/fedora:45), RAUM_BAU_CONTAINER (podman|docker).

im_container() {
  [ -f /run/.containerenv ] || [ -f /.dockerenv ] && return 0
  command -v systemd-detect-virt >/dev/null 2>&1 && systemd-detect-virt -cq
}

container_bau() {
  _skript=$1
  _pakete=$2
  _ce=${RAUM_BAU_CONTAINER:-}
  if [ -z "$_ce" ]; then
    if command -v podman >/dev/null 2>&1; then _ce=podman
    elif command -v docker >/dev/null 2>&1; then _ce=docker
    else
      echo "Weder podman noch docker gefunden. Die RPMs werden nur in einem Container gebaut, nie auf dem Display." >&2
      echo "Auf einem Bau-Rechner: dnf install -y podman, dann erneut aufrufen." >&2
      exit 1
    fi
  fi
  _img=${RAUM_BAU_IMAGE:-registry.fedoraproject.org/fedora:45}
  _root=$(cd .. && pwd)
  # Versionslabel hier ermitteln (Git-Historie und Tags), der Container braucht dann kein git
  _label=${SAGA_VERSION_LABEL:-$(sh ../tools/version-label.sh)}
  mkdir -p dist
  echo "Baue $_skript in $_img ($_ce run --rm), Ergebnis: $(pwd)/dist" >&2
  "$_ce" run --rm --security-opt label=disable \
    -v "$_root:/src:ro" -v "$(pwd)/dist:/out" \
    -e SAGA_VERSION_LABEL="$_label" -e RAUM_RELEASE="${RAUM_RELEASE:-}" -e RAUM_DIST=/out \
    "$_img" sh -euc "dnf -y -q install $_pakete >/dev/null
      sh /src/raum/$_skript
      # Besitzer wie dist/ selbst: stimmt fuer rootful und rootless (podman ohne root bildet die Host-UID auf 0 ab)
      chown --reference=/out /out/*.rpm"
}
