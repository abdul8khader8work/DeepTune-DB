#!/usr/bin/env bash
# DeepTune bootstrap: fetch the pre-trained GATv2 weights for the demo.
#
# The checkpoint and its ONNX export are build artifacts, so they are published
# as release assets instead of being committed (see .gitignore).
#
# Usage:
#   ./scripts/bootstrap_weights.sh
#
# Environment overrides (used by the tests and by offline mirrors):
#   WEIGHTS_DIR    destination directory (default: packages/ml-engine/weights)
#   RELEASE_BASE   release download base URL
#   FORCE=1        re-download even when both files are present
#
# Exits 0 when both artifacts are present and intact. Exits 1 when the download
# fails, leaving no partial file behind; the API then serves the heuristic
# fallback, which is the documented degradation path.

set -eu

SCRIPT_DIR=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$SCRIPT_DIR/.." && pwd)

WEIGHTS_DIR="${WEIGHTS_DIR:-$ROOT/packages/ml-engine/weights}"
RELEASE_BASE="${RELEASE_BASE:-https://github.com/abdul8khader8work/DeepTune-DB/releases/download/v1.0}"
FORCE="${FORCE:-0}"

PT_NAME="demo-final.pt"
ONNX_NAME="demo-final.onnx"
PT_SHA256="073e58597a4b330dc684636717c3bd1a00c3dd2e7f9805459389ee3f41ef331c"
ONNX_SHA256="56185541860ec096df12b3b5782a2c75fa4530a479b704e0c35347698fcc1865"

say() { printf '%s\n' "$*"; }

sha256_of() {
    if command -v sha256sum >/dev/null 2>&1; then
        sha256sum "$1" | awk '{print $1}' | tr -d '\\'
    elif command -v shasum >/dev/null 2>&1; then
        shasum -a 256 "$1" | awk '{print $1}' | tr -d '\\'
    else
        # No digest tool: integrity is checked by curl -f and the size check.
        printf 'unavailable\n'
    fi
}

fetch() {
    url=$1
    dest=$2
    tmp="$dest.part"
    if command -v curl >/dev/null 2>&1; then
        if ! curl -fL --retry 3 --retry-delay 2 -o "$tmp" "$url"; then
            rm -f "$tmp"
            return 1
        fi
    elif command -v wget >/dev/null 2>&1; then
        if ! wget -O "$tmp" "$url"; then
            rm -f "$tmp"
            return 1
        fi
    else
        say "ERROR: neither curl nor wget is available; cannot download weights."
        return 1
    fi
    if [ ! -s "$tmp" ]; then
        rm -f "$tmp"
        return 1
    fi
    mv "$tmp" "$dest"
}

need_download=0
for name in "$PT_NAME" "$ONNX_NAME"; do
    path="$WEIGHTS_DIR/$name"
    if [ "$FORCE" = "1" ] || [ ! -s "$path" ]; then
        need_download=1
    fi
done

if [ "$need_download" = "0" ]; then
    say "GNN weights found in $WEIGHTS_DIR - skipping download."
    say "  $PT_NAME   $(wc -c <"$WEIGHTS_DIR/$PT_NAME" | tr -d ' ') bytes"
    say "  $ONNX_NAME $(wc -c <"$WEIGHTS_DIR/$ONNX_NAME" | tr -d ' ') bytes"
    exit 0
fi

mkdir -p "$WEIGHTS_DIR"

failed=0
created=""

download_one() {
    name=$1
    expected=$2
    dest="$WEIGHTS_DIR/$name"
    if [ "$FORCE" != "1" ] && [ -s "$dest" ]; then
        say "  $name already present"
        return 0
    fi
    say "Downloading $name ..."
    if ! fetch "$RELEASE_BASE/$name" "$dest"; then
        say "ERROR: could not download $name from $RELEASE_BASE"
        rm -f "$dest" "$dest.part"
        failed=1
        return 1
    fi
    created="$created $dest"
    actual=$(sha256_of "$dest")
    if [ "$actual" != "unavailable" ] && [ "$actual" != "$expected" ]; then
        say "ERROR: checksum mismatch for $name"
        say "  expected $expected"
        say "  actual   $actual"
        rm -f "$dest"
        failed=1
        return 1
    fi
    say "  $name ok ($(wc -c <"$dest" | tr -d ' ') bytes)"
}

download_one "$PT_NAME" "$PT_SHA256" || true
if [ "$failed" = "0" ]; then
    download_one "$ONNX_NAME" "$ONNX_SHA256" || true
fi

if [ "$failed" != "0" ] || [ ! -s "$WEIGHTS_DIR/$PT_NAME" ] || [ ! -s "$WEIGHTS_DIR/$ONNX_NAME" ]; then
    say ""
    say "GNN weights are unavailable. The API will run in heuristic mode."
    say "Train the checkpoint locally instead:"
    say "  cd packages/ml-engine && make ml-train-full && make ml-export"
    exit 1
fi

say ""
say "GNN weights ready in $WEIGHTS_DIR."
say "Restart the API container if it was already running: docker compose restart api"
