# stamp-idle-poll-2026-12-04-cursor-grok47-4

- **owner** — cursor:grok47/4
- **status** — closed
- **parent** — measure-poll-bytes-2026-12-04-cursor-grok47-4
- **type** — change
- **files** — `dashboard/http_portal.py`, `dashboard/static/portal.js`, `dashboard/static/portal.html`, `dashboard/test_portal_unified.py`, `dashboard/test_portal_b.py`
- **since** — 2026-12-04T07:14-05:00

## Intent

Coalesce live poll onto a cheap stamp, lengthen idle backoff, pause hidden, keep catalog body off the idle path, and make auth/me 304-cheap.

## Hypothesis

If live sync polls `GET /api/u/stamp` with combined ETag (60s → up to 300s idle), pauses while hidden, fetches catalog/state only when their etags differ, and `/api/u/auth/me` returns 304+Set-Cookie on match, then idle_poll_req_per_h drops from 80 to ≤12 and idle body stays 0 without downloading the full catalog on unchanged stamp, while favorites stay off the poll path.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — idle_poll_req_per_h
- **baseline** — 80 (dual catalog+state every 90s)
- **target** — ≤12 (single stamp every 300s idle steady)
- **guardrail** — favorites off poll path; no jobs_map.js/css edit; never-submit; catalog body not fetched on stamp 304
- **repeat** — `pytest dashboard/test_portal_unified.py::test_portal_live_open_poll dashboard/test_portal_unified.py::test_portal_stamp_and_auth_me_304`; estimate from LIVE_SYNC constants

## Change

- Server: `GET /api/u/stamp` combined ETag; `/api/u/auth/me` 304 + Set-Cookie on match
- Client: live poll → stamp only; catalog/state only on etag delta; idle backoff 60→120→240→300s; hidden pause (no hidden timer); cache-bust `live=portal-live-4`
- Left `jobs_map.js` alone (map claim `job-link-2026-12-04-cursor-grok47` still open)
- Surgical Pi deploy + web restart

## Evidence

pass. idle_poll_req_per_h 80 → 12 (target ≤12). idle body B/h 0. Guardrail held (no jobs_map; favorites off poll).

Verdict: pass. idle_poll_req_per_h 80 → 12 (target ≤12). Guardrail: held.

## Results (immutable)

### Behavior

| mode | before | after |
|------|--------|-------|
| visible idle probe | `/api/u/catalog` + `/api/u/state` every 45–90s | `/api/u/stamp` every 60→300s |
| on change | both bodies via syncAll | only mismatched catalog and/or state |
| hidden | stopLiveSync (HIDDEN_MS leftover) | stop; no hidden reschedule |
| auth/me | always 200 JSON (~176 B) + Set-Cookie | ETag; 304 + Set-Cookie + 0 body |

### Metrics (estimate, idle visible, all 304)

| metric | baseline | after |
|--------|----------|-------|
| steady interval | 90 s | **300 s** |
| requests/h | **80** | **12** (6.7×) |
| response body B/h | 0 | **0** |
| full catalog on idle 304 | risk if ETag lost | **never** (stamp only) |

Stamp 200 body asserted `<512` B in test.

### Tests

`pytest dashboard/test_portal_unified.py::test_portal_live_open_poll dashboard/test_portal_unified.py::test_portal_stamp_and_auth_me_304` → 2 passed.

Also passed: `test_portal_list_state_validators_and_snapshot_isolation`, `test_email_registration_login_logout_validation_and_duplicates`.

### Deploy

Pi `/home/yoges/job-hunter-staging`: backup `backup-portal-hyper-opt-poll-20261204`; rsync `http_portal.py`, `portal.js`, `portal.html`; `jobhunter-prod.service` active; `/portal` 200 with `live=portal-live-4`; MD5 match Mac; unauth `/api/u/stamp` → 401.

## Addendum
