# measure-source-chip-2026-12-03-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — none
- **type** — measure
- **files** — none
- **since** — 2026-12-03T19:12-05:00

## Intent

Name why the expresskaam SOURCES chip does not open a tab.

## Hypothesis

If the live job row and the served click path are read only, then the no-op is either a missing href or a click handler that never opens the user’s browser.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — expresskaam URL-field shape and detail click path
- **baseline** — this node is the baseline
- **target** — a named cause
- **guardrail** — read-only jobs.db; never submit
- **repeat** — Pi `sqlite3` read-only count of expresskaam apply_url vs job_url; `curl` served `app.js` for `data-open-brave`

## Change

none

## Evidence

pass. Deloitte expresskaam 8/8 have equal apply_url and job_url on apply.deloitte.com, empty sources and alternates. All expresskaam rows: 1056 same URL, 12 differ, 1068 total. Served detail chips use `data-open-brave`.

Verdict: pass. named cause recorded (baseline → cause). Guardrail: held.

## Results (immutable)

Read-only Pi query on `data/jobs.db` (hosts only, no full URLs stored here):

- Deloitte + expresskaam, 4 then 8 rows: `source=expresskaam`, `source_names=["expresskaam"]`, apply host `apply.deloitte.com`, job host the same, `source_url` empty, `alternate_urls` 0, `sources` 0, apply_url equal to job_url (8 same, 0 differ).
- All `source=expresskaam`: same URL 1056, differ 12, total 1068.

`sourceUrlForName` (`catalog_tags.js`) returns the single URL when `urls.length === 1`, so the Deloitte row does resolve. It returns `""` when more than one http URL is present and none of the hosts contain the source key. The dead `<span class="source-chip">` has no `title`.

Served `https://orangepizero3w.tail393012.ts.net/app.js`: `safeExternalAnchor` sets `data-open-brave="1"`. Capture click `preventDefault` + `stopPropagation` then `POST /api/open-url`, which runs `xdg-open` / `open` on the Pi. A successful server response does not open a tab in the browser that received the click. `dossierSourceChipsHtml` uses that helper. Portal list renders only `sourceLabel` (first name) and a span with no title when the URL is missing.

## Addendum
