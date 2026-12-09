# measure-recall-2026-12-03-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — none
- **type** — measure
- **files** — attempts/skills-recall-gap/audit.js
- **since** — 2026-12-03T19:12-05:00

## Intent

Record baseline tech-probe recall, soft-skill emits, and title-echo tags on a fixed Open JD sample before any extractor edit.

## Hypothesis

If the current `skills_extract.js` is scored read-only on at least 100 full Open JDs plus the Flexon fixture, the script prints held-out micro recall, Flexon hits, soft emit rate, and title-echo count without editing product code.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — held-out micro probe recall
- **baseline** — this node is the baseline
- **target** — n ≥ 100 and recall, Flexon hits, soft emit rate, and title-echo count recorded
- **guardrail** — read-only catalog; no product edit; never submit
- **repeat** — `node attempts/skills-recall-gap/audit.js /tmp/jh-skills-full.jsonl`

Declare this block before the change. A target written after you see the result cannot support `pass`.

## Change

none

## Evidence

pass. Held-out micro recall 0.830 (127/153) on 171 full JDs (34 held out). Flexon skills were REST and data engineer. Soft emit 71/171. Title-echo tags 110. This node is the baseline.

## Results (immutable)

2026-12-03T19:20-05:00. Read-only. `node attempts/skills-recall-gap/audit.js /tmp/jh-skills-full.jsonl`. Sample: 171 `discovered` jobs with `resumes/<id>/jd_full.txt` (stride across 8006 long JDs), plus Flexon `flexon-technologies-data-engineer-116355-1`. No product file edited.

Held-out micro probe recall 127/153 = 0.830. All-sample 666/864 = 0.771. Train 539/711 = 0.758. Python/SQL/AWS 214/214. Soft-skill emit (Leadership, Communication, Mentoring, Collaboration, Stakeholder management, Problem solving) 71/171 = 0.415. Title-echo other-tags 110 tags on 101 jobs. Mean tags 9.19.

Flexon `Data Engineer(116355-1)` skill_tags `["data engineer"]`. Extracted: tools REST, other data engineer. JD spans that should extract: Guidewire ClaimCenter, Guidewire, ClaimCenter, SOAP, Agile, Scrum, Integration Gateway, Guidewire Cloud, event-driven, on-premise. REST already extracted. Should not extract: bare cloud, enterprise, data engineer, leadership, messaging, batch.

Train misses (count ≥ 2), held-out misses in parentheses: Agile 18 (2), Machine Learning via bare ML 17 (0), Scrum 8 (1), Reinforcement Learning 5 (1), Windows 5 (1), Semantic Kernel 4 (1), IAM 4 (1), EKS 4 (0), EMR 3 (1), AutoGen 3 (0), Unix 3 (0), ECS 3 (0), OpenTelemetry 3 (0), Qlik 2 (2), Transformers 2 (1), vLLM 2 (1), Kubeflow 2 (1), Hive 2 (1), Serverless 2 (1), Azure Functions 2 (0), A/B Testing 2 (0), VBA 2 (0), C 2 (0), CloudWatch 2 (0), OpenShift 2 (0), VS Code 2 (0), Seaborn 2 (0), Pub/Sub 2 (0), Dataflow 2 (0), CUDA 2 (0), CrewAI 2 (0), EC2 2 (0), Playwright 2 (0), Postman 2 (0). Held-out-only names: Visual Basic, Microsoft Access, Cloudflare, Temporal, Zig, Notion, GitLab CI, Athena. Bare C is not a promotion candidate.

Guidewire, SOAP, and Integration Gateway occur on the Flexon JD and are below the train ≥ 2 line.

## Addendum
