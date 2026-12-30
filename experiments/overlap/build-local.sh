#!/bin/sh
# macOS arm64 only. Build a single target in the separate experimental workspace.
set -eu
here=$(CDPATH= cd "$(dirname "$0")" && pwd)
cd "$here/../VoiceLab"
lab="$PWD/../../work/side-overlap"
if ! grep -q 'build_slice.seen=set()' "$lab/build/resource_guard.py"; then
  echo 'Prepare the isolated build supervisor in work/side-overlap/build first.' >&2
  exit 64
fi
export BLOOD_JOBS=1 BLOOD_THREADS=1 BLOOD_JOBSERVER_SLOTS=1 RAYON_NUM_THREADS=1
export MACOSX_DEPLOYMENT_TARGET=14.4
: "${LOVE_BIN:=$(command -v lovec || true)}"
if [ ! -x "$LOVE_BIN" ]; then echo 'Set LOVE_BIN to the local Love compiler.' >&2; exit 64; fi
export LOVE_BIN
export BLOOD_STD_STORE="${BLOOD_STD_STORE:-$(dirname "$LOVE_BIN")/std-store}"
if [ -x /opt/homebrew/opt/llvm@20/bin/clang ]; then
  export BLOOD_CC=/opt/homebrew/opt/llvm@20/bin/clang
fi
export PATH="/opt/homebrew/opt/lld@20/bin:$PATH"
export OVERLAP_DIR="$here"
case "${1:-}" in
 test) job='cd "$OVERLAP_DIR" && "$LOVE_BIN" test core' ;;
 build) job='cd "$OVERLAP_DIR" && "$LOVE_BIN" build voice --target macos-arm64 --release --emit cdylib --emit-header overlap.h -o liboverlap.dylib' ;;
 *) echo 'Choose test or build.'; exit 64 ;;
esac
show_usage(){
    ps -axo pid,ppid,%cpu,rss,command | awk '/(live_room|resource_guard|resource_check|meetings|latency_check|v12)\.py|VoiceLab.*MacOS\/VoiceLab$/ { if(!/awk/ && !/bin\/zsh/) print substr($0,1,132) }'
}
show_usage
trap show_usage EXIT
run=$(mktemp -d "$lab/runs/compiler.XXXXXXXX")
echo "$run"
python3 -B "$lab/build/resource_guard.py" --build --seconds 165 --report "$run/usage.json" -- /bin/zsh -c "$job"
