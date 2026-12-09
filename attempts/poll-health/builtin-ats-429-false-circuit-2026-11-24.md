# builtin-ats-429-false-circuit-2026-11-24

## Change

`builtin_error_is_blocker`: ignore `ats json fetch failed` + 429; require Built In–specific 429 markers.

Pi: cleared `circuit_open_until` / `circuit_reason` on builtin; rsync `poll_units.py`; SIGTERM poll child.

## Results

**Verdict:** pass

- Before: circuit until `2026-11-24T21:21:48Z`, reason ATS Workday 429, UI ~1h stale.
- After: circuit `null`; `scrape_builtin` started within seconds of recycle; health 200.
- Test: `pytest scripts/test_poll_units.py -k builtin_blocker` 2 passed.