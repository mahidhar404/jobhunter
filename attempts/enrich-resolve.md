# JD enrich queue and non-LinkedIn apply resolve

- **question** — Why does the limited missing-JD backfill keep spending its batch on closed rows and on fetches that already failed, instead of untried open jobs?
- **success** — limit-1 backfill target on a mixed fixture moves from the deleted id to the untried open id; an already-failed open job stays eligible when it is the only open row; an empty fetch stamps `fetch_failed`
- **guardrails** — never submit, never CAPTCHA, never guess EEO, dummy autofill only, do not delete open jobs, do not lengthen the 300s backfill interval, do not undo newest-first LinkedIn resolve
- **status** — done

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`. Node body: copy `attempts/_NODE_TEMPLATE.md`.

## Claims

Append-only. Do not edit a line. The latest line for a node wins. A node is open when that line is **open**. Create the node file before the `open` line. At close, the owner fills their own node block and appends a matching `closed` line.

- `2026-11-27T06:56-05:00` **open** `cursor:enrich` node `open-jd-miss-rank-2026-11-27-cursor-enrich` parent `none` files: `scripts/backfill_missing_jds.py`, `scripts/test_backfill_missing_jds.py`
- `2026-11-27T06:59-05:00` **closed** `cursor:enrich` node `open-jd-miss-rank-2026-11-27-cursor-enrich` evidence `pass`
- `2026-11-27T07:25-05:00` **open** `cursor:enrich2` node `jd-fill-zero-2026-11-27-cursor-enrich2` parent `open-jd-miss-rank-2026-11-27-cursor-enrich` files: `scripts/block_page.py`, `scripts/test_block_page.py`
- `2026-11-27T07:27-05:00` **closed** `cursor:enrich2` node `jd-fill-zero-2026-11-27-cursor-enrich2` evidence `pass`
- `2026-11-27T07:43-05:00` **open** `cursor:enrich3` node `jd-next-board-2026-11-27-cursor-enrich3` parent `jd-fill-zero-2026-11-27-cursor-enrich2` files: `none`
- `2026-11-27T07:45-05:00` **closed** `cursor:enrich3` node `jd-next-board-2026-11-27-cursor-enrich3` evidence `pass`
- `2026-11-27T07:46-05:00` **open** `cursor:resolve` node `needs-url-backlog-2026-11-27-cursor-resolve` parent `none` files: `jobhunter/apply_resolve_drain.py`, `scripts/test_apply_resolve_drain.py`
- `2026-11-27T07:48-05:00` **closed** `cursor:resolve` node `needs-url-backlog-2026-11-27-cursor-resolve` evidence `pass`

## open-jd-miss-rank-2026-11-27-cursor-enrich

- **status** — closed
- **owner** — cursor:enrich
- **files** — `scripts/backfill_missing_jds.py`, `scripts/test_backfill_missing_jds.py`
- **parent** — none
- **type** — change
- **intent** — Spend the missing-JD batch on untried open jobs, and record an empty fetch so the same miss is not first again.
- **hypothesis** — If selection skips non-open rows and sorts a prior `jd_fetch_status` behind untried rows, and an empty batch fetch is stamped `fetch_failed`, then the fixture limit-1 target moves from the deleted id to the untried open id, the failed open job remains eligible when alone, and the 300s interval is unchanged.
- **metric** — fixture limit-1 target id; baseline deleted id (rank ignores status and `jd_fetch_status`); target untried open id, failed-open still selected when it is the only open row, empty miss stamp `fetch_failed`; guardrail open rows stay eligible and backfill interval stays 300s
- **change** — Skip deleted/merged/applied/blocked_captcha in backfill selection. Rank a prior `jd_fetch_status` after untried rows (older stamps retry first). Stamp empty and non-upgrade batch fetches as `fetch_failed`.
- **evidence** — pass — fixture limit-1 `aaa-deleted` → `zzz-fresh-open`; failed-open still selected when alone; 36 passed. Pi empty-size probe deleted-in-top-5 3 → 0. Health HTTP 200 `integrity_ok` true. `jd_incomplete_open` 934. Interval 300s. No restart.
- **results** — `attempts/enrich-resolve/open-jd-miss-rank-2026-11-27-cursor-enrich.md` section Results
- **documents** — `attempts/enrich-resolve/open-jd-miss-rank-2026-11-27-cursor-enrich.md`

## jd-fill-zero-2026-11-27-cursor-enrich2

- **status** — closed
- **owner** — cursor:enrich2
- **files** — `scripts/block_page.py`, `scripts/test_block_page.py`
- **parent** — open-jd-miss-rank-2026-11-27-cursor-enrich
- **type** — change
- **intent** — Keep a long public job description when the only wall signal is a phrase inside the posting.
- **hypothesis** — If classify_page_content treats text of at least 4000 characters and 400 words as ok when it is not a challenge interstitial, then the empty-disk Greenhouse row (~6907 characters, id prefix figure-s) moves from skip:blocked / 0 characters to a stored description of at least 6000 characters with kind ok, and a limited run of at most 5 jobs fills at least 1.
- **metric** — stored characters for that row, plus limited-run filled count; baseline skip:blocked and 0 characters on disk; target at least 6000 characters kind ok and filled at least 1; guardrail short walls stay blocked and challenge pages stay challenges
- **change** — `classify_page_content` returns ok for 4000+ characters and 400+ words when the text is not a challenge page.
- **evidence** — pass — Pi filled 1; `figure-s` 0 → 6907 characters, kind ok, `jd_incomplete` 0. pytest 18 passed. Rank keys unchanged. No restart.
- **results** — `attempts/enrich-resolve/jd-fill-zero-2026-11-27-cursor-enrich2.md` section Results
- **documents** — `attempts/enrich-resolve/jd-fill-zero-2026-11-27-cursor-enrich2.md`

## jd-next-board-2026-11-27-cursor-enrich3

- **status** — closed
- **owner** — cursor:enrich3
- **files** — none
- **parent** — jd-fill-zero-2026-11-27-cursor-enrich2
- **type** — probe
- **intent** — Store a real description for the largest incomplete board the backfill can still fetch.
- **hypothesis** — If the existing missing-JD backfill runs with `--source linkedin --limit 5` and no rank or classify edit, then at least one empty-disk row in that batch stores a description of at least 5000 characters.
- **metric** — newly stored descriptions in that run; baseline 0 stored this session and disk 0 on the empty rows whose fetch already returns api 6084 and api 5577; target at least 1 stored description of at least 5000 characters; guardrail at most 5 jobs, never submit, never CAPTCHA, no cookie logging, rank and classify fixes unchanged, no service restart
- **change** — none
- **evidence** — pass — LinkedIn limit-5 stored 3: `tubescience-s` 6084 api, `solace-data-sc` 5577 api, `s-p-global` 8370 linkedin_guest. `jd_incomplete_open` 931 → 928. Health HTTP 200 `integrity_ok` true. No restart.
- **results** — `attempts/enrich-resolve/jd-next-board-2026-11-27-cursor-enrich3.md` section Results
- **documents** — `attempts/enrich-resolve/jd-next-board-2026-11-27-cursor-enrich3.md`

## needs-url-backlog-2026-11-27-cursor-resolve

- **status** — closed
- **owner** — cursor:resolve
- **files** — `jobhunter/apply_resolve_drain.py`, `scripts/test_apply_resolve_drain.py`
- **parent** — none
- **type** — change
- **intent** — Select open non-LinkedIn aggregator jobs the store unresolved predicate never returns, so the drip can resolve a real apply URL.
- **hypothesis** — If the drain store selector also loads open jobs whose apply/job host is an aggregator omitted from the jobs.db unresolved predicate, then a newer Himalayas row is chosen before an older Adzuna row, a newer LinkedIn row still wins when the session is ready, and a live run of at most 5 unattempted Himalayas jobs writes at least 1 non-aggregator apply URL.
- **metric** — unattempted open Himalayas rows that gain a non-aggregator apply URL; baseline 115 unattempted and 0 resolved (needs_url_total 1678, almost all recovered-no-url empty stubs); target fixture order plus at least 1 live ATS URL; guardrail no deletes, 90s interval, LinkedIn newest-first when newer
- **change** — Drain store selector also loads open jobs on aggregator hosts the jobs.db unresolved predicate omits, then uses the same newest-first sort.
- **evidence** — pass — live 5 → 2 greenhouse `ok` (`launchdarkly`, `grafana-labs`). Unattempted Himalayas 115 → 110. `needs_url_total` 1678 → 1678. Deleted since run 0. pytest 31 passed. Interval 90s. Health HTTP 200 `integrity_ok` true.
- **results** — `attempts/enrich-resolve/needs-url-backlog-2026-11-27-cursor-resolve.md` section Results
- **documents** — `attempts/enrich-resolve/needs-url-backlog-2026-11-27-cursor-resolve.md`

## Stopped

- 2026-11-27 — done — Stop rule 1 (success metric met and guardrails held) — fixture limit-1 is the untried open id; health HTTP 200 `integrity_ok` true; `jd_incomplete_open` 934
- 2026-11-27 — done — Stop rule 1 (success metric met and guardrails held) — limited run filled 1; `figure-s` 0 → 6907 characters, kind ok
- 2026-11-27 — done — Stop rule 1 (success metric met and guardrails held) — LinkedIn limit-5 stored 3 descriptions (6084, 5577, 8370); `jd_incomplete_open` 931 → 928
- 2026-11-27 — done — Stop rule 1 (success metric met and guardrails held) — Himalayas live 5 wrote 2 greenhouse apply URLs; unattempted 115 → 110; `needs_url_total` stayed 1678; health HTTP 200 `integrity_ok` true
