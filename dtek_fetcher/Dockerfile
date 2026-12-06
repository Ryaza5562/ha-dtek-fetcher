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

COPY fetch.py /fetch.py
COPY run.sh /run.sh
RUN chmod +x /run.sh

ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["/run.sh"]
