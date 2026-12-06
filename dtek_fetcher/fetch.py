#!/usr/bin/env python3
"""DTEK fetcher add-on.

Runs a real Chromium (headful under Xvfb) so Imperva's JS challenge is solved
the way a browser solves it, then calls the site's own getHomeNum AJAX from
inside the page (carrying the solved cookies + csrf) and writes the raw JSON to
/share/dtek_dnem/gethomenum.json. The Home Assistant integration reads that file
instead of hitting the Imperva-gated site itself.

Nothing here is secret: city/street come from the add-on options.
"""
from __future__ import annotations

import json
import os
import pathlib
import sys
import time
import traceback

from playwright.sync_api import sync_playwright, TimeoutError as PWTimeout

OPTIONS_FILE = "/data/options.json"
PROFILE_DIR = "/data/profile"
OUT_DIR = pathlib.Path("/share/dtek_dnem")
OUT_FILE = OUT_DIR / "gethomenum.json"
STATUS_FILE = OUT_DIR / "status.json"

PAGE_URL = "https://www.dtek-dnem.com.ua/ua/shutdowns"
AJAX_PATH = "/ua/ajax"
OLD_FACT_STAMP = "01.01.2000 00:00"

# How long to let the browser resolve Imperva before giving up this cycle.
CSRF_WAIT_MS = 60_000
GOTO_TIMEOUT_MS = 60_000
# After a failed or gated cycle, retry soon rather than waiting the full interval.
ERROR_INTERVAL_S = 60


def log(*a):
    print(time.strftime("%Y-%m-%dT%H:%M:%S"), *a, flush=True)


def load_options() -> dict:
    try:
        with open(OPTIONS_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:  # noqa: BLE001
        log("options read failed, using defaults:", e)
        return {}


def write_status(ok: bool, note: str) -> None:
    try:
        OUT_DIR.mkdir(parents=True, exist_ok=True)
        tmp = str(STATUS_FILE) + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"ts": time.time(), "iso": time.strftime("%Y-%m-%dT%H:%M:%S"),
                       "ok": ok, "note": note}, f)
        os.replace(tmp, STATUS_FILE)
    except Exception as e:  # noqa: BLE001
        log("status write failed:", e)


def write_data(text: str) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    tmp = str(OUT_FILE) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, OUT_FILE)


# JS run inside the page: replicates the site's own getHomeNum POST.
_FETCH_JS = """
async ([csrf, city, street, stamp]) => {
  const body = new URLSearchParams();
  body.set('method', 'getHomeNum');
  body.set('data[0][name]', 'city');   body.set('data[0][value]', city);
  body.set('data[1][name]', 'street'); body.set('data[1][value]', street);
  body.set('data[2][name]', 'updateFact'); body.set('data[2][value]', stamp);
  const r = await fetch('/ua/ajax', {
    method: 'POST',
    headers: {
      'X-CSRF-Token': csrf,
      'X-Requested-With': 'XMLHttpRequest',
      'Content-Type': 'application/x-www-form-urlencoded; charset=UTF-8',
    },
    body: body.toString(),
    credentials: 'include',
  });
  return { status: r.status, text: await r.text() };
}
"""


def one_cycle(pw, city: str, street: str, headless: bool) -> bool:
    """Run one fetch; return True only when fresh getHomeNum JSON was written."""
    ctx = pw.chromium.launch_persistent_context(
        PROFILE_DIR,
        headless=headless,
        locale="uk-UA",
        timezone_id="Europe/Kiev",
        viewport={"width": 1366, "height": 900},
        args=["--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu"],
    )
    try:
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        # The HA VM's network can blip mid-navigation (Chromium then aborts with
        # ERR_NETWORK_CHANGED); those errors are transient, so retry a few times
        # before giving up the cycle.
        last_err = None
        for attempt in range(1, 4):
            try:
                log("goto %s (attempt %d)" % (PAGE_URL, attempt))
                page.goto(PAGE_URL, wait_until="domcontentloaded", timeout=GOTO_TIMEOUT_MS)
                last_err = None
                break
            except Exception as e:  # noqa: BLE001
                last_err = e
                log("goto failed (attempt %d): %s" % (attempt, str(e).splitlines()[0][:120]))
                if attempt < 3:
                    page.wait_for_timeout(4000)
        if last_err is not None:
            write_status(False, "goto-failed")
            return False
        # Imperva injects a challenge script; a real browser runs it and reloads
        # to the real page, where this meta appears. Wait for it.
        try:
            page.wait_for_selector('meta[name="csrf-token"]', timeout=CSRF_WAIT_MS)
        except PWTimeout:
            title = ""
            try:
                title = page.title()
            except Exception:  # noqa: BLE001
                pass
            log("NO csrf within %ss — still gated (title=%r)" % (CSRF_WAIT_MS // 1000, title[:60]))
            write_status(False, "challenge-not-passed")
            return False
        csrf = page.get_attribute('meta[name="csrf-token"]', "content") or ""
        log("csrf ok:", csrf[:8], "…")
        res = page.evaluate(_FETCH_JS, [csrf, city, street, OLD_FACT_STAMP])
        status = res.get("status")
        text = res.get("text") or ""
        if status == 200 and text.lstrip().startswith("{"):
            # sanity: must be JSON with a data object
            try:
                obj = json.loads(text)
            except ValueError:
                log("ajax 200 but not JSON (%d bytes)" % len(text))
                write_status(False, "ajax-not-json")
                return False
            if not isinstance(obj, dict) or obj.get("result") is None:
                log("ajax JSON without result field")
                write_status(False, "ajax-no-result")
                return False
            write_data(text)
            houses = (obj.get("data") or {})
            log("OK wrote %d bytes, houses=%d, updateTimestamp=%s"
                % (len(text), len(houses), obj.get("updateTimestamp")))
            write_status(True, "ok")
            return True
        log("ajax bad status=%s len=%d head=%r" % (status, len(text), text[:80]))
        write_status(False, "ajax-status-%s" % status)
        return False
    finally:
        try:
            ctx.close()
        except Exception:  # noqa: BLE001
            pass


def main() -> int:
    opts = load_options()
    city = opts.get("city") or "м. Підгороднє"
    street = opts.get("street") or "вул. Залізнична"
    interval = max(1, int(opts.get("interval_min") or 10)) * 60
    headless = bool(opts.get("headless", False))
    if os.environ.get("HEADLESS") == "1":
        headless = True
    log("start: city=%r street=%r interval=%ds headless=%s" % (city, street, interval, headless))
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        while True:
            t0 = time.time()
            ok = False
            try:
                ok = one_cycle(pw, city, street, headless)
            except Exception as e:  # noqa: BLE001
                log("CYCLE ERROR:", type(e).__name__, str(e)[:200])
                traceback.print_exc()
                write_status(False, "error:%s" % type(e).__name__)
            dt = time.time() - t0
            sleep_s = max(5, (interval if ok else ERROR_INTERVAL_S) - int(dt))
            log("cycle done in %.1fs, ok=%s, sleep %ds" % (dt, ok, sleep_s))
            time.sleep(sleep_s)


if __name__ == "__main__":
    sys.exit(main())
