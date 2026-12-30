#!/bin/zsh
set -eu
: "${VL_GUARD_PID:?run through resource_guard.py}"
cd "${0:A:h}/.."
stage="$1"
app="$stage/Lovely Cocktail Party Context.app"
target="${2:-$PWD/../Lovely Cocktail Party Context.app}"
if [[ -e "$target" || -e "$app" ]]; then echo "Choose an unused preview path"; exit 1; fi
test -x "$stage/VoiceLab"
cp -cR '../Lovely Cocktail Party.app' "$app"
cp "$stage/VoiceLab" "$app/Contents/MacOS/VoiceLab"
plutil -replace CFBundleIdentifier -string local.voicelab.love.context "$app/Contents/Info.plist"
plutil -replace CFBundleDisplayName -string 'Lovely Cocktail Party Context' "$app/Contents/Info.plist"
plutil -replace CFBundleName -string 'Lovely Cocktail Party Context' "$app/Contents/Info.plist"
extra="$app/Contents/Resources/optional"
mkdir -p "$extra/asr"
cp "$stage/VoiceReader" "$extra/"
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
plutil -replace NSMicrophoneUsageDescription -string 'השמע מוקלט ונשמר מקומית. עזרת הקשר יכולה לשלוח טקסט ל־OpenAI רק אחרי אישור.' "$app/Contents/Info.plist"
codesign --force -s - --timestamp=none "$app"
codesign --verify --strict "$app"
mv -n "$app" "$target"
codesign --verify --strict "$target"
echo "$target"
