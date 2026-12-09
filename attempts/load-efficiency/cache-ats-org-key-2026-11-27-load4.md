# cache-ats-org-key-2026-11-27-load4

- **owner** — cursor:load4
- **status** — closed
- **parent** — measure-identity-wall-2026-11-27-load4
- **type** — change
- **files** — `scripts/posting_identity.py`, `scripts/test_duplicate_identity.py`
- **since** — 2026-11-27T07:48-05:00

## Intent

Repeat employer-org lookups skip URL parsing when the URL and company fields are unchanged.

## Hypothesis

If `ats_org_key` memoizes by the fields it reads, a second pass over active jobs drops from 0.681s to ≤ 0.15s and the memoized org mismatches the uncached org on 0 jobs.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — second-pass wall seconds of `ats_org_key` on active jobs (status not deleted or skipped_duplicate), and mismatch count versus `_ats_org_key_uncached` on every live job
- **baseline** — 0.681s on 13112 active jobs, no memo (full-store cold pass 2.447s)
- **target** — second pass ≤ 0.15s and mismatch 0
- **guardrail** — health 200, `integrity_ok` true, job count not down, poll still running, same org strings so repost grouping does not change
- **repeat** — readonly load, time two `ats_org_key` passes on active jobs, count mismatches against `_ats_org_key_uncached`

## Change

`ats_org_key` stores its result under a tuple of the URL fields, company, company_key, and a blake2s digest of `description`. The uncached walk is unchanged. Cache clears past 65536 entries.

## Evidence

pass. Second `ats_org_key` pass on 13112 active jobs **0.681s → 0.070s**. Mismatch versus `_ats_org_key_uncached` **0** on 39588 jobs. Jobs 39588 before and after. tests 51 passed.

Verdict: pass. warm `ats_org_key` **0.681s → 0.070s** (target ≤ 0.15s, mismatch 0). Guardrail: held.

## Results (immutable)

Mac: `.venv/bin/python -m pytest scripts/test_duplicate_identity.py scripts/test_jd_fingerprint.py scripts/test_restore_false_reposts.py scripts/test_ashby_owned_urls.py -q` → 51 passed.

Pi backup: `scripts/posting_identity.py.bak-20261127-load4`. One `systemctl --user restart jobhunter-prod.service`. After restart: ActiveState=active, SubState=running, NRestarts=0. Poll pid 105114 (`scripts/continuous_poll.py`). Health `GET /api/system-health?fresh=1` http=200 ok=True status=green integrity_ok=True.

`SELECT COUNT(*) FROM jobs` 39588 before restart and 39588 after the bench.

Readonly bench on the deployed module, descriptions omitted, active = status not in (`deleted`, `skipped_duplicate`): cold pass **1.206s**, warm pass **0.070s**, active n=13112, loaded n=39588, mismatch **0**. Cold is one fill while poll had just started; the declared metric is the warm pass.

## Addendum
