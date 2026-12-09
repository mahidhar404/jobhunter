# Portal onboarding preferences

Wizard on `/portal` after register or first login when the user has no filter favorites. Optional steps can be skipped. A usable step 1 (at least one of region, work mode, role family, or title) is required to save as the default.

## URL

`/portal` shows the wizard when setup is needed. Reopen it at `/portal?setup=1`. The Filters favorites block gets an Edit setup link to that URL. There is no separate `/portal/onboarding` page.

## What gets saved

Per user in `user_portal.db`:

- `user_onboarding` row: `status` (`pending` | `complete` | `skipped`), `prefs_json`, `preset_name` (default "My default"), `updated_at`.
- `filter_presets` row for scope `user:<id>`, client id `onboard-default`, family `open`, name from the review step.
- Filters blob: `{ "onboard": "1", "prefs": { ... } }`. `hide_clearance` / `hide_citizenship` are set only when that row is "exclude".
- Save as default sets `default_id` to `onboard-default`. "No filter" keeps the favorite and clears `default_id`. "Skip setup" stores status `skipped`, writes no favorite, and clears `default_id`.

`prefs` holds regions, modes, role families, free-text titles, seniority, YOE min/max, salary floor/currency/`hide_unknown_salary`, skills must/nice/hide, clearance, citizenship, ITAR, visa, job types, exclude staffing, Easy Apply, aggregator, sources, industries, JD include/exclude, posted days, language, and onsite metros.

A fresh `/portal` load applies the mask when status is `complete` and that preset is the default. The mask filters the shared catalog in the browser. Legacy single region/mode/salary/date keys are not written, so they do not double-filter.

## Repro

1. `JOBHUNTER_PORTAL_REQUIRE_VERIFICATION=0` and a portal that serves `/portal` (standalone or prod).
2. Create an account (password at least 10 characters). The wizard replaces the auth card. OmniDex is on the first viewport. Steps: Place, Experience, Skills, Limits, More, Review.
3. Pick at least one place, mode, or role. Continue or Skip through the optional steps.
4. Review shows "About N of M open roles match." Save as my default, choose No filter, or Skip setup.
5. After save as default, reload `/portal`. The Open list is the masked set, the bar says "Default filter is on. Edit setup", and Filters favorites lists "My default".

Fixture check (3 jobs, dummy account): review "About 1 of 3 open roles match" for US + machine learning + years up to 6 + salary floor 150000 USD + Python must-have + clearance exclude. After save, the list was "1 filter · 1 job" (Fixture AI ML Engineer). The India and clearance rows were gone.

## Checks

- `pytest dashboard/test_portal_onboarding.py` → 8 passed.
- Pi `jobhunter-prod.service` restarted after a file-level rsync. `http://127.0.0.1:8788/portal` returned 200 and loads `portal_onboarding.js` before `portal.js`.
- Public URL: `https://orangepizero3w.tail393012.ts.net/portal`.

Regions come from the onboarding copy of the catalog region labels plus live stamp counts. The open tags/regions claim files were not edited.
