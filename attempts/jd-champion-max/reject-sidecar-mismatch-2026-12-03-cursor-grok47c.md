# reject-sidecar-mismatch-2026-12-03-cursor-grok47c

- **owner** — cursor:grok47c
- **status** — closed
- **parent** — chain-decode-rules-2026-12-02-cursor-grok47
- **type** — reject
- **files** — none
- **since** — 2026-12-03T03:00-05:00

## Intent

Name the one frozen-test job chain-decode-rules fails, and decide whether one source-preserving edit can pass it.

## Hypothesis

If the failed list items and headings are already in `jd_full` plain text, then copying those source lines back would move that job from gate fail to gate pass with invented span staying 0.

Belief this fork changes (forks only): n/a — reject, no product edit.

## Metric

- **name** — frozen-test gate on `michigan-farm-bureau-family-of-companies-data-engineer`, plus invented span if the missing HTML strings were appended
- **baseline** — chain-decode-rules gate 82/83; this job `gate_pass` false, `fail_reasons` list and heading, `list_retention` 0.0, `heading_recall` 0.0, `gram5` 1.0, `invented` 0
- **target** — a source-preserving edit passes this job with invented span 0
- **guardrail** — a fix that invents text fails; no test rescore unless a dev-cleared source-preserving edit exists; never submit, no PII, no deploy
- **repeat** — `score_jd.list_items` / `headings` / `gram_recall` on `corpus/test.jsonl` for this id

## Change

none

## Evidence

Verdict: reject. The job stays a gate fail. List retention 0/23 and heading recall 0/4. Zero of 23 HTML list items reach 0.85 5-gram recall against the plain source (max 0.626). Zero of 4 HTML headings are in the source (max 0.429). Appending those strings invents a span of 209 characters. Guardrail: held. No code change.

## Results (immutable)

2026-12-03T03:00-05:00. Job id `michigan-farm-bureau-family-of-companies-data-engineer`, stratum `html_sidecar`, source builtin. Chain score from `results/chain-decode-rules-test-scores.jsonl`: gram5 1.0, invented 0, list_n 23, list_retention 0.0, heading_n 4, heading_recall 0.0, fidelity 0.5, fail_reasons `list` and `heading`. Plain text is 3335 characters, 26 lines, 0 bullet lines. HTML sidecar is 4850 characters.

HTML headings, none present in the plain source: `about bureau` (gram 0.375), `why bureau?` (0.429), `our culture` (0.0), `compensation` (0.125). The plain lines are a Built In summary plus an insurance data-engineer posting (SQL Server, SSIS, pay range). The sidecar list items describe a different posting (cloud lakehouse, Airflow, fraud graphs). Max list-item 5-gram recall against the plain source is 0.626. `longest_invented` after appending the sidecar headings and items is 209, above the 40-character gate. P1 on this same job already scored gram5 0.3639 and invented 233.

A one-variable source-preserving fix cannot pass this job. The strings the list and heading gates require are not in the source. Putting them in the output fails the invented-span gate. No formatter change was made. Dev was not re-scored. The frozen test was not re-scored.

## Addendum
