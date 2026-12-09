# account-safety-2026-12-01-grok

- **owner** — cursor:grok-auth
- **status** — closed
- **parent** — none
- **type** — change
- **files** — dashboard/user_portal_db.py, dashboard/test_portal_account_safety.py
- **since** — 2026-12-01T12:21-05:00

## Intent

Portal accounts reject duplicate emails that differ only by case or surrounding space, refuse short passwords, lock an email in the database after repeated failed logins, and drop expired sessions on lookup.

## Hypothesis

If `user_portal_db` stores emails trimmed and lowercased, rejects passwords under 10 characters while keeping scrypt, records login failures in SQLite (8 failures / 15 minutes, cleared on success), and treats sessions as expired after 14 days on lookup (deleting expired rows), then `dashboard/test_portal_account_safety.py` passes and `dashboard/test_portal_unified.py` stays green, without storing plaintext passwords.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — pytest failures on the two portal auth suites
- **baseline** — password floor is 8 characters; no `login_failures` table; session TTL is 7 days
- **target** — 0 failures; new safety tests pass (case-unique email, min length 10, scrypt, DB lockout survives a fresh connection, success clears failures, expired sessions deleted)
- **guardrail** — never submit, never CAPTCHA, never guess EEO, dummy autofill only; existing `register_user` / `authenticate_user` / `resolve_session` callers keep working; passwords stay scrypt hashes
- **repeat** — `.venv/bin/python -m pytest -q dashboard/test_portal_account_safety.py dashboard/test_portal_unified.py`

## Change

Canonical email (trim, lowercase, case-insensitive lookup). Password minimum raised from 8 to 10; hashes stay scrypt. Failed logins are rows in `login_failures` (8 within 15 minutes, cleared on success, not reset by process restart). Session TTL is 14 days; lookup rejects expired tokens and deletes expired rows.

## Evidence

Verdict: pass. pytest failures 8-char floor / no lockout table / 7-day TTL → 0 (target 0). Guardrail: held.

## Results (immutable)

`.venv/bin/python -m pytest -q dashboard/test_portal_account_safety.py dashboard/test_portal_unified.py` → 14 passed, exit 0, 3.99s. Unified suite included; no mid-edit rerun required. Dummy emails only.

## Addendum
