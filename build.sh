#!/bin/sh
set -eu
export BLOOD_JOBS=1 RAYON_NUM_THREADS=1 BLOOD_THREADS=1 BLOOD_JOBSERVER_SLOTS=1
cd "$(dirname "$0")"

OS="$(uname -s)"
case "$OS" in
  Darwin)
    export MACOSX_DEPLOYMENT_TARGET=14.4
    LIB_NAME="libvoice.dylib"
    TARGET_FLAGS="--target macos-arm64 --release"
    if [ -x /opt/homebrew/opt/llvm@20/bin/clang ]; then
      export BLOOD_CC="${BLOOD_CC:-/opt/homebrew/opt/llvm@20/bin/clang}"
    fi
    ;;
  Linux)
    LIB_NAME="libvoice.so"
    if command -v clang >/dev/null 2>&1; then
      CC_FOR_C="${BLOOD_CC:-clang}"
      TARGET_FLAGS="--release"
    else
      # On Linux hosts without Clang, Blood's built-in libllvm compiles LLVM IR
      # at -O3 under --dev --opt 3 and links cleanly with gcc + GNU ld.
      export BLOOD_CC="${BLOOD_CC:-gcc}"
      export BLOOD_DEV_CC="${BLOOD_DEV_CC:-libllvm}"
      export BLOOD_TEST_CC="${BLOOD_TEST_CC:-libllvm}"
      CC_FOR_C="$BLOOD_CC"
      TARGET_FLAGS="--dev --opt 3"
    fi
    "$CC_FOR_C" -O3 -march=native -fPIC -c core/tensor_portable.c -o core/tensor_portable.o
    ar rcs core/libvl_portable.a core/tensor_portable.o
    rm -f core/tensor_portable.o
    ;;
  *)
    LIB_NAME="libvoice.so"
    TARGET_FLAGS="--release"
    ;;
esac

PYTHON_BIN="${PYTHON_BIN:-python3}"
if ! "$PYTHON_BIN" -c 'import psutil' 2>/dev/null; then
  if [ -x ".venv/bin/python" ] && ".venv/bin/python" -c 'import psutil' 2>/dev/null; then
    PYTHON_BIN=".venv/bin/python"
  fi
fi

if [ -z "${VL_GUARD_PID:-}" ] && [ -e "$LIB_NAME" ]; then
    exec "$PYTHON_BIN" -B resource_guard.py --build --seconds 240 -- "./$(basename "$0")" "$@"
fi

if [ -z "${LOVE_BIN:-}" ]; then
  if command -v lovec >/dev/null 2>&1; then
    LOVE_BIN="lovec"
  elif command -v blood >/dev/null 2>&1; then
    LOVE_BIN="blood"
  else
    LOVE_BIN="lovec"
  fi
fi

if [ -z "${BLOOD_STD_STORE:-}" ]; then
  LOVE_PATH="$(command -v "$LOVE_BIN" 2>/dev/null || printf '%s' "$LOVE_BIN")"
  export BLOOD_STD_STORE="$(dirname "$LOVE_PATH")/std-store"
fi

"$LOVE_BIN" test core
# shellcheck disable=SC2086
"$LOVE_BIN" build voice $TARGET_FLAGS --emit cdylib --emit-header voice.h -o "$LIB_NAME"
