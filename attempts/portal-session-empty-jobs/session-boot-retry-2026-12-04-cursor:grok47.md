# session-boot-retry-2026-12-04-cursor:grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — none
- **type** — change
- **files** — dashboard/static/portal.js
- **since** — 2026-12-04T05:19:40Z

## Intent

Stop treating transient `/api/u/auth/me` failures during web restarts as a portal logout.

## Hypothesis

If boot retries non-401 `/api/u/auth/me` failures and only shows the sign-in view on 401, then hard-reload during a brief web outage keeps the portal session instead of forcing login, without changing catalog payload size.

Belief this fork changes (forks only): n/a — root

## Metric

- **name** — boot_fake_logout
- **baseline** — non-401 `/api/u/auth/me` (or fetch network error) → `clearPortalSnapshots` + `showAuthView` (observed in portal.js boot; Pi had many SIGTERM restarts tonight; Tailscale `/portal` returned 502 while 8788 was down)
- **target** — non-401 → retry with backoff; `showAuthView` / snapshot clear only on 401
- **guardrail** — real 401 still signs out; no catalog perf changes; never-submit / no real PII in attempts
- **repeat** — read `boot()` / `fetchPortalAuthMe` in `dashboard/static/portal.js`; Pi: `data/jobs.db` discovered≈8049, authenticated `/api/u/catalog?region=all` count≈8104

## Change

`dashboard/static/portal.js`: added `fetchPortalAuthMe` with exponential backoff; `boot()` only clears snapshots / `showAuthView` on 401; on transient failures schedules retry in 5s without wiping session. Deployed same file to Pi staging static path (no service restart). Catalog speed not touched.

## Evidence

pass. boot_fake_logout: baseline fake-logout on non-401 → target code path only unauth→sign-in (transient retries). Guardrail held: no catalog/filter-drawer edits; dummy probe user cleaned from user_portal.db.

## Results (immutable)

Pi measure (before fix):
- `data/jobs.db` statuses: discovered≈8049, deleted≈39299, applied≈57; root `jobs.db` is 0-byte stub (real DB is `data/jobs.db`).
- Authenticated throwaway portal session: `GET /api/u/catalog?region=all` → 200, count≈8104, gzip≈1.1MB via Tailscale.
- Portal sessions are SQLite `user_sessions` (14d TTL), not HMAC process secret — secret rotation is not the portal logout cause.
- Web role SIGTERM-restarted many times tonight; while 8788 was down, Tailscale `/portal` and `/api/u/*` returned 502.
- Old `boot()` mapped any `!r.ok` and fetch `.catch` to `showAuthView()` — that is the sign-in-on-reload root cause during restarts.
- Empty Open after re-auth was transient (Yogesh confirmed jobs load; catalog API was never empty). Speed owned by sibling.

Code check after change: Pi `portal.js` contains `fetchPortalAuthMe` and `kind === "transient"` retry path.

## Addendum
