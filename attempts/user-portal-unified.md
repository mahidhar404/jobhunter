# User Portal — unified Best-of-All-Three

- **question** — Can the three competing multi-user portal builds (A: users_db / users_portal_http, B: user_portal_db / portal_catalog / http_portal, C: portal_app / portal_db) collapse into one B-based portal with C's read-only jobs.db + standalone runner and A's RBAC / dual rate limit / paginated ETag, without losing uncommitted OmniDex work?
- **success** — pytest failures across `dashboard/test_portal_unified.py` + 5 required dashboard suites from "unified suite absent; three portals mounted side by side" to 0 failures with the unified suite green; JS checks exit 0
- **guardrails** — never submit, never CAPTCHA, never guess EEO, dummy autofill only (no autofill code touched); portal never opens `jobs.db` RW; portal users never mutate `jobs.status`; owner OmniDex routes + uncommitted System Health / Beta / Open-region / single-row status work unchanged; local workspace only (no SSH, deploy, restart, commit, push)
- **status** — done

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`.

## Claims

- `2026-12-01T06:55-05:00` **open** `cursor:portal` node `best-of-three-2026-12-01-cursor-portal` parent `none` files: `dashboard/portal_catalog.py`, `dashboard/http_portal.py`, `dashboard/user_portal_db.py`, `dashboard/portal_standalone.py`, `dashboard/test_portal_unified.py`, `dashboard/server.py`, `dashboard/static/app.js`
- `2026-12-01T07:50-05:00` **closed** `cursor:portal` node `best-of-three-2026-12-01-cursor-portal` evidence `pass`

## best-of-three-2026-12-01-cursor-portal

- **status** — closed
- **owner** — cursor:portal
- **files** — `dashboard/portal_catalog.py`, `dashboard/http_portal.py`, `dashboard/user_portal_db.py`, `dashboard/portal_standalone.py`, `dashboard/test_portal_unified.py`, `dashboard/server.py`, `dashboard/static/app.js`
- **parent** — none
- **type** — change
- **intent** — One mounted B-based User Portal carrying C's RO jobs.db + standalone runner and A's RBAC / dual rate limit / paginated ETag.
- **hypothesis** — If B becomes the only mounted portal with C's and A's features merged in, then `test_portal_unified.py` passes and the 5 required suites stay 112/0, without breaking owner OmniDex routes or the RO-jobs.db guardrail.
- **metric** — pytest failures (count); baseline 112 passed / 0 failed on 5 suites, unified suite absent; target 0 failures incl. unified suite; guardrail owner routes green + chmod 444 jobs.db read works
- **change** — B sole mount; C `mode=ro`+`query_only`+`mmap_size=0` reader + `portal_standalone.py`; A dual IP/email limiter, method-aware default-deny RBAC, `has_more`/`next_offset`; server.py drops A/C mounts (fixes 403 on portal users' own `/api/u/*` writes); app.js theme sync
- **evidence** — pass — 121 passed / 0 failed (baseline 112/0 + unified absent); JS 5/5 ok; chmod 444 jobs.db sha256 unchanged
- **results** — `attempts/user-portal-unified/best-of-three-2026-12-01-cursor-portal.md` section Results
- **documents** — `attempts/user-portal-unified/best-of-three-2026-12-01-cursor-portal.md`

## Stopped

- 2026-12-01 — done — rule 1 (success metric met, guardrails hold) — 121 passed / 0 failed, JS 5/5. Not deployed; A/C modules remain unmounted on disk pending Yogesh's OK to trash.
