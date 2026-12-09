# system-health-full-subsystems-2026-11-27-cursor-sub

- **owner** — cursor:sub
- **since** — 2026-11-27T05:15-05:00
- **parent** — open-region-default-2026-11-27-cursor-sub

## Intent

System Health shows all pipelines/subsystems (Pi companions, discovery regions, DB region split, resolve/CDP, http_cache) expanded and scannable.

## Baseline (Pi fresh=1)

Sections: hardware, service, database, polling, ingest, dedup, resolve, web — score 100, ms ~2834, integrity_ok true. Missing: companion units UI, region_open in DB, discover_india summary, LinkedIn drain/CDP, http_cache, work_queue by kind.

## Hypothesis

Bounded collectors + UI panels → full coverage without full-store scans; fresh latency <5s Pi.

## Metric

All new fields populated on Pi fresh GET; pytest green; integrity_ok true.

## Results (immutable)

Pi fresh after deploy: score 100, integrity_ok true, collect_ms ~3–4s. New fields: companion_units×4, discover_india true, region_open {us,india,unknown}, pipelines.linkedin_resolve_drain, desktop_chrome off Pi, http_cache rows, work_queue_by_kind, jd_incomplete_open. pytest 28 passed.