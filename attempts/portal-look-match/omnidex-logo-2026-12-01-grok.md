# omnidex-logo-2026-12-01-grok

- **owner** — cursor:portal-logo
- **status** — closed
- **parent** — feature-subtract-2026-12-01-grok
- **type** — fork
- **files** — `dashboard/static/portal.html`, `dashboard/static/portal.css`
- **since** — 2026-12-01T15:29-05:00

## Intent

Restore the portal brand wordmark to OmniDex, matching the personal Orbitron mark.

## Hypothesis

If the signed-in and signed-out portal marks say OmniDex in the Orbitron stack used by personal `.brand .mark`, then loopback `/portal` HTML contains OmniDex as the wordmark and does not use Job Hunter as that mark, while `GET /` stays 200 and `index.html` is untouched.

Belief this fork changes: the portal wordmark should be OmniDex, the same string as personal.

## Metric

- **name** — portal wordmark string on loopback HTML
- **baseline** — served `/portal` marks read Job Hunter
- **target** — both `.mark` nodes read OmniDex; HTML has no Job Hunter wordmark; `GET /` is 200
- **guardrail** — never submit, never CAPTCHA, never guess EEO, dummy autofill only (no fill). Personal OmniDex `index.html` not edited. One prod restart.
- **repeat** — `curl -sS -D- http://127.0.0.1:8788/portal` on the Pi; `curl -sS -o /dev/null -w '%{http_code}' http://127.0.0.1:8788/`

## Change

`portal.html` title and both `.mark` nodes now say OmniDex; Orbitron is loaded with `text=OmniDex`. `portal.css` gives the signed-out `.auth-brand .mark` the same Orbitron stack as personal `.brand .mark`. Cache query `?v=portal-omnidex-1`. Personal `index.html` not edited.

## Evidence

pass. Loopback `/portal` 200, two `class="mark">OmniDex`, `Job Hunter` count 0. `GET /` 200, title OmniDex.

## Results (immutable)

2026-12-01T15:30-05:00 — Backup `/home/yoges/backup-portal-logo-153044/` holds the previous Pi `portal.html` (9689 bytes) and `portal.css` (3955 bytes). Rsynced those two files only. `systemctl --user restart jobhunter-prod.service` once → `active`. After listen: `GET /portal` 200 contains `<title>OmniDex</title>`, `<h1 class="mark">OmniDex</h1>`, `<div class="mark">OmniDex</div>`, `portal-omnidex-1`. `grep -c "Job Hunter"` on that body is 0. `grep -c 'class="mark">OmniDex'` is 2. `GET /` 200 with `<title>OmniDex</title>`. `index.html` was not deployed.

## Addendum
