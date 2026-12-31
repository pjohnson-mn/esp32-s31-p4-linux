#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
python3 -c 'import json,pathlib;print(json.dumps(pathlib.Path("discover.sh").read_text()))' > "$tmp/inventory.inc"
gcc -I"$tmp" -Wall -Wextra -Werror -std=c11 -Os control.c -o "$tmp/compile-only"
gcc -I"$tmp" -Wall -Wextra -Werror -std=c11 -Os test-radio.c -o "$tmp/test-radio"
"$tmp/test-radio"
bash build.sh --host
python3 test_idle.py
python3 tests_api.py
python3 test.py "$@"
if command -v node >/dev/null; then
  cat ui.js dashboard.js | node --check
  node test-ui.js
fi
