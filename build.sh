#!/bin/sh
set -eu
export BLOOD_JOBS=1 RAYON_NUM_THREADS=1 BLOOD_THREADS=1 BLOOD_JOBSERVER_SLOTS=1
export MACOSX_DEPLOYMENT_TARGET=14.4
cd "$(dirname "$0")"
if [ -x /opt/homebrew/opt/llvm@20/bin/clang ]; then export BLOOD_CC="${BLOOD_CC:-/opt/homebrew/opt/llvm@20/bin/clang}"; fi
if [ -z "${VL_GUARD_PID:-}" ] && [ -e libvoice.dylib ]; then
    exec python3 -B resource_guard.py --build --seconds 240 -- "./$(basename "$0")" "$@"
fi
: "${LOVE_BIN:=lovec}"
if [ -z "${BLOOD_STD_STORE:-}" ]; then
 export BLOOD_STD_STORE="$(dirname "$(command -v "$LOVE_BIN")")/std-store"
fi
"$LOVE_BIN" test core
"$LOVE_BIN" build voice --target macos-arm64 --release --emit cdylib --emit-header voice.h -o libvoice.dylib
