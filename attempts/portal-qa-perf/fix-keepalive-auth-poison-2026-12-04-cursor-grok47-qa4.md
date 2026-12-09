# fix-keepalive-auth-poison-2026-12-04-cursor-grok47-qa4

- **owner** — cursor:grok47-qa4
- **status** — closed
- **parent** — measure-blaze1-smoke-2026-12-04-cursor-grok47-qa4
- **type** — change
- **files** — dashboard/http_portal.py, dashboard/server.py, dashboard/portal_standalone.py, dashboard/test_portal_account_safety.py
- **since** — 2026-12-04T07:17:52-05:00

## Intent

Stop HTTP/1.1 keep-alive from leaking the previous request's portal user across Cookie changes on the same connection.

## Hypothesis

If `get_portal_user` memo is keyed by the current session cookie (and cleared each `handle_one_request`), then a keep-alive sequence auth → empty Cookie → bogus Cookie returns 401 for the unauthenticated calls without breaking per-request memo or never-submit rules.

Belief this fork changes: measure assumed handler `_cached_portal_user` was request-scoped; HTTP/1.1 keep-alive reused the handler and poisoned auth for Tailscale Serve multiplexed clients.

## Metric

- **name** — keepalive_auth_isolation
- **baseline** — loopback keep-alive: auth 200 then empty/bogus Cookie still 200 same user (poison)
- **target** — auth 200 then empty/bogus Cookie → 401; unit test pass; fresh connection still 401
- **guardrail** — never-submit; no secrets in tests; do not regress blaze-2 stamps
- **repeat** — `pytest dashboard/test_portal_account_safety.py -q`; Pi curl `--http1.1` auth then empty Cookie on one connection

## Change

`get_portal_user` memo keyed by raw cookie (`_cached_portal_token`); `clear_portal_user_request_cache` at each `Handler.handle_one_request` (server + portal_standalone); logout paths use clearer; unit test in `test_portal_account_safety.py`. Surgical Pi deploy of the four files + web restart.

## Evidence

pass. keepalive_auth_isolation: Pi loopback keep-alive r1=200 → r2=401 → r3=401; Tailscale unauth `/api/u/auth/me` 401; `pytest dashboard/test_portal_account_safety.py` 5 passed. Guardrail: held.

## Results (immutable)

Before fix (loopback keep-alive one TCP): auth 200 → empty Cookie 200 same user → bogus Cookie 200 same user; fresh TCP 401. Serve unauth returned another user's `auth/me` / jobs / state.

After deploy (`started_at` 2026-12-04T12:18:34Z):

```
r1=200
r2=401
r3=401
ts=401  # Tailscale unauth /api/u/auth/me
```

`pytest dashboard/test_portal_account_safety.py -q` → 5 passed (includes `test_keepalive_handler_does_not_poison_portal_user_across_cookies`).

Throwaway user cleaned after verify.

## Addendum
