#!/bin/zsh
# Guarded overlay. Base source, engine and signed releases remain untouched.
set -eu
setopt pipefail
cd "${0:A:h}/.."
if [[ -z "${VL_GUARD_PID:-}" ]]; then
  : "${LOVE_BIN:=lovec}"
  export LOVE_BIN="$(command -v "$LOVE_BIN")"
  export RUN="$(mktemp -d "${TMPDIR:-/tmp}/vl-context.XXXXXX")"
  echo "$RUN"
  exec python3 -B resource_guard.py --build --seconds 300 --report "$RUN/usage.json" -- /bin/zsh "$0" "$@"
fi
: "${RUN:?fresh directory needed}"
root="$PWD"
[[ ! -e "$RUN/desktop" ]]
export BLOOD_JOBS=1 BLOOD_THREADS=1 BLOOD_JOBSERVER_SLOTS=1 RAYON_NUM_THREADS=1 MACOSX_DEPLOYMENT_TARGET=14.4
export BLOOD_STD_STORE="$(dirname "$LOVE_BIN")/std-store"
export BLOOD_CC=/opt/homebrew/opt/llvm@20/bin/clang
cp -R desktop "$RUN/"
cp optional/{optional.inc,realtime.inc,turns.blood,panel.blood} "$RUN/desktop/"
cd "$RUN"
echo 'Workspace { members: ["desktop"] }' > workspace.blood
sed -i '' -e '/^fn dispatch(k: /a\
    if k>=70 \&\& k<=72 { Mac.action(k); return }
' desktop/main.blood
sed -i '' -e '/^    recording_bar(x,y,w,s\[2\])/a\
    y = optional_panel(x,y+48,w)-48
' -e 's/VoiceLab Studio 1.4/VoiceLab · Context/g;s/Lovely Cocktail Party/Lovely · Context/g' desktop/screen.blood
sed -i '' -e 's/Lovely Cocktail Party/Lovely Cocktail Party Context/g' -e '/^#include "recording.inc"/a\
#include "optional.inc"
' -e '/^        captureEvent(e);/i\
        if(speechChild)observeAssist(e,visible);
' -e '/^    \[pending removeAllObjects\];busy=YES/i\
    if(speechChild)speechFrame=packet;
' -e '/^static void stopAudio(void){/a\
    if(streaming && phraseMode==2){turnKey=nil;turnModel=nil;phraseMode=1;data[@"assistMode"]=@1;}\
    endAssist();
' -e '/^    streaming=YES;position=0;/a\
    if(phraseMode \&\& !testPath \&\& !example)beginAssist();
' -e '/^void vl_action(int code){/a\
    if(code>=70 \&\& code<=72){selectAssist(code-70);return;}
' desktop/mac.m
for hook in 'observeAssist(e,visible)' 'speechFrame=packet' 'endAssist();' 'beginAssist();' 'selectAssist(code-70)' ; do grep -Fq "$hook" desktop/mac.m; done
grep -Fq 'optional_panel(' desktop/screen.blood
grep -Fq 'if k>=70' desktop/main.blood
"$BLOOD_CC" -fobjc-arc -isysroot "$(xcrun --show-sdk-path)" -fsyntax-only -Wno-incompatible-pointer-types desktop/mac.m
if [[ "${ONLY_BUILD:-0}" != 1 ]]; then "$LOVE_BIN" test desktop; fi
"$LOVE_BIN" build voicelab.main --target macos-arm64 --release -o "$RUN/VoiceLab"
test -x "$RUN/VoiceLab"
echo "Built in $RUN"
