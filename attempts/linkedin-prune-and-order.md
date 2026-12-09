# LinkedIn closed-job pruning, newest-first ordering, and pruning health

- **question** — How do we prune LinkedIn "No longer accepting applications" jobs in both HTTP and CDP paths, enforce newest-to-oldest LinkedIn resolve ordering everywhere, and ensure overall pruning works cleanly on the Pi?
- **success** — LinkedIn closed-job detection/pruning + newest-first ordering across all resolve queues + Pi pruning health verified with unit tests passing and `/api/system-health?fresh=1` HTTP 200 `integrity_ok: true`
- **guardrails** — never submit applications, never automate login/2FA, never solve CAPTCHAs, never guess EEO, dummy autofill only, never read/print secrets or PII, do not touch autofill/fastfill/PartyRock, no git commit/push, back up Pi files before overwrite.
- **status** — done

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`. Node body: copy `attempts/_NODE_TEMPLATE.md`.

## Claims

Append-only. Do not edit a line. The latest line for a node wins. A node is open when that line is **open**. Create the node file before the `open` line. At close, the owner fills their own node block and appends a matching `closed` line.

- `2026-11-27T06:25-05:00` **open** `cursor:sub` node `baseline-audit-2026-11-27-sub` parent `none` files: `none`
- `2026-11-27T06:30-05:00` **closed** `cursor:sub` node `baseline-audit-2026-11-27-sub` evidence `pass`
- `2026-11-27T06:35-05:00` **open** `cursor:sub` node `closed-prune-newest-order-2026-11-27-sub` parent `baseline-audit-2026-11-27-sub` files: `scripts/linkedin_resolve_apply.py`, `jobhunter/tasks.py`, `jobhunter/apply_resolve_drain.py`, `jobhunter/linkedin_resolve_drain.py`, `scripts/resolve_apply_urls.py`, `scripts/linkedin_auto_enrich.py`, `scripts/jobs_db.py`, `scripts/test_linkedin_resolve_apply.py`, `scripts/test_apply_resolve_drain.py`, `scripts/test_linkedin_resolve_drain.py`, `scripts/test_resolve_apply_urls.py`, `scripts/test_linkedin_auto_enrich.py`
- `2026-11-27T06:37-05:00` **closed** `cursor:sub` node `closed-prune-newest-order-2026-11-27-sub` evidence `pass`

## baseline-audit-2026-11-27-sub

- **status** — closed
- **owner** — cursor:sub
- **files** — none
- **parent** — none
- **type** — measure
- **intent** — Measure baseline behavior of LinkedIn closed-job pruning, newest-to-oldest resolve ordering, and Pi pruning health before editing code.
- **hypothesis** — If we audit resolver/drain/prune modules and live Pi DB/logs read-only, we will isolate the exact gaps preventing closed LinkedIn pruning and newest-first ordering without breaking guardrails.
- **metric** — baseline defect count + live Pi DB/health snapshot; baseline this node is the baseline; target all three subsystems audited; guardrail read-only + PLAYBOOK
- **change** — none
- **evidence** — pass — 3 concrete code gaps identified (missing LinkedIn closed-job detection/pruning, oldest-first/unsorted LinkedIn queues in 4 places, `closed_posting=0` in Pi DB)
- **results** — `attempts/linkedin-prune-and-order/baseline-audit-2026-11-27-sub.md` section Results
- **documents** — `attempts/linkedin-prune-and-order/baseline-audit-2026-11-27-sub.md`

## closed-prune-newest-order-2026-11-27-sub

- **status** — closed
- **owner** — cursor:sub
- **files** — `scripts/linkedin_resolve_apply.py`, `jobhunter/tasks.py`, `jobhunter/apply_resolve_drain.py`, `jobhunter/linkedin_resolve_drain.py`, `scripts/resolve_apply_urls.py`, `scripts/linkedin_auto_enrich.py`, `scripts/jobs_db.py`, `scripts/test_linkedin_resolve_apply.py`, `scripts/test_apply_resolve_drain.py`, `scripts/test_linkedin_resolve_drain.py`, `scripts/test_resolve_apply_urls.py`, `scripts/test_linkedin_auto_enrich.py`
- **parent** — baseline-audit-2026-11-27-sub
- **type** — change
- **intent** — Detect and prune LinkedIn "No longer accepting applications" jobs in both HTTP and CDP paths, and enforce strict newest-to-oldest ordering across all LinkedIn resolve/drain queues.
- **hypothesis** — If we detect LinkedIn closed-posting markers in HTTP+CDP and prune them cleanly, and sort all LinkedIn resolve queues newest-to-oldest, then all new and existing unit tests pass and live Pi health remains HTTP 200 `integrity_ok: true`.
- **metric** — pytest pass rate + live Pi `/api/system-health?fresh=1`; baseline 0 closed-job detection + 4 oldest/unsorted queues; target all tests pass + Pi healthy; guardrail PLAYBOOK + no false positives
- **change** — Added HTTP+CDP LinkedIn closed-posting detection/pruning (`closed_posting` / `closed/linkedin` + tombstone) and newest-to-oldest sorting across all LinkedIn resolve/drain queues.
- **evidence** — pass — 316 passed (0 failed, 1 Windows-only deselected); Pi `/api/system-health?fresh=1` HTTP 200 `integrity_ok: true`, `score: 100`
- **results** — `attempts/linkedin-prune-and-order/closed-prune-newest-order-2026-11-27-sub.md` section Results
- **documents** — `attempts/linkedin-prune-and-order/closed-prune-newest-order-2026-11-27-sub.md`

## Stopped

- 2026-11-27 — done — Stop rule 1 (success metric met and every guardrail held) — 316/316 affected tests passing; Pi `/api/system-health?fresh=1` HTTP 200 `integrity_ok: true`, `score: 100`
