#!/bin/sh
set -eu
cd "$(dirname "$0")"
base="${VOICE_WORK:-$PWD/../../work}"
export VOICE_CACHE="${VOICE_CACHE:-$base/features}"
export LIBRISPEECH="${LIBRISPEECH:-$base/data/LibriSpeech/test-clean}"
mkdir -p "$base/data" "$VOICE_CACHE"
if [ ! -d "$LIBRISPEECH" ]; then
  echo "Fetching LibriSpeech test-clean"
  curl -fsSL --retry 3 https://www.openslr.org/resources/12/test-clean.tar.gz -o "$base/test-clean.tar.gz"
  test "$(md5 -q "$base/test-clean.tar.gz")" = 32fa31d27d2e1cad72775fee3f4849a9
  tar xzf "$base/test-clean.tar.gz" -C "$base/data"
fi
python3 assets.py --research
python3 checks.py
python3 live_checks.py
python3 corpus.py dev cam we res eres red
python3 compare.py
python3 segment_eval.py
python3 corpus.py test cam red
python3 evaluate.py
python3 growth.py
python3 stream_eval.py
python3 advanced_eval.py
python3 live_eval.py
python3 live_summary.py
python3 live_turns.py
python3 hebrew.py
python3 stress.py
python3 voice.py --json demo > results/demo.jsonl
python3 viewer.py
