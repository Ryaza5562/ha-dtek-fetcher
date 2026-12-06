# DTEK Fetcher

Headless-browser fetcher for `dtek-dnem.com.ua`, which sits behind Imperva.
A plain HTTP client gets stuck on Imperva's JS challenge; a real Chromium browser
solves it. This add-on runs Chromium (headful under Xvfb), navigates the
outage page, calls the site's own `getHomeNum` AJAX from inside the page, and
writes the raw JSON to `/config/dtek_dnem/gethomenum.json`.

The `dtek_dnem` Home Assistant integration reads that file instead of hitting
the gated site itself.

## Options

| Option | Default | Meaning |
|--------|---------|---------|
| `city` | `м. Підгороднє` | DTEK city string (must match the integration) |
| `street` | `вул. Залізнична` | DTEK street string (must match the integration) |
| `interval_min` | `10` | Minutes between fetches |
| `headless` | `false` | Run Chromium headless (less reliable past Imperva) |

Chromium keeps a persistent profile in the add-on's `/data/profile`, so the
solved Imperva session carries across cycles and the challenge appears less
often.

Outputs:
- `/config/dtek_dnem/gethomenum.json` — the raw AJAX response (written only on success).
- `/config/dtek_dnem/status.json` — last cycle result for debugging.
