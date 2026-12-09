# Hybrid HTML sanitize then small LLM

- **question** — Does allowlisted HTML structure plus a small residual LLM beat deterministic sanitize alone and beat an LLM on stripped text?
- **success** — hybrid_margin (best model's mean structure+fidelity, hybrid minus B-only) from unknown — first node measures to ≥ 0.5, with hybrid_vs_A ≥ 0 and Greenhouse hybrid fidelity ≥ 4
- **guardrails** — never submit, never CAPTCHA, never guess EEO, dummy/synthetic text only, no portal wiring, no profile or credentials
- **status** — done

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`. Node body: copy `attempts/_NODE_TEMPLATE.md`.

## Claims

- `2026-12-02T13:51-05:00` **open** `cursor:jd-hybrid` node `hybrid-html-llm-2026-12-02-grok` parent `none` files: `attempts/jd-hybrid-html-llm.md`, `attempts/jd-hybrid-html-llm/`
- `2026-12-02T13:58-05:00` **closed** `cursor:jd-hybrid` node `hybrid-html-llm-2026-12-02-grok` evidence `pass`

## hybrid-html-llm-2026-12-02-grok

- **status** — closed
- **owner** — cursor:jd-hybrid
- **files** — `attempts/jd-hybrid-html-llm.md`, `attempts/jd-hybrid-html-llm/`
- **parent** — none
- **type** — measure
- **intent** — Measure whether allowlisted HTML plus a residual small LLM beats A-only and B-only.
- **hypothesis** — If Stage A reuses the `jd_html` allowlist and emits markdown, then a temperature-0 residual edit on models ≤3B moves hybrid_margin from unknown to ≥ 0.5 and hybrid_vs_A to ≥ 0 without portal edits or a Greenhouse fidelity under 4.
- **metric** — hybrid_margin and hybrid_vs_A, mean structure+fidelity points; baseline this node is the baseline; target hybrid_margin ≥ 0.5, hybrid_vs_A ≥ 0, Greenhouse hybrid fidelity ≥ 4; guardrail no portal/profile/submit
- **change** — none in product code; measurement harness under `attempts/jd-hybrid-html-llm/`
- **evidence** — pass, hybrid_margin 2.99, hybrid_vs_A 0.67, Greenhouse hybrid fidelity 5 (qwen2.5:1.5b)
- **results** — `attempts/jd-hybrid-html-llm/hybrid-html-llm-2026-12-02-grok.md` section Results
- **documents** — `attempts/jd-hybrid-html-llm/hybrid-html-llm-2026-12-02-grok.md`, `attempts/jd-hybrid-html-llm/REPORT.md`

## Stopped

- 2026-12-02 — done — success metric met and guardrails held — hybrid_margin 2.99, hybrid_vs_A 0.67, Greenhouse fidelity 5
