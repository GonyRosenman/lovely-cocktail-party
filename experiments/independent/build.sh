#!/bin/sh
set -eu
cd "$(dirname "$0")"
export MACOSX_DEPLOYMENT_TARGET=14.4
if [ -x /opt/homebrew/opt/llvm@20/bin/clang ]; then export BLOOD_CC="${BLOOD_CC:-/opt/homebrew/opt/llvm@20/bin/clang}"; fi
: "${LOVE_BIN:=lovec}"
export BLOOD_STD_STORE="${BLOOD_STD_STORE:-$(dirname "$(command -v "$LOVE_BIN")")/std-store}"
mkdir -p tmp
export TMPDIR="$PWD/tmp"
"$LOVE_BIN" test core
"$LOVE_BIN" build voice --target macos-arm64 --release --emit cdylib --emit-header near.h -o libnear.dylib
