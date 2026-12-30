#!/bin/sh
# Manual, single-run entry point. Never waits for another job, records audio or opens a window.
set -eu
here=$(CDPATH= cd "$(dirname "$0")" && pwd)
cd "$here/../VoiceLab"
lab="$PWD/../../work/side-overlap"
export OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OPENBLAS_NUM_THREADS=1 OMP_THREAD_LIMIT=1 MKL_NUM_THREADS=1
export BLOOD_JOBS=1 BLOOD_THREADS=1 BLOOD_JOBSERVER_SLOTS=1 RAYON_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="$lab/engine:$here:$PWD"
show_usage(){
    ps -axo pid,ppid,%cpu,rss,command | awk '/(live_room|resource_guard|resource_check|meetings|latency_check|v12)\.py|VoiceLab.*MacOS\/VoiceLab$/ { if(!/awk/ && !/bin\/zsh/) print substr($0,1,132) }'
}
case "${1:-}" in
 checks) cmd=checks.py; shift ;;
 replay) cmd=replay.py; shift ;;
 cache) cmd=cache_review.py; shift ;;
 coverage) cmd=coverage.py; shift ;;
 *) echo 'Choose checks, cache, coverage or replay'; exit 64 ;;
esac
show_usage
trap show_usage EXIT
RUN_DIR=$(mktemp -d "$lab/runs/manual.XXXXXXXX")
export RUN_DIR
echo "$RUN_DIR"
python3 -B resource_guard.py --seconds 90 --report "$RUN_DIR/usage.json" -- python3 -B "$here/$cmd" "$@"
