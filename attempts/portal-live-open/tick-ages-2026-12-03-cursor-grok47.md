# tick-ages-2026-12-03-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — poll-etag-2026-12-03-cursor-grok47
- **type** — fork
- **files** — dashboard/static/portal.js, dashboard/static/portal.html, dashboard/test_portal_unified.py
- **since** — 2026-12-03T18:59-05:00

## Intent

Keep the Open list on a 30s visible stamp poll and advance relative ages on a client clock.

## Hypothesis

If the visible catalog poll moves from 15000 ms to 30000 ms, the hidden tab still does not poll, and a separate 30000 ms timer rewrites `.job-age-rel` from `listAge` with no fetch, then stamp checks stay inside 20–30s and a shown `13m` becomes the next minute within 30s without a catalog body download.

Belief this fork changes (forks only): 15s was tighter than the Pi lock, and a 304 poll must not be the only way relative ages move.

## Metric

- **name** — visible stamp-poll interval and client age-tick interval
- **baseline** — poll 15000 ms; age tick none (crumbs change only inside `render`)
- **target** — poll 30000 ms while visible; hidden tab does not schedule a poll; age tick 30000 ms; `paintRelativeAges` does not call `fetch` or `syncAll`
- **guardrail** — favorites stay off the poll and the age tick; onboarding files stay unedited
- **repeat** — `.venv/bin/python3 -m pytest dashboard/test_portal_unified.py::test_portal_live_open_poll -q`

## Change

Visible catalog/state ETag poll is 30000 ms. A hidden tab still clears that timer (no hidden poll). Errors while visible still back off up to 120000 ms. `paintRelativeAges` rewrites sidebar and detail `.job-age-rel` from `listAge` every 30000 ms and again at the end of `render`, with no fetch. Detail meta keeps the absolute posted date and adds the same relative crumb. Cache token `live=portal-live-2`.

## Evidence

Verdict: pass. Poll 15000 → 30000 ms while visible; age tick none → 30000 ms. Hidden poll stays paused. Guardrail: held.

## Results (immutable)

2026-12-03T19:02-05:00. `.venv/bin/python3 -m pytest dashboard/test_portal_unified.py::test_portal_live_open_poll dashboard/test_portal_unified.py::test_portal_list_state_validators_and_snapshot_isolation dashboard/test_portal_onboarding.py::test_shell_hook_lands_before_portal_js -q` → `3 passed in 0.35s`. `node --check dashboard/static/portal.js` exit 0.

Source: `LIVE_SYNC_MS` 30000, `AGE_TICK_MS` 30000. `paintRelativeAges` calls `listAge` and does not call `fetch` or `syncAll`. Hidden `visibilitychange` calls `stopLiveSync` and `stopAgeTick`. A 304 catalog response still skips `render`. `render` calls `paintRelativeAges`, so a stamp change paints the new minute immediately.

Pi: rsync `dashboard/static/portal.js`. sha256 `6ee898e9de7f8424fddd0b830d4939d65a1657bb7117ee6167afb3c272187624` matches Mac and `/home/yoges/job-hunter-staging/dashboard/static/portal.js` (100494 bytes). Pi `portal.html` token `live=portal-live-1` → `live=portal-live-2` on that script tag only. Backups `/tmp/portal.js.bak-portal-live-2` and `/tmp/portal.html.bak-portal-live-2`. `systemctl --user restart jobhunter-prod.service` so the process build id picks up the new static digest. After restart: `ActiveState=active`, `NRestarts=0`, `GET /api/build` 200, build id ending `6ee898e9`. Loopback `GET /portal` 200 contains `live=portal-live-2`. `GET /portal.js?v=portal-skills-1&live=portal-live-2` 200, 100494 bytes, contains `var LIVE_SYNC_MS = 30000`, `var AGE_TICK_MS = 30000`, and `function paintRelativeAges()`.

## Addendum
