# warm-feed-ingest-band-2026-11-25-worker

- **owner** — cursor:worker-pi
- **status** — closed
- **parent** — post-slim-hot-ingest-2026-11-24-worker
- **type** — measure
- **files** — none
- **since** — 2026-11-25T03:35-05:00

## Intent

Name why overnight `relevant_new=0` feed merges (jobicy, builtin, etc.) often exceed the **≤2.0s** post-slim hot floor while `ats_batch` stays ~1–4s.

## Hypothesis

Live variance is dominated by ingest prep + slim/index cold paths in isolated runs, not a steady hot-poll regression; url-keys **replay** dominates live poll after the merge wave.

## Metric

- **name** — `done (total)` for `relevant_new=0` by source since **19:30Z** 2026-11-24; url-keys scanned vs replay since same; Pi bench warm qualify+ingest on jobicy fixture
- **baseline** — post-slim measure **3.44s / 0.24s** @ 19:28Z
- **target** — record p50/max per source; name one ≥5s phase; no product edit unless floor met
- **guardrail** — no autofill; no product edit on this node
- **repeat** — poll log grep + Pi SSH microbench (copy paths)

## Change

none

## Evidence

Verdict: **pass**. Feeds show high variance (p50 **8.3s** jobicy, **2.4s** himalayas; max **28–38s** on several feeds). **ats_batch** p50 **3.8s** (max **8.5s**). Live url-keys: **47** replay lines vs **2** scan pairs since **19:30Z** (09:18+05:31s @ 04:46Z). Warm second qualify **0.32s**; warm repeat ingest **3.4–4.2s** (blocked-only jobicy). Fresh-process ingest **41s** with **~25s** `_JobIdentityIndex` build + **~10s** tombstone identity keys (**73014** tombs → **48807** keys in **~2.9s** load+derive). **slim-rev replay** lines **0** in poll log (replay may be absent from merge-writer banner). Next cut: **store-tombstone-identity-keys** (persist expanded identity keys on blocked doc write).

## Results (immutable)

**Claim:** `2026-11-25T03:35-05:00` **open** → **closed** `cursor:worker-pi`

Feed `relevant_new=0` (last 12 ticks per source, log parse):

| source | p50 s | max s | min s |
|--------|-------|-------|-------|
| jobicy | 8.30 | 28.85 | 3.44 |
| builtin | 23.70 | 23.70 | 23.70 |
| expresskaam | 20.43 | 38.35 | 2.65 |
| remoteok | 3.81 | 30.52 | 1.11 |
| himalayas | 2.42 | 35.13 | 0.24 |
| ats_batch | 3.82 | 8.54 | 2.59 |

Recent hot lines: jobicy **08:28:51 7.68s**; ats_batch **08:30:29 4.07s**; url-keys replay **0.01–0.05s**.

Pi bench (separate Python, not poll pid): cold url-keys scan **8.76–9.07s**; warm qualify **0.322s**; warm ingest **3.4–4.2s** on 10 blocked listings.

Health **200**, deploy **none**.