# clear-badge-when-ats-2026-12-03-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — measure-false-unresolved-2026-12-03-cursor-grok47
- **type** — change
- **files** — scripts/apply_urls.py, scripts/test_apply_urls.py, dashboard/portal_catalog.py, dashboard/jobs_list.py, dashboard/static/portal.js, dashboard/static/portal.html, dashboard/static/app.js, dashboard/test_unresolved_url_badge.py, dashboard/test_unresolved_url_badge.js
- **since** — 2026-12-03T04:52-05:00

## Intent

Stop showing Unresolved URL when a direct ATS or company listing URL is already on the job.

## Hypothesis

If the portal catalog, the OmniDex list payload, and the badge predicates treat a non-aggregator http(s) URL as resolved, then portal false-unresolved jobs move from 43 to 0 and portal still-unresolved stays 1481, without writing jobs.db or changing the LinkedIn-resolve poller.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — false-unresolved jobs (stamp true and a concrete listing URL already present) that still project `unresolved_apply_url` true
- **baseline** — 43 portal-eligible, 132 all statuses; portal still-unresolved 1481
- **target** — projected false-unresolved 0; portal still-unresolved stays 1481
- **guardrail** — jobs.db writes stay 0; Dice and Jobright unresolved-filter tests stay red/green as they are now; never submit
- **repeat** — `python3 -m pytest scripts/test_apply_urls.py dashboard/test_unresolved_url_badge.py -q` and `node dashboard/test_unresolved_url_badge.js` and `node dashboard/test_list_filters_inclusive.js`

## Change

`job_has_concrete_listing_url` / `display_unresolved_apply_url` in `scripts/apply_urls.py`. Portal catalog projection and OmniDex `slim_job_for_list` clear a stale `unresolved_apply_url` when that predicate is true and set `apply_resolved` from the visible URL. Portal `showsUnresolvedUrl` and OmniDex `jobShowsUnresolvedUrlBadge` hide the chip when a direct listing URL is already present. No poller edit. No jobs.db write.

## Evidence

pass. Portal false-unresolved 43 → 0. Portal still-unresolved 1481 → 1481. `false_unresolved_left` 0. jobs.db writes 0.

Verdict: pass. projected false-unresolved 43 → 0 (target 0). Guardrail: held.

## Results (immutable)

`.venv/bin/python3 -m pytest scripts/test_apply_urls.py dashboard/test_unresolved_url_badge.py dashboard/test_portal_detail_parity.py -q` → 35 passed.

`node dashboard/test_unresolved_url_badge.js` → `unresolved url badge: direct ATS hides, aggregator stamp stays`.

`node dashboard/test_list_filters_inclusive.js` → OK. `node dashboard/test_posted_tag_dedupe.js` → chip emit 0. `node --check` on `portal.js` and `app.js` exit 0.

Deploy: backup `/home/yoges/backup-unresolved-ats-20261203`. Rsynced `scripts/apply_urls.py`, `dashboard/portal_catalog.py`, `dashboard/jobs_list.py`, `dashboard/static/portal.js`, `dashboard/static/portal.html`, `dashboard/static/app.js` to `/home/yoges/job-hunter-staging`. One `systemctl --user restart jobhunter-prod.service` → active.

After restart, deployed `project_public_job` over read-only `data/jobs.db`:

```
portal_rows 14661
stamped_before_projection 1524
badge_after_projection 1481
false_unresolved_left 0
cleared_by_concrete_url 43
```

Talkdesk Applied AI Engineer: apply `https://grnh.se/8gtyveow1us`, `unresolved_apply_url` false, `apply_resolved` true.

Loopback `GET /portal` 200 and HTML contains `unresolved=ats-1`. Served `portal.js` contains `function showsUnresolvedUrl` (1) and the grnh.se comment (1). Served `app.js` contains `function jobShowsUnresolvedUrlBadge` (1). `GET /app.js` 200. jobs.db not written.

All-status baseline from the measure node, same predicate: 132 false-unresolved cleared by the list payload, 2397 still unresolved.

## Addendum
