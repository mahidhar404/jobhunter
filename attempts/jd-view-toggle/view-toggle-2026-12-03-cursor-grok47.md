# view-toggle-2026-12-03-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — measure-copy-jd-2026-12-03-cursor-grok47
- **type** — change
- **files** — dashboard/static/jd_format.js, dashboard/http_jobs.py, dashboard/http_static.py, dashboard/test_jd_view.py
- **since** — 2026-12-03T05:39-05:00

## Intent

Add Super original, Current, and Champion beside Copy JD, with Current as the load default and Champion computed for one job on selection.

## Hypothesis

If `jd_format.js` installs a three-way control beside Copy JD and Champion is `decodeJdEntities` → `formatJdHtml` → `restoreJdRuleLines` only after that mode is selected, then view modes move from 0 to 3, Current is checked on load, the fixture champion HTML matches that chain, and `formatJdHtml` remains the default body renderer.

Belief this fork changes (forks only): n/a — root. The missing control is the bottleneck the measure node recorded.

## Metric

- **name** — view modes beside Copy JD
- **baseline** — 0
- **target** — 3, Current checked on load, one fixture champion HTML equal to decode → `formatJdHtml` → rule restore
- **guardrail** — `formatJdHtml` does not call the champion; no catalog batch; prune-to-filters claim paths untouched
- **repeat** — `.venv/bin/python3 dashboard/test_jd_view.py` and `.venv/bin/python3 dashboard/test_jd_format.py`

## Change

`jd_format.js` installs Super original / Current / Champion beside Copy JD and runs chain-decode-rules only after Champion is selected. `GET /api/jobs/<id>/description/raw` returns that job's unsanitized text. `jd_format.js` ETag on the Mac static path includes mtime and size. Portal HTML and `http_portal.py` were left on the open prune claim, so the portal uses the plain description already loaded when the raw route is not available.

## Evidence

Verdict: pass. view modes 0 → 3, Current checked on load. Fixture champion HTML matched decode → `formatJdHtml` → rule restore. Guardrail: held.

## Results (immutable)

`.venv/bin/python3 -m pytest dashboard/test_jd_view.py dashboard/test_jd_format.py dashboard/test_http_static_gzip.py -q --tb=line` → 19 passed.

`test_jd_view.py` fixture `A&amp;nbsp;B` plus dash and equals lines: champion HTML equaled Python `html.unescape` (3 passes) then `formatJdHtml` then rule restore. Output had no `nbsp` letters, contained `<p class="jd-p">---</p>` and `<p class="jd-p">======</p>`, escaped `<script>`, and differed from plain `formatJdHtml`. `formatJdHtml` does not call `formatJdChampionHtml`.

Raw route for `dummy-view` returned the unsanitized string, source `jd_full.txt`, no `description_html`. The sanitized description route still returned `SANITIZED`. `..` returned 400. A missing id returned 404. A rejecting handler returned 403 before fetch.

Local fixture `http://127.0.0.1:8766/` (dummy text only): three radios beside Copy JD. On load, Current was checked and the body was `CURRENT RENDER marker`. Super original checked, body note `Super original — untouched stored text (jd_full.txt), before formatting. Not the HTML sidecar.` Champion checked, visible text `A B`, `Keep`, `---`, `======`, with the champion note. Current again restored `CURRENT RENDER marker`.

Pi deploy: copied `dashboard/static/jd_format.js`, `dashboard/http_jobs.py`, and `dashboard/http_static.py` to `/home/yoges/job-hunter-staging` and restarted user `jobhunter-prod.service` (active). Loopback `GET /api/jobs/bad..id/description/raw` → 400 `{"error": "bad job id"}`. `GET /api/jobs/jd-view-missing-dummy/description/raw` → 404 `{"error": "not found"}`. `GET /jd_format.js?v=jd-format-3` → 200, 102318 bytes, contains `Super original` and `formatJdChampionHtml`. No catalog pass. No prune-claim paths edited.

## Addendum
