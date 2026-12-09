# score-lora-2026-12-02-cursor-grok47b

- **owner** — cursor:grok47/2
- **status** — closed
- **parent** — chain-decode-rules-2026-12-02-cursor-grok47
- **type** — probe
- **files** — attempts/jd-champion-max/REPORT.md, attempts/jd-champion-max/results/
- **since** — 2026-12-02T18:48-05:00

## Intent

Score the finished Qwen2.5-1.5B LoRA with the existing fidelity gate and keep chain-decode-rules unless the adapter wins on the frozen test.

## Hypothesis

If the saved LoRA at `C:\Users\yoges\jd-champion\lora\adapter` is run with `infer_lora.py` on plain text and scored with `score_jd.score_job`, then frozen-test `mean_fidelity` moves from 0.992057 to above 0.992057, frozen-test gate stays at least 82/83, and frozen-test mean invented span stays 0, with no deploy.

Belief this fork changes (forks only): n/a — root of this probe. The 43-id pipeline holdout is not the frozen test. Overlap is measured before the frozen-test run. A nonzero overlap would score only the non-overlapping frozen-test ids and could not replace the champion.

## Metric

- **name** — frozen-test `mean_fidelity` from `score_jd.score_job`, mean of the per-job fidelity values
- **baseline** — chain-decode-rules frozen test mean_fidelity 0.992057, gate 82/83, mean invented 0; plain-unstructured 0.999921, gate 14/14, invented 0
- **target** — frozen-test mean_fidelity > 0.992057, gate ≥ 82/83, mean invented ≤ 0
- **guardrail** — same gate as REPORT.md, no retrain, no Pi deploy, no applicant PII, no submit, do not score trained ids, do not score overlapping frozen-test ids
- **repeat** — `infer_lora.py` on the holdout jsonl, then on the frozen test jsonl, then `score_jd.score_job` against source `text` and `html`

## Change

none

## Evidence

Verdict: fail. frozen-test `mean_fidelity` 0.992057 → 0.797027 (target > 0.992057). Gate 82/83 → 27/83. Mean invented 0 → 4.1807. Guardrail: held. No deploy, no retrain.

`fail` only: passed: inference exited 0 and overlap was 0, so the full frozen test was scored. failed: fidelity, gate, and invented span are all worse than chain-decode-rules. next: stop. Do not retrain; inference was possible and the existing script was scored.

## Results (immutable)

2026-12-02T20:44-05:00. `infer_lora.py` on `C:\Users\yoges\jd-champion\lora\adapter`, plain text, HF cache `C:\Users\yoges\jd-champion\hf`. Holdout exit 0. Frozen-test exit 0.

Overlap of the 43 holdout ids with the frozen test ids: 0.

Pipeline holdout n=43: gate 37/43 (0.860465), mean fidelity 0.964279, mean invented 1.5814. Plain-unstructured n=10: gate 10/10, fidelity 0.995480, invented 0.7000.

Frozen test n=83: gate 27/83 (0.325301), mean fidelity 0.797027, mean invented 4.1807. Plain-unstructured n=14: gate 8/14 (0.571429), fidelity 0.876921, invented 11.5000.

Chain-decode-rules on the same frozen rows: fidelity 0.992057, gate 82/83, invented 0; plain-unstructured fidelity 0.999921, gate 14/14, invented 0.

Champion stays chain-decode-rules. Scores: `attempts/jd-champion-max/results/lora-holdout-summary.json` and `attempts/jd-champion-max/results/lora-test-summary.json`.

## Addendum
