#!/usr/bin/env bash
set -euo pipefail
cd "$HOME/public_html/Mini App"
export TMPDIR="$PWD/.tmp"
# Agar siz ilgari py deps/zip-import work qilgan bo'lsangiz, shu yerda PYTHONPATH ni qo'shing
# misol: export PYTHONPATH="$PWD/vendor_pure/pyaes-1.6.1:$PWD/vendor_native:$(printf '%s:' "$PWD"/libs/*.whl)$PYTHONPATH"
exec python3 test.py >> "$PWD/bot.log" 2>&1
