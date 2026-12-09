# serve-omnidex-beta-2026-12-01-grok

- **owner** — cursor:ui-beta
- **status** — closed
- **parent** — find-and-restore-2026-12-01-grok
- **type** — change
- **files** — `dashboard/http_static.py`, `dashboard/test_http_static_gzip.py`
- **since** — 2026-12-01T13:31-05:00

## Intent

Serve the existing `dashboard/static/omnidex-beta.js` at `/omnidex-beta.js` with the same gzip, ETag, and cache policy as other static JavaScript.

## Hypothesis

If `resolve_static` returns any safe existing file under `static/` and JavaScript or CSS outside the historical no-store names uses the build cache policy, then GET `/omnidex-beta.js` and `?v=beta2` move from HTTP 404 to 200 with `application/javascript` and a non-empty body, without breaking CSP, gzip/ETag, or HTTP 200 on `/`, `/portal`, and the satellite pages.

Belief this fork changes: the 404 is a missing static route, not a missing file. The Pi file (7838 bytes, 2026-11-23) stays in place.

## Metric

- **name** — HTTP status and body length of `GET /omnidex-beta.js` on Pi `:8788`
- **baseline** — 404 (file on disk, route unmapped)
- **target** — 200 and body length > 0 for `/omnidex-beta.js` and `?v=beta2`
- **guardrail** — `/`, `/portal`, `/market`, `/hive`, `/applicant/dashboard`, `/tools`, `/cover-letter`, `/kit` stay 200. `satellite_nav.js` and `satellite.css` stay `no-store`. Pi `omnidex-beta.js` bytes are not replaced.
- **repeat** — `pytest dashboard/test_http_static_gzip.py`; on Pi `curl -sS -o /dev/null -w '%{http_code}' http://127.0.0.1:8788/omnidex-beta.js`

## Change

`dashboard/http_static.py`: after the existing named routes, `resolve_static` returns any safe file that already exists under `static/` (no `..`, no dotfiles, known web suffixes only). `index.html` and `portal.html` stay off that fallback so `/` and `/portal` keep their gates. JavaScript and CSS other than `login.html`, `service-worker.js`, `satellite.css`, and `satellite_nav.js` use the same build cache as shell scripts: immutable when `?v=` equals the build id, otherwise `must-revalidate` plus ETag. Gzip is unchanged (`.js` already in the gzip suffix set). The Pi file `omnidex-beta.js` (7838 bytes, md5 `60a95f445b39c2109f336b827289a280`) was not copied or overwritten. Mac checkout already had a 572-byte stub, so it was left in place.

## Evidence

Verdict: pass. Pi `GET /omnidex-beta.js` 404 → 200, body 7838 bytes (target 200 and length > 0). Guardrail: held.

## Results (immutable)

2026-12-01T13:35-05:00. `pytest dashboard/test_http_static_gzip.py dashboard/test_http_routes.py` → 37 passed.

Pi backup `/home/yoges/backup-omnidex-beta-133432/http_static.py` (pre-change md5 `aaec6622bdc93f3cb9a97211012b5d0c`). Deployed `dashboard/http_static.py` md5 `bf78ae2d39d5162a322cc234184534ee`. `systemctl --user restart jobhunter-prod.service` → active.

`curl` `http://127.0.0.1:8788` identity:

- `/omnidex-beta.js` 200, 7838 bytes, `Content-Type: application/javascript`
- `/omnidex-beta.js?v=beta2` 200, 7838 bytes, `Cache-Control: public, max-age=0, must-revalidate`, ETag present, `Vary: Accept-Encoding`
- same URL with `Accept-Encoding: gzip` 200, `Content-Encoding: gzip`, 2188 bytes, same cache and ETag
- `/` 200, 192938; `/portal` 200, 6847; `/market` 200, 17704; `/hive` 200, 14831; `/applicant/dashboard` 200, 10438; `/tools` 200, 10080; `/cover-letter` 200, 5773; `/kit` 200, 24639; `/app.js` 200, 572755
- `/satellite_nav.js` 200, `Cache-Control: no-cache, no-store, must-revalidate`
- `omnidex-beta.js` md5 still `60a95f445b39c2109f336b827289a280`

## Addendum
