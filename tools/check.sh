#!/bin/bash
# Checks to run before every release: bash tools/check.sh
cd "$(dirname "$0")/.." || exit 1
fails=0
run() { local n="$1"; shift; if out="$("$@" 2>&1)"; then echo "PASS  $n"; else echo "FAIL  $n"; echo "$out" | tail -n 20; fails=$((fails+1)); fi; }
run "python syntax" python3 -m compileall -q recipehelper wsgi.py
run "version files match" sh -c 'test "$(tr -d "[:space:]" < VERSION)" = "$(python3 -c "import recipehelper; print(recipehelper.__version__)")"'
run "tests" python3 -m pytest -q
run "app kit unchanged" sh -c 'sha256sum --quiet -c deploy/appkit.sha256'
echo "$((4-fails)) passed, $fails failed"; [ "$fails" = 0 ]
