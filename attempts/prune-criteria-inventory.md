# Prune criteria inventory

- **question** — Which rules today remove a job from discovery, from Open, or from the DB, and which of those are personal to Yogesh rather than shared quality?
- **success** — removal factors documented in `attempts/prune-criteria-inventory/REPORT.md`, from no inventory to a list that states clearance and YOE as present or absent and records the live age cap
- **guardrails** — inventory only. Do not change prune thresholds. Do not edit files claimed by `attempts/job-age-cap-15d.md`. Never submit, never CAPTCHA, never guess EEO, dummy autofill only. No jobs.db writes.
- **status** — done

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`. Node body: copy `attempts/_NODE_TEMPLATE.md`.

## Claims

- `2026-12-03T05:05-05:00` **open** `cursor:grok47/inv` node `inventory-2026-12-03-cursor-grok47-inv` parent `none` files: `attempts/prune-criteria-inventory.md`, `attempts/prune-criteria-inventory/REPORT.md`, `attempts/prune-criteria-inventory/inventory-2026-12-03-cursor-grok47-inv.md`
- `2026-12-03T05:07-05:00` **closed** `cursor:grok47/inv` node `inventory-2026-12-03-cursor-grok47-inv` evidence `partial`

## inventory-2026-12-03-cursor-grok47-inv

- **status** — closed
- **owner** — cursor:grok47/inv
- **files** — `attempts/prune-criteria-inventory.md`, `attempts/prune-criteria-inventory/REPORT.md`, `attempts/prune-criteria-inventory/inventory-2026-12-03-cursor-grok47-inv.md`
- **parent** — none
- **type** — measure
- **intent** — Inventory every current rule that drops a job from discovery, keeps it out of jobs.db, or hides it from Open, without changing those rules.
- **hypothesis** — If this node only reads the prune paths and writes the inventory, then the report names each removal factor with file, mechanism, threshold, and personal vs global, clearance and YOE are each marked present or absent, and `STALE_LISTING_MAX_AGE_DAYS` stays 10.
- **metric** — removal factors in the report, count of rows with file + mechanism + threshold + personal/global; baseline this node; target report exists, clearance and YOE each present or absent, age cap still 10 days; guardrail no prune-code edits
- **change** — none
- **evidence** — partial. 20 factors documented; clearance present; YOE present (≥ 6). Age clause missed: sibling `cap-15d` set the Mac constant to 15 while this node was open. Report records 15 on the working tree and 10 on the Pi SSH read. Guardrail held.
- **results** — `attempts/prune-criteria-inventory/inventory-2026-12-03-cursor-grok47-inv.md` section Results
- **documents** — `attempts/prune-criteria-inventory/inventory-2026-12-03-cursor-grok47-inv.md`, `attempts/prune-criteria-inventory/REPORT.md`

## Stopped

- 2026-12-03 — done — inventory written; no fork. The “cap stays 10” hypothesis clause was overtaken by sibling `cap-15d-2026-12-03-cursor-grok47` (Mac working tree now 15, node still open, Pi still 10 at the SSH read). Report corrected. 20 factors. Clearance present. YOE present at ≥ 6. 
