# full-audit-2026-11-25-cursor

- **owner** — cursor:poll-sub
- **status** — open
- **parent** — poll-freshness-quiet-2026-11-24-worker
- **type** — measure
- **files** — none
- **since** — 2026-11-25T03:36-05:00

## Intent

Thorough Nov-25 Pi prod poll + discovery→open pipeline audit with post-fix re-verify if any change ships.

## Hypothesis

If every enabled source is within 2.5× interval (or explained COLD/circuit) and merge/relevant_new + jobs.db inserts are live, no product fix is needed; otherwise one targeted poll/merge fix + deploy + soak.

## Metric

- **name** — stale_enabled_no_circuit count; pipeline relevant_new + recent job rows
- **baseline** — prior quiet pass: stale **0**, health ok @ 19:31Z
- **target** — stale **0**; health ok degraded []; post-audit soak shows board ticks
- **guardrail** — never-submit; no autofill; no list-without-full-hydrate edits
- **repeat** — SSH Pi venv inspection + curl health + poll_metrics tail

## Change

none (until measure fails)

## Evidence

Verdict: **pass**. stale_enabled_no_circuit **0**; open_circuits **[]**; builtin circuit null; pipeline live (236 discovered/1h, linkedin merge relevant_new=6 @ 08:29Z). No product edit or deploy.

Guardrail: held.

## Results (immutable)

**When:** 2026-11-25T08:34–08:38Z UTC SSH `yoges@100.126.51.72`, `/home/yoges/job-hunter-staging`.

**Service:** `systemctl --user jobhunter-prod` **active** (13h uptime). `GET /api/health` → `ok=true`, `degraded_reasons=[]`, poll pid **404215**, worker **404216**, web **404213**. No stuck poll children; no active scrape_ats child during idle window.

**Sources:** 23 enabled (`adzuna`, `internshala` OFF by map). `STALE_NO_CIRCUIT []`, `OPEN_CIRCUITS []`. Built In: `last_checked_at` 07:49Z, age ~46m, `int=3600s`, ratio 0.77, `circuit_open_until=null`, `consecutive_failed=0`, `outcome=changed`. Workable: age 168.5m, `int=7200s`, ratio 1.4, **`due=True`** (COLD board on schedule, not stale).

**Pipeline:** `data/jobs.db` — discovered **12935**, **+236** created in 1h, **+937** in 24h. Recent rows: LinkedIn batch 08:29Z, Adzuna 08:26Z. `poll_metrics` today: **5656** board checks, **relevant_new sum 51** (builtin 18, indeed 9, linkedin 6, adzuna_us 7+2, rippling 2). Poll log: `merge writer linkedin ok … relevant_new=6` @ 08:29:44. `GET /api/jobs` **200** in **1.6s**, **~95KB** stamp payload.

**Built In false-circuit fix:** `scripts/poll_units.py` md5 **99371e67790a** Mac=Pi; `builtin_error_is_blocker` ignores ATS JSON 429 pattern.

**Soak (90s @ 08:36Z):** poll log ats_batch lines advancing; post-soak `stale_enabled_no_circuit=0`, builtin circuit still null.

**Fixes deployed this session:** none (read-only).

**Residual risk:** root `jobs.db` is 0-byte stub; live store is `data/jobs.db` (294MB) — harmless but confusing for manual inspection.