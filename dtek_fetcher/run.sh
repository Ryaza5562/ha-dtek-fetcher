#!/usr/bin/env bash
# The mcr playwright/python image keeps the Playwright package in a location that
# is not on the default python path when we override the entrypoint. Locate the
# installed `playwright` package, then run with an interpreter that can import it.
echo "=== run.sh $(date -u +%FT%TZ) whoami=$(whoami 2>&1) ==="
echo "PATH=$PATH"
echo "PLAYWRIGHT_BROWSERS_PATH=${PLAYWRIGHT_BROWSERS_PATH:-unset}"

# site-packages dir that contains the playwright package. Search ONLY root-owned
# system locations (/usr, /opt) and never cross into writable mounts like
# /share, /data or /config — an interpreter/package planted there must never run.
PLW=$(find /usr /opt -xdev -maxdepth 8 -type d -path '*/site-packages/playwright' \
        -not -path '*/node_modules/*' 2>/dev/null | head -1)
echo "playwright pkg: ${PLW:-NONE}"

PY=python3
if [ -n "$PLW" ]; then
  SP=$(dirname "$PLW")                 # .../site-packages
  base=${PLW%/lib/*}                   # strip /lib/pythonX.Y/site-packages/playwright
  for cand in "$base/bin/python" "$base/bin/python3"; do
    [ -x "$cand" ] && PY="$cand" && break
  done
  # If the chosen interpreter still can't import it, expose the dir via PYTHONPATH.
  if ! "$PY" -c "import playwright" >/dev/null 2>&1; then
    export PYTHONPATH="$SP:${PYTHONPATH:-}"
  fi
fi

echo "using PY=$PY PYTHONPATH=${PYTHONPATH:-<none>}"
"$PY" -c "import playwright,sys;print('playwright',playwright.__version__ if hasattr(playwright,'__version__') else '?','on',sys.executable)" 2>&1 || true

echo "xvfb-run=$(command -v xvfb-run 2>&1) tini=$(command -v tini 2>&1)"
if command -v xvfb-run >/dev/null 2>&1; then
  echo "launching under xvfb with $PY"
  exec xvfb-run -a "$PY" -u /fetch.py
else
  echo "no xvfb-run -> headless with $PY"
  HEADLESS=1 exec "$PY" -u /fetch.py
fi
