# prune-skip-young-names-2026-11-24

- **owner** — cursor:composer-lead
- **status** — closed
- **parent** — prune-root-listings-2026-11-24-grok
- **type** — change
- **files** — `scripts/listing_retention.py`, `scripts/test_listing_retention.py`
- **since** — 2026-11-24T12:10-05:00

## Intent

Retention should not stat poll dumps whose filename date is today or yesterday.

## Hypothesis

If `prune_old_poll_listings` skips `YYYY-MM-DD` names newer than today−2, a walk stats only the older prefix and still unlinks files with mtime older than two days.

Belief this fork changes: n/a — name-date fast path before stat.

## Metric

- **name** — `stat` calls on fixture; live young files remain
- **baseline** — Pi walk 0.065s, 8766 files (2208 / 2902 / 3656)
- **target** — test stats ≤ today−2 count; old day still unlinked; live young ≥ 6500
- **guardrail** — health 200, no unlink today/yesterday names
- **repeat** — `test_skips_stat_for_today_and_yesterday_poll_names`; Pi prune stats

## Change

`_poll_name_day` + `_skip_stat_for_young_poll_name`; summary fields `stats`, `skipped_young_names`.

## Evidence

pass. Test stats=3, skipped_young=6. Pi 8769 files: stats=2197, skipped_young=6572, young by date 6570 (2026-11-23+24). health 200.

## Results (immutable)

Unit: `test_skips_stat_for_today_and_yesterday_poll_names` ok.

Pi `prune_old_poll_listings(listings/poll)`:

```text
scanned=8769 stats=2197 skipped_young_names=6572 deleted=11
by_date {2026-11-22:2197, 2026-11-23:2902, 2026-11-24:3670}
```

Target stats ≤2208 on mix: **2197** pass. Young files **6570** ≥6500.

## Addendum