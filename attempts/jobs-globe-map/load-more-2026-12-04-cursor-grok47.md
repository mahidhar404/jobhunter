# load-more-2026-12-04-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — hover-card-2026-12-04-cursor-grok47
- **type** — change
- **files** — `dashboard/static/jobs_map.js`, `dashboard/static/jobs_map.css`, `dashboard/static/portal.html`, `dashboard/static/index.html`, `dashboard/test_jobs_map.js`
- **since** — 2026-12-04T00:25-05:00

## Intent

Page the cluster hover list and show the same compact chips the job row already has, without clipping the last row.

## Hypothesis

If the card scrolls only its list, pages 8 jobs per Load more click, and chips come from work mode, YOE, salary, direct apply, incomplete JD, and source, then `node dashboard/test_jobs_map.js` exits 0 and those strings are present, without a paid geo host.

Belief this fork changes (forks only): the hover capped the list at 12 and used “+N more. Click the cluster to zoom” instead of a Load more control, and it omitted the list-card chips.

## Metric

- **name** — hover page and chip checks in `node dashboard/test_jobs_map.js`
- **baseline** — fixed 12-row cap and a “+N more” line; chips are only mode and salary
- **target** — test exits 0 and asserts Load more, page size 8, and the chip fields
- **guardrail** — no paid geo host; `/portal?job=` new-tab links stay
- **repeat** — `node dashboard/test_jobs_map.js`

## Change

Hover list pages 8 jobs at a time. Footer Load more appends the next 8 inside the same scroll. When nothing remains, the footer says That’s all. Chips use work mode, min_yoe, salary_min/salary_max, apply_resolved, jd_incomplete or has_description false, and source. The list scrolls with bottom padding; the footer sits under the list, not over the last row. Leaflet content height is cleared so the tip does not clip the card.

## Evidence

pass. `node dashboard/test_jobs_map.js` → `checks 59`. Guardrail: no cartocdn. `/portal?job=` links remain.

Verdict: pass. checks 54 → 59 (target exit 0 with Load more, PAGE 8, and chip fields). Guardrail: held.

## Results (immutable)

`node dashboard/test_jobs_map.js` exit 0. Output: `checks 59 bulk_ms 19`.

Pi: rsync `jobs_map.js`, `jobs_map.css`, `portal.html`. Index query bumped to `jobs-map-4`. Loopback `GET /portal` contains `jobs-map-4`. Disk script has `var PAGE = 8`, `Load more`, `Direct apply`, `Incomplete JD`, `min_yoe`, and not `Click the cluster to zoom`. No service restart. No whole-dashboard rsync.

## Addendum
