# onboard-wizard-2026-12-03-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — none
- **type** — change
- **files** — dashboard/portal_onboarding.py, dashboard/static/portal_onboarding.js, dashboard/static/portal_onboarding.css, dashboard/http_portal.py, dashboard/server.py, dashboard/http_static.py, dashboard/portal_standalone.py, dashboard/test_portal_onboarding.py
- **since** — 2026-12-03T17:16-05:00

## Intent

Collect portal preferences in a setup wizard and store them as that user's default filter favorite.

## Hypothesis

If register/first login opens a wizard that writes a named preset in `user_portal.db` and the portal shell loads the matcher before `portal.js`, then onboarding tests move from no route (404) to all passing and a fresh load applies that default, without editing the open regions claim.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — `pytest dashboard/test_portal_onboarding.py` pass count
- **baseline** — 0. `/api/u/onboarding` is not a route (404). This node is the baseline.
- **target** — all tests in that file pass
- **guardrail** — never submit, never CAPTCHA, never guess EEO, dummy data only; do not edit the open tags/regions claim paths
- **repeat** — `cd /Users/job/Projects/job-hunter && .venv/bin/python -m pytest dashboard/test_portal_onboarding.py -q`

Declare this block before the change. A target written after you see the result cannot support `pass`.

## Change

Added `dashboard/portal_onboarding.py`, `dashboard/static/portal_onboarding.js`, and `dashboard/static/portal_onboarding.css`. Portal HTML is injected at serve time (before `portal.js`) from `server.py`, `http_static.py`, and `portal_standalone.py`. `GET/POST /api/u/onboarding` and preview/options live in `http_portal.py`. Prefs are stored on `user_onboarding` and as filter preset `onboard-default` (`filters.onboard` + `filters.prefs`). The wizard script masks `GET /api/u/catalog` when that preset is the default. Did not edit the open tags/regions claim paths.

## Evidence

pass. pytest pass count 8 (baseline 0). Fresh fixture load showed 1 open job after save (3 in the catalog).

Verdict: pass.

## Results (immutable)

2026-12-03T17:43-05:00. Command: `cd /Users/job/Projects/job-hunter && .venv/bin/python -m pytest dashboard/test_portal_onboarding.py -q` → `8 passed in 0.50s`. Baseline for this node: 0 (route was absent).

Fixture portal `http://127.0.0.1:8791/portal` (dummy account, 3 jobs). Wizard review text: "About 1 of 3 open roles match." After "Save as my default", a fresh load showed the bar "Default filter is on. Edit setup", queue "1 Open", and "1 filter · 1 job" (Fixture AI ML Engineer only). India and clearance rows were not in the list.

Saved row: `user_onboarding` status `complete`, preset name `My default`; `filter_presets` name `My default`, `is_default=1`, client id `onboard-default`, filters `{onboard:"1", prefs:{...}, hide_clearance:"1"}`.

Guardrail: `git status` still shows the tags/regions paths as the other claim's dirty files; this node did not edit `portal.js`, `portal.html`, `catalog_tags.js`, or the other listed claim paths. No submit, no CAPTCHA, dummy account only.

Pi: rsync of the onboarding files only (diff vs Pi was the onboarding insertions). `systemctl --user restart jobhunter-prod.service` → active. `curl http://127.0.0.1:8788/portal` → 200, `portal_onboarding.js` before `portal.js`.

## Addendum
