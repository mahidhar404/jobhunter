# security-headers-2026-12-01-grok

- **owner** — cursor:grok-sec
- **status** — closed
- **parent** — none
- **type** — change
- **files** — dashboard/server.py, dashboard/dashboard_auth.py, dashboard/test_security_headers.py
- **since** — 2026-12-01T12:17-05:00

## Intent

Every dashboard HTTP response carries company security headers, and session cookies are HttpOnly, SameSite=Lax, and Secure only on HTTPS.

## Hypothesis

If `dashboard_auth.security_headers` is applied from `Handler.end_headers` and session cookies are built by `format_session_cookie`, then the four security headers are present on responses and cookies gain Secure only when the request is HTTPS, without failing the auth, route-matrix, or HTTP route tests.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — pytest failures on the four named dashboard suites
- **baseline** — this node is the baseline (headers absent before the change)
- **target** — 0 failures; security-header assertions pass
- **guardrail** — route authorization unchanged; no submit, CAPTCHA, EEO, or real autofill PII
- **repeat** — `.venv/bin/python -m pytest -q dashboard/test_security_headers.py dashboard/test_dashboard_auth.py dashboard/test_route_auth_matrix.py dashboard/test_http_routes.py`

## Change

`dashboard_auth.security_headers` plus `Handler.end_headers`. HTML inline scripts get a process-stable nonce. Session cookies go through `format_session_cookie` (Secure only when `X-Forwarded-Proto: https` or `X-Forwarded-Ssl: on`).

## Evidence

pass. pytest failures 0 (target 0). Guardrail: held (auth, route matrix, HTTP routes still green).

Verdict: pass. pytest failures unknown/absent headers → 0 failed, 75 passed (target 0). Guardrail: held.

## Results (immutable)

`.venv/bin/python -m pytest -q dashboard/test_security_headers.py dashboard/test_dashboard_auth.py dashboard/test_route_auth_matrix.py dashboard/test_http_routes.py` → `75 passed in 1.12s`.

style-src includes `'unsafe-inline'` (page `<style>` blocks and `style=""`). script-src uses a nonce, not `'unsafe-inline'`. `script-src-attr 'unsafe-inline'` keeps OmniDex `onclick` handlers. Fonts: fonts.googleapis.com / fonts.gstatic.com. pdf.js: cdn.jsdelivr.net.

## Addendum
