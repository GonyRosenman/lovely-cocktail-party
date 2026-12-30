#!/bin/zsh
set -eu
: "${VL_GUARD_PID:?run through resource_guard.py}"
cd "${0:A:h}/.."
export BLOOD_JOBS=1 BLOOD_THREADS=1 BLOOD_JOBSERVER_SLOTS=1 RAYON_NUM_THREADS=1 MACOSX_DEPLOYMENT_TARGET=14.4
export BLOOD_STD_STORE="$(dirname "$LOVE_BIN")/std-store" BLOOD_CC=/opt/homebrew/opt/llvm@20/bin/clang
base="$PWD/vendor/sherpa_onnx"
mkdir -p "$RUN/reader"
cp optional/{reader.c,reader.blood} "$RUN/reader/"
cp "$base/include/sherpa-onnx/c-api/c-api.h" "$RUN/reader/"
cd "$RUN"
echo 'Workspace { members: ["reader"] }' > workspace.blood
cat > reader/package.blood <<EOF
Package {
  name: "reader"
  entry: "reader.main"
  ffi: Ffi {
    symbols: ["vl_zip_*"]
    macos: Link {
      c_sources: ["reader.c"]
      c_flags: ["-O2"]
    }
  }
}
EOF
"$LOVE_BIN" build reader.main --target macos-arm64 --release -o "$RUN/VoiceReader"
