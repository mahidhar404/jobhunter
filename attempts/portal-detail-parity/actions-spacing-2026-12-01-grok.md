# actions-spacing-2026-12-01-grok

- **owner** — cursor:portal-detail-ui
- **status** — closed
- **parent** — tags-highlight-copy-2026-12-01-grok
- **type** — change
- **files** — dashboard/static/portal.js, dashboard/static/portal.css, dashboard/static/portal.html, dashboard/test_portal_detail_parity.py
- **since** — 2026-12-01T17:00-05:00

## Intent

Portal job detail drops the redundant Open badge and the Copy link / Copy JD / Open action buttons, and separates tags from the Sources row.

## Hypothesis

If the detail header omits the open status pill, the action row keeps Apply directly plus a 3-segment status control, and portal.css increases list and detail tag gaps plus the space before Sources, then those markers are present and Copy link / Copy JD / status-pill are absent, without changing OmniDex shell tag gap.

Belief this fork changes (forks only): copy buttons and a separate Open action are not required on the portal detail action row.

## Metric

- **name** — portal detail action and spacing markers
- **baseline** — action row includes Copy link, Copy JD, and Open; header renders status-pill; detail tags have no portal gap; source-chips have no portal margin-top; list `.job-row .meta-line` gap is 4px in the shell
- **target** — `status-seg` and `portal-open-apply` present; `Copy link`, `Copy JD`, and `status-pill` absent from portal.js; portal.css sets list and detail tag `gap: 6px 10px` and source-chips `margin-top: 16px`; shell list gap stays `gap: 4px`; detail-parity pytest passes
- **guardrail** — `omnidex-shell.css` `.job-row .meta-line` gap stays 4px; never submit; no jobs.db writes
- **repeat** — `.venv/bin/python3 -m pytest dashboard/test_portal_detail_parity.py -q --tb=line`

Declare this block before the change. A target written after you see the result cannot support `pass`.

## Change

Portal detail header no longer renders a status pill. The action row keeps Apply directly and a 3-segment status control (current segment disabled). Copy link and Copy JD are gone from that row. Source names are deduped and omitted from the detail tag row. Portal CSS sets list and detail tag gap to 6px 10px and 16px before Sources. Cache query `portal-actions-1`.

## Evidence

pass. Markers present (`status-seg`, `portal-open-apply`); `Copy link`, `Copy JD`, and `status-pill` absent. Portal tag gap `6px 10px` (2 rules) and source-chips `margin-top: 16px`. Shell `.job-row .meta-line` gap stays `4px`. Guardrail held.

## Results (immutable)

`.venv/bin/python3 -m pytest dashboard/test_portal_detail_parity.py dashboard/test_portal_unified.py dashboard/test_portal_b.py dashboard/test_portal_account_settings.py -q --tb=line` → 24 passed.

Pi backup `/home/yoges/backup-portal-actions-20261201T220133Z`. Rsynced `portal.js`, `portal.css`, `portal.html`. One `systemctl --user restart jobhunter-prod.service` → `active`. Loopback `GET /portal` 200 with `portal-actions-1` and `profile-popover`. `GET /portal.js?v=portal-actions-1` 200 contains `status-seg`, `portal-open-apply`, `jd-copy-btn`, `highlightJdPlain`, `source-chips`; absent `Copy link`, `Copy JD`, `status-pill`, `portal-copy-link`, `portal-copy-jd`. `GET /portal.css?v=portal-actions-1` 200 has two `gap: 6px 10px`, `#dossier .id-band .detail-tags`, `#portal-app .job-row .meta-line`, and `margin-top: 16px`. `GET /` 200 title OmniDex and does not contain `portal-actions-1`.

## Addendum
