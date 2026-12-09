# measure-all-sources-2026-11-24-poll

## Results

**Command:** SSH Pi `logs/continuous_poll_state.json` + `enabled_poll_sources()`

**Verdict:** pass

- 25 source records; **23 enabled** in poll map (`adzuna`, `internshala` OFF by dashboard map; India region off).
- **builtin:** last_ok ~85m; `circuit_open_until` 21:21Z with reason Workday **ATS JSON 429** (false blocker; successful tick at 15:21 outcome `changed`).
- **workable:** due, last_ok ~194m — only stalled **on-map** source besides builtin circuit.
- No stuck 429 backoff on feeds/scouts besides builtin circuit.