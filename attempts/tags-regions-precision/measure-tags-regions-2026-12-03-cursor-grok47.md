# measure-tags-regions-2026-12-03-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — none
- **type** — measure
- **files** — none
- **since** — 2026-12-03T16:45-05:00

## Intent

Name the UNKNOWN chip, the region gap, and the onsite miss from the live Open catalog.

## Hypothesis

If the Open catalog is counted read-only, then UNKNOWN is one chip class and onsite misses are JD-body hits the list stamp never saw, without breaking never-submit.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — catalog region and work-mode counts, plus the chip class that prints UNKNOWN
- **baseline** — this node is the baseline
- **target** — a named chip class and numeric counts
- **guardrail** — read-only jobs.db, no submit
- **repeat** — SSH python read-only on `file:/home/yoges/job-hunter-staging/data/jobs.db?mode=ro`

## Change

none

## Evidence

Verdict: pass. Eligible 7929. Region unknown 1101. Work mode onsite 592, unknown 5185. Chip class `.tag.region`. Guardrail: held.

## Results (immutable)

2026-12-03 read-only Pi `data/jobs.db`, eligible statuses excluding deleted/skipped/cancelled.

Region stamps: us 5789, unknown 1101, india 1035, blank 4.
Work mode: unknown 5185, remote 1159, hybrid 993, onsite 592.

`doitintl-applied-software-engineer-ai-native` location `Remote Indonesia`, region `unknown`, work_mode `remote`. Portal `detailBadges` prints `String(job.region).toUpperCase()` so the chip text is UNKNOWN. Class is `tag region`, not visa, salary, or job type.

`impulsespace-supply-chain-data-analytics-intern-summer-2027` location `Redondo Beach`, region `unknown`, work_mode `unknown`, preview length 540, `jd_full.txt` length 4259. The only work-mode hit in the full text is `Willing and able to work on-site in Redondo Beach, CA`. The preview ends before that sentence. `tag_stamp_jd_len` is null, so the list stamp never saw on-site.

Frequent unknown-region locations include `Brno, cz`, `London, gb`, `Paris, France`, `Sofia, bg`, `São Paulo, br`, `Remote`. The region `<select>` options are only All, US, and India.

## Addendum
