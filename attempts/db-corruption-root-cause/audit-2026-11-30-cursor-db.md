# audit-2026-11-30-cursor-db

- **owner** — cursor:db
- **status** — closed
- **parent** — none
- **type** — measure
- **files** — none
- **since** — 2026-11-30T15:54-05:00

## Intent

Identify the root cause(s) of the three `data/jobs.db` SQLite corruptions on the Orange Pi (2026-11-23, 2026-11-27, 2026-11-30) across Pi hardware/power/storage and repo SQLite/process/systemd code.

## Hypothesis

If we inspect Pi boots, `dmesg`, `mmcblk1` sysfs/diskstats, ext4 mount options, systemd unit/journals, raw bytes of all three `data/jobs.db.corrupt-*` backups, and all SQLite PRAGMA/connection/process/backup paths in the repo, then we will determine whether hardware/storage, software/config, or both caused the corruptions with repeatable forensic evidence, without touching live data or PLAYBOOK guardrails.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — root-cause attribution across all 3 corrupt backups (exact byte signatures, Pi boot/mmc/diskstats evidence, SQLite PRAGMA/lock/fork/backup audit)
- **baseline** — this node is the baseline (3 corruptions in 7 days, cause unknown)
- **target** — all 3 corrupt backups hex-audited + Pi hardware/OS logs audited + full SQLite code audit completed
- **guardrail** — read-only investigation; never read secrets/PII; never touch autofill/fastfill/PartyRock; live Pi `/api/system-health?fresh=1` remains HTTP 200, `integrity_ok: true`, score 100
- **repeat** — SSH read-only Python page/sector scan on Pi `data/jobs.db.corrupt-*` + `dmesg -T` + `tune2fs -l /dev/mmcblk1p1` + `/proc/diskstats` + `grep -n PRAGMA scripts/jobs_db.py`

## Change

none

## Evidence

Verdict: pass. All 3 corrupt backups (`11-23`, `11-27`, `11-30`) share an identical hardware/storage FTL corruption signature, plus 2 unsafe SQLite PRAGMAs (`mmap_size=67108864`, `synchronous=NORMAL`) widen crash/power-loss exposure. Guardrail: held (read-only; Pi health 200 / green / score 100 / `integrity_ok: true`).

## Results (immutable)

### 1. Smoking-gun forensic signature across ALL THREE corrupt backups (Pi read-only)

Every single corruption overwrote 4 KiB SQLite database page(s) with **4-byte big-endian `(u16_page_in_block, u16_physical_block)` FTL L2P (Logical-to-Physical) mapping table entries** (`page_in_block` incrementing `+1` up to `0x097d = 2429` then wrapping to `0x0000` in the next physical block, with scattered single-entry overrides pointing to newer write blocks):

1. **`data/jobs.db.corrupt-20261123T151355Z`** (467,116,032 B, 114,042 pages):
   - **Pages `107010`, `107011`, `107012`** (3 consecutive 4 KiB pages = 12 KiB) overwritten with `(0x0017..0x0956, block 0x01af..0x0314)` FTL L2P table entries (e.g., `093601e1 093701e1 093801e1...`, `070c01e2 070d01e2...`, `066201df 066301df...`, `015001f0 015101f0...`).
   - Preceded by an **unclean reboot** at `2026-11-23T15:00:02Z` (13 min before repair backup).
2. **`data/jobs.db.corrupt-20261127T081830Z`** (310,685,696 B, 75,851 pages):
   - **Page `49668`** (`Tree 45893`, `jobs` B-tree, `btreeInitPage() returns error code 11`) overwritten with `(0x07df, 0x0097)..(0x097d, 0x0097)` wrapping at entry 415 (`@1660`, `0x097e = 2430` pages/block) to `(0x0000, 0x00a0)..(0x0260, 0x00a0)`.
   - Preceded by **two unclean reboots**: `2026-11-26T13:00:21Z` (~2 min after `jobs max created_at = 2026-11-26T12:58:29Z`) and `2026-11-27T06:00:35Z`.
3. **`data/jobs.db.corrupt-20261130T202845Z`** (362,897,408 B, 88,598 pages):
   - **Page `73220`** (overflow page 2 of `work_queue` row `12862`, `amazon-sr-software-development-engineer-amazon-quick`, written **`2026-11-29T03:40Z`** between rows 12861 `03:40:06Z` and 12863 `03:40:20Z`) overwritten with `(0x03fd, 0x0369)..(0x0959, 0x0369)` plus remapped LBA runs in block `0x035c`. Its first 4 bytes (`0x03fd0369 = 66913129`) became the invalid next-overflow page pointer (`Tree 11 page 70246 cell 2: invalid page number 66913129`).
   - **Occurred with ZERO reboot, ZERO OOM, ZERO `SIGKILL`** (Pi uptime 3d 14h since `2026-11-27T06:00:35Z`, `NRestarts=0`).
