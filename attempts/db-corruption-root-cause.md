# data/jobs.db Repeated SQLite Corruption Root Cause

- **question** — Why did `data/jobs.db` on the Orange Pi corrupt 3 times in 7 days (2026-11-23, 2026-11-27, 2026-11-30), and what software/config hardening is proven needed?
- **success** — root cause proven across all 3 corrupt backups with repeatable forensic evidence, and any proven unsafe SQLite/config settings hardened with tests + live Pi `/api/system-health?fresh=1` HTTP 200, `integrity_ok: true`, green, score 100
- **guardrails** — never read secrets/PII (`.env`, `credentials.json`, `profile.json`, `web_keys.json`, cookies, `li_at`, `resumes/`, `listings/`); never submit, never CAPTCHA, never guess EEO, dummy autofill only; do not touch autofill/fastfill/PartyRock; no commits/push/whole-dashboard rsync; backup Pi files before overwrite; restart `jobhunter-prod` at most once
- **status** — done

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`. Node body: copy `attempts/_NODE_TEMPLATE.md`.

## Claims

Append-only. Do not edit a line. The latest line for a node wins. A node is open when that line is **open**. Create the node file before the `open` line. At close, the owner fills their own node block and appends a matching `closed` line.

- `2026-11-30T15:54-05:00` **open** `cursor:db` node `audit-2026-11-30-cursor-db` parent `none` files: `none`
- `2026-11-30T15:55-05:00` **closed** `cursor:db` node `audit-2026-11-30-cursor-db` evidence `pass`
- `2026-11-30T15:56-05:00` **open** `cursor:db` node `harden-sqlite-pragmas-2026-11-30-cursor-db` parent `audit-2026-11-30-cursor-db` files: `scripts/jobs_db.py`, `scripts/test_jobs_db.py`
- `2026-11-30T16:00-05:00` **closed** `cursor:db` node `harden-sqlite-pragmas-2026-11-30-cursor-db` evidence `pass`

## audit-2026-11-30-cursor-db

- **status** — closed
- **owner** — cursor:db
- **files** — none
- **parent** — none
- **type** — measure
- **intent** — Identify the root cause(s) of the three `data/jobs.db` SQLite corruptions on the Orange Pi (2026-11-23, 2026-11-27, 2026-11-30).
- **hypothesis** — Inspecting Pi boots, dmesg, mmcblk1 sysfs/diskstats, ext4 mount options, systemd unit/journals, raw bytes of all three `data/jobs.db.corrupt-*` backups, and all repo SQLite code will attribute hardware vs software causes with repeatable evidence.
- **metric** — root-cause attribution across all 3 corrupt backups + Pi hardware/OS audit + SQLite code audit; baseline unknown; target complete forensic attribution; guardrail read-only
- **change** — none
- **evidence** — pass. Primary cause is hardware/storage: all 3 corrupt backups (`11-23` pages 107010–107012, `11-27` page 49668, `11-30` page 73220) have 4 KiB pages overwritten with identical Phison microSD (`SD128`, `manfid=0x27`) internal FTL L2P mapping tables (`(u16_be page 0..2429, u16_be block)`), including `11-30` with zero reboot/OOM/SIGKILL, alongside 409 GB written in 3.5d (~116 GB/d), 47 `4020000.sdmmc` DMA timeouts, 3 unclean power-loss reboots (`11-23`, `11-26`, `11-27`), and ext4 `journal_data_writeback,commit=120`. Software risk factors found: `scripts/jobs_db.py` sets `PRAGMA mmap_size=67108864` (64 MiB) and `PRAGMA synchronous=NORMAL`.
- **results** — `attempts/db-corruption-root-cause/audit-2026-11-30-cursor-db.md` section Results
- **documents** — `attempts/db-corruption-root-cause/audit-2026-11-30-cursor-db.md`

## harden-sqlite-pragmas-2026-11-30-cursor-db

- **status** — closed
- **owner** — cursor:db
- **files** — `scripts/jobs_db.py`, `scripts/test_jobs_db.py`
- **parent** — audit-2026-11-30-cursor-db
- **type** — change
- **intent** — Harden `scripts/jobs_db.py` SQLite connection PRAGMAs against crash/power-loss and I/O-fault corruption by defaulting `mmap_size` to `0` and `synchronous` to `FULL`.
- **hypothesis** — If `scripts/jobs_db.py` defaults `PRAGMA mmap_size=0` and `PRAGMA synchronous=FULL` (with safe env overrides disallowing `OFF`), then connections report `synchronous=2` and `mmap_size=0`, pytest passes, and live Pi `/api/system-health?fresh=1` stays HTTP 200, green, score 100, `integrity_ok: true`.
- **metric** — `PRAGMA synchronous` (baseline 1 -> target 2), `PRAGMA mmap_size` (baseline 67108864 -> target 0), pytest pass count, live Pi health HTTP 200 / green / score 100 / `integrity_ok: true`; guardrail backup Pi file, <=1 restart, PLAYBOOK rules
- **change** — Defaulted `PRAGMA mmap_size=0` and `PRAGMA synchronous=FULL` (rejecting `OFF`) in `scripts/jobs_db.py`, added 3 unit tests in `scripts/test_jobs_db.py`, deployed to Pi with timestamped backups, restarted `jobhunter-prod` once.
- **evidence** — pass. `synchronous` 1 → 2 (`FULL`), `mmap_size` 67108864 → 0 (RW & RO); local pytest 63 passed, Pi unittest 21 passed; Pi `/api/system-health?fresh=1` HTTP 200, `green`, score 100, `integrity_ok: true`, `warns=[]`, `NRestarts=0`.
- **results** — `attempts/db-corruption-root-cause/harden-sqlite-pragmas-2026-11-30-cursor-db.md` section Results
- **documents** — `attempts/db-corruption-root-cause/harden-sqlite-pragmas-2026-11-30-cursor-db.md`

## Stopped

- 2026-11-30 — done — rule 1 (root cause proven across all 3 corrupt backups + unsafe SQLite PRAGMAs hardened, tested, deployed, and Pi health verified HTTP 200 / green / score 100 / `integrity_ok: true`; remaining SD card replacement and ext4/UPS actions require human action) — `synchronous=2`, `mmap_size=0`, Pi score 100, `integrity_ok: true`
