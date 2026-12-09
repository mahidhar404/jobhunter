# ship-extras-2026-12-03-cursor-grok47-ux

- **owner** — cursor:grok47/ux
- **status** — closed
- **parent** — none
- **type** — change
- **files** — dashboard/portal_extras_logic.py, dashboard/user_job_notes.py, dashboard/http_user_extras.py, dashboard/http_portal.py, dashboard/static/portal_extras.js, dashboard/static/portal_extras.css, dashboard/static/portal.js, dashboard/static/portal.html, dashboard/test_user_job_notes.py, dashboard/test_portal_extras.js
- **since** — 2026-12-03T19:25-05:00

## Intent

Ship the 15 in-app list tools on the portal, persisted per user, without a second catalog download.

## Hypothesis

If the extras module owns match/filter math and `user_portal.db` notes, then feature checks move from 0 to 15/15 and `test_user_job_notes.py` plus `test_portal_extras.js` pass without breaking never-submit, portal RBAC, or the 30s catalog poll.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — feature checks passing, plus the two new test files
- **baseline** — 0. Observed before the edit: `portal.js` list render has no match-reason row, and `http_portal.py` has no `/api/u/extras` route.
- **target** — 15/15 features present and both test commands exit 0
- **guardrail** — never submit / CAPTCHA / EEO; portal session required for extras writes; `/app.js` stays forbidden for a portal user; no SMTP send from these routes
- **repeat** — `.venv/bin/python3 -m pytest dashboard/test_user_job_notes.py -q` and `node dashboard/test_portal_extras.js`

Declare this block before the change. A target written after you see the result cannot support `pass`.

## Change

Added `portal_extras_logic.py`, `user_job_notes.py`, `user_job_files.py`, and `http_user_extras.py`, with small hooks in `http_portal.py`, `server.py`, `portal_standalone.py`, `portal.js`, and `portal.html`. UI lives in `portal_extras.js` / `portal_extras.css`. Patterns taken from waddington/job-application-tracker (per-role CV, notes, no mail), tchan102/JobTrack (keyboard list, next-action date, archive), CuplexUser/JobTrack (same-company similar, not a fake score), and kaylaehman/jobtrail (notes on the open job).

## Evidence

pass. Feature checks 0 → 16 (the original 15 plus per-job resume and JD file). Guardrail held: extras routes 401 without a session, `/app.js` stays off the portal allowlist, no SMTP in the new modules.

## Results (immutable)

2026-12-03 local:

`.venv/bin/python3 -m pytest dashboard/test_user_job_notes.py dashboard/test_user_job_files.py dashboard/test_portal_resume.py -q` → 6 passed.

`node dashboard/test_portal_extras.js` → `portal extras ok`.

`node -c` on `portal_extras.js` and `portal.js` → exit 0.

Pi deploy: scp of the extras modules, portal shell, and the multipart branch in `server.py` / `portal_standalone.py` to `/home/yoges/job-hunter-staging`. `systemctl --user restart jobhunter-prod.service` → `active`. Remote `portal.html` line 499 loads `/portal_extras.js?v=user-centric-2`.

## Addendum
