# restore-features-2026-12-01-grok

- **owner** — cursor:feature-restore
- **status** — closed
- **parent** — none
- **type** — measure
- **files** — none
- **since** — 2026-12-01T12:55-05:00

## Intent

Count original OmniDex controls, including search and keyword highlighting, that are missing from the current tree or the live Pi page, and restore only those.

## Hypothesis

If this session removed an in-scope original control, the missing-control count versus commit 51f2148 and the Pi pre-session backup is greater than 0.

Belief this fork changes: n/a — root.

## Metric

- **name** — in-scope original controls missing from current tree and live HTML/JS
- **baseline** — this node is the baseline
- **target** — 0 missing
- **guardrail** — auth, CSP, caching, and account-safety unchanged; no autofill, PartyRock, or CAPTCHA edits
- **repeat** — diff `git show 51f2148:dashboard/static/index.html` and `app.js` plus `/home/yoges/backup-unified-deploy-20261201-121022/dashboard/static/` against the working tree; grep live `http://127.0.0.1:8788/` and `/app.js`

## Change

none

## Evidence

Verdict: pass. Missing in-scope controls 0 → 0 (target 0). Guardrail: held.

No product file was edited. No deploy.

## Results (immutable)

Inventory sources: `git show 51f2148:dashboard/static/index.html` and `app.js` (no separate style files in that commit); Pi pre-session copies in `/home/yoges/backup-unified-deploy-20261201-121022/dashboard/static/index.html` and `app.js`. Current local `index.html` and `app.js` hashes match the live Pi files (`11816fcde8f8`, `047fce008054`). Look-restore worker `2cf688fd` changed no files.

Element ids in 51f2148 index: 88. Current: 120. Ids only in 51f2148: 0. JS functions only in 51f2148: 0. Pi backup vs current HTML body differs only by the theme toggle. Highlight helpers (`highlightSearchInText`, `applySearchHighlightMarks`, `collectJdHighlightRanges`, `mark.search-hit`, `jd-prune-hit`) are in both original and current `app.js` (45 highlight lines each) and in live `/app.js`.

Checklist (feature, original, before, after). After = current live page. No code restore.

| feature | original | before | after |
|---|---|---|---|
| Region US/India/All `#region-filter` | present | present | present |
| Source `#source-filter` | present | present | present |
| Search `#search` + `setIf("search")` | present | present | present |
| Search highlight `highlightSearchInText` / `mark.search-hit` | present | present | present |
| JD keyword + prune highlight `jd-prune-hit` | present | present | present |
| Sort `#sort-by`, group, mode, YOE, posted, salary, apply URL, flags | present | present | present |
| Queue tabs open / in progress / stuck / ready / applied | present | present | present |
| Pagination `limit`/`offset` on `/api/jobs` | present | present | present |
| JD view + status actions, Mark applied, Restore | present | present | present |
| Applied edit `#applied-edit-form` | present | present | present |
| Cart / open-employer popover | present | present | present |
| System Health `#system-health-btn` (beta-gated, same as pre-session) | present | present | present |
| Beta menu `#beta-master-toggle` | present | present | present |
| Poll `#continuous-poll-toggle`, prune `#prune-now-btn` (JS-rendered) | present | present | present |

Excluded, still in tree, not restored and not removed: autofill (`beta-autofill` / `#fill-wrap`), PartyRock, experimental pipeline demo / live-flow / widgets.

`/portal` has search, region, work mode, queue tabs, status buttons, and show-more. It has no JD/search `<mark>` highlighting and no source/sort/date/YOE/salary/flags. That page did not exist in 51f2148. Owner OmniDex at `/` still has those controls. Not treated as a regression.

Live Pi `127.0.0.1:8788` (no file deploy): `GET /` 200, `GET /portal` 200, `GET /api/jobs?queue=open&limit=5` 200, `GET /api/system-health` 200 (`integrity_ok: true`).

Tests: `.venv/bin/python -m pytest -q` on the seven requested files — 99 passed in 3.56s. `node --check` on `app.js`, `theme.js`, `portal.js`, `filters_snapshot.js`, `omnidex-beta.js` — exit 0. No JS file was changed. Backup dir: none. Deploy: none.

## Addendum
