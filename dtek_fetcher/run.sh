#!/usr/bin/env bash
# Diagnostics go to stdout (visible via Supervisor add-on logs). The mcr image
# may keep Playwright in an interpreter that is not the default `python3`, so
# pick the first python that can import playwright.
echo "=== run.sh $(date -u +%FT%TZ) whoami=$(whoami 2>&1) ==="
echo "PATH=$PATH"
echo "PLAYWRIGHT_BROWSERS_PATH=${PLAYWRIGHT_BROWSERS_PATH:-unset}"
ls -d /ms-playwright* 2>/dev/null || true

PY=""
CANDS="python3 python $(ls /usr/local/bin/python3* /usr/bin/python3* /opt/*/bin/python3 /ms-*/bin/python3 2>/dev/null)"
for c in $CANDS; do
  if command -v "$c" >/dev/null 2>&1 && "$c" -c "import playwright" >/dev/null 2>&1; then
    PY="$c"; break
  fi
done
echo "detected python-with-playwright: ${PY:-NONE}"
[ -z "$PY" ] && PY=python3   # fall back so the traceback is logged

echo "xvfb-run=$(command -v xvfb-run 2>&1) tini=$(command -v tini 2>&1)"
if command -v xvfb-run >/dev/null 2>&1; then
  echo "launching under xvfb with $PY"
  exec xvfb-run -a "$PY" -u /fetch.py
else
  echo "no xvfb-run -> headless with $PY"
  HEADLESS=1 exec "$PY" -u /fetch.py
fi
