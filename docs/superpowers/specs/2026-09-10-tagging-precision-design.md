# Tagging precision + vocabulary — 2026-09-10

## Goal

Hyper-accurate, precision-first tagging for prune gates **and** training/filter
chips. When ambiguous → leave untagged. Do not broaden prune thresholds.

## Tag vocabulary

### A. Hard prune reasons (`auto_delete_reason`)

| Tag / reason | Meaning | Threshold / rule |
|--------------|---------|------------------|
| `management_track` | People-mgr / exec / above-Senior IC | Staff/Principal/Lead/Architect/MTS/Fellow/Distinguished; Senior kept |
| `non_us_location` | Outside enabled regions | US default; ISO-2 tail; CA provinces; cities |
| `stale_listing` | Exact `date_posted` age | ≥ 10 calendar days |
| `excessive_yoe` | Min YOE floor | ≥ 6 (months ≠ years) |
| `clearance_or_intel` | Clearance / IC agency | Requirement language; preferred-only stripped |
| `citizenship_or_greencard` | USC/GC/US Person hard gate | No-sponsor alone does **not** prune |
| `contract` | Non-FT job_type (not C2C) | Intern/part-time/temp/…; C2C is tag-only |
| `not_relevant` | Outside AI/ML/DS circle | Separate toggle |

### B. Existing stamp chips (Open + deleted payloads)

| Field | Values | Prune? |
|-------|--------|--------|
| `clearance` | bool | Via reason when true at discovery |
| `us_person` | bool | Via citizenship reason |
| `staffing_agency` | bool | Tag only |
| `c2c` | bool | Tag only |
| `visa_sponsorship` | `no` / `yes` / null | Tag only |
| `work_mode` / `work_mode_fallback` | remote/hybrid/onsite/unknown | Tag only |
| `region` | us/india/unknown | Discovery gate |
| `min_yoe` / `min_yoe_fallback` | int / ~int | Prune when ≥6 |
| `skill_tags` | list | Training |
| `multi_opening` | bool | Filter |
| `jd_incomplete` | bool | Filter |
| salary / INR fields | display | Never prune |

### C. New precision chips (shipped for **new ingest only**)

| Field | Precision notes | Prune? |
|-------|-----------------|--------|
| `phd_required` | Explicit required; preferred → `phd_preferred` | No |
| `phd_preferred` | Preferred-only PhD | No |
| `relocation_required` | Negations stripped (`does not require relocation`) | No |
| `travel_required` | Negations stripped (`No Travel Required`) | No |
| `internship_title` | Title `intern` / co-op (not international) | No |
| `new_grad_or_entry` | new grad / entry-level / junior / associate DS/DE/ML | No |
| `senior_ic_title` | Senior/Sr/II/III and **not** management_track | No |
| `management_track_title` | Mirror of title exclude (training label) | No (reason already prunes) |

### D. Proposed — held back (need more validation / UI)

| Candidate | Why held |
|-----------|----------|
| `tag_confidence` soft/hard map | Schema + UI work |
| `equity_mentioned` | High FP in benefits fluff |
| `degree_required` (BS/MS) | Very noisy |
| `repost` as live chip | Exists as delete_reason; identity system owns it |
| Bulk Open restamp of visa/staffing/c2c | Truncated `job_description` in payload → false disagreements |
| OmniDex filter chips for new fields | Wait until Open backfill approved |

## Precision fixes shipped (existing detectors)

1. Canadian province abbrevs `ON|BC|AB|QC|…` after US state check
2. Canadian metros: Markham, Burnaby, Brampton, Vaughan, …
3. `lead` ≠ lead gen(eration); `principal` ≠ principal component
4. Staffing: bare `recruiter(s)` removed; agency-shaped only; +Experis
5. C2C: bare `c2c` ignored with marketplace/messaging noise
6. Relocation/travel negation stripping on new tags

## Validation (`scripts/validate_tagging_precision.py`)

Read-only against `data/jobs.db`. Full scan: open=3468, deleted=15820.

| Finding | N | Action |
|---------|---|--------|
| Visa stamp≠recompute (mostly truncated JD) | hundreds | **Hold** bulk restamp |
| Staffing stamp+ recompute− (BMO/Samsung/…) | ~60 | Likely stale FPs; **hold** bulk clear until full-JD confirm |
| Experis stamp− recompute+ | 1 | Fix shipped (add Experis) |
| C2C stamp+ recompute− | ~23 | Mixed truncated JD vs noise; **hold** bulk |
| CA province / Markham ON non-US | dozens TP | Shipped |
| Lead-gen keep | 1 TP in deleted | Shipped |
| `phd_required` open | 4 / 4 look TP | Shipped new-ingest |
| `relocation_required` open after negation fix | 0 | Shipped |
| `internship_title` / `new_grad` | look TP on titles | Shipped new-ingest |

**No bulk Open rewrite performed.**

## Restart

- **Poll code reload** needed for new ingest to stamp extra chips + detector fixes (subprocess usually picks up on next unit; long-lived same interpreter may need recycle — ask before recycling).
- **Web recycle** needed for OmniDex JS mirror (location/title hide heuristics). Not done (poll ON constraint).
- Existing Open rows keep old stamps until explicit backfill.
