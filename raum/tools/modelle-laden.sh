#!/bin/sh
# Modelle des Sprach-Rechners laden und gegen data/modelle.sha256 pruefen (feste Revisionen, kein "latest").
#   sh tools/modelle-laden.sh <zielordner>        (Standard /var/lib/saga-raum-modelle; als root: danach chmod -R a+rX)
# Laedt nur, was fehlt oder nicht passt. Bricht bei jeder falschen Pruefsumme ab und laesst die Datei nicht liegen.
set -eu
HIER=$(cd "$(dirname "$0")/.." && pwd)
ZIEL=${1:-/var/lib/saga-raum-modelle}
SUMMEN=$HIER/data/modelle.sha256
HF=https://huggingface.co
W=$HF/Systran/faster-whisper-base/resolve/ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66
P=$HF/rhasspy/piper-voices/resolve/670c4b326e8dfbdbbe6c14a9c5f56d4bb93dcd05/de/de_DE/thorsten/medium
O=https://github.com/dscripka/openWakeWord/releases/download/v0.5.1
laden() {   # <relativer pfad> <url>
  soll=$(awk -v p="$1" '$2 == p {print $1}' "$SUMMEN")
  [ -n "$soll" ] || { echo "keine Pruefsumme fuer $1" >&2; exit 1; }
  if [ -f "$ZIEL/$1" ] && [ "$(sha256sum "$ZIEL/$1" | cut -d' ' -f1)" = "$soll" ]; then echo "ok      $1"; return; fi
  mkdir -p "$(dirname "$ZIEL/$1")"
  curl -fsSL --proto '=https' -o "$ZIEL/$1.neu" "$2"
  ist=$(sha256sum "$ZIEL/$1.neu" | cut -d' ' -f1)
  if [ "$ist" != "$soll" ]; then rm -f "$ZIEL/$1.neu"; echo "FALSCH  $1 ($ist)" >&2; exit 1; fi
  mv "$ZIEL/$1.neu" "$ZIEL/$1"
  echo "geladen $1"
}
for f in config.json model.bin tokenizer.json vocabulary.txt; do laden "whisper/base/$f" "$W/$f"; done
laden piper/de_DE-thorsten-medium.onnx "$P/de_DE-thorsten-medium.onnx"
laden piper/de_DE-thorsten-medium.onnx.json "$P/de_DE-thorsten-medium.onnx.json"
for f in hey_jarvis_v0.1.onnx melspectrogram.onnx embedding_model.onnx; do laden "wach/$f" "$O/$f"; done
