# collapse-apply-url-2026-12-03-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — measure-open-poll-dedupe-2026-12-03-cursor-grok47
- **type** — change
- **files** — scripts/dedup_jobs.py, scripts/resolve_apply_urls.py, scripts/collapse_same_apply_dupes.py, scripts/test_apply_url_collapse.py
- **since** — 2026-12-03T10:10-05:00

## Intent

Collapse Open rows that share one specific apply URL and the same company and title, and do that again when a resolve writes that URL.

## Hypothesis

If Open rows with the same normalized company, title, and specific apply URL keep one winner and soft-delete the rest as duplicates, and resolve persistence runs that collapse, then those extra Open rows go from 147 to 0 without merging SAP country variants that have different SmartRecruiters URLs.

Belief this fork changes (forks only): n/a — sibling of the personal-fit restore, parented to the measure.

## Metric

- **name** — extra Open rows sharing normalized company + title + specific apply URL
- **baseline** — 147 extra rows in 104 groups
- **target** — 0
- **guardrail** — applied count stays 57; SAP IT Business Systeme titles with different apply URLs stay Open; no URL block on the shared apply link; never submit
- **repeat** — `.venv/bin/python -m pytest scripts/test_apply_url_collapse.py -q` and `scripts/collapse_same_apply_dupes.py` on the Pi

## Change

`collapse_same_apply_dupes.py` soft-deletes discovered peers that share a normalized company, title, and specific apply URL. `persist_job_resolution` calls `collapse_apply_url_peers` after it saves an Open row. Generic form, Recruitics, and Jobgether explainer URLs are not an identity. URL folding does not re-parse the JD.

## Evidence

pass. Extras 186 → 0 (`scripts/collapse_same_apply_dupes.py` dry-run after `--apply`, merged=186 upserted=298). applied stayed 57. SAP discovered stayed 152, including Solution Advisor 3 and Solution Sales 4 with different URLs. `pytest scripts/test_apply_url_collapse.py` 6 passed. Guardrail held.

## Results (immutable)

2026-12-03T15:13Z dry-run after the personal-fit restore: open_rows=7381, apply_dup_groups=113, extras=186, protected_only_groups=0. Largest groups: Deloitte AI Developer 35, Deloitte Customer Agentic AI Engineer 20, Ramboll Lead Consultant 6.

SAP same-city different-URL pairs: Data Engineering- Intelligent Operations jd_hashes=2 identical=False; Industry AI Strategic Execution & Product Expert jd_hashes=2 identical=False. Not collapsed.

`--apply` merged=186 upserted=298. Recount: apply_dup_groups=0 extras=0, sap_discovered=152, discovered=7138, applied=57, active=1, rows with duplicate/apply_url detail=186.

Service restarted 15:16:52Z and was active, so resolve persistence loads the collapse hook.

## Addendum
