# Portal live feed + drawer + top strip (2026-12-07)

- **question** — Can /portal open Filters beside the list column, keep the "N new" strip at the top of the list without layout shift, and add newly polled jobs live from a small delta (not the full catalog) on the existing stamp poll?
- **success**
  - drawer left edge = list column right edge (full width at ≤900px);
  - banner above the list with CLS 0;
  - a 3-job insert arrives as a delta ≤ 5 KB with 1 request per change, 0 extra requests on idle polls, and CLS 0;
  - baseline in the first node.
- **guardrails**
  - existing JS and portal pytest suites pass;
  - no second poller and no shorter prod interval; no timers while hidden;
  - delta endpoint per-user authed (401 without a cookie), shared projection only, read-only jobs.db;
  - row height unchanged;
  - deploy only changed files with a sha256 match, one prod restart only if Python changed, Pi DB read-only.
  - PLAYBOOK rules: never submit, never CAPTCHA, never guess EEO, dummy/fixture data only (fixture `jobs.db` via the `jobs_db` API + dummy `@example.test` account in `/tmp`).
- **status** — done

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`. Node body: copy `attempts/_NODE_TEMPLATE.md`.

## Claims

Append-only. Do not edit a line. The latest line for a node wins. A node is open when that line is **open**. Create the node file before the `open` line. At close, the owner fills their own node block and appends a matching `closed` line.

- `2026-12-07T04:15-05:00` **open** `cursor:grok47` node `live-feed-drawer-2026-12-07-cursor-grok47` parent `glitch-hardening-2026-12-06-cursor-grok47` files: `dashboard/portal_catalog.py`, `dashboard/http_portal.py`, `dashboard/static/portal.js`, `dashboard/static/portal.css`, `dashboard/static/portal.html`, `dashboard/static/portal_extras.js`, `dashboard/static/portal_extras.css`, `dashboard/test_portal_delta.py`, `dashboard/test_portal_live_delta.js`
- `2026-12-07T05:10-05:00` **closed** `cursor:grok47` node `live-feed-drawer-2026-12-07-cursor-grok47` evidence `partial`

## live-feed-drawer-2026-12-07-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `dashboard/portal_catalog.py`, `dashboard/http_portal.py`, `dashboard/static/portal.js`, `dashboard/static/portal.css`, `dashboard/static/portal.html`, `dashboard/static/portal_extras.js`, `dashboard/static/portal_extras.css`, `dashboard/test_portal_delta.py`, `dashboard/test_portal_live_delta.js`
- **parent** — glitch-hardening-2026-12-06-cursor-grok47 (`attempts/portal-ui-tweaks-2026-12-06/glitch-hardening-2026-12-06-cursor-grok47.md`)
- **type** — change
- **intent** — Drawer beside the list, top "N new" strip with no shift, live delta add of new jobs on the existing stamp poll.
- **hypothesis** — If the drawer is pinned to the list-width variable, the banner lives in a fixed strip above the list, and the stamp poll fetches a `slim_rev_events`-backed `/api/u/jobs/delta` with additions behind an anchored "N new jobs · Show" chip, then the drawer gap is ≤ 1px, CLS stays 0, and a 3-job insert costs ≤ 5 KB in 1 request (versus the full catalog), with tests green.
- **metric** — drawer left gap px @1280/1440/1920 (800 full width); banner top vs list top; CLS; delta bytes / requests per change / idle requests / time-to-chip; correctness scenarios; console errors. Baseline and targets in the node doc.
- **change** — drawer docks at `--portal-list-w` (full-width sheet ≤900px); fixed `#ux-banner-slot` strip above the list; new authed `/api/u/jobs/delta` (slim_rev_events + snapshot) driven by the existing stamp poll; client merge with "N new jobs · Show" / "List updated · Show" / "Job list changed · Refresh" chip, scroll anchoring, keyed row patch; `test_portal_delta.py`. Deployed 7 files (sha256 match), one restart.
- **evidence** — partial:
  - drawer gap 0 px at 1280/1440/1920 (was 500/660/1140), 800 full width;
  - strip above the list, CLS 0;
  - 3-job delta 524 B / 1 request (was 8317 B fixture catalog), 0 idle requests, anchor shift 0 (was +291.5 px), 3 row adds (was 80);
  - missed: time-to-chip 19.94 s = 2nd poll, same as baseline 19.96 s (stamp stale-while-revalidate).
- **results** — `attempts/portal-live-feed-2026-12-07/live-feed-drawer-2026-12-07-cursor-grok47.md` section Results
- **documents** — `attempts/portal-live-feed-2026-12-07/live-feed-drawer-2026-12-07-cursor-grok47.md`

## Stopped

Append the reason when status becomes `done`, `stopped`, or `blocked`. Leave empty while exploring.

- `2026-12-07T05:10-05:00` done:
  - the task success metric is met (drawer gap 0 / full width ≤900; strip above the list with CLS 0; 3-job delta 524 B in 1 request, 0 idle requests, CLS 0) and guardrails hold.
  - The node closed `partial` only on its stricter time-to-chip target (2nd poll, unchanged from baseline). Optional future fork: stamp freshness after a revision bump without blocking request threads.