4. Current live `data/jobs.db` (372 MiB) and `data/http_cache.db` (2.8 MiB): **0 hits** on the FTL pattern scan, both `PRAGMA quick_check` = `ok`.

### 2. Pi Hardware, Storage, Boots, Thermal, Memory

- **Storage device:** `/dev/mmcblk1` (`mmc1:0001` on `4020000.sdmmc`, driver `sunxi-mmc`, Orange Pi Zero 3W, kernel `6.6.98-vendor-sun60iw2`):
  - Consumer microSDXC card: `type=SD`, `name=SD128`, `manfid=0x000027` (**Phison**), `oemid=0x5048` (`"PH"`), `date=05/2026`, `cid=2750485344313238607a6d860401a517`.
  - Volatile `write_cache`: `write back`.
  - Bus mode: UHS-I **SDR104** at `150000000 Hz` (`1.80 V`).
- **SD controller DMA timeouts:** `sunxi_mmc_host-4020000.sdmmc` (which hosts `mmcblk1`) performs hourly retuning (`opcode=19`) and logged **`47` occurrences of `[ERR]: wait dma hold bit clear timeout`** over 3.5 days (including `2026-11-29 03:04:13` and `04:05:24`, bracketing row 12862).
- **Extreme microSD write load:** `/proc/diskstats` shows **`799,790,200` sectors written = 409.5 GB in 3.5 days (~116 GB/day)** on `mmcblk1`. `tune2fs -l /dev/mmcblk1p1` reports `Lifetime writes: 817 GB` (updates on unmount/sync).
- **Filesystem mount options:** `/etc/fstab` mounts `/` as `ext4 (rw,relatime,errors=remount-ro,commit=120)` with ext4 default mount option **`journal_data_writeback`** (seen in `tune2fs -l` and `kern.log`: `mounted ... with writeback data mode`).
- **Unclean reboots:** `/var/log.hdd/kern.log.1` + `/var/log.hdd/syslog.1` show **3 abrupt power-loss/watchdog reboots** (`2026-11-23T15:00:02Z`, `2026-11-26T13:00:21Z`, `2026-11-27T06:00:35Z`) with no preceding `systemd-shutdown` and clock restored to `fake-hwclock` `:00`.
- **Ruled out:** No OOM kills in syslog/kern.log/dmesg (`Mem 6.1/11 GiB`, `5.5 GiB` available, `Swap 220 MiB/5.8 GiB`), no disk-full (`13G/114G`, `12%` used, `100G` free), no kernel `EXT4-fs error` or `I/O error` (silent FTL corruption returns valid bus CRC), thermals `65–75°C`.

### 3. Software / SQLite / Systemd Code Audit

- **Unsafe PRAGMAs in `scripts/jobs_db.py`** (identical sha256 `3dbf222d...` on Mac and Pi):
  1. `PRAGMA mmap_size=67108864` (64 MiB, line 49 & 83) applied to every read and write connection on multi-process WAL — SQLite explicitly warns `mmap_size > 0` increases corruption/SIGBUS risk on I/O errors and crashes.
  2. `PRAGMA synchronous=NORMAL` (line 421) — in WAL mode on ext4 `journal_data_writeback,commit=120` + SD `write_cache=write back`, skips `fsync` on transaction commits, widening power-loss corruption/durability risk.
- **Safe / ruled out:**
  - `os.fork()` / fork multiprocessing: none (`scripts/scout.py` explicitly uses `multiprocessing.get_context("spawn")`).
  - Unsafe live copies/deletes of `jobs.db*`: none (no user/root crontab entries, no user systemd timers, `jobs_lock.py` only copies legacy `jobs.json`, `listing_retention.py` only runs `PRAGMA wal_checkpoint(PASSIVE/TRUNCATE)`).
  - `jobhunter-prod.service`: `TimeoutStopUSec=1min 30s`, `KillMode=control-group`, `KillSignal=15`, `NRestarts=0`. (`jobhunter/supervisor.py` waits 8s before `proc.kill()`, which SIGKILLed `worker` once during manual stop at `2026-11-30T20:28:43Z`, after corruption already existed; SIGKILL in WAL mode rolls back cleanly and cannot inject FTL L2P tables.)
  - `jobhunter/queue.py`: uses `BEGIN IMMEDIATE` / `COMMIT` via `jobs_db.connect()`.
- **Baseline live Pi health:** `GET /api/system-health?fresh=1` HTTP 200, `status: green`, `score: 100`, `integrity_ok: true`, `total_rows: 41372`, `fts.lag: 0`.

## Addendum
