# upload-2026-12-01-grok

- **owner** — cursor:portal-resume
- **status** — closed
- **parent** — none
- **type** — change
- **files** — `dashboard/portal_resume.py`, `dashboard/http_portal.py`, `dashboard/server.py`, `dashboard/portal_standalone.py`, `dashboard/static/portal.html`, `dashboard/static/portal.js`, `dashboard/static/portal.css`, `dashboard/test_portal_resume.py`, `.gitignore`
- **since** — 2026-12-01T16:25-05:00

## Intent

Signed-in portal users can upload, replace, and remove their own PDF or DOCX resume, stored as account files, and see that status in the Account menu.

## Hypothesis

If `/api/u/resume` stores one PDF or DOCX (≤ 5 MB) per session user under `data/user_resumes/<user_id>/` with metadata in `user_portal.db`, then owner upload, replace, download, and delete succeed and other users get 403, from a baseline of no resume route (404) to the new portal resume tests passing, without writing `resumes/` or submitting an application.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — `dashboard/test_portal_resume.py` pass count, and unauthenticated `GET /api/u/resume` status on the Pi
- **baseline** — no `/api/u/resume` branch in `http_portal.try_handle_get` (falls through to 404); 0 resume tests
- **target** — all tests in `test_portal_resume.py` pass; Pi `GET /api/u/resume` without a session is 401 or 403
- **guardrail** — never submit, never CAPTCHA, never guess EEO, dummy autofill only; this store is not used by autofill; no reads of `credentials.json` or `profile.json`; no writes under `resumes/`
- **repeat** — `.venv/bin/python3 -m pytest dashboard/test_portal_resume.py -q`

Declare this block before the change. A target written after you see the result cannot support `pass`.

## Change

Added owner-only `/api/u/resume` (GET metadata, GET `/file`, POST multipart, DELETE). PDF and DOCX only, 5 MB file cap, multipart request cap 5 MB + 64 KB. Bytes under `data/user_resumes/<user_id>/resume.pdf|docx`; metadata in `user_portal.db` table `user_resumes`. Account menu shows Upload/Replace, Remove, filename, and time. Not wired to autofill.

## Evidence

pass. `dashboard/test_portal_resume.py` 0 → 3 passed. Pi unauthenticated `GET /api/u/resume` 401 (target 401 or 403). Guardrail: held.

Verdict: pass. resume tests 0 → 3 passed (target all pass). Pi `GET /api/u/resume` 404 → 401. Guardrail: held.

## Results (immutable)

2026-12-01T16:32-05:00 — `.venv/bin/python3 -m pytest dashboard/test_portal_resume.py -q` → `3 passed in 0.47s`. Covers owner PDF upload/replace/download/delete, other-user 403, type and magic 415, 5 MB validate 413, multipart Content-Length above `MAX_RESUME_REQUEST_BYTES` returns 413 before read, JSON `/api/u/auth/login` Content-Length 70000 still 413.

Pi backup `/home/yoges/backup-portal-resume-20261201-163141`. One `systemctl --user restart jobhunter-prod.service`. After web bind: `GET /api/u/resume` 401 `{"error":"authentication required"}`, `GET /api/u/resume/file` 401, `DELETE /api/u/resume` 401. `GET /portal` 200, `portal-resume-action` count 1, `jd_format.js` count 1, `data-jh-theme-toggle` count 2, `data-queue="stuck"` count 0. `jobhunter-prod.service` active.

## Addendum
