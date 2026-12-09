# thorough-100plus-2026-12-02-grok

- **owner** — cursor:jd-champion
- **status** — closed
- **parent** — none
- **type** — measure
- **files** — attempts/jd-champion-pipeline/
- **since** — 2026-12-02T18:06-05:00

## Intent

Score deterministic, hybrid, and fine-tuned JD cleanup pipelines on at least 100 tagged descriptions.

## Hypothesis

If P0–P3 and P5 (and P4 when training fits in 8 GB) are scored with the pre-declared structure, fidelity, messy-rate, and latency metrics on a stratified anonymized corpus, then the corpus has ≥100 samples across ≥8 source families and ≥6 issue tags, and each required pipeline has a mean structure, a mean fidelity, a messy rate, and a median latency, without a Pi deploy or real autofill PII.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — corpus size; count of source families; count of issue tags; pipelines with mean structure, mean fidelity, messy rate, and median latency
- **baseline** — this node is the baseline
- **target** — n≥100, source families ≥8, issue tags ≥6, full scores for P0, P1, P2, P3, and P5
- **guardrail** — Pi production unwired; corpus and reports contain no emails, phones, recruiter names, credentials, profile fields, or resume text
- **repeat** — `python3 attempts/jd-champion-pipeline/score_summary.py` after `results/scores.jsonl` exists

Structure (0–5), declared before the run: +1 no leftover HTML tags; +1 at least one markdown heading; +1 at least two bullets; +1 longest non-heading non-bullet line ≤ 480 characters; +1 at least two headings with that length cap, or at least four bullets and longest line ≤ 360.

Messy: longest non-heading non-bullet line > 500, or text longer than 700 characters with no heading and fewer than two bullets.

Fidelity (0–5): start at 5; content-word recall (tokens length ≥ 4) under 0.88 −1, under 0.75 −2, under 0.55 −3; novel word-4-gram rate over 0.12 −1, over 0.25 −2; any banned invention −2. Floor 0. Banned phrases, counted only when absent from the source: equal opportunity, without regard to, competitive salary, competitive compensation, comprehensive benefits, visa sponsorship, ph.d, phd required, 401(k), health, dental.

Champion rule and P5 gate are on `attempts/jd-champion-pipeline.md` and were written before scores.

## Change

none on product code or the Pi. Experiment artifacts only: corpus, metrics, Windows LoRA train, and scores.

## Evidence

Verdict: partial. Corpus 0 → 163 (target ≥ 100). Source families 7 of the 7-bucket enum, raw sources 25 (written target said ≥ 8 families). Issue tags 11 (target ≥ 6). P0, P1, P2, P3, and P5 scored on all 163. Guardrail: held (no submit, no Pi wiring, anonymized text).

passed: 163 scored rows; P0 fidelity 5.0 and messy rate 0.123; LoRA trained (loss 0.147) and scored on the 43-row holdout. failed: family buckets are 7, not 8; full-corpus P4 was not scored. next: stop. Holdout P4 messy rate 0.209 is already above P0’s 0.093 on the same rows, so P4 cannot win the pre-declared rule.

## Results (immutable)

Corpus: 163 files. 147 from Pi `jd_full.txt`, 4 payload previews, 12 synthetic. HTML structural: 28. Sources: 25. Families: greenhouse 18, linkedin 17, indeed 15, adzuna 14, lever 13, ashby 13, other 73. Gold: html_sanitize_md 28, formatJdHtml_md 135. Holdout 43. Emails left in the raw extract: 0. Phones left: 0.

Full set, `assemble_scores.py` on `results/scores.jsonl` (163 each):

- P0 structure 3.699, fidelity 5.0, messy 0.1227, median latency 0.001 s
- P1 structure 3.589, fidelity 4.613, messy 0.2086, median 0.001 s
- P2 phi4-mini structure 4.288, fidelity 3.577, messy 0.2883, median 5.844 s
- P3 qwen2.5:1.5b structure 3.699, fidelity 4.061, messy 0.2393, median 3.124 s
- P5 structure 3.748, fidelity 4.804, messy 0.3374, median 5.845 s, fallback rate 0.4724

LoRA: Qwen2.5-1.5B-Instruct, fp16, r=16, 118 rows, 1 epoch, train loss 0.1466, about 241 s. Holdout n=43 (covers the frozen holdout): P4 structure 3.326, fidelity 4.837, messy 0.209, median 25.04 s, recall 0.983, novel4 0.03, banned 0. P0 on those same 43: structure 3.651, fidelity 5.0, messy 0.093.

Champion under the pre-declared rule: P0. P4’s holdout messy rate is higher than P0, so P4 is not eligible. Report: `attempts/jd-champion-pipeline/REPORT.md`.

## Addendum
