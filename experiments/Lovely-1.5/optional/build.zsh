#!/bin/zsh
# The preview is built entirely from current sources. Never clone an installed bundle.
set -eu
cd "${0:A:h}/.."
exec ./build-desktop.sh "$@"
