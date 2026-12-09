# Open poll, dedupe, and prune health

- **question** — Are Open rows true duplicates, is poll coverage current per source, and are personal-fit deletes still hard-pruning the shared catalog?
- **success** — SAP Open cluster classified (same URL / apply_url / company+title vs distinct postings); Open duplicate groups on those keys counted; personal-fit `deleted_reason` rows counted; each active source has last_ok, 24h/7d adds, and a gap flag. Baseline is this measure. Target: those counts recorded, then any true-duplicate or personal-fit hard prune fixed on a child node.
- **guardrails** — never submit, never CAPTCHA, never guess EEO, dummy autofill only. No secrets or applicant PII in the graph. Soft status changes only (no row wipe). No LinkedIn-resolve policy change. No PartyRock or autofill edits. No whole-dashboard rsync. Dry-run before any mass status move.
- **status** — done

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`.

## Claims

- `2026-12-03T09:50-05:00` **open** `cursor:grok47` node `measure-open-poll-dedupe-2026-12-03-cursor-grok47` parent `none` files: `none`
- `2026-12-03T10:05-05:00` **closed** `cursor:grok47` node `measure-open-poll-dedupe-2026-12-03-cursor-grok47` evidence `pass`
- `2026-12-03T10:06-05:00` **open** `cursor:grok47` node `restore-personal-fit-2026-12-03-cursor-grok47` parent `measure-open-poll-dedupe-2026-12-03-cursor-grok47` files: `scripts/discovery_complete.py`, `scripts/write_discovered_jobs.py`, `scripts/test_write_discovered_tombstone.py`, `scripts/restore_personal_fit_open.py`
- `2026-12-03T10:10-05:00` **closed** `cursor:grok47` node `restore-personal-fit-2026-12-03-cursor-grok47` evidence `pass`
- `2026-12-03T10:10-05:00` **open** `cursor:grok47` node `collapse-apply-url-2026-12-03-cursor-grok47` parent `measure-open-poll-dedupe-2026-12-03-cursor-grok47` files: `scripts/dedup_jobs.py`, `scripts/resolve_apply_urls.py`, `scripts/collapse_same_apply_dupes.py`, `scripts/test_apply_url_collapse.py`
- `2026-12-03T10:20-05:00` **closed** `cursor:grok47` node `collapse-apply-url-2026-12-03-cursor-grok47` evidence `pass`

## measure-open-poll-dedupe-2026-12-03-cursor-grok47

- **status** — closed
- **owner** — `cursor:grok47`
- **files** — none
- **parent** — none
- **type** — measure
- **intent** — Record Open duplicate keys, deleted-reason mix, per-source poll recency, and Open age/URL/JD health on Pi prod.
- **hypothesis** — If the read-only Pi queries group Open rows by normalized company+title, exact URL, and apply_url, and count `deleted_reason`, then the SAP cluster and any personal-fit hard prunes are classifiable without writing `jobs.db`.
- **metric** — Open duplicate group counts (company+title, URL, apply_url) and personal-fit deleted row count; baseline this node; target counts recorded; guardrail no status writes, never-submit
- **change** — none
- **evidence** — pass. Open extras company+title 858, URL 237, apply_url 228; same company+title+apply_url extras 147; personal-fit deleted 666
- **results** — `attempts/open-poll-dedupe-health/measure-open-poll-dedupe-2026-12-03-cursor-grok47.md` section Results
- **documents** — `attempts/open-poll-dedupe-health/measure-open-poll-dedupe-2026-12-03-cursor-grok47.md`

## restore-personal-fit-2026-12-03-cursor-grok47

- **status** — closed
- **owner** — `cursor:grok47`
- **files** — `scripts/discovery_complete.py`, `scripts/write_discovered_jobs.py`, `scripts/test_write_discovered_tombstone.py`, `scripts/restore_personal_fit_open.py`
- **parent** — `measure-open-poll-dedupe-2026-12-03-cursor-grok47`
- **type** — change
- **intent** — Stop personal-fit tombstones from swallowing a new listing, and restore safe personal-fit deletes to discovered.
- **hypothesis** — If org+title tombstones keep only stale_listing, and personal-fit deleted rows that are not otherwise a hard prune return to discovered, then a new company+title is not kept deleted for YOE, clearance, or citizenship, and the safe tombstones are Open again.
- **metric** — personal-fit rows restored, count; baseline 666 deleted and 2 tombstone tests swallow a new URL; target tests show a new discovered row and Pi restore equals the safe dry-run; guardrail age, missing URL, missing JD, not_relevant, easy_apply, closed still delete
- **change** — org+title tombstone is stale_listing only; restore script returned 617 safe rows to discovered
- **evidence** — pass. restored 617; personal-fit still deleted 49 (36 stale, 10 missing JD, 3 not_relevant); tombstone tests 14 passed
- **results** — `attempts/open-poll-dedupe-health/restore-personal-fit-2026-12-03-cursor-grok47.md` section Results
- **documents** — `attempts/open-poll-dedupe-health/restore-personal-fit-2026-12-03-cursor-grok47.md`

## collapse-apply-url-2026-12-03-cursor-grok47

- **status** — closed
- **owner** — `cursor:grok47`
- **files** — `scripts/dedup_jobs.py`, `scripts/resolve_apply_urls.py`, `scripts/collapse_same_apply_dupes.py`, `scripts/test_apply_url_collapse.py`
- **parent** — `measure-open-poll-dedupe-2026-12-03-cursor-grok47`
- **type** — change
- **intent** — Collapse Open rows that share one specific apply URL and the same company and title.
- **hypothesis** — If those groups keep one winner and the rest are soft-deleted as duplicates, and resolve persistence runs the same collapse, then the extra rows move from 147 to 0 without merging SAP postings that have different apply URLs.
- **metric** — extra Open rows with the same normalized company, title, and specific apply URL; baseline 147; target 0; guardrail applied stays 57 and SAP distinct URLs stay
- **change** — soft-deleted 186 apply-URL twins; resolve persistence collapses the same key
- **evidence** — pass. extras 186 → 0; applied 57; SAP discovered 152
- **results** — `attempts/open-poll-dedupe-health/collapse-apply-url-2026-12-03-cursor-grok47.md` section Results
- **documents** — `attempts/open-poll-dedupe-health/collapse-apply-url-2026-12-03-cursor-grok47.md`

## Stopped

- 2026-12-03 — done — success metric met and guardrails held — apply-URL extras 0, personal-fit safe restores 617, poll sources all last_ok under 1.2h
