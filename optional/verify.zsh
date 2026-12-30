#!/bin/zsh
set -eu
: "${VL_GUARD_PID:?run through resource_guard.py}"
: "${RUN:?fresh run directory required}"
cd "${0:A:h}/.."
here="$PWD"
res="${1:-$PWD/../Lovely Cocktail Party Context.app/Contents/Resources}"
clip="$PWD/../../work/fresh/hebrew/0.f32"
mkdir "$RUN/core"
cp optional/turns.blood "$RUN/core/"
cp optional/{observer.m,realtime.inc} "$RUN/"
sed 's/NSBundle.mainBundle.resourcePath/fixtureRoot/' optional/optional.inc > "$RUN/optional.inc"
cd "$RUN"
echo 'Workspace { members: ["core"] }' > workspace.blood
echo 'Package { name: "voicelab", ffi: Ffi { symbols: ["vl_*"] } }' > core/package.blood
export BLOOD_STD_STORE="$(dirname "$LOVE_BIN")/std-store"
export BLOOD_CC=/opt/homebrew/opt/llvm@20/bin/clang
"$LOVE_BIN" build voicelab --target macos-arm64 --release --emit cdylib -o "$RUN/libturns.dylib"
clang -fobjc-arc -Wno-incompatible-pointer-types -framework AppKit observer.m "$RUN/libturns.dylib" -Wl,-rpath,"$RUN" -o observer
./observer "$res" "$clip"
