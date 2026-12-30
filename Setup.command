#!/bin/zsh
# Local installation only. Does not start the app or request device access.
set -eu
setopt pipefail
cd "${0:A:h}"
export BLOOD_JOBS=1 BLOOD_THREADS=1 RAYON_NUM_THREADS=1
export OMP_NUM_THREADS=1 OMP_THREAD_LIMIT=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1
if [[ "$(uname -s)" != Darwin || "$(uname -m)" != arm64 ]]; then
    echo "Lovely Cocktail Party requires an Apple silicon Mac." >&2
    exit 1
fi
if [[ -e "Lovely Cocktail Party.app" ]]; then
    echo "Use a fresh folder for an update. Your existing app and its private data were left in place." >&2
    exit 1
fi
if [[ ! -x .venv/bin/python ]]; then
    if ! command -v python3.12 >/dev/null; then
        echo "Install Python 3.12 from python.org, then run Setup.command again." >&2
        exit 1
    fi
    python3.12 -m venv .venv
fi
export PATH="$PWD/.venv/bin:$PATH"
python -B -c "import sys; assert sys.version_info[:2]==(3,12), 'Use Python 3.12'"
python -B -m pip install --disable-pip-version-check --only-binary=:all: -r requirements.txt onnx==1.24.0
if [[ -x compiled/VoiceLab && -f compiled/libvoice.dylib ]]; then
    (cd compiled; shasum -a 256 -c SHA256SUMS)
    cp compiled/libvoice.dylib libvoice.dylib
    export PREBUILT_LOVE="$PWD/compiled/VoiceLab"
else
    : "${LOVE_BIN:=lovec}"
    if ! command -v "$LOVE_BIN" >/dev/null; then
        echo "Source checkout requires the Love SDK. Use the macOS release ZIP for prebuilt code." >&2
        exit 1
    fi
    export LOVE_BIN
    ./build.sh
fi
python -B resource_guard.py --seconds 900 -- python -B assets.py
python -B resource_guard.py --seconds 120 -- python -B pack_separator.py
python -B resource_guard.py --build --seconds 360 -- ./build-desktop.sh
echo "Installed. Keep the folder together and double-click Live.command when you are ready."
