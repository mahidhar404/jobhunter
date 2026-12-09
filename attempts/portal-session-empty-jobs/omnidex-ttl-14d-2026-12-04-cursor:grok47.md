# omnidex-ttl-14d-2026-12-04-cursor:grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — session-boot-retry-2026-12-04-cursor:grok47
- **type** — change
- **files** — dashboard/dashboard_auth.py, dashboard/server.py, dashboard/http_static.py, dashboard/http_portal.py, dashboard/static/login.html, dashboard/test_dashboard_auth.py, dashboard/static/portal.html, dashboard/test_portal_b.py, TOOLS.md
- **since** — 2026-12-04T10:48:24Z

## Intent

Stop OmniDex/portal reload from forcing sign-in when the user still has a valid session.

## Hypothesis

If OmniDex idle/Max-Age matches portal (14d), HTML 200 responses flush the sliding session cookie, and `/api/u/auth/me` re-issues the portal cookie Max-Age, then a Tailscale HTTPS reload stays signed in without breaking real 401 logout.

Belief this fork changes (forks only): Prior node fixed portal.js fake-logout on 502; Yogesh still saw sign-in because OmniDex `jh_session` Max-Age/idle was 30 minutes and HTML reloads did not refresh Max-Age; portal cookie Max-Age was also never refreshed after login.

## Metric

- **name** — reload_stays_signed_in
- **baseline** — OmniDex `SESSION_IDLE_TIMEOUT_S=1800` (login.html said 30m); `/` without cookie serves login; portal DB sessions OK 14d but browser cookie Max-Age not refreshed on `/api/u/auth/me`
- **target** — OmniDex Max-Age/idle = 14d; authenticated HTML/JSON refresh Set-Cookie; portal `/api/u/auth/me` 200 re-sets `jh_portal_session` Max-Age=1209600; simulated reload with cookie → 200 authenticated
- **guardrail** — real missing/invalid cookie still 401 / login; never-submit; no secrets in attempts; Secure still only when HTTPS forwarded
- **repeat** — loopback login+me cookie probe on Pi; `curl` `/` with/without cookie; unit tests in `dashboard/test_dashboard_auth.py`

## Change

- `SESSION_IDLE_TIMEOUT_S` → `14 * 24 * 3600` in `dashboard_auth.py`
- Flush pending OmniDex session cookie on HTML 200 (`server._send_file`, `http_static._write_static`)
- Portal `/api/u/auth/me` re-issues `jh_portal_session` Max-Age on success
- login.html hint + TOOLS.md; portal.html cache-bust `session=me-cookie-refresh-1`
- Deployed to Pi staging; restarted `dashboard/server.py` under `jobhunter start`

## Evidence

pass. reload_stays_signed_in: baseline OmniDex 30m → target 14d Max-Age=1209600; portal me1/me2 200 auth True with Set-Cookie Max-Age=1209600 Secure; OmniDex GET `/` with valid cookie returns app (not login) + slides Set-Cookie. Guardrail: unauth `/` still login; unauth `/api/u/auth/me` 401. Tests: `test_dashboard_auth.py` + `test_portal_b.py` 42 passed.

## Results (immutable)

Pi probe 2026-12-04 (~10:50Z) after deploy+web restart (pid 2641604):

- `SESSION_IDLE_TIMEOUT_S=1209600` (14d)
- login.html: "Stays signed in for 14 days of activity"
- Portal login Set-Cookie: `jh_portal_session=…; HttpOnly; Path=/; SameSite=Lax; Max-Age=1209600; Secure`
- `/api/u/auth/me` x2 with cookie: status 200 authenticated true; each response Set-Cookie Max-Age=1209600 Secure
- DB throwaway user: live sessions with ~336h TTL left before cleanup
- OmniDex GET `/` + valid `jh_session`: 200, not login page, Set-Cookie Max-Age=1209600 Secure
- Prior portal.js `fetchPortalAuthMe` 401-only logout already on Pi (unchanged this node)
- `jobhunter-prod.service` unit absent; live stack is `python -m jobhunter start --roles web,poll,worker` (sessions survive that process restart because portal is SQLite + OmniDex HMAC key is password-derived, not ephemeral)

## Addendum
