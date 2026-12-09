# experiments-2026-12-02-grok

- **owner** — cursor:jd-llm-exp
- **status** — closed
- **parent** — none
- **type** — measure
- **files** — attempts/jd-llm-format-experiments.md, attempts/jd-llm-format-experiments/
- **since** — 2026-12-02T11:24-05:00

## Intent

Measure whether very small local models can turn messy job-description text into readable markdown without inventing requirements.

## Hypothesis

If three or more local models at or under about 2B parameters run at temperature 0 on synthetic job descriptions on the Windows laptop, then at least one model reaches structure ≥ 4 and fidelity ≥ 4 (scale 1–5) with median latency under 20 seconds, and the Pi portal stays unwired.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — models that finish all samples with a manual structure score and a fidelity score
- **baseline** — this node is the baseline
- **target** — ≥ 3 models stored under results/, one recommendation, portal unwired
- **guardrail** — no Pi wiring, no frontier model as the primary test, no real profile or production JD text, never submit
- **repeat** — read REPORT.md and results/<model>/<sample>.md; re-run the Windows script only if Ollama is up

Declare this block before the change. A target written after you see the result cannot support `pass`.

## Change

Ran four local Ollama models at temperature 0 on four synthetic job descriptions on the Windows laptop. Stored markdown and timing sidecars. No portal code.

## Evidence

Verdict: partial. Models scored 0 → 4 (target ≥ 3 stored, with a recommendation). Guardrail: held.

passed: four models finished all four samples; report and scores exist; Pi portal untouched; warm median for the best model was 0.96 s (target under 20 s); structure mean for qwen2.5:1.5b was 4.8. failed: no model reached fidelity ≥ 4 (best mean 3.8). next: stop. A prompt-only fork on qwen2.5:1.5b is the single next belief; this task does not open it.

## Results (immutable)

Host spiderman, RTX 4070 Laptop 8 GB, 16 GB RAM, Ollama 0.34.0, CUDA. Models pulled and run: qwen2.5:0.5b (397 MB), qwen2.5:1.5b (986 MB), granite3-moe:1b (821 MB), hf.co/prism-ml/Bonsai-1.7B-gguf:Q1_0 (248 MB). Temperature 0, seed 1, num_predict 800. Four fixtures. 16/16 calls returned without API error.

Warm median wall seconds (samples b, c, d): 0.5B 0.36, 1.5B 0.96, Granite 0.75, Bonsai 0.62. Generate tok/s about 375, 195, 374, 397.

Manual means, structure / fidelity, scale 1–5: qwen2.5:0.5b 2.5 / 3.0; qwen2.5:1.5b 4.8 / 3.8; granite3-moe:1b 3.0 / 2.0; Bonsai 3.0 / 2.5. Granite sample a hit eval_count 800 and looped an EEO line, and sample c invented “Competitive salary”. Bonsai sample a stored 0 characters after 251 generated tokens. Recommendation: Windows batch with qwen2.5:1.5b plus human review. Do not wire the Pi.

Repeat: read `attempts/jd-llm-format-experiments/REPORT.md` and `results/summary.json`.

## Addendum
