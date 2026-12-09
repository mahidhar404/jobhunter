# poll-etag-2026-12-03-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — measure-portal-live-2026-12-03-cursor-grok47
- **type** — change
- **files** — dashboard/static/portal.js, dashboard/static/portal.html, dashboard/test_portal_unified.py
- **since** — 2026-12-03T18:53-05:00

## Intent

Refresh the filtered Open list from the existing catalog and state ETags while the portal tab is visible.

## Hypothesis

If the signed-in portal polls `GET /api/u/catalog?region=all` and `GET /api/u/state` with `If-None-Match` every 15s while visible, backs off up to 120s on errors, and re-renders only when a response is not 304, then a newly matching Open job appears within 30s of the catalog revision without a reload and without reapplying or clearing filter favorites.

Belief this fork changes (forks only): n/a — the measure named the missing client poll as the single cause. Server ETag and revision checks already exist.

## Metric

- **name** — visible poll interval
- **baseline** — none (0 timers; sync only on boot, sign-in, and `#portal-refresh`)
- **target** — `LIVE_SYNC_MS` 15000 while the tab is visible; hidden tab does not schedule; error backoff capped at 120000; poll body does not call `applyPortalFilterBlob`, `clearPortalFilters`, or `initPortalFavorites`
- **guardrail** — favorites stay applied via the existing one-shot `onReady`; onboarding files are not edited
- **repeat** — `.venv/bin/python3 -m pytest dashboard/test_portal_unified.py::test_portal_live_open_poll dashboard/test_portal_unified.py::test_portal_session_snapshot_and_etag -q`

## Change

Signed-in portal polls `GET /api/u/catalog?region=all` and `GET /api/u/state` with `If-None-Match` every 15000 ms while the tab is visible. A hidden tab clears the timer. Errors double the delay up to 120000 ms. A 304 pair skips `render`. Filter favorites are not reapplied. `portal.html` cache token `live=portal-live-1`.

## Evidence

Verdict: partial. Visible poll  none → 15000 ms (target was 15000; Yogesh then locked 20000–30000). Guardrail: held.

`partial` only: passed: ETag poll, hidden pause, 304 skips render, favorites stay off the poll path, Pi deploy of that build. failed: interval is tighter than the locked 20–30s window, and `.job-age-rel` is painted only inside `render`. next: `tick-ages-2026-12-03-cursor-grok47`.

## Results (immutable)

2026-12-03T18:57-05:00. `.venv/bin/python3 -m pytest dashboard/test_portal_unified.py::test_portal_live_open_poll dashboard/test_portal_unified.py::test_portal_list_state_validators_and_snapshot_isolation dashboard/test_portal_onboarding.py::test_shell_hook_lands_before_portal_js -q` → `3 passed in 0.40s`. `node --check dashboard/static/portal.js` exit 0. Source contained `var LIVE_SYNC_MS = 15000` and no age timer.

Pi: rsync `dashboard/static/portal.js` only. sha256 `a3b83e285e172d46f9d760c137867e71816d26fcaff2f99b47a58c39d75b7f21` matched Mac and `/home/yoges/job-hunter-staging/dashboard/static/portal.js`. Pi `portal.html` gained `&amp;live=portal-live-1` on the `portal.js` tag only. Backups `/tmp/portal.js.bak-portal-live-1` and `/tmp/portal.html.bak-portal-live-1`. `systemctl --user restart jobhunter-prod.service` because the shell ETag is the process build id. After restart: `ActiveState=active`, `NRestarts=0`, `GET /api/build` 200, build id ending `a3b83e28`. Loopback `GET /portal` with the previous ETag returned 200 and contained `live=portal-live-1`. `GET /portal.js?v=portal-skills-1&live=portal-live-1` 200, 98832 bytes, body contains `var LIVE_SYNC_MS = 15000`.

`listAge` / `.job-age-rel` still update only when `render()` runs. A steady 304 poll does not call `render`, so `13m` stays `13m` until a catalog change or a reload.

## Addendum
