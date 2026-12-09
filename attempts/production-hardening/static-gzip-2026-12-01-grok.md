# static-gzip-2026-12-01-grok

- **owner** — cursor:grok-cache
- **status** — closed
- **parent** — none
- **type** — change
- **files** — dashboard/http_static.py, dashboard/test_http_static_gzip.py
- **since** — 2026-12-01T12:31-05:00

## Intent

Serve precomputed gzip for compressible static files when the client accepts gzip, without changing cache policy for versioned and revalidated URLs.

## Hypothesis

If static responses gzip `.js`, `.css`, `.html`, `.svg`, and `.json` from an in-memory cache keyed by `(path, mtime_ns, size)` when `Accept-Encoding` allows gzip, and every static response sends `Vary: Accept-Encoding`, then `app.js` gzip size falls from 572744 bytes with no `Content-Encoding` to under 40% of the raw size, and `dashboard/test_http_static_gzip.py` plus `dashboard/test_system_health.py` pass, without dropping immutable `?v=<build>` caching or ETag/304 for a missing or stale `?v=`.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — gzip size of `dashboard/static/app.js` divided by raw size, and pytest result
- **baseline** — app.js 572744 bytes uncompressed; static responses send no Content-Encoding
- **target** — gzip size under 40% of raw; both pytest modules pass
- **guardrail** — `?v=<current build>` stays `public, max-age=31536000, immutable`; missing or stale `?v=` stays `public, max-age=0, must-revalidate` with ETag/304; clients that do not accept gzip still get raw bytes; never submit, never CAPTCHA, never guess EEO, dummy autofill only
- **repeat** — `.venv/bin/python -m pytest -q dashboard/test_http_static_gzip.py dashboard/test_system_health.py`

Declare this block before the change. A target written after you see the result cannot support `pass`.

## Change

`dashboard/http_static.py` caches gzip bytes by `(path, mtime_ns, size)` for `.js`, `.css`, `.html`, `.svg`, and `.json`. When `Accept-Encoding` allows gzip, HEAD and GET send those bytes with `Content-Encoding: gzip`, `Vary: Accept-Encoding`, and `Content-Length` of the gzip body. Clients that do not accept gzip still get the raw file. `?v=<build>` stays immutable; a missing or stale `?v=` stays `max-age=0, must-revalidate` with ETag and 304. Shell HTML is query-stamped and CSP-nonce-stamped before it is gzipped; that variant key also includes build, port, and nonce.

## Evidence

Verdict: pass. app.js gzip ratio 0.258 (147835 / 572755, target < 0.40). pytest 44 passed. Guardrail: held.

## Results (immutable)

`.venv/bin/python -m pytest -q dashboard/test_http_static_gzip.py dashboard/test_system_health.py` → `44 passed in 0.60s`.

`dashboard/static/app.js` at measure time: raw 572755 bytes, `gzip.compress` level 9 mtime 0 → 147835 bytes, ratio 0.2581. Baseline at claim was 572744 bytes and no `Content-Encoding` on static. Same-session `dashboard/test_http_routes.py` stayed green (73 passed together with the two modules above).

## Addendum
