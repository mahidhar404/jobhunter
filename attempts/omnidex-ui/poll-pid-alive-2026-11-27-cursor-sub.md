# poll-pid-alive-2026-11-27-cursor-sub

- **owner** — cursor:sub
- **status** — open
- **parent** — poll-state-path-2026-11-27-cursor-sub
- **type** — change
- **files** — dashboard/poll_supervisor.py, dashboard/test_system_health.py
- **since** — 2026-11-27T04:58-05:00

## Intent

`continuous_poll_status(schedule_heal=False)` must not NameError on `_pid_is_alive` when system_health imports poll_supervisor without server adoption.

## Hypothesis

Module-level `_pid_is_alive`, orchestrator imports, and `_catchup_active` on poll_supervisor make standalone status return a dict without `error` containing `_pid_is_alive`.

## Metric

- **baseline** — Pi `sections.service.continuous_poll.error` = `name '_pid_is_alive' is not defined`
- **target** — no `_pid_is_alive` in response; HTTP 200 integrity_ok true
- **repeat** — subprocess test; `curl …/api/system-health?fresh=1`

## Change

poll_supervisor standalone helpers + regression test; Pi deploy.

## Evidence

pass. Mac subprocess `continuous_poll_status` without server; Pi post-restart fresh health.

## Results (immutable)

**Before:** `sections.service.continuous_poll` = `{"error": "name '_pid_is_alive' is not defined"}` on Pi fresh health.

**After deploy + `systemctl --user restart jobhunter-prod`:** GET `/api/system-health?fresh=1` → 200, integrity_ok true, score 95, `continuous_poll.running` true, no `error` field, `_pid_is_alive` absent from payload.

**Change:** `poll_supervisor._pid_is_alive`, orchestrator/pause imports, `_catchup_active`, `now_iso`, `_discovery_running_blocks_poll` / `is_session_running` delegates; `test_continuous_poll_status_without_server_adoption`.