#!/bin/zsh
# Only run on an installed 1.4 preview checkout. No microphone or real database.
set -eu
setopt pipefail
origin="${0:A:h}"
checkout="${1:A}"
mode="${2:-prepared}"
if [[ "$mode" != red && "$mode" != prepared && "$mode" != cold ]]; then exit 2; fi
if [[ ! -f "$checkout/models/red.onnx" || ! -f "$checkout/libvoice.dylib" ]]; then
  echo "Supply an installed Lovely Cocktail Party preview folder." >&2
  exit 2
fi
export PATH="$checkout/.venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1
cd "$checkout"
if [[ -z "${VL_GUARD_PID:-}" ]]; then
    export JOB="$(mktemp -d "${TMPDIR:-/tmp}/party-lean.XXXXXX")"
    echo "Local results in $JOB"
    exec python -B resource_guard.py --seconds 75 --report "$JOB/usage.json" -- /bin/zsh "$origin/run.zsh" "$checkout" "$mode"
fi
: "${JOB:?Use a fresh guard job}"
mkdir "$JOB/candidate"
cp *.py libvoice.dylib "$JOB/candidate/"
cp -cR models "$JOB/candidate/"
cd "$JOB/candidate"
touch .temporary-study
patch -p1 < "$origin/$mode-start.patch"
if [[ "$mode" != cold ]]; then
    cp "$origin/optimize.py" .
    python -B optimize.py "$mode"
fi
python -B "$origin/pipe_compare.py" "$checkout" "$JOB/candidate" "$JOB"
