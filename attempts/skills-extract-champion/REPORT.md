# Skills extract champion

The skills section is the six rows in `dashboard/static/skills_extract.js`: Languages, Frameworks/Libraries, Tools/Platforms, Cloud/DevOps, Data/ML, and Soft/Other. Portal and OmniDex both call `extractSkillGroups` on the job title and description. No server-side skills extractor.

## Corpus

300 distinct postings, drawn from the 418-job pool whose text came from Pi `resumes/<id>/jd_full.txt`. Seed `20261203`, frozen before any skill pattern was chosen. Emails and phone-like numbers were redacted. No applicant profile fields.

| Split | Jobs |
| --- | --- |
| train | 172 |
| dev | 63 |
| test | 65 |

25 sources, including linkedin, indeed, adzuna, greenhouse, ashby, lever, builtin, himalayas, jazzhr, workable, smartrecruiters, bamboohr, and the rest of the pool. Issue tags (wall of text, HTML lists, very short, very long, non-English mix, glued requirements, no skills heading, Amazon-style, skill-dense and skill-sparse proxies) are in `corpus/split_stats.json`. Test was missing non-English mix and Amazon-style until one train row of each was moved, before fitting.

## Gold

Gold is extractive. For each JD it is the current extractor’s spans, minus three false spans found on train, union a second-pass lexicon that only emits when its regex matches the JD text.

Train-only gold exclusions:

- `Excel` only when the token is capital-E `Excel`. The verb “excel” is not the spreadsheet.
- `Go` dropped when the only hit is `Go-Live` or `Go Live`.
- `R` dropped when the only hit is `R&D`.

Second-pass fixes before freeze, also from train context: `JS` must not be the `.js` suffix of `Vue.js` / `Node.js`; `C` must not be the C in `C++`; `Workday` removed because both train hits were apply-portal boilerplate.

Test gold: 65 jobs, 465 skill mentions. Labels are `corpus/gold_test.jsonl`. The extractor hash at freeze is `corpus/gold_meta.json`.

## Baseline vs champion (frozen test)

| Metric | Baseline | Champion |
| --- | --- | --- |
| Micro recall | 0.7484 (348/465) | 0.9269 (431/465) |
| Micro precision | 0.9971 (348/349) | 0.9977 (431/432) |
| Macro recall | 0.7922 | 0.9346 |
| Category coverage | 0.8985 | 0.9797 |
| Ungrounded rate | 0 | 0 |
| Empty when the JD has skills | 0.0164 (1/61) | 0.0164 (1/61) |

The one champion false positive on test is `Excel` on `msci-ai-engineer`, the same verb class left unchanged on purpose. Guard sentences (react-to, go-to-market, Java vs JavaScript, trust/Rust, C-suite) still pass. `node dashboard/test_skills_extract.js` passes.

Train told the cause before the edit: 449 extra-only mentions, 434 of them names the product lexicon did not contain, 15 alias forms of names it already had (`ML` → Machine Learning 14, bare `Hive` 1). The second pass reads the same plain text, so HTML lists and section headers were not the miss. The change added the 45 missing names with train support of at least 3 (343 train mentions). Alias widenings and the Excel/Go/R false spans were not this change.

## What was added

No new category row. The six labels were already the product taxonomy. These names were missing inside them:

- Languages: JSON
- Frameworks/Libraries: Spring, Matplotlib, Plotly, JAX, LlamaIndex, LangGraph, GraphQL
- Tools/Platforms: Slack, Salesforce, SAP, ServiceNow, SharePoint, Outlook, PowerPoint, OpenAI, Anthropic, REST
- Cloud/DevOps: S3, Lambda, Azure DevOps, CloudFormation, CI/CD, CDK, Microservices
- Data/ML: Computer Vision, Statistics, Feature Engineering, Time Series, RAG, GPT, SQL Server, Delta Lake, Vertex AI, Pinecone, MLOps, Prompt Engineering, Generative AI, NoSQL, Fivetran, Azure Data Factory, Synapse, Microsoft Fabric, Neural Networks, Bedrock

Not added, because train support was under 3 or the hit was only an alias: bare `ML`, bare `Hive`, standalone `JS`, SciPy, CUDA, Jupyter, and the rest of the long tail. `Python 3` and `CUDA 12` already resolve to the base name when that name is in the lexicon; CUDA itself was a single train hit, so it stayed out.

## Before / after

