#!/bin/zsh
set -eu
export BLOOD_JOBS=1 RAYON_NUM_THREADS=1 BLOOD_THREADS=1 BLOOD_JOBSERVER_SLOTS=1
export MACOSX_DEPLOYMENT_TARGET=14.4
cd "${0:A:h}"
if [ -z "${VL_GUARD_PID:-}" ] && [ -e libvoice.dylib ]; then
    exec python3 -B resource_guard.py --build --seconds 540 -- "./$(basename "$0")" "$@"
fi
: "${LOVE_BIN:=lovec}"
if [[ -x /opt/homebrew/opt/llvm@20/bin/clang ]]; then export BLOOD_CC="${BLOOD_CC:-/opt/homebrew/opt/llvm@20/bin/clang}"; fi
if [[ -d /opt/homebrew/opt/lld@20/bin ]]; then export PATH="/opt/homebrew/opt/lld@20/bin:$PATH"; fi
export BLOOD_STD_STORE="${BLOOD_STD_STORE:-$(dirname "$(command -v "$LOVE_BIN")")/std-store}"
scratch="$(mktemp -d "${TMPDIR:-/tmp}/voicebuild.XXXXXX")"
trap 'rm -r "$scratch"' EXIT
bundle="${VOICELAB_BUNDLE:-../Lovely Cocktail Party 1.5.app}"
if [[ -e "$bundle" ]]; then
    echo "Choose an unused VOICELAB_BUNDLE to keep the installed preview intact." >&2
    exit 1
fi
target="$bundle"
bundle="$scratch/Lovely Cocktail Party 1.5.app"
root="$bundle/Contents"
export LOVE_BIN
if [[ -z "${PREBUILT_READER:-}" ]]; then
    RUN="$scratch/reader-build" /bin/zsh optional/reader.zsh
    PREBUILT_READER="$scratch/reader-build/VoiceReader"
fi
if [[ -z "${PREBUILT_OVERLAP:-}" ]]; then
    (cd overlap; "$LOVE_BIN" test core; "$LOVE_BIN" build voice --target macos-arm64 --release --emit cdylib -o "$scratch/liboverlap.dylib")
    PREBUILT_OVERLAP="$scratch/liboverlap.dylib"
fi
res="$root/Resources"
engine="$res/engine"
mkdir -p "$root/MacOS" "$engine/vendor" "$engine/demo" "$scratch/VoiceLab.iconset"
if [[ -z "${PREBUILT_LOVE:-}" ]]; then
    "$LOVE_BIN" test desktop
    "$LOVE_BIN" build voicelab.main --target macos-arm64 --release -o "$scratch/VoiceLab"
    PREBUILT_LOVE="$scratch/VoiceLab"
fi
cp "$PREBUILT_LOVE" "$root/MacOS/VoiceLab"
cp "$PREBUILT_LOVE.love-map.json" desktop/VoiceLab.love-map.json
cp overlap_runtime.py prepare_red.py "$engine/"
cp "$PREBUILT_OVERLAP" "$engine/liboverlap.dylib"
cp Map/review.json "$res/review.json"
cp desktop/Info.plist "$root/"
cp resource_guard.py engines.py native.py service.py live_room.py room_context.py current_voice.py lab.py review.py libvoice.dylib SOURCES.md "$engine/"
cp -R models "$engine/"
python3 -B prepare_red.py "$engine/models"
cp demo/{solo-a,solo-b,guest}.flac demo/{A[012],B[012]}.flac demo/{LICENSE.txt,sources.json} "$engine/demo/"
rsync -a --exclude=__pycache__ vendor/sherpa_onnx* "$engine/vendor/"
ffmpeg -nostdin -hide_banner -loglevel error -y -i demo/session.flac -ar 16000 -ac 1 -c:a pcm_s16le "$res/sample.wav"
for source in a b; do
    ffmpeg -nostdin -loglevel error -y -i "demo/solo-$source.flac" -ar 16000 -ac 1 -c:a pcm_s16le "$res/$source.wav"
done
for n in 16 32 128 256 512; do
    rsvg-convert -w $n -h $n desktop/icon.svg -o "$scratch/VoiceLab.iconset/icon_${n}x${n}.png"
    rsvg-convert -w $((n*2)) -h $((n*2)) desktop/icon.svg -o "$scratch/VoiceLab.iconset/icon_${n}x${n}@2x.png"
done
iconutil -c icns "$scratch/VoiceLab.iconset" -o "$res/VoiceLab.icns"
extra="$res/optional"
mkdir -p "$extra/asr"
cp "$PREBUILT_READER" "$extra/"
genie="${GENIE_OUTPUTS:?point to your licensed local ASR installation}"
asr="$genie/Genie-Live-Next/public/asr"
weights="$genie/Genie-Live/models/private/round4/eval/he"
cp -c "$weights"/{encoder.int8.onnx,decoder.int8.onnx,joiner.int8.onnx,tokens.txt} "$extra/asr/"
cp "$asr/CREDITS.txt" "$extra/asr/"
for p in "$extra/asr"/*.onnx "$extra/asr/tokens.txt"; do
    digest=$(shasum -a 256 "$p" | cut -c1-64)
    grep -Fq "$digest" "$asr/core.js"
done
codesign --force -s - --timestamp=none "$extra/VoiceReader"
codesign --force -s - --timestamp=none "$bundle"
codesign --verify --strict "$bundle"
mv -n "$bundle" "$target"
codesign --verify --strict "$target"
echo "$target"
