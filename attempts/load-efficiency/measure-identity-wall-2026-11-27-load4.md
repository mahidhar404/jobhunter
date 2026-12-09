# measure-identity-wall-2026-11-27-load4

- **owner** — cursor:load4
- **status** — closed
- **parent** — fingerprint-orjson-2026-11-27-load3
- **type** — measure
- **files** — none
- **since** — 2026-11-27T07:38-05:00

## Intent

Name the next merge/identity CPU cost after the orjson fingerprint cut, or stop if none is large enough to change.

## Hypothesis

If `ats_org_key` and `posting_key` are timed once each over every live job, one of those passes is at least 0.60s and names the next coverage-neutral cut, or both are under 0.60s and this branch stops.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — wall seconds of one `ats_org_key` pass and one `posting_key` pass over every live job, descriptions omitted
- **baseline** — this node; prior full-payload `_fingerprint` is 0.594s on 39577 jobs
- **target** — both times recorded; a cut is named only if one pass is ≥ 0.60s
- **guardrail** — health 200, `integrity_ok` true, no product edit, poll still running, no source or dedup change
- **repeat** — readonly `load_all_as_dict(omit_job_description=True)` then time `ats_org_key` and `posting_key` on each job

## Change

none

## Evidence

pass. Full-store `ats_org_key` **2.447s** (repeat **2.464s**) and `posting_key` **0.171s** on 39586 jobs. Active jobs (not deleted or skipped_duplicate) are the merge-repost scan: **0.681s** on 13112 jobs. A same-input memo prototype’s second pass was **0.051s**.

Verdict: pass. `ats_org_key` active **0.681s** (target record both; cut named because ≥ 0.60s). Guardrail: held.

## Results (immutable)

Pi 2026-11-27 ~12:40 UTC. Before the bench, health `GET /api/system-health?fresh=1` http=200 ok=True status=green integrity_ok=True. `jobhunter-prod` active, SubState=running, NRestarts=0. Poll pid 101914 (`scripts/continuous_poll.py`).

Readonly `load_all_as_dict(omit_job_description=True)` then time each function. n=39586. load 2.239s (not the metric). `ats_org_key` 2.447s (orgs 34605), repeat 2.464s (orgs 34605). `posting_key` 0.171s (keys 34689).

Active subset `status not in (deleted, skipped_duplicate)`: n=13112, `ats_org_key` **0.681s**, orgs 10781. Deleted rows are skipped by `merge_reposts_for_ids` before `ats_org_key`. cProfile tottime on a later active pass: `normalize_url` 0.269s, `urlsplit` 0.236s, `posting_identity_for_url` 0.157s.

Prototype memo of the same return values, second pass including key build: **0.051s**, 12416 entries. `description` present on 0 active jobs. No product edit in this node.

Named cut: memoize `ats_org_key` in `scripts/posting_identity.py`. Do not edit `_fingerprint` or `continuous_poll.py`.

## Addendum
