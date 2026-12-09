# clear-unresolved-stamps-2026-12-04-cursor-grok47-audit-data

- **owner** — cursor:grok47-audit-data
- **status** — closed
- **parent** — measure-integrity-2026-12-04-cursor-grok47-audit-data
- **type** — change
- **files** — scripts/clear_stale_unresolved_stamps.py, scripts/test_clear_stale_unresolved_stamps.py
- **since** — 2026-12-04T07:42-05:00

## Intent

Clear stale `unresolved_apply_url` DB stamps when a concrete employer/ATS URL is already on the row.

## Hypothesis

If a dry-run/apply script uses `job_has_concrete_listing_url` and `upsert_jobs_batch`, then clearable employer FPs move from ~47–50 to 0 while true aggregator stamps stay.

Belief this fork changes (forks only): display projection hid the chip but DB stamps remained.

## Metric

- **name** — clearable_unresolved_stamps
- **baseline** — dry-run clearable=47 (flagged employer hosts ~50 incl. appcast miscount)
- **target** — after --apply clearable=0; aggregator stamps retained
- **guardrail** — LinkedIn/Indeed/Appcast stamps kept; never hand-edit jobs.json
- **repeat** — Pi `scripts/clear_stale_unresolved_stamps.py`

## Change

New `scripts/clear_stale_unresolved_stamps.py` (+ unit test). Pi `--apply`: cleared=47 upserted=47.

## Evidence

Verdict: pass. clearable_unresolved_stamps: 47 → 0. Guardrail: held (flagged 1178 all aggregator; appcast retained).

## Results (immutable)

- Mac: `pytest scripts/test_clear_stale_unresolved_stamps.py` pass
- Pi dry-run: `flagged=1225 clearable=47 keep_aggregator=1178`
- Pi apply: `cleared=47 upserted=47`
- Pi after: `flagged=1178 clearable=0`
- Audit `flagged_but_employer_host` residual 3 = click.appcast.io only (intermediate board; correctly kept)

## Addendum
