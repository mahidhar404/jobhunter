# Portal resume upload

Signed-in portal users store their own PDF or DOCX. Account storage only.

- **question** — Can a signed-in portal user upload, replace, download, and remove only their own resume?
- **success** — `dashboard/test_portal_resume.py` from 0 tests (route absent, 404) to all passing, and Pi `GET /api/u/resume` without a session returns 401 or 403
- **guardrails** — never submit, never CAPTCHA, never guess EEO, dummy autofill only. Do not use this store for autofill, fastfill, or PartyRock. Do not read `credentials.json` or `profile.json`. Do not write `resumes/`.
- **status** — done

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`. Node body: copy `attempts/_NODE_TEMPLATE.md`.

## Claims

- `2026-12-01T16:25-05:00` **open** `cursor:portal-resume` node `upload-2026-12-01-grok` parent `none` files: `dashboard/portal_resume.py`, `dashboard/http_portal.py`, `dashboard/server.py`, `dashboard/portal_standalone.py`, `dashboard/static/portal.html`, `dashboard/static/portal.js`, `dashboard/static/portal.css`, `dashboard/test_portal_resume.py`, `.gitignore`
- `2026-12-01T16:34-05:00` **closed** `cursor:portal-resume` node `upload-2026-12-01-grok` evidence `pass`

## upload-2026-12-01-grok

- **status** — closed
- **owner** — cursor:portal-resume
- **files** — `dashboard/portal_resume.py`, `dashboard/http_portal.py`, `dashboard/server.py`, `dashboard/portal_standalone.py`, `dashboard/static/portal.html`, `dashboard/static/portal.js`, `dashboard/static/portal.css`, `dashboard/test_portal_resume.py`, `.gitignore`
- **parent** — none
- **type** — change
- **intent** — Signed-in portal users can upload, replace, and remove their own PDF or DOCX resume and see it in the Account menu.
- **hypothesis** — If `/api/u/resume` stores one PDF or DOCX (≤ 5 MB) per session user under `data/user_resumes/<user_id>/` with metadata in `user_portal.db`, then owner upload, replace, download, and delete succeed and other users get 403, from a baseline of no resume route (404) to the new portal resume tests passing, without writing `resumes/` or submitting an application.
- **metric** — `test_portal_resume.py` pass count and Pi unauthenticated `GET /api/u/resume`; baseline 0 tests / route 404; target all tests pass and Pi returns 401 or 403; guardrail never-submit and no `resumes/` writes
- **change** — `/api/u/resume` owner PDF/DOCX store under `data/user_resumes/<user_id>/` plus `user_resumes` metadata; Account menu Upload/Replace/Remove
- **evidence** — pass. 3 tests passed. Pi `GET /api/u/resume` 401
- **results** — `attempts/portal-resume-upload/upload-2026-12-01-grok.md` section Results
- **documents** — `attempts/portal-resume-upload/upload-2026-12-01-grok.md`

## Stopped

- 2026-12-01 — done — success metric met and guardrails hold — 3 tests passed; Pi unauthenticated GET 401
