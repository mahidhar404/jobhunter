# reject-p4pre-2026-12-03-cursor-grok47c

- **owner** — cursor:grok47c
- **status** — closed
- **parent** — lora-uncapped-2026-12-03-cursor-grok47c
- **type** — reject
- **files** — attempts/jd-champion-max/REPORT.md
- **since** — 2026-12-03T04:05-05:00

## Intent

Do not spend the GPU on P4pre unless the uncapped LoRA can beat chain-decode-rules.

## Hypothesis

If uncapped LoRA fidelity on the frozen 83 were above 0.992057 with gate at least 82/83 and invented span 0, then LoRA-on-chain-decode-rules plus the fidelity gate would be worth one GPU run.

Belief this fork changes: none. The parent already showed the full-source LoRA loses. P4pre is rejected rather than run. The adapter was trained on plain text cut at 2400 characters, so a markdown prepass would also be a different task.

## Metric

- **name** — frozen-test uncapped LoRA `mean_fidelity`
- **baseline** — chain-decode-rules 0.992057, gate 82/83, invented 0
- **target** — run P4pre only if uncapped fidelity > 0.992057 with gate ≥ 82/83 and invented ≤ 0
- **guardrail** — no extra GPU after a loss, no retrain, no deploy, invented span not worse than 0
- **repeat** — `attempts/jd-champion-max/results/lora-uncapped-test-summary.json`

## Change

none

## Evidence

Verdict: reject. Uncapped fidelity 0.825866 is below 0.992057. Gate 29/83. Invented 0.951807. P4pre was not run. Guardrail: held.

## Results (immutable)

2026-12-03T04:05-05:00. Step 2 lost, so P4pre was not scored. No 10-job dev slice was generated. Uncapped frozen-test numbers: fidelity 0.825866 versus truncated 0.797027 and versus chain 0.992057; gate 29/83 versus 27/83 and 82/83; invented 0.951807 versus 4.1807 and 0. Plain-unstructured fidelity 0.894614 versus chain 0.999921. Champion stays chain-decode-rules.

## Addendum
