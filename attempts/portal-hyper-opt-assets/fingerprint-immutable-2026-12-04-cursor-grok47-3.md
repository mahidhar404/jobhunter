# fingerprint-immutable-2026-12-04-cursor-grok47-3

- **owner** — cursor:grok47/3
- **status** — closed
- **parent** — measure-cache-matrix-2026-12-04-cursor-grok47-3
- **type** — change
- **files** — dashboard/http_static.py, dashboard/http_portal.py, dashboard/test_http_static_gzip.py
- **since** — 2026-12-04T07:14-05:00

## Intent

Long-cache all `?v=` fingerprinted JS/CSS; keep HTML revalidating; gzip portal HTML via static writer.

## Hypothesis

If any non-empty `?v=` on JS/CSS returns immutable and `/portal` uses `http_static._write_static`, then fingerprinted repeat-visit transfer drops from ~256 KB cold-equivalent to 0 B while HTML stays must-revalidate+gzip and cache-bust queries still change the URL.

Belief this fork changes (forks only): Measure showed immutable required `v == build_id`, so portal custom stamps (blaze-1, themes-picker-1, jd-links-1, …) stayed must-revalidate; `/portal` bypassed gzip.

## Metric

- **name** — portal_static_repeat_bytes
- **baseline** — fingerprinted cold gzip 256382 B; 21/26 custom-`?v=` must-revalidate; `/portal` HTML identity 31588 B
- **target** — all fingerprinted JS/CSS `immutable`; HTML `must-revalidate` + gzip; warm repeat fingerprinted transfer 0 B (browser cache); tests pass
- **guardrail** — satellite/login/sw stay no-store; `?v=` still required for long-cache; no portal.js logic edits; never-submit
- **repeat** — `dashboard/test_http_static_gzip.py`; Pi curl Cache-Control matrix + Content-Encoding

## Change

- `static_cache_control`: any non-empty `?v=` on JS/CSS → `public, max-age=31536000, immutable` (no longer requires `v == build_id`)
- `http_portal` `/portal`+`/app` → `http_static._write_static` (gzip + same Cache-Control/ETag path)
- Tests: fingerprint matrix + custom-stamp immutable expectations
- Pi: surgical rsync of those two modules; `jobhunter-prod` restarted (active, NRestarts=0). No `portal.js` logic edits.

## Evidence

Verdict: pass. portal_static_repeat_bytes: baseline 256382 B cold / 21 custom stamps revalidate → after: 26/26 immutable, HTML must-revalidate+gzip 6573 B (was identity 31588), repeat fingerprinted transfer 0 B. Guardrail: satellite no-store; bare `/portal.js` still must-revalidate; no portal.js thrash. Tests: `test_http_static_gzip.py` 9 passed.

## Results (immutable)

Pi loopback post-deploy 2026-12-04 (~12:15Z):

| Class | Cache-Control | Encoding | Wire |
| --- | --- | --- | --- |
| `/portal` HTML | `public, max-age=0, must-revalidate` + ETag | gzip | 6573 B (decoded ~31555) |
| JS/CSS with `?v=` (26) | `public, max-age=31536000, immutable` | gzip | 256382 B cold; **0 B repeat** |
| bare `/portal.js` | `public, max-age=0, must-revalidate` + ETag | gzip | revalidate |
| `satellite_nav.js` | `no-cache, no-store, must-revalidate` | — | unchanged |

Savings: repeat visit avoids **256382 B** gzip fingerprinted redownload (100% of that set). HTML wire **31588 → 6573 B** (−79% / −25015 B) via gzip path. No nginx; br N/A on Pi. Backup `/home/yoges/backup-portal-hyper-opt-assets-*`. sha256 Mac==Pi for both modules.

## Addendum
