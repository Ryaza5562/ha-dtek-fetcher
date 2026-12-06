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


# JS run inside the page: discover the CSRF token wherever the site keeps it,
# call the site's own getHomeNum POST, and return diagnostics so a gated vs
# loaded page and the real token location are both visible from the log.
_FETCH_JS = """
async ([city, street, stamp]) => {
  const q = (sel, attr) => { const e = document.querySelector(sel); return e ? (attr ? e.getAttribute(attr) : e.value) : null; };
  let token =
       q('meta[name="csrf-token"]', 'content')
    || q('meta[name="_token"]', 'content')
    || q('meta[name="csrf"]', 'content')
    || q('meta[name="csrf_token"]', 'content')
    || q('input[name="_token"]')
    || q('input[name="csrf_token"]')
    || (window.Laravel && window.Laravel.csrfToken)
    || null;
  if (!token) {
    const c = document.cookie.split('; ').find(x => x.startsWith('XSRF-TOKEN='));
    if (c) token = decodeURIComponent(c.split('=').slice(1).join('='));
  }
  const body = new URLSearchParams();
  body.set('method', 'getHomeNum');
  body.set('data[0][name]', 'city');   body.set('data[0][value]', city);
  body.set('data[1][name]', 'street'); body.set('data[1][value]', street);
  body.set('data[2][name]', 'updateFact'); body.set('data[2][value]', stamp);
  const headers = {
    'X-Requested-With': 'XMLHttpRequest',
    'Content-Type': 'application/x-www-form-urlencoded; charset=UTF-8',
  };
  if (token) headers['X-CSRF-Token'] = token;
  let status = 0, text = '';
  try {
    const r = await fetch('/ua/ajax', { method: 'POST', headers, body: body.toString(), credentials: 'include' });
    status = r.status; text = await r.text();
  } catch (e) { text = 'FETCH_ERR:' + ((e && e.message) || e); }
  const html = document.documentElement.outerHTML;
  const challenge = /_Incapsula_Resource|incapsula|Request unsuccessful|Pardon the interruption|window\\.location\\s*=\\s*window\\.location/i.test(html);
  const metas = [...document.querySelectorAll('meta[name]')].map(m => m.getAttribute('name')).slice(0, 40);
  return { status, text, tokenFound: !!token, tokenSrc: token ? token.slice(0, 6) + '…' : null,
           title: (document.title || '').slice(0, 70), url: location.href, bodyLen: html.length,
           challenge, metas };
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
        # Real Chromium runs Imperva's JS challenge during goto; by now the real
        # page is loaded. Let any post-load JS settle, then discover the CSRF
        # token and call getHomeNum from inside the page.
        page.wait_for_timeout(3000)
        res = page.evaluate(_FETCH_JS, [city, street, OLD_FACT_STAMP])
        status = res.get("status")
        text = res.get("text") or ""
        log("probe: title=%r url=%r bodyLen=%s challenge=%s token=%s(%s) ajax=%s metas=%s head=%r"
            % (res.get("title"), res.get("url"), res.get("bodyLen"), res.get("challenge"),
               res.get("tokenFound"), res.get("tokenSrc"), status, res.get("metas"), text[:160]))
        if res.get("challenge"):
            write_status(False, "challenge-not-passed")
            return False
        if status == 200 and text.lstrip().startswith("{"):
            try:
                obj = json.loads(text)
            except ValueError:
                log("ajax 200 but not JSON (%d bytes) head=%r" % (len(text), text[:120]))
                write_status(False, "ajax-not-json")
                return False
            if not isinstance(obj, dict) or obj.get("result") is None:
                log("ajax JSON without result field head=%r" % text[:120])
                write_status(False, "ajax-no-result")
                return False
            write_data(text)
            houses = (obj.get("data") or {})
            log("OK wrote %d bytes, houses=%d, updateTimestamp=%s"
                % (len(text), len(houses), obj.get("updateTimestamp")))
            write_status(True, "ok")
            return True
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
