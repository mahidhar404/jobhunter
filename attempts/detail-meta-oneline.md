# Detail meta on one line

- **question** — Can the portal (and OmniDex if same markup) job-detail header show company · location · Posted · age · host on one line without a redundant OPEN status label above it?
- **success** — redundant `status-now` / OPEN above company from 1 → 0; company·location·Posted·age·host render as one `.id-meta` line (ellipsis overflow; wrap only when viewport forces)
- **guardrails** — never submit, never CAPTCHA, never guess EEO, dummy autofill only. No real PII. Surgical Pi static deploy only. Status move controls (`status-seg`) stay. List-row location clamp stays.
- **status** — blocked

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`.

## Claims

- `2026-12-05T11:02-05:00` **open** `cursor:grok47` node `meta-oneline-2026-12-05-cursor-grok47` parent `none` files: `dashboard/static/portal.js`, `dashboard/static/portal.css`, `dashboard/static/portal.html`, `dashboard/test_portal_detail_parity.py`
- `2026-12-05T11:08-05:00` **closed** `cursor:grok47` node `meta-oneline-2026-12-05-cursor-grok47` evidence `partial`

## meta-oneline-2026-12-05-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `dashboard/static/portal.js`, `dashboard/static/portal.css`, `dashboard/static/portal.html`, `dashboard/test_portal_detail_parity.py`
- **parent** — none
- **type** — change
- **intent** — Remove redundant OPEN above company; keep company · location · Posted · age · host on one ellipsis-preferring meta line.
- **hypothesis** — If we drop `status-now` from `renderDetail` and stop giving `.id-meta .id-loc` blocky `-webkit-box` clamp (keep clamp on list `.loc` only), then the detail header meta becomes one line (ellipsis; wrap only when forced) and OPEN above company goes 1→0 without breaking status-seg or list density.
- **metric** — status-now in portal renderDetail, count; baseline 1; target 0; plus `#dossier .id-band .id-meta` single-line CSS present; guardrail status-seg + list `.loc` clamp remain
- **change** — drop status-now; fix .id-meta/.id-loc one-line CSS; cache-bust detail-meta-1; tests; Pi scp blocked offline
- **evidence** — partial — status-now 0; one-line CSS present; pytest 4 passed; Pi SSH timeout
- **results** — `attempts/detail-meta-oneline/meta-oneline-2026-12-05-cursor-grok47.md` section Results
- **documents** — `attempts/detail-meta-oneline/meta-oneline-2026-12-05-cursor-grok47.md`

## Stopped

- 2026-12-05 — blocked — Pi Tailscale offline (rule 6: human/network) — Mac metric met; deploy pending
