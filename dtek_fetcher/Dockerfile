# Base: official Playwright image (Ubuntu jammy) with Python + Playwright + Chromium
# and all browser OS deps already baked in. Served from mcr.microsoft.com (reliable,
# not Docker Hub rate-limited). The default makes FROM valid even if the Supervisor
# build-arg is not passed.
ARG BUILD_FROM=mcr.microsoft.com/playwright/python:v1.65.3-jammy
FROM ${BUILD_FROM}

ENV DEBIAN_FRONTEND=noninteractive

# tini for PID1 reaping (Chromium spawns children); xvfb for headful mode
# (usually already present via Playwright deps — apt is idempotent).
RUN apt-get update \
 && apt-get install -y --no-install-recommends tini xvfb \
 && rm -rf /var/lib/apt/lists/*

# This image bakes the Chromium build at $PLAYWRIGHT_BROWSERS_PATH, but the python
# `playwright` package is NOT importable by the default python3 in the add-on build
# context (measured: v1.0.1–1.0.5 all died with ModuleNotFoundError). Install it
# explicitly — version pinned to the baked browsers, so pip adds only the python
# package and downloads no browser — then FAIL THE BUILD if it still can't import,
# so a broken image never ships as a silent runtime crash.
RUN python3 -m pip install --no-cache-dir "playwright==1.65.3" \
 || python3 -m pip install --no-cache-dir --break-system-packages "playwright==1.65.3"
RUN python3 -c "import importlib.metadata as m, playwright.sync_api, sys; print('playwright', m.version('playwright'), 'importable on', sys.executable)"

COPY fetch.py /fetch.py
COPY run.sh /run.sh
RUN chmod +x /run.sh

ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["/run.sh"]
