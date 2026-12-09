# inventory-2026-12-03-cursor-grok47-inv

- **owner** — cursor:grok47/inv
- **status** — closed
- **parent** — none
- **type** — measure
- **files** — attempts/prune-criteria-inventory.md, attempts/prune-criteria-inventory/REPORT.md, attempts/prune-criteria-inventory/inventory-2026-12-03-cursor-grok47-inv.md
- **since** — 2026-12-03T05:05-05:00

## Intent

Inventory every current rule that drops a job from discovery, keeps it out of jobs.db, or hides it from Open, without changing those rules.

## Hypothesis

If this node only reads the prune paths and writes the inventory, then the report names each removal factor with file, mechanism, threshold, and personal vs global, clearance and YOE are each marked present or absent, and `STALE_LISTING_MAX_AGE_DAYS` stays 10.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — removal factors in `attempts/prune-criteria-inventory/REPORT.md`, each with file, mechanism, threshold, and personal vs global; plus an explicit present/absent line for clearance and for YOE
- **baseline** — this node is the baseline
- **target** — report exists; clearance present or absent is stated; YOE present or absent is stated; age section says the on-disk cap is still 10 days because `attempts/job-age-cap-15d.md` has not landed a code change
- **guardrail** — no edits under `scripts/discovery_filters.py`, `dashboard/server.py`, `dashboard/static/app.js`, `dashboard/jobs_export.py`, prune settings, or jobs.db. Never submit, never CAPTCHA, never guess EEO, dummy autofill only.
- **repeat** — read `attempts/prune-criteria-inventory/REPORT.md` and `rg STALE_LISTING_MAX_AGE_DAYS scripts/discovery_filters.py dashboard/server.py dashboard/jobs_export.py dashboard/static/app.js`

Declare this block before the change. A target written after you see the result cannot support `pass`.

## Change

none

## Evidence

Verdict: partial. Removal factors 0 → 20 in the report (target: a report that states clearance and YOE and the live age cap). Guardrail: held (this node did not edit prune code).

`partial` only: passed: 20 factors with file, mechanism, threshold, and personal vs global; clearance present (`clearance_or_intel`); YOE present (`excessive_yoe`, minimum ≥ 6). failed: the declared age sentence “cap still 10, 15-day node has not landed” — sibling `cap-15d-2026-12-03-cursor-grok47` wrote `STALE_LISTING_MAX_AGE_DAYS = 15` on the Mac working tree before this node closed. next: stop.

## Results (immutable)

2026-12-03T05:07-05:00. Inventory only. Product prune files were not edited by this node.

Repeat: `rg "STALE_LISTING_MAX_AGE_DAYS" scripts/discovery_filters.py dashboard/server.py dashboard/jobs_export.py dashboard/static/app.js`

Observed after the sibling write: `scripts/discovery_filters.py` assigns 15; `dashboard/server.py` re-exports it; `dashboard/jobs_export.py` imports it; `dashboard/static/app.js` assigns 15. `attempts/job-age-cap-15d.md` node `cap-15d-2026-12-03-cursor-grok47` was still **open** (evidence pending). Pi SSH read earlier the same morning: staging `discovery_filters.py` line 122 was still 10. No user crontab. No job-prune systemd timer in `systemctl list-timers`.

Report rows: 8 personal-fit, 12 global/ops, 20 total. Clearance present. YOE present at ≥ 6. Visa, salary, and work mode are chips, not prunes.

## Addendum
