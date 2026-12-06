ARG BUILD_FROM
FROM ${BUILD_FROM}

ENV DEBIAN_FRONTEND=noninteractive \
    PIP_NO_CACHE_DIR=1 \
    PLAYWRIGHT_BROWSERS_PATH=/ms-browsers

# tini for PID1 reaping (chromium spawns children), xvfb for headful mode
RUN apt-get update \
 && apt-get install -y --no-install-recommends tini xvfb ca-certificates \
 && rm -rf /var/lib/apt/lists/*

# Playwright + a matching Chromium build, plus its system deps (apt, via --with-deps)
RUN pip install --no-cache-dir playwright \
 && playwright install --with-deps chromium

COPY fetch.py /fetch.py
COPY run.sh /run.sh
RUN chmod +x /run.sh

ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["/run.sh"]
