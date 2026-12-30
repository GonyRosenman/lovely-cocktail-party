#!/bin/zsh
set -eu
export BLOOD_JOBS=1 RAYON_NUM_THREADS=1 BLOOD_THREADS=1 BLOOD_JOBSERVER_SLOTS=1
export MACOSX_DEPLOYMENT_TARGET=14.4
cd "${0:A:h}"
if [ -z "${VL_GUARD_PID:-}" ] && [ -e libvoice.dylib ]; then
    exec python3 -B resource_guard.py --build --seconds 240 -- "./$(basename "$0")" "$@"
fi
: "${LOVE_BIN:=lovec}"
if [[ -x /opt/homebrew/opt/llvm@20/bin/clang ]]; then export BLOOD_CC="${BLOOD_CC:-/opt/homebrew/opt/llvm@20/bin/clang}"; fi
if [[ -d /opt/homebrew/opt/lld@20/bin ]]; then export PATH="/opt/homebrew/opt/lld@20/bin:$PATH"; fi
export BLOOD_STD_STORE="${BLOOD_STD_STORE:-$(dirname "$(command -v "$LOVE_BIN")")/std-store}"
scratch="$(mktemp -d "${TMPDIR:-/tmp}/voicebuild.XXXXXX")"
trap 'rm -r "$scratch"' EXIT
bundle="${VOICELAB_BUNDLE:-./Lovely Cocktail Party.app}"
root="$bundle/Contents"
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
cp Map/review.json "$res/review.json"
cp desktop/Info.plist "$root/"
cp resource_guard.py engines.py native.py service.py live_room.py room_context.py current_voice.py lab.py review.py libvoice.dylib SOURCES.md "$engine/"
mkdir -p "$engine/models"
cp models/{*.LICENSE,*.json,tas.onnx,tas.f32,pyannote.onnx,red.onnx,silero.onnx,3dspeaker_speech_campplus_sv_zh_en_16k-common_advanced.onnx} "$engine/models/"
cp demo/{solo-a,solo-b,guest}.flac demo/{A[012],B[012]}.flac demo/{LICENSE.txt,sources.json} "$engine/demo/"
if [[ -d vendor/sherpa_onnx ]]; then rsync -a --exclude=__pycache__ vendor/sherpa_onnx* "$engine/vendor/"; fi
if [[ -f compiled/media/VoiceLab.icns && -n "${PREBUILT_LOVE:-}" ]]; then
    cp compiled/media/{a.wav,b.wav,sample.wav,VoiceLab.icns} "$res/"
else
ffmpeg -nostdin -hide_banner -loglevel error -y -i demo/session.flac -ar 16000 -ac 1 -c:a pcm_s16le "$res/sample.wav"
for source in a b; do
    ffmpeg -nostdin -loglevel error -y -i "demo/solo-$source.flac" -ar 16000 -ac 1 -c:a pcm_s16le "$res/$source.wav"
done
for n in 16 32 128 256 512; do
    rsvg-convert -w $n -h $n desktop/icon.svg -o "$scratch/VoiceLab.iconset/icon_${n}x${n}.png"
    rsvg-convert -w $((n*2)) -h $((n*2)) desktop/icon.svg -o "$scratch/VoiceLab.iconset/icon_${n}x${n}@2x.png"
done
iconutil -c icns "$scratch/VoiceLab.iconset" -o "$res/VoiceLab.icns"
fi
codesign --force -s - --timestamp=none "$bundle"
codesign --verify --strict "$bundle"
