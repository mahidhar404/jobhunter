# bakeoff-10to15-2026-12-02-grok

- **owner** — cursor:jd-llm-bakeoff
- **status** — closed
- **parent** — experiments-2026-12-02-grok
- **type** — fork
- **files** — `attempts/jd-llm-format-experiments.md`, `attempts/jd-llm-format-experiments/`
- **since** — 2026-12-02T13:44-05:00

## Intent

Rank 10–15 small local instruct models on synthetic plain-text job descriptions and name one Windows-only cleanup model.

## Hypothesis

If the same temperature-0 reformat prompt runs on 10–15 laptop-class instruct models (about 0.6B–4B) across the four synthetic fixtures, then at least 10 models store outputs and the best model reaches mean structure ≥ 4 and mean fidelity ≥ 4 (scale 0–5), moving best fidelity from 3.8, without wiring the Pi portal.

Belief this fork changes: the partial 4-model pass stopped too early; a wider shortlist of stronger small instruct models can clear fidelity 4.

## Metric

- **name** — models with stored outputs and manual structure/fidelity scores; best mean fidelity
- **baseline** — 4 models stored; best fidelity mean 3.8 (qwen2.5:1.5b)
- **target** — ≥ 10 models finished; best structure mean ≥ 4 and fidelity mean ≥ 4
- **guardrail** — portal unwired; synthetic fixtures only; no frontier API as a primary runner; no submit
- **repeat** — `python3 attempts/jd-llm-format-experiments/run_bakeoff.py` against Windows Ollama on 127.0.0.1:11434 (SSH `ollama serve`)

## Change

Ran the 15-model shortlist through `run_bakeoff.py` on the Windows Ollama server. Same prompt, temperature 0, four synthetic fixtures. No portal code.

## Evidence

Verdict: pass. Models scored 4 → 14 (target ≥ 10). Best fidelity 3.8 → 4.5 and structure 4.75 (target ≥ 4 and ≥ 4) on phi4-mini. Guardrail: held.

## Results (immutable)

Shortlist declared before runs:

1. qwen2.5:1.5b — prior anchor, Apache-2.0, Ollama Q4 ~1 GB
2. qwen2.5:3b — 3.1B, higher IFEval than 1.5B in the Qwen3 report
3. qwen2.5-coder:1.5b — same size, code/markdown bias
4. qwen3:0.6b — non-thinking IFEval 54.5, 523 MB
5. qwen3:1.7b — Q4 stand-in for Bonsai; non-thinking IFEval 68.2
6. qwen3:4b — one ~4B slot, 2.5 GB, fits 8 GB with short context
7. gemma2:2b — community strict-instruction ~80%, 1.6 GB
8. gemma3:1b — official IFEval 80.2, 806 MB
9. llama3.2:1b — community strict ~68%, 1.3 GB
10. llama3.2:3b — community strict ~82% on a 32-prompt local test, 2.0 GB
11. smollm2:1.7b — Apache-2.0 on-device instruct, ~1.8 GB F16 tag
12. granite3.3:2b — Apache-2.0, community strict ~79%, 1.5 GB
13. granite3-moe:1b — small-active MoE already on the laptop
14. phi4-mini — 3.8B MIT, IFEval 68.6, 2.5 GB
15. Ternary Bonsai 2 2B Q2_0 — better pack than Bonsai 1.7B Q1_0; skip if Ollama rejects the tensor

Not on the shortlist: Bonsai 1.7B has no quant above Q1_0; TinyLlama ~16% strict instruction; Yi-1.5-6B is over the laptop cap; InternLM2-1.8B and MiniCPM have no Ollama library tag; StableLM2 is non-commercial; markdown-formatter checkpoints found were 7B/11B vision with no use; qwen3:30b-a3b is 18 GB.

Run: `python3 attempts/jd-llm-format-experiments/run_bakeoff.py` against Ollama 0.34.0 on the Windows RTX 4070 laptop (8 GB, ~6.9 GB free), `num_ctx` 2048, `think: false`. 14 models stored four samples each. Bonsai 2 Q2_0 pulled and failed every call: `tensor "token_embd.weight" size overflow`.

Means (structure / fidelity, 0–5): phi4-mini 4.75 / 4.5; qwen2.5:3b 3.5 / 4.5; llama3.2:3b 5.0 / 3.75; granite3.3:2b 4.75 / 3.75; qwen2.5:1.5b 3.0 / 3.75; smollm2:1.7b 3.25 / 3.5; gemma2:2b 4.5 / 3.5; qwen3:1.7b 3.25 / 3.25; gemma3:1b 2.5 / 3.0; qwen3:0.6b 2.75 / 2.75; granite3-moe:1b 2.25 / 2.75; llama3.2:1b 4.75 / 2.5; qwen2.5-coder:1.5b 4.5 / 2.25; qwen3:4b 1.0 / 2.0. phi4-mini warm median 1.46 s, ~88 tok/s, 2.5 GB. Full table: `REPORT.md`. Scores file: `results/bakeoff-scores.json`.

## Addendum

2026-12-02T14:05-05:00 — The pre-run line “gemma3:1b official IFEval 80.2” is the GenAIList board. Qwen3 report Table 20 lists Gemma 3 1B non-thinking IFEval at 54.5. Rank uses the bakeoff scores, not that figure.
