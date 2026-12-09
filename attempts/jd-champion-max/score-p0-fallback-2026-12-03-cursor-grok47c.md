# score-p0-fallback-2026-12-03-cursor-grok47c

- **owner** — cursor:grok47c
- **status** — closed
- **parent** — chain-decode-rules-2026-12-02-cursor-grok47
- **type** — probe
- **files** — attempts/jd-champion-max/score_p0_fallback.py, attempts/jd-champion-max/results/p0-fallback-gate-summary.json, attempts/jd-champion-max/results/p0-fallback-gate-scores.jsonl
- **since** — 2026-12-03T03:00-05:00

## Intent

Score the pipeline report's unscored rule: keep phi4-mini when the fidelity gate passes, otherwise fall back to P0 instead of the HTML sidecar.

## Hypothesis

If P2 is kept only when `metrics.gate_rejects` is false and otherwise replaced with existing P0 markdown, then on the 163-job pipeline set mean fidelity moves from P5's 4.804 to above 4.804 and messy rate moves from 0.3374 to below 0.3374, without a new phi4-mini run.

Belief this fork changes (forks only): the fallback target. P5 used P1. This probe uses P0. The metric is the pipeline 0–5 fidelity and messy rate, not the frozen-test `score_jd` gate, because these 163 ids are not the frozen 83 and no new generation is allowed.

## Metric

- **name** — 163-job pipeline mean fidelity and messy rate for P2-else-P0
- **baseline** — P5 (fallback P1) fidelity 4.804, messy rate 0.3374, fallback rate 0.4724; P0 alone fidelity 5.0, messy rate 0.1227
- **target** — fidelity > 4.804 and messy rate < 0.3374 on the same 163 jobs
- **guardrail** — no new phi4-mini generation, no Pi deploy, no applicant PII, do not overwrite `results/scores.jsonl` or `P2.jsonl`
- **repeat** — `.venv/bin/python3 attempts/jd-champion-max/score_p0_fallback.py`

## Change

none. Scoring script only. Outputs already on disk.

## Evidence

Verdict: pass. 163-job P2-else-P0 fidelity 4.803681 → 4.920245 (target > 4.804). Messy rate 0.337423 → 0.312883 (target < 0.3374). Guardrail: held. No new generation. Champion unchanged: this is not the frozen 83, and messy rate 0.312883 is worse than P0 alone at 0.122699.

## Results (immutable)

2026-12-03T03:02-05:00. Command: `.venv/bin/python3 attempts/jd-champion-max/score_p0_fallback.py`. Set: pipeline corpus n=163. All of P0, P1, and P2 jsonl had 163 rows. Gate is `metrics.gate_rejects`. Fallback count 77/163 (0.472393), the same rows P5 rejects.

| Pipeline | fidelity | messy rate | structure | banned rate |
| --- | ---: | ---: | ---: | ---: |
| P0 | 5.0 | 0.122699 | 3.699387 | 0.0 |
| P5 fallback P1 | 4.803681 | 0.337423 | 3.748466 | 0.018405 |
| P2 else P0 | 4.920245 | 0.312883 | 3.766871 | 0.0 |

P2 else P0 recall 0.973680, novel4 0.023696. P0 on the same 163 remains fidelity 5.0 and messy 0.122699. Summary: `attempts/jd-champion-max/results/p0-fallback-gate-summary.json`.

## Addendum
