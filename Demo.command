#!/bin/zsh
set -eu
cd "${0:A:h}"
if [[ -x .venv/bin/python ]]; then
  py=.venv/bin/python
else
  py=/Library/Frameworks/Python.framework/Versions/3.12/bin/python3
fi
"$py" voice.py demo
echo
read -r 'reply?Press Return to close  '
