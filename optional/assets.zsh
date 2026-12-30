#!/bin/zsh
# Local dependency adapter. Clone APFS extents where possible. No downloads.
set -eu
: "${VL_GUARD_PID:?run through resource_guard.py}"
dir="$1"
genie="${GENIE_OUTPUTS:?point to your licensed local ASR installation}"
asr="$genie/Genie-Live-Next/public/asr"
weights="$genie/Genie-Live/models/private/round4/eval/he"
mkdir -p "$dir/asr/prebuilt"
cp "${0:A:h}/purple.mjs" "$dir/"
cp -c "$asr"/{asr-*.js,tokens-*.js,core.js,index.js,CREDITS.txt,LICENSE.txt,ort-ThirdPartyNotices.txt} "$dir/asr/"
cp -c "$asr/prebuilt/asr.wasm" "$dir/asr/prebuilt/"
cp -c "$weights"/{encoder.int8.onnx,decoder.int8.onnx,joiner.int8.onnx,tokens.txt} "$dir/asr/"
echo '{"type":"module"}' > "$dir/asr/package.json"
