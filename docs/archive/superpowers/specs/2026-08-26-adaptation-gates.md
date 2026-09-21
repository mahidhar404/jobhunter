# Adaptation gates checklist (2026-08-26)

Human-readable pass/fail gates for community discovery adaptations. Run the
automated harness before merging each phase:

```bash
./scripts/validate_adaptations.sh --phase all --compare-baseline
```

Capture or refresh baseline after a known-good Discover run:

```bash
./scripts/validate_adaptations.sh --capture-baseline
```

---

## Global baseline gates (all phases)

These metrics are captured from the jobs store (`jobs_lock.locked_jobs_for_read`).

| Metric | Gate |
|--------|------|
| `open_non_staffing` | Must not drop **>5%** vs baseline |
| `staffing_pct` | Must not increase **>3pp** vs baseline |
| `salary_stamped_pct` | Track only (open jobs with `jd_full` + `salary_min`) |
| `region_stamped_pct` | Track only (open jobs with stamped `region`) |
| `hot_allowlist_count` | Track only (`logs/ats_hot_allowlist.json`) |
| `registry_slug_count` | Track only (`ats_companies.json` minus `tried_and_failed`) |
| `tier1_count` | Track only (`logs/ats_cold_tier1.json`) |
| `tier1_hot_overlap` | Track only (slugs in both tier1 and HOT) |

`--compare-baseline` exits **1** when `open_non_staffing` or `staffing_pct` gates fail.

---

## Phase A — Parser / filter hygiene

**Goal:** Salary, region, YOE, and prune/tag behavior stay correct; no recall
regressions on golden fixtures.

**Automated checks:**

- [ ] `scripts/fixtures/parser_golden.jsonl` — salary + region extraction (~15 rows)
- [ ] `scripts/test_discovery_filters.py` — full filter suite
- [ ] `scripts/test_prune_tag_goldens.py` — prune/tag goldens

**Manual spot-check (optional):**

- [ ] Dashboard Open queue: no India ISO-2 tails admitted under US-only gate
- [ ] Staffing agencies tagged, not auto-deleted

```bash
./scripts/validate_adaptations.sh --phase A
```

---

## Phase B — ATS registry / HOT / COLD

**Goal:** Registry imports, HOT append-only promotion, and COLD tier1 sharding
behave correctly without rewriting baselines.

**Automated checks:**

- [ ] `scripts/test_ats_hot_allowlist_promote.py` — append-only HOT promotion
- [ ] `scripts/test_ats_cold_shard.py` — shard + tier1-only filtering
- [ ] `scripts/test_scrape_ats_platforms.py` — platform adapters (offline)

**Operational checks:**

- [ ] `import_public_ats_slugs.py --snapshot-only` run once before expand
- [ ] HOT Discover uses `JOBHUNTER_ATS_FETCH_MODE=hot` + `--no-guess`
- [ ] Tier1 promotion (optional): `scripts/promote_tier1_to_hot.py --dry-run`

```bash
./scripts/validate_adaptations.sh --phase B
```

---

## Phase C — Ingest / merge / liveness

**Goal:** Write path, tombstones, URL resolution, and link-liveness rules stay
safe under load.

**Automated checks:**

- [ ] `scripts/test_write_discovered_tombstone.py` — ingest + tombstone rules
- [ ] `scripts/test_resolve_apply_urls.py` — apply URL resolution
- [ ] `scripts/test_link_liveness.py` — dead-link classification (soak; skippable)

**Soak:**

Phase C includes heavier tests. Skip for quick CI:

```bash
./scripts/validate_adaptations.sh --phase C --skip-soak
```

---

## Report output

Write JSON for CI artifacts:

```bash
./scripts/validate_adaptations.sh --phase all --compare-baseline \
  --json-out logs/adaptation_validation_report.json
```

Report shape: `{ pass, metrics, baseline_compare, phase_results: { A, B, C } }`.
