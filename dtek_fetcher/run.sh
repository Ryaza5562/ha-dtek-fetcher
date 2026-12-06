#!/usr/bin/env bash
# Log to a file the HA File editor + the integration can read (/config = /homeassistant),
# with environment diagnostics up front so a start failure is visible.
OUTDIR=/config/dtek_dnem
mkdir -p "$OUTDIR"
LOG="$OUTDIR/addon.log"
{
  echo "=== run.sh $(date -u +%FT%TZ) ==="
  echo "whoami=$(whoami 2>&1) uid=$(id -u 2>&1)"
  echo "python3=$(command -v python3 2>&1)"
  echo "xvfb-run=$(command -v xvfb-run 2>&1)"
  echo "tini=$(command -v tini 2>&1)"
  if command -v xvfb-run >/dev/null 2>&1; then
    echo "launching under xvfb"
    xvfb-run -a python3 -u /fetch.py
  else
    echo "no xvfb-run -> forcing headless"
    HEADLESS=1 python3 -u /fetch.py
  fi
  echo "=== fetch.py exited rc=$? $(date -u +%FT%TZ) ==="
} 2>&1 | tee -a "$LOG"
