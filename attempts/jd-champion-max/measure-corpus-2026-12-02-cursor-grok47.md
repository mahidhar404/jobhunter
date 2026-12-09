# measure-corpus-2026-12-02-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — none
- **type** — measure
- **files** — attempts/jd-champion-max/corpus/, attempts/jd-champion-max/measure_lengths.py
- **since** — 2026-12-02T18:06-05:00

## Intent

Measure real stored JD length from `jd_full.txt` (not payload `job_description`) and freeze a stratified corpus of at least 100 jobs before any formatter fitting.

## Hypothesis

If length is taken from `resumes/<id>/jd_full.txt` when that sidecar exists, else from payload `job_description` with the preview suffix stripped, then the share of descriptions longer than 1500 characters is above 10% among rows that have `jd_full.txt`, unlike the prior payload-only bucket that put ~0 rows above 1500, and a stratified draw can reach at least 100 distinct jobs.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — `jd_full_gt_1500_share` among jobs with a `jd_full.txt` sidecar; `corpus_n`; `source_count` in the frozen corpus
- **baseline** — prior payload `json_extract(job_description)` bucket: ~0 rows above 1500 characters (this node remeasures; payload histogram is recorded, not trusted)
- **target** — `jd_full_gt_1500_share` > 0.10; `corpus_n` ≥ 100; `source_count` ≥ 15
- **guardrail** — no applicant PII, no jobs.json edit, no Pi write, no submit; public posting text only (`jd_full.txt`, `jd_html.txt`, title, company, source, url)
- **repeat** — `ssh -i ~/.ssh/jobhunter_pi -o ConnectTimeout=20 yoges@100.126.51.72 python3 - < attempts/jd-champion-max/measure_lengths.py`

Declare this block before the change. A target written after you see the result cannot support `pass`.

## Change

none (measurement only; corpus JSONL is the measurement artifact)

## Evidence

Verdict: pass. `jd_full_gt_1500_share` 0 → 0.9394 (target > 0.10). `corpus_n` 418 (target ≥ 100). `source_count` 25 (target ≥ 15). Guardrail: held.

## Results (immutable)

Read-only Pi probe `measure_lengths.py` on `jobs.db` (43748 rows) and `resumes/*/jd_full.txt`.

Payload `json_extract(job_description)` buckets: 0 above 1500 characters (`payload_gt_1500` = 0). 42173 rows contain the `jd_full.txt` truncation marker. The 400–1500 bucket (42900 rows) is the preview cap, not the posting.

`jd_full.txt` matched to a job id: 43305. Byte-length buckets: 1–199 = 61, 200–399 = 172, 400–1500 = 2392, 1501–4000 = 11432, 4001–8000 = 23006, 8001+ = 6242. `full_gt_1500_bytes` = 40680. `full_gt_1500_share` = 0.9394. `jd_html.txt` matched = 1165, and all 1165 also have `jd_full.txt`.

Frozen corpus after the non-English supplement (still before any pipeline output): 418 jobs, 25 sources, html sidecar on 72. Split seed 20261202. Counts: train 252, dev 83, test 83. `split_stats.json` gaps = []. `non_english_mix` = 26 (test 4). `tables` = 1 (below the ≥5 test-coverage rule). `remotive` has 1 job and sits in train.

## Addendum
