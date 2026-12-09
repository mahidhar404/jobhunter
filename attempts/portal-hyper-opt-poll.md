# Portal hyper-opt live poll

- **question** — How far can visible-tab stamp/ETag polling cut idle poll bytes/hour while still refreshing Open when the catalog or user state changes?
- **success** — estimated idle poll body-bytes/hour drops ≥4× vs dual catalog+state 304 every 45–90s; hidden tab polls 0; full catalog body never downloaded on unchanged stamp; auth/me supports cheap 304
- **guardrails** — never submit, never CAPTCHA, never guess EEO, dummy autofill only. Do not edit `jobs_map.js` / `jobs_map.css` while `job-link-2026-12-04-cursor-grok47` claim is open. Favorites stay off the poll path. Surgical Pi deploy only.
- **status** — done

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`. Node body: copy `attempts/_NODE_TEMPLATE.md`.

## Claims

- `2026-12-04T07:12-05:00` **open** `cursor:grok47/4` node `measure-poll-bytes-2026-12-04-cursor-grok47-4` parent `none` files: `none`
- `2026-12-04T07:14-05:00` **closed** `cursor:grok47/4` node `measure-poll-bytes-2026-12-04-cursor-grok47-4` evidence `pass`
- `2026-12-04T07:14-05:00` **open** `cursor:grok47/4` node `stamp-idle-poll-2026-12-04-cursor-grok47-4` parent `measure-poll-bytes-2026-12-04-cursor-grok47-4` files: `dashboard/http_portal.py`, `dashboard/static/portal.js`, `dashboard/static/portal.html`, `dashboard/test_portal_unified.py`, `dashboard/test_portal_b.py`
- `2026-12-04T07:25-05:00` **closed** `cursor:grok47/4` node `stamp-idle-poll-2026-12-04-cursor-grok47-4` evidence `pass`

## measure-poll-bytes-2026-12-04-cursor-grok47-4

- **status** — closed
- **owner** — cursor:grok47/4
- **files** — none
- **parent** — none
- **type** — measure
- **intent** — Baseline idle live-poll request count and body-bytes/hour from current portal.js constants and syncAll path.
- **hypothesis** — If the visible live path still dual-fetches `/api/u/catalog` + `/api/u/state` every 45s (90s after two stales) with 304 empty bodies, then estimated idle body-bytes/hour is ~0 but request count stays high (~80/h) and any missed ETag risks a full catalog download.
- **metric** — idle_poll_body_Bph and idle_poll_req_per_h; baseline this node; target a named gap; guardrail read-only
- **change** — none
- **evidence** — pass. idle_poll_body_Bph=0; idle_poll_req_per_h=80 at 90s dual; gap=stamp + longer idle
- **results** — `attempts/portal-hyper-opt-poll/measure-poll-bytes-2026-12-04-cursor-grok47-4.md` section Results
- **documents** — `attempts/portal-hyper-opt-poll/measure-poll-bytes-2026-12-04-cursor-grok47-4.md`

## stamp-idle-poll-2026-12-04-cursor-grok47-4

- **status** — closed
- **owner** — cursor:grok47/4
- **files** — `dashboard/http_portal.py`, `dashboard/static/portal.js`, `dashboard/static/portal.html`, `dashboard/test_portal_unified.py`, `dashboard/test_portal_b.py`
- **parent** — measure-poll-bytes-2026-12-04-cursor-grok47-4
- **type** — change
- **intent** — Coalesce live poll onto a cheap stamp, lengthen idle backoff, pause hidden, keep catalog body off the idle path, and make auth/me 304-cheap.
- **hypothesis** — If live sync polls `GET /api/u/stamp` with combined ETag (60s → up to 300s idle), pauses while hidden, fetches catalog/state only when their etags differ, and `/api/u/auth/me` returns 304+Set-Cookie on match, then idle_poll_req_per_h drops from 80 to ≤12 and idle body stays 0 without downloading the full catalog on unchanged stamp, while favorites stay off the poll path.
- **metric** — idle_poll_req_per_h; baseline 80; target ≤12; guardrail favorites off poll; no jobs_map edit; never-submit
- **change** — stamp endpoint + idle backoff + hidden pause + auth/me 304; Pi deploy
- **evidence** — pass. idle_poll_req_per_h 80 → 12; body B/h 0; no jobs_map
- **results** — `attempts/portal-hyper-opt-poll/stamp-idle-poll-2026-12-04-cursor-grok47-4.md` section Results
- **documents** — `attempts/portal-hyper-opt-poll/stamp-idle-poll-2026-12-04-cursor-grok47-4.md`

## Stopped

- 2026-12-04 — done — idle_poll_req_per_h 80 → 12; stamp 304 keeps catalog body off idle path; deployed

