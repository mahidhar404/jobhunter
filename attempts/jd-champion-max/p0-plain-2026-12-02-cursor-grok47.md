# p0-plain-2026-12-02-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — measure-corpus-2026-12-02-cursor-grok47
- **type** — measure
- **files** — attempts/jd-champion-max/run_det.js, attempts/jd-champion-max/eval_pipeline.py, attempts/jd-champion-max/score_jd.py, attempts/jd-champion-max/results/
- **since** — 2026-12-02T18:25-05:00

## Intent

Record the held-out fidelity of deterministic `formatJdHtml` on plain `jd_full` text.

## Hypothesis

If P0 is `jd_format.js` `formatJdHtml` on the plain JD and nothing else, then test `gate_pass_rate` is at least 0.90 and mean invented span is at most 5 characters, because the formatter reflows source text and does not add requirements.

Belief this fork changes (forks only): n/a — root measure of the plain-text formatter.

## Metric

- **name** — test `gate_pass_rate`; also report test `mean_fidelity`, `structure_rate`, `mean_invented`
- **baseline** — this node is the baseline
- **target** — test `gate_pass_rate` ≥ 0.90 and test `mean_invented` ≤ 5
- **guardrail** — no submit, no Pi write, no PII, test scored once, thresholds in `score_jd.py` unchanged during the run
- **repeat** — `.venv/bin/python3 attempts/jd-champion-max/eval_pipeline.py p0 test`

## Change

none (call the existing formatter)

## Evidence

Verdict: pass. test `gate_pass_rate` 0.9759 (81/83), target ≥ 0.90. test `mean_invented` 0.07, target ≤ 5. Guardrail: held.

## Results (immutable)

`.venv/bin/python3 attempts/jd-champion-max/eval_pipeline.py p0 dev` then `p0 test`. Formatter: `formatJdHtml` only.

Dev n=83: gate_pass_rate 0.9518 (79/83), mean_fidelity 0.9846, mean_gram5 0.9964, mean_invented 0.10, structure_rate 0.9857 (70 structured), mean_length_ratio 0.9988. Fail reasons: list 4, heading 2.

Test n=83: gate_pass_rate 0.9759 (81/83), mean_fidelity 0.9860, mean_gram5 0.9829, mean_invented 0.07, structure_rate 0.9853 (68 structured), mean_length_ratio 0.9862. Fail reasons: gram5 1, list 1, heading 1.

Test misses: `hrforyou-data-engineer` (gram5 0, very short, no html); `michigan-farm-bureau-family-of-companies-data-engineer` (list retention 0 and heading recall 0, html sidecar present, gram5 1.0). One structure miss: `algorized-data-scientist-wireless-people-sensing-2` (html present).

## Addendum
