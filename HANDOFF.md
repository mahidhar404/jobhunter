# HANDOFF — Mac Cursor retired (Sep 10, 2026)

**Read [`PROJECT_STATE.md`](PROJECT_STATE.md) first** (Mac `/Users/job/Projects/job-hunter` and Windows `C:\Users\yoges\job-hunter`). This file is a lean pointer only.

## Who owns what now

| Seat | Role |
|------|------|
| **Windows Remote-SSH Cursor** | Primary ops (prod disk, observe/ship, NativeStart/recover when needed) |
| **B1 Grokbot** | PartyRock / OmniDex product |
| **Mac Cursor** | **Retired** — coordination chat closed; Mac tree remains for git / fill client |

## Last Mac-chat arc (depth in PROJECT_STATE)

1. **Poll soak** — Sun Sep 6 → Thu Sep 10 SOAK; poll **On** (PID **298940** at last SOAK); VIP 304s healthy; **Built In still broken**; do not casually recycle. Branch `cursor/poll-lock-yield-cadence` @ `d8ecc65`.
2. **PartyRock** — v3 Real/Testing URLs; Windows `ChromePartyRock` `:18800`; never wipe profile; B1 owns product.
3. **SSH / Windows setup** — prod on `spiderman` NativeStart + `jobs.db`; Mac is edit + fill client; never dual-own `jobs.db` / `:8787`.
4. **Three-way alignment** — Mac docs ↔ Windows prod tree ↔ B1 PartyRock; land identical docs both places; commit only when Yogesh asks.

**Poll stays On.** Do not stop poll for docs or handoff.
