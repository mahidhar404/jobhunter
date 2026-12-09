# Portal catalog / Open list speed

- **question** — Why is the portal Open list slow to become interactive after sign-in with ~8k jobs, and can first paint of the first ~50–100 rows land well under a few seconds on Tailscale?
- **success** — First ~80 Open rows visible (catalog TTI proxy) from unknown — first node measures to clearly faster than baseline (target under a few seconds end-to-end; document numbers)
- **guardrails** — never submit, never CAPTCHA, never guess EEO, dummy autofill only; no secrets / real PII in attempts; do not fight filter_drawer, list tag overflow, or skills claims; leave portal-session auth durability to that graph unless it adds catalog round-trips; no whole-dashboard rsync
- **status** — done

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`. Sibling `attempts/portal-session-empty-jobs.md` owns session durability (done). This graph owns catalog load speed after successful auth.

## Claims

- `2026-12-04T00:20-05:00` **open** `cursor:grok47` node `measure-catalog-tti-2026-12-04-cursor-grok47` parent `none` files: `none`
- `2026-12-04T00:25-05:00` **closed** `cursor:grok47` node `measure-catalog-tti-2026-12-04-cursor-grok47` evidence `pass`
- `2026-12-04T00:25-05:00` **open** `cursor:grok47` node `early-open-page-2026-12-04-cursor-grok47` parent `measure-catalog-tti-2026-12-04-cursor-grok47` files: `dashboard/static/portal.js`, `dashboard/static/portal.html`, `dashboard/test_portal_unified.py`
- `2026-12-04T00:32-05:00` **closed** `cursor:grok47` node `early-open-page-2026-12-04-cursor-grok47` evidence `pass`

## measure-catalog-tti-2026-12-04-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — none
- **parent** — none
- **type** — measure
- **intent** — Name the bottleneck for portal Open-list TTI after auth.
- **hypothesis** — Read-only Pi timings of `/api/u/catalog` cold/warm plus client parse+first-80-row build name one bottleneck without product edits.
- **metric** — catalog_tti_components; baseline this node; target all components recorded + one named bottleneck; guardrail no product edit, no secrets
- **change** — none
- **evidence** — pass. Bottleneck = full-catalog wait before paint (gzip 1.14 MB; TS median 759 ms warm). First page 80 rows ~200 ms / 85 KB.
- **results** — `attempts/portal-catalog-speed/measure-catalog-tti-2026-12-04-cursor-grok47.md` section Results
- **documents** — `attempts/portal-catalog-speed/measure-catalog-tti-2026-12-04-cursor-grok47.md`

## early-open-page-2026-12-04-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `dashboard/static/portal.js`, `dashboard/static/portal.html`, `dashboard/test_portal_unified.py`
- **parent** — measure-catalog-tti-2026-12-04-cursor-grok47
- **type** — change
- **intent** — Paint first ~80 Open rows from `/api/u/jobs` before full catalog arrives.
- **hypothesis** — If empty-catalog boot fetches `/api/u/jobs?limit=80` and renders immediately while syncAll loads `/api/u/catalog`, then first_open_rows_ms moves from catalog-wait (~759 ms warm TS) into the page band (~200 ms) without breaking full-catalog sync or filter_drawer/skills.
- **metric** — first_open_rows_ms; baseline catalog-wait ~759 ms warm; target ≤ 300 ms page path; guardrail full catalog still loads
- **change** — `fetchOpenPageFirstPaint` + boot/sign-in call when catalog empty; stamp `speed=catalog-tti-1`
- **evidence** — pass. first_open_rows_ms 759 → 227 ms Tailscale warm; full catalog still background-loads
- **results** — `attempts/portal-catalog-speed/early-open-page-2026-12-04-cursor-grok47.md` section Results
- **documents** — `attempts/portal-catalog-speed/early-open-page-2026-12-04-cursor-grok47.md`

## Stopped

- 2026-12-04 — done — first ~80 Open rows TTI met (759→227 ms Tailscale warm) — residual: full catalog still ~1.14 MB gzip for search/filter/map; cold rebuild ~1.7 s

