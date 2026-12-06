#!/usr/bin/env bash
# Always run under a virtual display so headful Chromium works; harmless if headless.
exec xvfb-run -a python3 /fetch.py
