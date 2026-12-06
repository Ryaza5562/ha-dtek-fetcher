#!/usr/bin/env bash
# playwright is pip-installed for the system python3 at build time (see Dockerfile),
# and the build fails if it cannot be imported — so here we just pick the first
# system interpreter that imports it. We only ever exec a root-owned system python
# (/usr, /usr/local) and never touch writable mounts (/share, /data, /config).
echo "=== run.sh $(date -u +%FT%TZ) whoami=$(whoami 2>&1) ==="
echo "PATH=$PATH"
echo "PLAYWRIGHT_BROWSERS_PATH=${PLAYWRIGHT_BROWSERS_PATH:-unset}"

PY=""
for cand in python3 python /usr/bin/python3 /usr/local/bin/python3; do
  p=$(command -v "$cand" 2>/dev/null) || continue
  if "$p" -c "import playwright" >/dev/null 2>&1; then PY="$p"; break; fi
done

if [ -z "$PY" ]; then
  echo "!! playwright still not importable by a system python — diagnostics:"
  command -v -a python3 python 2>/dev/null
  ls -d /usr/lib/python3*/*-packages /usr/local/lib/python3*/*-packages 2>/dev/null
  find /usr /opt -xdev -maxdepth 9 -type d -name playwright -path '*packages/*' 2>/dev/null | head
  PY=python3
fi

echo "using PY=$PY"
"$PY" -c "import playwright,sys;print('playwright',getattr(playwright,'__version__','?'),'on',sys.executable)" 2>&1 || true

echo "xvfb-run=$(command -v xvfb-run 2>&1) tini=$(command -v tini 2>&1)"
if command -v xvfb-run >/dev/null 2>&1; then
  echo "launching under xvfb with $PY"
  exec xvfb-run -a "$PY" -u /fetch.py
else
  echo "no xvfb-run -> headless with $PY"
  HEADLESS=1 exec "$PY" -u /fetch.py
fi
