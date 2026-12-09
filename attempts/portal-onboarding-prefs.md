# Portal onboarding preferences

- **question** — After a portal account is created, how does the user set a thorough default Open filter without landing on a blank list?
- **success** — `pytest dashboard/test_portal_onboarding.py` from 0 passing (no `/api/u/onboarding`, 404) to all tests passing, and a fresh `/portal` load applies the saved default favorite.
- **guardrails** — never submit, never CAPTCHA, never guess EEO, dummy autofill only. No secrets or applicant PII in this graph. Do not edit paths on the open `attempts/tags-regions-precision.md` claim. No whole-dashboard rsync.
- **status** — done

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`.

## Claims

- `2026-12-03T17:16-05:00` **open** `cursor:grok47` node `onboard-wizard-2026-12-03-cursor-grok47` parent `none` files: `dashboard/portal_onboarding.py`, `dashboard/static/portal_onboarding.js`, `dashboard/static/portal_onboarding.css`, `dashboard/http_portal.py`, `dashboard/server.py`, `dashboard/http_static.py`, `dashboard/portal_standalone.py`, `dashboard/test_portal_onboarding.py`
- `2026-12-03T17:43-05:00` **closed** `cursor:grok47` node `onboard-wizard-2026-12-03-cursor-grok47` evidence `pass`

## onboard-wizard-2026-12-03-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `dashboard/portal_onboarding.py`, `dashboard/static/portal_onboarding.js`, `dashboard/static/portal_onboarding.css`, `dashboard/http_portal.py`, `dashboard/server.py`, `dashboard/http_static.py`, `dashboard/portal_standalone.py`, `dashboard/test_portal_onboarding.py`
- **parent** — none
- **type** — change
- **intent** — Collect portal preferences in a setup wizard and store them as that user's default filter favorite.
- **hypothesis** — If register/first login opens a wizard that writes a named preset in `user_portal.db` and the portal shell loads the matcher before `portal.js`, then onboarding tests move from no route (404) to all passing and a fresh load applies that default, without editing the open regions claim.
- **metric** — `pytest dashboard/test_portal_onboarding.py` pass count; baseline 0 (route absent); target all tests pass; guardrail regions-claim files untouched and never-submit
- **change** — wizard assets plus `/api/u/onboarding`; serve-time inject; preset `onboard-default`
- **evidence** — pass, pytest 8 passed; fixture fresh load 1 of 3 jobs
- **results** — `attempts/portal-onboarding-prefs/onboard-wizard-2026-12-03-cursor-grok47.md` section Results
- **documents** — `attempts/portal-onboarding-prefs/onboard-wizard-2026-12-03-cursor-grok47.md`

## Stopped
