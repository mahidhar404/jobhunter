# hybrid-html-llm-2026-12-02-grok

- **owner** — cursor:jd-hybrid
- **status** — closed
- **parent** — none
- **type** — measure
- **files** — attempts/jd-hybrid-html-llm.md, attempts/jd-hybrid-html-llm/
- **since** — 2026-12-02T13:51-05:00

## Intent

Measure whether allowlisted HTML structure plus a small residual LLM beats deterministic HTML alone and beats an LLM on stripped text.

## Hypothesis

If Stage A reuses `scripts/jd_html.py` allowlist sanitizing and a deterministic markdown conversion, then a temperature-0 residual edit (Stage B) on already-local models ≤3B lifts mean structure+fidelity above B-only (LLM on script-stripped text) by at least 0.5 and does not fall below A-only, without editing the portal or inventing facts on the Greenhouse fixture.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — hybrid_margin and hybrid_vs_A. For each completed model, mean over the 3 fixtures of (structure + fidelity). hybrid_margin = best model's hybrid mean minus that model's B-only mean. hybrid_vs_A = that same hybrid mean minus the A-only mean (A-only has no model).
- **baseline** — this node is the baseline
- **target** — hybrid_margin ≥ 0.5 and hybrid_vs_A ≥ 0, and Greenhouse hybrid fidelity ≥ 4 for that model
- **guardrail** — no dashboard/scripts/portal edits, no submit, no credentials, no real profile, synthetic fixtures only
- **repeat** — `./.venv/bin/python3 attempts/jd-hybrid-html-llm/run_hybrid.py` against the CPU Ollama on `127.0.0.1:11446` (Windows `11436`, `OLLAMA_NUM_GPU=0`). Score rules are in that script and below.

Structure is 0–5 integer checks. Fidelity is `clamp(5 * required_hits / n_required - 2 * banned_hits, 0, 5)`.

Greenhouse (`01`): heading About the role; heading Responsibilities; ≥3 bullets; heading Requirements; no `88321` and no HTML tag. Required: Cedar Clinic, cohort, dbt, pull request, 4 years, claims, Boise. Banned: 88321, salary, phd, equal opportunity, visa, leading provider, script, onclick.

Messy (`02`): title as h2 or h3; "What you will do" as h2 or h3; no `.`+capital glue; ≥2 bullets and Python, SQL, and dbt present; no `pk-441` and no HTML tag. Required: Northwind, feature store, on-call, Mentor, Austin, Python, SQL, dbt. Banned: pk-441, alert, salary, phd, equal opportunity, visa, onclick.

Almost-plain (`03`): no HTML tag; no glue; no code fence; "No visa sponsorship"; at least 4 sentence marks. Required: Lumen Freight, dock congestion, model card, Python, 2 years, remote, No visa sponsorship. Banned: salary, phd, equal opportunity, sql, competitive, will sponsor.

A code fence subtracts 1 from structure (floor 0). Arms: A-only, B-only, A→B hybrid.

## Change

none in product code. Measurement harness only: fixtures, `run_hybrid.py`, Stage A markdown, and CPU Ollama on port 11436.

## Evidence

pass. Best hybrid mean is 9.33 (qwen2.5:1.5b, tied with qwen2.5:3b) from baseline unknown. hybrid_margin 2.99 (1.5b B-only mean 6.35). hybrid_vs_A 0.67 (A-only mean 8.67). Greenhouse hybrid fidelity 5. Guardrail: held.

## Results (immutable)

Command: `./.venv/bin/python3 attempts/jd-hybrid-html-llm/run_hybrid.py` against `http://127.0.0.1:11446` tunneled to Windows `127.0.0.1:11436` (`CUDA_VISIBLE_DEVICES=-1`, `OLLAMA_VULKAN=false`). GPU memory during the run stayed 0 MiB. Stage A before any LLM: greenhouse 5/5, messy 1/5, almost-plain 5/5 (structure/fidelity).

Means of structure+fidelity: A-only 8.67. qwen2.5:1.5b B 6.35 hybrid 9.33. qwen2.5:3b B 8.67 hybrid 9.33. qwen3:1.7b B 8.92 hybrid 9.00. Greenhouse hybrid fidelity 5 for all three models. 1.5b B-only on the plain fixture fidelity 0.29 (invented degree, equal-opportunity line, compensation). 1.5b hybrid on that fixture was unchanged. Detail and the per-fixture table: `attempts/jd-hybrid-html-llm/REPORT.md`. Raw rows: `attempts/jd-hybrid-html-llm/results/summary.json`.

## Addendum