Long builtin posting `healthpartners-data-engineer` (11,897 chars). Before: Python, SQL, Git, Power BI, Azure, Machine Learning, Spark, Snowflake, Databricks, Kafka, plus three soft chips. After, the same list plus JSON, CI/CD, Statistics, SQL Server, MLOps, Azure Data Factory, and Synapse.

Wall with glued requirements `publicis-groupe-data-scientist-2-client-analytics` (expresskaam, 8,316 chars). Before: Python, SQL, AWS, Azure, Machine Learning, LLM, PySpark, Databricks, and three soft chips. After, also Statistics, Feature Engineering, and Neural Networks.

Shorter recovered posting `lyft-machine-learning-engineer-lyft-business-ads`. Before: LangChain, AWS, Machine Learning, LLM, SageMaker. After, also LangGraph, RAG, Prompt Engineering, Generative AI, Neural Networks, and Bedrock.

Already-dense wall `algorized-data-scientist-wireless-people-sensing-2`. Before: Python, NumPy, PyTorch, Machine Learning, Communication, Collaboration. After adds Time Series. SciPy is in that JD and still absent, because it occurred once on train.

## Product and Pi

`dashboard/static/skills_extract.js` has the 45 names. OmniDex `index.html` now requests `/skills_extract.js?v=skills-tags-2` so a cached copy of `?v=skills-tags-1` is not reused. The static cache revalidates with a build-id ETag, and `skills_extract.js` is not part of that build digest, so the query string is what busts the browser cache.

`portal.html` was not edited. An open claim on `attempts/portal-parity.md` (`thorough-fix-2026-12-01-grok`, owner `cursor:portal-parity`) lists that file. Portal still requests `?v=skills-tags-1`.

The Pi copy did not run. `ssh -i ~/.ssh/jobhunter_pi yoges@100.126.51.72` stopped on a Tailscale SSH check (`https://login.tailscale.com/a/lba455e63325be`) and was killed after it did not return. Prod is still the previous `skills_extract.js` until this copy:

```bash
rsync -av -e "ssh -i ~/.ssh/jobhunter_pi" \
  dashboard/static/skills_extract.js \
  yoges@100.126.51.72:/home/yoges/job-hunter-staging/dashboard/static/skills_extract.js
```

Do not rsync `index.html`; the Mac file has other uncommitted edits. On the Pi, change only the `skills_extract.js` query in `index.html` from `skills-tags-1` to `skills-tags-2`. No service restart: gzip cache is keyed by mtime and size. Portal needs the same query bump in `portal.html` after that claim is free, or cached portal sessions keep the old script.

## Reproduce

```bash
python3 attempts/skills-extract-champion/build_corpus.py
node attempts/skills-extract-champion/run_skills.js audit
node attempts/skills-extract-champion/run_skills.js score \
  --extract dashboard/static/skills_extract.js \
  --gold attempts/skills-extract-champion/corpus/gold_test.jsonl \
  --jobs attempts/skills-extract-champion/corpus/test.jsonl
node dashboard/test_skills_extract.js
```

`freeze` refuses if `corpus/gold_meta.json` already exists. Do not regenerate test gold after changing the extractor.

## Addendum

- `2026-12-03T04:19-05:00` — Pi deploy blocked again. `ssh -i ~/.ssh/jobhunter_pi yoges@100.126.51.72` printed Tailscale SSH check `https://login.tailscale.com/a/lba455e63325be` and was stopped. `skills_extract.js` was not copied. No HTML cache-bust. `portal.html` left alone (`thorough-fix-2026-12-01-grok` still open). `sudo tailscale set --ssh=false` not run.
- `2026-12-03T04:36-05:00` — Pi deploy succeeded. SSH `yoges@100.126.51.72` returned a shell. Copied only `dashboard/static/skills_extract.js` to `/home/yoges/job-hunter-staging/dashboard/static/skills_extract.js`. sha256 `4cc61ce326cc8f18a1f10dc612ff79577082c54b0e3c180b7b631b6da9ca246e` and md5 `3c9eae47fafa7aac045064b1f77122b3` match Mac, Pi disk, and loopback `GET /skills_extract.js?v=skills-tags-2`. Pi `index.html` query bumped `skills-tags-1` → `skills-tags-2` (one line). Served `GET /` includes that query. `portal.html` left at `?v=skills-tags-1` (`thorough-fix-2026-12-01-grok` still open). No service restart. No whole-dashboard rsync.
