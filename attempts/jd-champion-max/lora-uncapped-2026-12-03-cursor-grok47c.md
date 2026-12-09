# lora-uncapped-2026-12-03-cursor-grok47c

- **owner** — cursor:grok47c
- **status** — closed
- **parent** — score-lora-2026-12-02-cursor-grok47b
- **type** — fork
- **files** — attempts/jd-champion-max/infer_lora_uncapped.py, attempts/jd-champion-max/check_win.py, attempts/jd-champion-max/check_win.bat, attempts/jd-champion-max/run_uncapped.bat, attempts/jd-champion-max/results/lora-uncapped-test.jsonl, attempts/jd-champion-max/results/lora-uncapped-test-summary.json
- **since** — 2026-12-03T03:00-05:00

## Intent

Re-score the same Qwen2.5-1.5B LoRA on the frozen 83 with the full source, not the first 3200 characters.

## Hypothesis

If `infer_lora_uncapped.py` sends the full plain source to the saved adapter (same `max_new_tokens` 640, no 3200-character slice) and `score_jd.score_job` scores it, then frozen-test `mean_fidelity` moves from 0.797027 to above 0.992057, gate stays at least 82/83, and mean invented span stays 0.

Belief this fork changes: the 3200-character input cap, not the adapter. Parent failed at fidelity 0.797027 with that cap. 56 of 83 sources are longer than 3200 characters.

## Metric

- **name** — frozen-test `mean_fidelity` from `score_jd.score_job`
- **baseline** — truncated LoRA 0.797027, gate 27/83, invented 4.1807; chain-decode-rules 0.992057, gate 82/83, invented 0
- **target** — fidelity > 0.992057, gate ≥ 82/83, invented ≤ 0
- **guardrail** — invented span not worse than 0 if this were to replace the champion; no retrain, no overwrite of `max_test_P4.jsonl`, no second GPU job, no Pi deploy, no applicant PII. If CUDA OOMs, record the error and the longest length that fits instead of silently restoring the 3200 cap.
- **repeat** — `run_uncapped.bat` on the Windows box, then `score_jd.score_job` on the new jsonl

## Change

Inference only: drop the `[:3200]` slice. Adapter, prompt, and `max_new_tokens` 640 stay the same. Output is `C:\Users\yoges\jd-champion\max_test_P4_uncapped.jsonl`. `max_test_P4.jsonl` was left in place (246863 bytes).

## Evidence

Verdict: fail. frozen-test `mean_fidelity` 0.797027 → 0.825866 (target > 0.992057). Gate 27/83 → 29/83. Mean invented 4.1807 → 0.951807. Guardrail: held. No OOM, no retrain, no deploy. Champion unchanged.

## Results (immutable)

2026-12-03T04:05-05:00. `infer_lora_uncapped.py` on `C:\Users\yoges\jd-champion\lora\adapter`, base `Qwen/Qwen2.5-1.5B-Instruct`, `HF_HUB_OFFLINE=1`, `max_new_tokens` 640, no character cap. Exit 0. 83/83 rows, all `uncapped` true, `oom_n` 0, `known_oom_chars` null, longest source sent in full was 18223 characters. `max_test_P4.jsonl` still 246863 bytes.

Frozen test n=83. Gate 29/83 (0.349398), mean fidelity 0.825866, mean invented span 0.951807. Fail reasons: gram5 51, entity 31, list 17, heading 6. Mean length ratio 0.7269.

Plain-unstructured n=14: gate 8/14 (0.571429), fidelity 0.894614, invented 0.785714. Fail reasons: gram5 6, entity 3.

Truncated LoRA on the same rows was fidelity 0.797027, gate 27/83, invented 4.1807; plain-unstructured fidelity 0.876921, gate 8/14, invented 11.5000. Chain-decode-rules remains fidelity 0.992057, gate 82/83, invented 0; plain-unstructured fidelity 0.999921, gate 14/14, invented 0.

The cap was not the loss. Removing it raised fidelity by 0.0288 and cut invented span, and the gate moved by 2 jobs. It does not beat chain-decode-rules. Scores: `attempts/jd-champion-max/results/lora-uncapped-test-summary.json`.

## Addendum
