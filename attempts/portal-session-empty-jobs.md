# Portal session empty jobs / sign-in on reload

- **question** — Why did a portal hard-reload force sign-in, and why did Open briefly show 0 after re-auth?
- **success** — Signed-in portal users survive service blips without a fake logout; Open count reflects catalog (thousands) once sync completes. Catalog load *speed* owned by sibling — out of scope.
- **guardrails** — never submit, never CAPTCHA, never guess EEO, dummy autofill only; do not print session secrets; do not thrash filter-drawer UI; leave catalog gzip/perf to sibling.
- **status** — done

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`.

## Claims

- `2026-12-04T05:19:40Z` **open** `cursor:grok47` node `session-boot-retry-2026-12-04-cursor:grok47` parent `none` files: `dashboard/static/portal.js`, `attempts/portal-session-empty-jobs.md`, `attempts/portal-session-empty-jobs/session-boot-retry-2026-12-04-cursor:grok47.md`
- `2026-12-04T05:21:30Z` **closed** `cursor:grok47` node `session-boot-retry-2026-12-04-cursor:grok47` evidence `pass`
- `2026-12-04T10:48:24Z` **open** `cursor:grok47` node `omnidex-ttl-14d-2026-12-04-cursor:grok47` parent `session-boot-retry-2026-12-04-cursor:grok47` files: `dashboard/dashboard_auth.py`, `dashboard/server.py`, `dashboard/http_static.py`, `dashboard/http_portal.py`, `dashboard/static/login.html`, `dashboard/test_dashboard_auth.py`, `dashboard/static/portal.html`

## session-boot-retry-2026-12-04-cursor:grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `dashboard/static/portal.js`
- **parent** — none
- **type** — change
- **intent** — Stop treating transient `/api/u/auth/me` failures (502 during restart thrash) as logout.
- **hypothesis** — If boot retries non-401 `/api/u/auth/me` failures and only shows the sign-in view on 401, then hard-reload during a brief web outage keeps the portal session instead of forcing login, without changing catalog payload size.
- **metric** — boot_fake_logout; unit observation; baseline: non-401 me failure → showAuthView + clear snapshots; target: non-401 → retry, showAuthView only on 401; guardrail: real 401 still signs out
- **change** — `fetchPortalAuthMe` retry + boot only signs out on 401; deployed to Pi static
- **evidence** — pass — non-401 no longer forces auth view; catalog was never empty (~8104)
- **results** — `attempts/portal-session-empty-jobs/session-boot-retry-2026-12-04-cursor:grok47.md` section Results
- **documents** — `attempts/portal-session-empty-jobs/session-boot-retry-2026-12-04-cursor:grok47.md`

## omnidex-ttl-14d-2026-12-04-cursor:grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `dashboard/dashboard_auth.py`, `dashboard/server.py`, `dashboard/http_static.py`, `dashboard/http_portal.py`, `dashboard/static/login.html`, `dashboard/test_dashboard_auth.py`, `dashboard/static/portal.html`
- **parent** — session-boot-retry-2026-12-04-cursor:grok47
- **type** — change
- **intent** — Stop OmniDex/portal reload from forcing sign-in when the user still has a valid session.
- **hypothesis** — If OmniDex idle/Max-Age matches portal (14d), HTML 200 responses flush the sliding session cookie, and `/api/u/auth/me` re-issues the portal cookie Max-Age, then a Tailscale HTTPS reload stays signed in without breaking real 401 logout.
- **metric** — reload_stays_signed_in; baseline OmniDex 30m idle + HTML reload no Max-Age refresh; target 14d + cookie refresh on HTML/me; guardrail real 401 still signs out
- **change** — OmniDex idle/Max-Age 14d; HTML 200 flushes sliding cookie; portal `/api/u/auth/me` re-issues Max-Age; deployed + web restarted on Pi
- **evidence** — pass — Max-Age=1209600 on OmniDex+portal; me reload 200; GET `/` stays app
- **results** — `attempts/portal-session-empty-jobs/omnidex-ttl-14d-2026-12-04-cursor:grok47.md` section Results
- **documents** — `attempts/portal-session-empty-jobs/omnidex-ttl-14d-2026-12-04-cursor:grok47.md`

## Claims (close)

- `2026-12-04T10:51:14Z` **closed** `cursor:grok47` node `omnidex-ttl-14d-2026-12-04-cursor:grok47` evidence `pass`

## Stopped

- 2026-12-04 — done — OmniDex+portal reload session durability met (14d sliding cookies); catalog speed still owned by blazing-fast audit

