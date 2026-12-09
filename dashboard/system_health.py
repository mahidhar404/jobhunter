"""Fast aggregate health snapshot for GET /api/system-health.

Never calls load_all_as_dict or full-store hydration. SQL uses readonly hot
connects with short busy timeouts. Expensive file reads are mtime/size keyed.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
import statistics
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parent.parent

_SQLITE_BUSY_MS = 200
_JSON_PARSE_MAX_BYTES = 512_000
_LOG_TAIL_BYTES = 400_000
_HEALTH_CACHE_TTL_S = 8.0
_LISTINGS_CACHE_TTL_S = 60.0
_HEALTH_CACHE: dict[str, Any] = {"mono": 0.0, "payload": None}
_POLL_STATE_CACHE: dict[str, Any] = {"key": None, "sources": {}, "meta": {}}
_BLOCKED_COUNT_CACHE: dict[str, Any] = {"key": None, "data": {}}
_LISTINGS_CACHE: dict[str, Any] = {"mono": 0.0, "data": None}

_RE_MERGE_DONE = re.compile(r"done \(total ([\d.]+)s\)")
_RE_SLIM_REPLAY = re.compile(
    r"slim-rev replay\b.*?(\d+\.\d+)s", re.IGNORECASE
)
_RE_URL_REPLAY = re.compile(
    r"url-keys replay\b.*?(\d+\.\d+)ms", re.IGNORECASE
)
_RE_URL_SCANNED = re.compile(
    r"url-keys scanned\b.*?(\d+\.\d+)s", re.IGNORECASE
)
_RE_MERGE_WRITER_OK = re.compile(
    r"merge writer .+ ok\b", re.IGNORECASE
)
_RE_MERGE_WRITER_ERR = re.compile(
    r"merge writer .+ error\b", re.IGNORECASE
)
_RE_MALFORMED_DB = re.compile(
    r"database disk image is malformed", re.IGNORECASE
)
_RE_MERGE_FAIL = re.compile(r"merge_ok\s*=\s*false", re.IGNORECASE)
_RE_PRUNE = re.compile(r"\bpruned\b", re.IGNORECASE)
_INTEGRITY_CACHE: dict[str, Any] = {
    "mono": 0.0,
    "wall": 0.0,
    "data": None,
    "fingerprint": None,
    "loaded": False,
}
_INTEGRITY_CACHE_TTL_S = 300.0
_INTEGRITY_LOCK_ATTEMPTS = 3
_INTEGRITY_LOCK_SLEEP_S = 0.08
_INTEGRITY_BG_ENABLED = True
_INTEGRITY_DISK_PATH: Path | None = None
_INTEGRITY_LOCK = threading.Lock()
_INTEGRITY_CHECK_LOCK = threading.Lock()
_integrity_bg_guard = threading.Lock()
_integrity_bg_started = False


def _sqlite_lockish_message(msg: str | None) -> bool:
    low = str(msg or "").lower()
    return (
        "database is locked" in low
        or "database is busy" in low
        or "sqlite_busy" in low
    )


def _sqlite_lockish_error(exc: BaseException) -> bool:
    if isinstance(exc, sqlite3.OperationalError) and exc.sqlite_errorcode == sqlite3.SQLITE_BUSY:
        return True
    return _sqlite_lockish_message(str(exc))

_HIGH_VOLUME_POLL_SOURCE_IDS = frozenset(
    {
        "builtin",
        "indeed",
        "linkedin",
        "adzuna_us",
        "adzuna",
        "greenhouse",
        "lever",
        "ashby",
    }
)
# Poll catalog ids that differ from jobs.source (Pi: all other enabled ids match DB source exactly).
_POLL_ID_DB_SOURCE_ALIASES: dict[str, str] = {
    "adzuna_us": "adzuna",
    # Poll catalog id matches jobs.source; India/US indeed share ``indeed``.
}
_INDIA_POLL_SOURCE_IDS = frozenset({"internshala", "expresskaam_in", "adzuna"})
_COMPANION_SYSTEMD_UNITS = (
    "jobhunter-prod.service",
    "jobhunter-xvfb99.service",
    "jobhunter-x11vnc.service",
    "jobhunter-linkedin-chrome.service",
)
_SPARSE_POLL_INTERVAL_S = 14_400
_POLL_INFLOW_WINDOW_H = 6
_WORK_QUEUE_ERROR_WINDOW_H = 6


def _iso_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _socket_reachable(host: str, port: int, *, timeout_s: float = 0.45) -> bool:
    import socket

    try:
        with socket.create_connection((host, int(port)), timeout=timeout_s):
            return True
    except OSError:
        return False


def _user_systemd_unit(unit: str) -> dict[str, Any]:
    """User-scoped systemd unit snapshot (no sudo). Missing units are optional."""
    out: dict[str, Any] = {
        "unit": unit,
        "optional": unit != "jobhunter-prod.service",
    }
    try:
        proc = subprocess.run(
            ["systemctl", "--user", "is-active", unit],
            capture_output=True,
            text=True,
            timeout=2.5,
        )
        out["active"] = (proc.stdout or "").strip() or "unknown"
        out["active_ok"] = proc.returncode == 0
    except Exception as e:
        out["active"] = "unknown"
        out["error"] = str(e)[:120]
        return out
    try:
        show = subprocess.run(
            [
                "systemctl",
                "--user",
                "show",
                unit,
                "-p",
                "ActiveState",
                "-p",
                "SubState",
                "-p",
                "MainPID",
                "--value",
            ],
            capture_output=True,
            text=True,
            timeout=2.5,
        )
        lines = [ln.strip() for ln in (show.stdout or "").splitlines() if ln.strip()]
        if len(lines) >= 1:
            out["active_state"] = lines[0]
        if len(lines) >= 2:
            out["sub_state"] = lines[1]
        if len(lines) >= 3:
            try:
                out["main_pid"] = int(lines[2] or 0) or None
            except ValueError:
                out["main_pid"] = None
    except Exception:
        pass
    return out


def _parse_systemctl_show(text: str) -> dict[str, dict[str, str]]:
    """Split `systemctl show` Key=value blocks (one unit per blank line)."""
    blocks: list[dict[str, str]] = []
    cur: dict[str, str] = {}
    for line in text.splitlines():
        if not line.strip():
            if cur:
                blocks.append(cur)
                cur = {}
            continue
        if "=" not in line:
            continue
        key, val = line.split("=", 1)
        cur[key.strip()] = val.strip()
    if cur:
        blocks.append(cur)
    out: dict[str, dict[str, str]] = {}
    for block in blocks:
        ident = block.get("Id") or ""
        if ident:
            out[ident] = block
    return out


def _companion_units() -> list[dict[str, Any]]:
    """One `systemctl show` for every companion unit."""
    units = list(_COMPANION_SYSTEMD_UNITS)
    try:
        proc = subprocess.run(
            [
                "systemctl",
                "--user",
                "show",
                *units,
                "-p",
                "Id",
                "-p",
                "ActiveState",
                "-p",
                "SubState",
                "-p",
                "MainPID",
            ],
            capture_output=True,
            text=True,
            timeout=3.0,
        )
    except Exception:
        return [_user_systemd_unit(unit) for unit in units]
    parsed = _parse_systemctl_show(proc.stdout or "")
    if len(parsed) < len(units):
        return [_user_systemd_unit(unit) for unit in units]
    out: list[dict[str, Any]] = []
    for unit in units:
        rec = parsed.get(unit) or {}
        state = (rec.get("ActiveState") or "unknown").strip() or "unknown"
        try:
            pid = int(rec.get("MainPID") or 0) or None
        except ValueError:
            pid = None
        out.append(
            {
                "unit": unit,
                "optional": unit != "jobhunter-prod.service",
                "active": state,
                "active_ok": state == "active",
                "active_state": state,
                "sub_state": rec.get("SubState"),
                "main_pid": pid,
            }
        )
    return out


def _discovery_settings_health() -> dict[str, Any]:
    settings_path = ROOT / "logs" / "discovery_settings.json"
    sources_path = ROOT / "logs" / "continuous_poll_sources.json"
    out: dict[str, Any] = {
        "settings_file": _file_stat(settings_path),
        "poll_sources_file": _file_stat(sources_path),
        "discover_us": True,
        "discover_india": False,
        "poll_sources_enabled": None,
        "poll_sources_total": None,
        "india_poll_sources_enabled": [],
        "india_poll_sources_off": [],
    }
    if settings_path.is_file():
        nbytes = int(out["settings_file"].get("bytes") or 0)
        if 0 < nbytes <= _JSON_PARSE_MAX_BYTES:
            try:
                raw = json.loads(settings_path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    out["discover_us"] = raw.get("discover_us", True) is not False
                    out["discover_india"] = bool(raw.get("discover_india"))
                    out["last_successful_discover_at"] = raw.get(
                        "last_successful_discover_at"
                    )
            except Exception as e:
                out["settings_error"] = str(e)[:120]
    enabled: dict[str, bool] = {}
    if sources_path.is_file():
        nbytes = int(out["poll_sources_file"].get("bytes") or 0)
        if 0 < nbytes <= _JSON_PARSE_MAX_BYTES:
            try:
                raw = json.loads(sources_path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    enabled = {str(k): bool(v) for k, v in raw.items()}
            except Exception as e:
                out["sources_error"] = str(e)[:120]
    if enabled:
        out["poll_sources_total"] = len(enabled)
        out["poll_sources_enabled"] = sum(1 for v in enabled.values() if v)
        for sid in _INDIA_POLL_SOURCE_IDS:
            if enabled.get(sid):
                out["india_poll_sources_enabled"].append(sid)
            else:
                out["india_poll_sources_off"].append(sid)
    return out


def _http_cache_stats() -> dict[str, Any]:
    path = ROOT / "data" / "http_cache.db"
    st = _file_stat(path)
    out: dict[str, Any] = {"path": str(path), **st, "rows": None}
    if not st.get("exists"):
        return out
    conn = None
    try:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=0.25)
        conn.execute(f"PRAGMA busy_timeout={int(_SQLITE_BUSY_MS)}")
        row = conn.execute("SELECT COUNT(*) AS n FROM http_cache").fetchone()
        out["rows"] = int(row[0]) if row else 0
        pending = conn.execute(
            "SELECT COUNT(*) AS n FROM http_cache WHERE pending_fingerprint IS NOT NULL"
        ).fetchone()
        out["pending_fingerprint"] = int(pending[0]) if pending else 0
    except Exception as e:
        out["error"] = str(e)[:120]
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
    return out


def _resolve_pipelines_summary() -> dict[str, Any]:
    out: dict[str, Any] = {}
    try:
        from jobhunter.linkedin_resolve_drain import drain_status_for_api

        out["linkedin_resolve_drain"] = drain_status_for_api()
    except Exception as e:
        out["linkedin_resolve_drain"] = {"error": str(e)[:120]}
    try:
        from jobhunter.desktop_chrome import desktop_chrome_enabled

        enabled = bool(desktop_chrome_enabled())
        cdp_port = 18801
        out["desktop_chrome"] = {
            "enabled": enabled,
            "cdp_port": cdp_port,
            "cdp_reachable": _socket_reachable("127.0.0.1", cdp_port) if enabled else False,
            "instance": (os.environ.get("JOBHUNTER_INSTANCE") or "").strip() or None,
        }
    except Exception as e:
        out["desktop_chrome"] = {"error": str(e)[:120]}
    return out


def _file_cache_key(path: Path) -> tuple[int, int] | None:
    try:
        st = path.stat()
        return (int(st.st_mtime_ns), int(st.st_size))
    except OSError:
        return None


def _parse_ts(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        raw = str(ts).strip()
        if raw.endswith("Z"):
            raw = raw[:-1] + "+00:00"
        dt = datetime.fromisoformat(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        return None


def _age_s(ts: str | None, *, now: datetime | None = None) -> float | None:
    dt = _parse_ts(ts)
    if dt is None:
        return None
    ref = now or datetime.now(timezone.utc)
    return max(0.0, (ref - dt).total_seconds())


def _file_stat(path: Path) -> dict[str, Any]:
    try:
        st = path.stat()
        return {
            "exists": True,
            "bytes": int(st.st_size),
            "mtime_iso": datetime.fromtimestamp(st.st_mtime, tz=timezone.utc).isoformat(),
        }
    except OSError:
        return {"exists": False, "bytes": 0, "mtime_iso": None}


def _read_tail_text(path: Path, *, max_bytes: int = _LOG_TAIL_BYTES) -> str:
    try:
        size = path.stat().st_size
    except OSError:
        return ""
    try:
        with open(path, "rb") as fh:
            start = max(0, size - max_bytes)
            fh.seek(start)
            data = fh.read()
        if start > 0:
            nl = data.find(b"\n")
            if nl >= 0:
                data = data[nl + 1 :]
        return data.decode("utf-8", errors="replace")
    except OSError:
        return ""


def _percentile(vals: list[float], pct: float) -> float | None:
    if not vals:
        return None
    if len(vals) == 1:
        return round(vals[0], 3)
    vals_sorted = sorted(vals)
    k = (len(vals_sorted) - 1) * pct
    f = int(k)
    c = min(f + 1, len(vals_sorted) - 1)
    if f == c:
        return round(vals_sorted[f], 3)
    return round(vals_sorted[f] + (vals_sorted[c] - vals_sorted[f]) * (k - f), 3)


def _watchdog_tail_text(
    tail: str, *, integrity_ok: bool
) -> tuple[str, dict[str, Any]]:
    """Slice poll-log tail for rollup penalties (post-recovery when DB is ok)."""
    meta: dict[str, Any] = {
        "watchdog_mode": "full_tail",
        "recovery_line": None,
    }
    if not tail:
        return tail, meta
    if not integrity_ok:
        return tail, meta
    lines = tail.split("\n")
    last_malformed_i = -1
    for i, line in enumerate(lines):
        if _RE_MALFORMED_DB.search(line):
            last_malformed_i = i
    if last_malformed_i < 0:
        meta["watchdog_mode"] = "no_malformed_in_tail"
        return tail, meta
    recovery_start: int | None = None
    for i in range(last_malformed_i + 1, len(lines)):
        if _RE_MERGE_WRITER_OK.search(lines[i]):
            recovery_start = i + 1
            meta["watchdog_mode"] = "post_recovery"
            meta["recovery_line"] = lines[i][:160]
            break
    if recovery_start is not None:
        return "\n".join(lines[recovery_start:]), meta
    start = last_malformed_i
    while start > 0:
        prev = lines[start - 1]
        prev_l = prev.lower()
        if _RE_MALFORMED_DB.search(prev) or (
            "merge writer" in prev_l and "fail" in prev_l
        ):
            start -= 1
        else:
            break
    meta["watchdog_mode"] = "active_incident"
    return "\n".join(lines[start:]), meta


def _finalize_ingest_watchdog(sections: dict[str, Any]) -> None:
    ingest = sections.get("ingest")
    if not isinstance(ingest, dict):
        return
    db = sections.get("database") or {}
    integrity_ok = db.get("integrity_ok") is True
    tail = ingest.get("_poll_log_tail_text")
    if not isinstance(tail, str):
        log_path = ROOT / "logs" / "jobhunter-poll.log"
        tail = _read_tail_text(log_path)
    wd_text, wd_meta = _watchdog_tail_text(tail, integrity_ok=integrity_ok)
    wd_stats = _parse_poll_log_tail(wd_text)
    poll_tail = ingest.get("poll_log_tail") if isinstance(ingest.get("poll_log_tail"), dict) else {}
    ingest["poll_log_watchdog"] = {
        **wd_meta,
        **wd_stats,
        "malformed_errors_tail": int(poll_tail.get("malformed_errors") or 0),
        "malformed_errors_recent": int(wd_stats.get("malformed_errors") or 0),
    }
    ingest["malformed_errors_watchdog"] = int(wd_stats.get("malformed_errors") or 0)
    ingest["merge_fail_lines_watchdog"] = int(wd_stats.get("merge_fail_lines") or 0)
    ingest["merge_writer_errors_watchdog"] = int(
        wd_stats.get("merge_writer_error_lines") or 0
    )


def _parse_poll_log_tail(tail: str) -> dict[str, Any]:
    merge_secs = [float(m.group(1)) for m in _RE_MERGE_DONE.finditer(tail)]
    replay_secs = [float(m.group(1)) for m in _RE_SLIM_REPLAY.finditer(tail)]
    url_replay_ms = [float(m.group(1)) for m in _RE_URL_REPLAY.finditer(tail)]
    url_scan_secs = [float(m.group(1)) for m in _RE_URL_SCANNED.finditer(tail)]
    merge_writer_ok = len(_RE_MERGE_WRITER_OK.findall(tail))
    merge_writer_errors = len(_RE_MERGE_WRITER_ERR.findall(tail))
    malformed_errors = len(_RE_MALFORMED_DB.findall(tail))
    merge_fail_lines = len(_RE_MERGE_FAIL.findall(tail))
    prune_hits = len(_RE_PRUNE.findall(tail))
    return {
        "merge_done_count": len(merge_secs),
        "merge_done_p50_s": _percentile(merge_secs, 0.5),
        "merge_done_p90_s": _percentile(merge_secs, 0.9),
        "merge_done_max_s": round(max(merge_secs), 3) if merge_secs else None,
        "merge_done_latest_s": round(merge_secs[-1], 3) if merge_secs else None,
        "merge_writer_ok_lines": merge_writer_ok,
        "merge_writer_error_lines": merge_writer_errors,
        "malformed_errors": malformed_errors,
        "merge_fail_lines": merge_fail_lines,
        "slim_rev_replay_count": len(replay_secs),
        "slim_rev_replay_latest_s": round(replay_secs[-1], 3) if replay_secs else None,
        "slim_rev_replay_p50_s": _percentile(replay_secs, 0.5),
        "url_keys_replay_count": len(url_replay_ms),
        "url_keys_replay_latest_ms": round(url_replay_ms[-1], 2) if url_replay_ms else None,
        "url_keys_replay_p50_ms": _percentile(url_replay_ms, 0.5),
        "url_keys_scanned_count": len(url_scan_secs),
        "url_keys_scanned_latest_s": round(url_scan_secs[-1], 3) if url_scan_secs else None,
        "url_keys_scanned_p50_s": _percentile(url_scan_secs, 0.5),
        "prune_mentions": prune_hits,
    }


def _thermal_zones() -> list[dict[str, Any]]:
    zones: list[dict[str, Any]] = []
    base = Path("/sys/class/thermal")
    if not base.is_dir():
        return zones
    for zdir in sorted(base.glob("thermal_zone*")):
        rec: dict[str, Any] = {"id": zdir.name}
        try:
            rec["type"] = (zdir / "type").read_text(encoding="utf-8").strip()
        except OSError:
            rec["type"] = None
        try:
            milli = int((zdir / "temp").read_text(encoding="utf-8").strip())
            rec["temp_c"] = round(milli / 1000.0, 1)
        except (OSError, ValueError):
            rec["temp_c"] = None
        for trip in ("trip_point_0_temp", "trip_point_1_temp"):
            tp = zdir / trip
            if tp.is_file():
                try:
                    rec[trip.replace("_temp", "")] = round(
                        int(tp.read_text(encoding="utf-8").strip()) / 1000.0, 1
                    )
                except (OSError, ValueError):
                    pass
        zones.append(rec)
    return zones


def _cooling_devices() -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    base = Path("/sys/class/thermal")
    if not base.is_dir():
        return out
    for cdir in sorted(base.glob("cooling_device*")):
        try:
            ctype = (cdir / "type").read_text(encoding="utf-8").strip()
        except OSError:
            continue
        entry: dict[str, Any] = {"id": cdir.name, "type": ctype}
        for fname in ("cur_state", "max_state"):
            try:
                entry[fname] = int((cdir / fname).read_text(encoding="utf-8").strip())
            except (OSError, ValueError):
                entry[fname] = None
        out.append(entry)
    return out


def _pwm_fan() -> dict[str, Any] | None:
    base = Path("/sys/class/hwmon")
    if not base.is_dir():
        return None
    for hdir in sorted(base.glob("hwmon*")):
        name_path = hdir / "name"
        try:
            name = name_path.read_text(encoding="utf-8").strip()
        except OSError:
            continue
        if name != "pwmfan":
            continue
        out: dict[str, Any] = {"name": name, "hwmon": hdir.name}
        for pwm in ("pwm1", "pwm1_enable"):
            p = hdir / pwm
            if p.is_file():
                try:
                    out[pwm] = int(p.read_text(encoding="utf-8").strip())
                except (OSError, ValueError):
                    out[pwm] = None
        duty = out.get("pwm1")
        if isinstance(duty, int) and duty >= 0:
            out["pwm1_duty_pct"] = round(100.0 * duty / 255.0, 1)
        enable = out.get("pwm1_enable")
        if enable == 1:
            out["mode"] = "manual"
        elif enable == 2:
            out["mode"] = "thermal-auto"
        else:
            out["mode"] = "unknown"
        return out
    return None


def _cpu_frequencies() -> dict[str, Any]:
    freqs: list[int] = []
    max_freqs: list[int] = []
    core_pairs: list[tuple[int, int | None]] = []
    cpu_base = Path("/sys/devices/system/cpu")
    if not cpu_base.is_dir():
        return {"cores": [], "clusters": {}}
    for cpu in sorted(cpu_base.glob("cpu[0-9]*")):
        if not cpu.name.startswith("cpu") or not cpu.name[3:].isdigit():
            continue
        cf = cpu / "cpufreq"
        if not cf.is_dir():
            continue
        cur_v: int | None = None
        mx_v: int | None = None
        try:
            cur_v = int((cf / "scaling_cur_freq").read_text(encoding="utf-8").strip())
            freqs.append(cur_v)
        except (OSError, ValueError):
            pass
        try:
            mx_v = int((cf / "scaling_max_freq").read_text(encoding="utf-8").strip())
            max_freqs.append(mx_v)
        except (OSError, ValueError):
            pass
        core_pairs.append((cur_v or 0, mx_v))
    clusters: dict[str, dict[str, Any]] = {}
    if freqs:
        uniq = sorted(set(freqs))
        if len(uniq) >= 2:
            split = uniq[len(uniq) // 2]
            big_idx = [i for i, (c, _) in enumerate(core_pairs) if c >= split]
            little_idx = [i for i, (c, _) in enumerate(core_pairs) if c < split]

            def _cluster_stats(idxs: list[int]) -> dict[str, Any]:
                curs = [core_pairs[i][0] for i in idxs if core_pairs[i][0]]
                maxes = [
                    core_pairs[i][1]
                    for i in idxs
                    if core_pairs[i][1] and core_pairs[i][0]
                ]
                if not curs:
                    return {}
                mhz_max = round(max(maxes) / 1000.0, 0) if maxes else None
                mhz_cur = round(statistics.mean(curs) / 1000.0, 0)
                throttled = False
                if maxes and curs:
                    throttled = any(
                        core_pairs[i][1]
                        and core_pairs[i][0] < 0.85 * core_pairs[i][1]
                        for i in idxs
                        if core_pairs[i][0] and core_pairs[i][1]
                    )
                return {
                    "mhz_cur": mhz_cur,
                    "mhz_avg": mhz_cur,
                    "mhz_min": round(min(curs) / 1000.0, 0),
                    "mhz_max": mhz_max,
                    "cores": len(curs),
                    "throttled": throttled,
                }

            if big_idx:
                clusters["big"] = _cluster_stats(big_idx)
            if little_idx:
                clusters["little"] = _cluster_stats(little_idx)
        else:
            mhz_max = round(max(max_freqs) / 1000.0, 0) if max_freqs else None
            mhz_cur = round(statistics.mean(freqs) / 1000.0, 0)
            throttled = any(
                m and c < 0.85 * m for c, m in core_pairs if c and m
            )
            clusters["all"] = {
                "mhz_cur": mhz_cur,
                "mhz_avg": mhz_cur,
                "mhz_min": round(min(freqs) / 1000.0, 0),
                "mhz_max": mhz_max,
                "cores": len(freqs),
                "throttled": throttled,
            }
    return {
        "cores_online": len(freqs),
        "mhz_avg": round(statistics.mean(freqs) / 1000.0, 0) if freqs else None,
        "mhz_max_ceiling": round(max(max_freqs) / 1000.0, 0) if max_freqs else None,
        "clusters": clusters,
    }


def _mem_snapshot() -> dict[str, Any] | None:
    try:
        with open("/proc/meminfo", encoding="utf-8") as fh:
            lines = fh.read().splitlines()
    except OSError:
        return None
    kv: dict[str, int] = {}

    def _kb(key: str) -> int:
        raw = kv.get(key)
        return int(raw) if raw is not None else 0

    for line in lines:
        if ":" not in line:
            continue
        k, v = line.split(":", 1)
        parts = v.strip().split()
        if parts and parts[0].isdigit():
            kv[k.strip()] = int(parts[0])
    total = _kb("MemTotal")
    avail = _kb("MemAvailable")
    free = _kb("MemFree")
    buffers = _kb("Buffers")
    cached = _kb("Cached")
    swap_t = _kb("SwapTotal")
    swap_f = _kb("SwapFree")
    if not total:
        return None
    used = total - avail
    swap_used = max(0, swap_t - swap_f)
    return {
        "total_mb": round(total / 1024, 1),
        "available_mb": round(avail / 1024, 1),
        "used_mb": round(used / 1024, 1),
        "used_pct": round(100.0 * used / total, 1),
        "free_mb": round(free / 1024, 1),
        "buffers_mb": round(buffers / 1024, 1),
        "cached_mb": round(cached / 1024, 1),
        "swap_total_mb": round(swap_t / 1024, 1),
        "swap_used_mb": round(swap_used / 1024, 1),
        "swap_used_pct": round(100.0 * swap_used / swap_t, 1) if swap_t else 0.0,
    }


def _proc_snapshot(pid: int | None) -> dict[str, Any] | None:
    if not pid or pid <= 0:
        return None
    out: dict[str, Any] = {"pid": int(pid), "alive": False}
    stat_p = Path(f"/proc/{pid}/stat")
    status_p = Path(f"/proc/{pid}/status")
    if not stat_p.is_file():
        return out
    out["alive"] = True
    try:
        fields = stat_p.read_text(encoding="utf-8").split()
        utime = int(fields[13])
        stime = int(fields[14])
        hz = float(os.sysconf("SC_CLK_TCK") or 100)
        out["cpu_time_s"] = round((utime + stime) / hz, 1)
    except (OSError, ValueError, IndexError):
        pass
    if status_p.is_file():
        try:
            for line in status_p.read_text(encoding="utf-8").splitlines():
                if line.startswith("VmRSS:"):
                    kb = int(line.split()[1])
                    out["rss_mb"] = round(kb / 1024.0, 1)
                    break
        except (OSError, ValueError):
            pass
    return out


def _disk_usage(path: Path) -> dict[str, Any]:
    try:
        du = shutil.disk_usage(path)
        pct = round(100.0 * du.used / du.total, 1) if du.total else 0.0
        return {
            "path": str(path),
            "total_gb": round(du.total / (1024**3), 2),
            "used_gb": round(du.used / (1024**3), 2),
            "free_gb": round(du.free / (1024**3), 2),
            "used_pct": pct,
        }
    except OSError:
        return {"path": str(path), "error": "unavailable"}


def _hardware_section() -> dict[str, Any]:
    import platform
    import socket

    mem = _mem_snapshot()
    thermals = _thermal_zones()
    skin = next(
        (z for z in thermals if z.get("type") and "skin" in str(z.get("type")).lower()),
        None,
    )
    soc = next(
        (z for z in thermals if z.get("type") and "cpu" in str(z.get("type")).lower()),
        thermals[0] if thermals else None,
    )
    max_temp = None
    for z in thermals:
        t = z.get("temp_c")
        if t is not None:
            max_temp = t if max_temp is None else max(max_temp, t)
    loadavg = None
    try:
        loadavg = [round(float(x), 2) for x in os.getloadavg()]
    except (AttributeError, OSError):
        pass
    staging = os.environ.get("JOBHUNTER_ROOT") or str(ROOT)
    return {
        "hostname": socket.gethostname(),
        "kernel": platform.release(),
        "os": platform.platform(),
        "cpu_count": os.cpu_count(),
        "loadavg": loadavg,
        "load_per_core": (
            round(loadavg[0] / os.cpu_count(), 2)
            if loadavg and os.cpu_count()
            else None
        ),
        "thermals": thermals,
        "max_temp_c": max_temp,
        "skin_temp_c": skin.get("temp_c") if skin else None,
        "soc_temp_c": soc.get("temp_c") if soc else None,
        "fan": _pwm_fan(),
        "cooling": _cooling_devices(),
        "cpu_freq": _cpu_frequencies(),
        "mem": mem,
        "disk_root": _disk_usage(Path("/")),
        "disk_staging": _disk_usage(Path(staging)),
        "artifacts": {
            "jobs_db": _file_stat(ROOT / "data" / "jobs.db"),
            "jobs_db_wal": _file_stat(ROOT / "data" / "jobs.db-wal"),
            "logs_dir": _file_stat(ROOT / "logs"),
            "listings_dir": _file_stat(ROOT / "listings"),
            "poll_metrics_dir": _file_stat(ROOT / "poll_metrics"),
            "blocked_urls": _file_stat(ROOT / "data" / "blocked_urls.json"),
            "skip_urls": _file_stat(ROOT / "continuous_poll_skip_urls.json"),
        },
    }


def _service_section() -> dict[str, Any]:
    from jobhunter.health import health_payload

    base = health_payload(role="web")
    roles = base.get("roles") or {}
    web = _proc_snapshot(base.get("pid"))
    poll_role = roles.get("poll") or {}
    worker_role = roles.get("worker") or {}
    poll_pid = poll_role.get("pid")
    worker_pid = worker_role.get("pid")
    base["processes"] = {
        "web": web,
        "poll": _proc_snapshot(int(poll_pid) if poll_pid else None),
        "worker": _proc_snapshot(int(worker_pid) if worker_pid else None),
    }
    try:
        import poll_supervisor as ps

        poll = ps.continuous_poll_status(schedule_heal=False)
    except Exception as e:
        poll = {"error": str(e)[:200]}
    base["continuous_poll"] = poll
    base["companion_units"] = _companion_units()
    base["discovery"] = _discovery_settings_health()
    try:
        from jobhunter import roles

        base["role_heartbeats"] = {
            "web": roles.read_role("web") or None,
            "poll": roles.read_role("poll") or None,
            "worker": roles.read_role("worker") or None,
        }
    except Exception as e:
        base["role_heartbeats_error"] = str(e)[:120]
    return base


# Recovered stubs and rows missing a URL. Discovered rows outside this set
# are read in the same pass as region. Other statuses that already have both
# URLs are not payload-scanned (they are not open stubs).
_NEEDS_URL_CANDIDATE_SQL = (
    "(lower(COALESCE(source, '')) = 'recovered' "
    "OR IFNULL(apply_url, '') = '' "
    "OR IFNULL(job_url, '') = '')"
)


def _jobs_payload_probe(conn: sqlite3.Connection) -> dict[str, Any]:
    """needs_url, open stubs, region_open, and jd_incomplete in two bounded queries."""
    needs_url_total = 0
    stub_by_status: dict[str, int] = {}
    cand = conn.execute(
        f"""
        SELECT COALESCE(status, '') AS status,
               SUM(CASE WHEN json_extract(payload_json, '$.needs_url') = 1
                        THEN 1 ELSE 0 END) AS nu,
               SUM(CASE WHEN COALESCE(json_extract(payload_json, '$.needs_url'), 0) = 1
                          OR (
                            lower(COALESCE(source, '')) = 'recovered'
                            AND IFNULL(apply_url, '') = ''
                            AND IFNULL(job_url, '') = ''
                          )
                        THEN 1 ELSE 0 END) AS stub_n
        FROM jobs
        WHERE {_NEEDS_URL_CANDIDATE_SQL}
        GROUP BY status
        """
    ).fetchall()
    for row in cand:
        needs_url_total += int(row["nu"] or 0)
        stub_n = int(row["stub_n"] or 0)
        if stub_n:
            stub_by_status[str(row["status"] or "")] = stub_n

    region_open: dict[str, int] = {}
    jd_incomplete = 0
    nu_outside = 0
    discovered = conn.execute(
        f"""
        SELECT COALESCE(NULLIF(TRIM(json_extract(payload_json, '$.region')), ''), 'unknown') AS r,
               COUNT(*) AS n,
               SUM(CASE WHEN json_extract(payload_json, '$.jd_incomplete') = 1
                        THEN 1 ELSE 0 END) AS jd,
               SUM(CASE WHEN json_extract(payload_json, '$.needs_url') = 1
                          AND NOT {_NEEDS_URL_CANDIDATE_SQL}
                        THEN 1 ELSE 0 END) AS nu_outside
        FROM jobs
        WHERE status = 'discovered'
        GROUP BY r
        """
    ).fetchall()
    for row in discovered:
        region_open[str(row["r"] or "unknown")] = int(row["n"] or 0)
        jd_incomplete += int(row["jd"] or 0)
        nu_outside += int(row["nu_outside"] or 0)
    if nu_outside:
        stub_by_status["discovered"] = int(stub_by_status.get("discovered") or 0) + nu_outside
        needs_url_total += nu_outside
    return {
        "needs_url_total": needs_url_total,
        "needs_url_open": sum(stub_by_status.values()),
        "stub_by_status": stub_by_status,
        "region_open": region_open,
        "jd_incomplete_open": jd_incomplete,
    }


def _db_connect():
    import jobs_db

    path = jobs_db.get_db_path()
    if not jobs_db.db_file_exists(path):
        return None, path
    conn = jobs_db.connect(path, readonly=True, fast=True)
    conn.execute(f"PRAGMA busy_timeout={int(_SQLITE_BUSY_MS)}")
    return conn, path


def _integrity_disk_path() -> Path:
    custom = _INTEGRITY_DISK_PATH
    if isinstance(custom, Path):
        return custom
    return ROOT / "logs" / "system_health_integrity.json"


def _integrity_db_path() -> Path:
    import jobs_db

    return Path(jobs_db.get_db_path())


def _db_integrity_fingerprint() -> tuple[int, int, int, int]:
    """DB size and mtime, plus WAL size and mtime.

    SHM is omitted: readers bump it constantly. An empty WAL has no frames,
    and opening the database bumps its mtime without changing pages, so that
    mtime is not part of the fingerprint while the WAL size stays 0. A WAL
    that contains frames still uses size and mtime.
    """
    try:
        db_path = _integrity_db_path()
    except Exception:
        return (0, 0, 0, 0)

    def _sig(path: Path) -> tuple[int, int]:
        try:
            st = path.stat()
            mtime_ns = int(getattr(st, "st_mtime_ns", int(st.st_mtime * 1_000_000_000)))
            return (int(st.st_size), mtime_ns)
        except OSError:
            return (0, 0)

    db_size, db_mtime = _sig(db_path)
    wal_size, wal_mtime = _sig(Path(str(db_path) + "-wal"))
    if wal_size <= 0:
        wal_mtime = 0
    return (db_size, db_mtime, wal_size, wal_mtime)


def _integrity_stored(out: dict[str, Any]) -> dict[str, Any]:
    stored = {
        "ok": out.get("ok"),
        "message": out.get("message"),
        "status": out.get("status"),
    }
    if out.get("skip_reason"):
        stored["skip_reason"] = out.get("skip_reason")
    return stored


def _integrity_cache_reusable(fp: tuple[int, int, int, int], *, force: bool) -> bool:
    """Last ok check is still valid when db and WAL size/mtime are unchanged."""
    if force:
        return False
    data = _INTEGRITY_CACHE.get("data")
    if not isinstance(data, dict):
        return False
    if data.get("ok") is not True or data.get("status") != "ok" or data.get("message") != "ok":
        return False
    cached_fp = _INTEGRITY_CACHE.get("fingerprint")
    if not isinstance(cached_fp, tuple) or cached_fp != fp:
        return False
    try:
        wall = float(_INTEGRITY_CACHE.get("wall") or 0.0)
    except (TypeError, ValueError):
        return False
    return wall > 0.0


def _load_integrity_disk() -> None:
    """Caller holds ``_INTEGRITY_LOCK``. Hydrates an empty memory cache once."""
    if _INTEGRITY_CACHE.get("loaded"):
        return
    _INTEGRITY_CACHE["loaded"] = True
    if _INTEGRITY_CACHE.get("data") is not None:
        return
    path = _integrity_disk_path()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeError):
        return
    if not isinstance(raw, dict):
        return
    data = raw.get("data")
    fp = raw.get("fingerprint")
    if not isinstance(data, dict) or not isinstance(fp, (list, tuple)) or len(fp) != 4:
        return
    try:
        fp_t = tuple(int(x) for x in fp)
        wall = float(raw.get("wall") or 0.0)
    except (TypeError, ValueError):
        return
    if wall <= 0.0:
        return
    age = max(0.0, time.time() - wall)
    _INTEGRITY_CACHE["data"] = _integrity_stored(data)
    _INTEGRITY_CACHE["fingerprint"] = fp_t
    _INTEGRITY_CACHE["wall"] = wall
    _INTEGRITY_CACHE["mono"] = time.monotonic() - age


def _save_integrity_disk(data: dict[str, Any], fp: tuple[int, int, int, int], wall: float) -> None:
    if data.get("status") == "skipped":
        return
    path = _integrity_disk_path()
    payload = {
        "wall": wall,
        "fingerprint": [int(x) for x in fp],
        "data": _integrity_stored(data),
    }
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(json.dumps(payload), encoding="utf-8")
        os.replace(tmp, path)
    except OSError:
        return


def _ensure_integrity_refresh_thread() -> None:
    global _integrity_bg_started
    if not _INTEGRITY_BG_ENABLED:
        return
    with _integrity_bg_guard:
        if _integrity_bg_started:
            return
        _integrity_bg_started = True
        threading.Thread(
            target=_integrity_refresh_loop,
            name="health-integrity-refresh",
            daemon=True,
        ).start()


def _integrity_refresh_loop() -> None:
    """Rerun quick_check off the request path so a fresh collect does not block."""
    while _INTEGRITY_BG_ENABLED:
        time.sleep(_INTEGRITY_CACHE_TTL_S)
        if not _INTEGRITY_BG_ENABLED:
            return
        try:
            _db_integrity_quick_check(force=True)
        except Exception:
            continue


def _run_integrity_pragma() -> dict[str, Any]:
    out: dict[str, Any] = {
        "ok": None,
        "message": None,
        "status": "unknown",
        "cache_hit": False,
    }
    for attempt in range(_INTEGRITY_LOCK_ATTEMPTS):
        conn = None
        try:
            conn, _ = _db_connect()
            if conn is None:
                out["ok"] = False
                out["message"] = "db_unavailable"
                out["status"] = "unavailable"
                break
            row = conn.execute("PRAGMA quick_check(1)").fetchone()
            msg = str(row[0]) if row else "no_result"
            if msg == "ok":
                out["ok"] = True
                out["message"] = msg
                out["status"] = "ok"
                break
            if _sqlite_lockish_message(msg):
                if attempt + 1 < _INTEGRITY_LOCK_ATTEMPTS:
                    time.sleep(_INTEGRITY_LOCK_SLEEP_S)
                    continue
                out["ok"] = None
                out["message"] = msg
                out["status"] = "skipped"
                out["skip_reason"] = "database_locked"
                break
            out["ok"] = False
            out["message"] = msg
            out["status"] = "failed"
            break
        except Exception as e:
            if _sqlite_lockish_error(e) and attempt + 1 < _INTEGRITY_LOCK_ATTEMPTS:
                time.sleep(_INTEGRITY_LOCK_SLEEP_S)
                continue
            if _sqlite_lockish_error(e):
                out["ok"] = None
                out["message"] = str(e)[:120]
                out["status"] = "skipped"
                out["skip_reason"] = "database_locked"
            else:
                out["ok"] = False
                out["message"] = str(e)[:120]
                out["status"] = "failed"
            break
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass
    return out


def _remember_integrity(out: dict[str, Any], fp: tuple[int, int, int, int]) -> None:
    if out.get("status") == "skipped":
        return
    fp_after = _db_integrity_fingerprint()
    if fp_after != fp:
        return
    wall = time.time()
    stored = _integrity_stored(out)
    with _INTEGRITY_LOCK:
        _INTEGRITY_CACHE["mono"] = time.monotonic()
        _INTEGRITY_CACHE["wall"] = wall
        _INTEGRITY_CACHE["data"] = stored
        _INTEGRITY_CACHE["fingerprint"] = fp
        _INTEGRITY_CACHE["loaded"] = True
    _save_integrity_disk(stored, fp, wall)


def _db_integrity_quick_check(*, force: bool = False) -> dict[str, Any]:
    fp = _db_integrity_fingerprint()
    with _INTEGRITY_LOCK:
        _load_integrity_disk()
        if _integrity_cache_reusable(fp, force=force):
            out = dict(_INTEGRITY_CACHE["data"])
            out["cache_hit"] = True
            reuse = True
        else:
            out = None
            reuse = False
    if reuse and out is not None:
        _ensure_integrity_refresh_thread()
        return out
    with _INTEGRITY_CHECK_LOCK:
        with _INTEGRITY_LOCK:
            _load_integrity_disk()
            if _integrity_cache_reusable(fp, force=force):
                cached = dict(_INTEGRITY_CACHE["data"])
                cached["cache_hit"] = True
                reuse_after = True
            else:
                cached = None
                reuse_after = False
        if reuse_after and cached is not None:
            _ensure_integrity_refresh_thread()
            return cached
        out = _run_integrity_pragma()
        _remember_integrity(out, fp)
    if out.get("ok") is True:
        _ensure_integrity_refresh_thread()
    return out


def _source_db_inflow() -> dict[str, dict[str, Any]]:
    """Per-source insert counts on the created_at index (24h window).

    ``db_24h`` / ``db_6h`` and ``last_db_insert_at`` are exact for every source
    that inserted inside 24h. Sources with no row in that window are omitted
    here; attach treats them as zero recent inflow. Lifetime ``db_total`` is
    not scanned (it is not a rollup input).
    """
    conn = None
    by_source: dict[str, dict[str, Any]] = {}
    try:
        conn, _ = _db_connect()
        if conn is None:
            return by_source
        ref = datetime.now(timezone.utc)
        cutoff_24h = (ref - timedelta(hours=24)).isoformat()
        cutoff_6h = (ref - timedelta(hours=_POLL_INFLOW_WINDOW_H)).isoformat()
        q = (
            "SELECT lower(COALESCE(NULLIF(trim(source), ''), 'unknown')) AS src, "
            "COUNT(*) AS db_24h, "
            "SUM(CASE WHEN created_at >= ? THEN 1 ELSE 0 END) AS db_6h, "
            "MAX(created_at) AS last_db_insert_at "
            "FROM jobs WHERE created_at >= ? GROUP BY src"
        )
        rows = conn.execute(q, (cutoff_6h, cutoff_24h)).fetchall()
        for row in rows:
            src = str(row["src"] or "unknown")
            last_at = row["last_db_insert_at"]
            age = _age_s(str(last_at), now=ref) if last_at else None
            by_source[src] = {
                "db_total": None,
                "db_24h": int(row["db_24h"] or 0),
                "db_6h": int(row["db_6h"] or 0),
                "last_db_insert_at": last_at,
                "last_db_insert_age_s": round(age, 1) if age is not None else None,
            }
    except Exception:
        pass
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
    return by_source


def _attach_source_inflow(
    rows: list[dict[str, Any]], inflow: dict[str, dict[str, Any]]
) -> None:
    if not inflow:
        return
    alias: dict[str, dict[str, Any]] = dict(inflow)

    def _norm(s: str) -> str:
        return re.sub(r"[^a-z0-9]+", "", (s or "").lower())

    for key, val in list(inflow.items()):
        nk = _norm(key)
        if nk and nk not in alias:
            alias[nk] = val
    for row in rows:
        poll_id = str(row.get("id") or "").lower()
        candidates = [
            poll_id,
            str(row.get("source") or "").lower(),
            str(row.get("label") or "").lower(),
        ]
        db_src = _POLL_ID_DB_SOURCE_ALIASES.get(poll_id)
        if db_src and db_src not in candidates:
            candidates.insert(0, db_src)
        matched: dict[str, Any] | None = None
        for c in candidates:
            if c and c in inflow:
                matched = inflow[c]
                break
            nk = _norm(c)
            if nk and nk in alias:
                matched = alias[nk]
                break
        if matched is None:
            sid = _norm(str(row.get("id") or ""))
            for k, v in inflow.items():
                if sid and sid in _norm(k):
                    matched = v
                    break
        if matched:
            row.update(matched)
        else:
            row.setdefault("db_total", None)
            row.setdefault("db_24h", 0)
            row.setdefault("db_6h", 0)
            row.setdefault("last_db_insert_at", None)
            row.setdefault("last_db_insert_age_s", None)


def _db_section() -> dict[str, Any]:
    import jobs_db

    path = jobs_db.get_db_path()
    out: dict[str, Any] = {
        "path": str(path),
        "file": _file_stat(Path(path)),
        "wal_bytes": _file_stat(Path(str(path) + "-wal")).get("bytes"),
        "journal_mode": None,
        "page_count": None,
        "page_size": None,
        "revision": None,
        "url_generation": None,
        "total_rows": 0,
        "status_counts": {},
        "queue_counts": {},
        "needs_url_open": 0,
        "needs_url_total": 0,
        "velocity": {},
        "fts": {},
        "events": {},
        "region_open": {},
        "jd_incomplete_open": None,
    }
    integrity = _db_integrity_quick_check()
    out["integrity"] = integrity
    out["integrity_ok"] = integrity.get("ok") is True
    if not jobs_db.db_file_exists(path):
        return out
    conn = None
    try:
        conn, _ = _db_connect()
        if conn is None:
            return out
        jm = conn.execute("PRAGMA journal_mode").fetchone()
        out["journal_mode"] = str(jm[0]) if jm else None
        pc = conn.execute("PRAGMA page_count").fetchone()
        ps = conn.execute("PRAGMA page_size").fetchone()
        out["page_count"] = int(pc[0]) if pc else None
        out["page_size"] = int(ps[0]) if ps else None
        out["revision"] = int(jobs_db.get_meta(conn, "revision", "0") or 0)
        try:
            out["url_generation"] = int(
                jobs_db.get_meta(conn, "url_generation", "0") or 0
            )
        except (TypeError, ValueError):
            out["url_generation"] = None
        counts: dict[str, int] = {}
        total = 0
        for row in conn.execute("SELECT status, COUNT(*) AS n FROM jobs GROUP BY status"):
            n = int(row["n"])
            total += n
            counts[str(row["status"])] = n
        out["status_counts"] = counts
        out["total_rows"] = total
        bucket_fn = getattr(jobs_db, "queue_bucket_status", None)
        qc = {
            "open": 0,
            "ready": 0,
            "stuck": 0,
            "progress": 0,
            "applied": 0,
            "deleted": 0,
        }
        if callable(bucket_fn):
            for status, n in counts.items():
                b = bucket_fn(status)
                if b in qc:
                    qc[b] += int(n)
        try:
            probe = _jobs_payload_probe(conn)
        except Exception as probe_err:
            probe = {}
            out["payload_probe_error"] = str(probe_err)[:200]
        for status, n in (probe.get("stub_by_status") or {}).items():
            if callable(bucket_fn) and bucket_fn(status) == "open":
                qc["open"] = max(0, qc["open"] - int(n))
        out["queue_counts"] = qc
        out["needs_url_open"] = int(probe.get("needs_url_open") or 0)
        out["needs_url_total"] = int(probe.get("needs_url_total") or 0)
        out["region_open"] = probe.get("region_open") or {}
        if probe.get("jd_incomplete_open") is not None and probe:
            out["jd_incomplete_open"] = int(probe.get("jd_incomplete_open") or 0)
        now = datetime.now(timezone.utc)
        for label, delta in (("1h", timedelta(hours=1)), ("24h", timedelta(hours=24)), ("7d", timedelta(days=7))):
            cutoff = (now - delta).isoformat()
            row = conn.execute(
                "SELECT COUNT(*) AS n FROM jobs WHERE created_at >= ?", (cutoff,)
            ).fetchone()
            out["velocity"][label] = int(row["n"]) if row else 0
        fts_jobs = total
        fts_rows = None
        if jobs_db._job_search_ready(conn):
            try:
                fts_row = conn.execute("SELECT COUNT(*) AS n FROM job_search").fetchone()
                fts_rows = int(fts_row["n"]) if fts_row else 0
            except sqlite3.OperationalError:
                pass
        out["fts"] = {
            "job_search_rows": fts_rows,
            "jobs_rows": fts_jobs,
            "lag": (fts_jobs - fts_rows) if fts_rows is not None else None,
        }
        events: dict[str, Any] = {}
        for table, key in (("url_gen_events", "generation"), ("slim_rev_events", "revision")):
            try:
                cnt = conn.execute(f"SELECT COUNT(*) AS n FROM {table}").fetchone()
                latest = conn.execute(
                    f"SELECT {key} FROM {table} ORDER BY {key} DESC LIMIT 1"
                ).fetchone()
                events[table] = {
                    "rows": int(cnt["n"]) if cnt else 0,
                    f"latest_{key}": int(latest[0]) if latest else None,
                }
            except sqlite3.OperationalError:
                events[table] = {"rows": None, "absent": True}
        out["events"] = events
    except Exception as e:
        out["error"] = str(e)[:200]
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
    return out


def _poll_state_sources() -> tuple[dict[str, dict], dict[str, Any]]:
    """Load per-source records from continuous_poll_state.json with mtime cache."""
    try:
        from poll_supervisor import _parse_poll_ts
    except Exception:
        _parse_poll_ts = _parse_ts  # noqa: N806
    path = ROOT / "logs" / "continuous_poll_state.json"
    meta: dict[str, Any] = {"state_file": str(path)}
    st = _file_stat(path)
    meta.update(st)
    if not st.get("exists"):
        return {}, meta
    key = _file_cache_key(path)
    cached = _POLL_STATE_CACHE
    if key and cached.get("key") == key and isinstance(cached.get("sources"), dict):
        meta["cache_hit"] = True
        return dict(cached["sources"]), {**meta, **(cached.get("meta") or {})}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except Exception as e:
        meta["error"] = str(e)[:120]
        return {}, meta
    if not isinstance(raw, dict):
        return {}, meta
    meta["cache_hit"] = False
    meta["updated_at"] = raw.get("updated_at")
    meta["started_at"] = raw.get("started_at")
    meta["last_tick_at"] = raw.get("last_tick_at") or raw.get("updated_at")
    meta["running"] = raw.get("running")
    ts = _parse_poll_ts(raw.get("updated_at"))
    if ts is not None:
        meta["state_age_s"] = round(
            max(0.0, (datetime.now(timezone.utc) - ts).total_seconds()), 1
        )
    sources = raw.get("sources") if isinstance(raw.get("sources"), dict) else {}
    clean: dict[str, dict] = {}
    now = datetime.now(timezone.utc)
    for sid, rec in sources.items():
        if not isinstance(rec, dict):
            continue
        interval_s = rec.get("interval_s")
        try:
            interval_i = int(interval_s) if interval_s is not None else None
        except (TypeError, ValueError):
            interval_i = None
        last_ok = rec.get("last_ok_at") or rec.get("last_success_at")
        last_chk = rec.get("last_checked_at")
        age_ok = _age_s(last_ok, now=now)
        ratio = None
        if age_ok is not None and interval_i and interval_i > 0:
            ratio = round(age_ok / float(interval_i), 2)
        cu = rec.get("circuit_open_until")
        circuit_open = False
        if cu:
            dt = _parse_poll_ts(str(cu))
            circuit_open = dt is not None and dt > now
        sched = rec.get("tier") or rec.get("schedule") or rec.get("schedule_class")
        due = bool(age_ok is not None and interval_i and age_ok >= float(interval_i))
        clean[str(sid)] = {
            "enabled_in_state": rec.get("enabled"),
            "schedule": sched,
            "tier": sched,
            "last_ok_at": last_ok,
            "last_checked_at": last_chk,
            "age_s": round(age_ok, 1) if age_ok is not None else None,
            "last_ok_age_s": round(age_ok, 1) if age_ok is not None else None,
            "interval_s": interval_i,
            "ratio": ratio,
            "age_interval_ratio": ratio,
            "due": due,
            "consecutive_failed": int(rec.get("consecutive_failed") or 0),
            "circuit_open_until": cu if circuit_open else None,
            "circuit_open": circuit_open,
            "circuit_reason": rec.get("circuit_reason") if circuit_open else None,
            "last_outcome": rec.get("outcome") or rec.get("last_outcome"),
            "outcome": rec.get("outcome"),
            "last_exit_code": rec.get("last_exit_code"),
            "runs": rec.get("runs"),
            "last_error": (
                str(rec.get("last_error") or rec.get("error") or "")[:160] or None
            ),
        }
    _POLL_STATE_CACHE["key"] = key
    _POLL_STATE_CACHE["sources"] = clean
    _POLL_STATE_CACHE["meta"] = {
        k: meta[k]
        for k in (
            "updated_at",
            "started_at",
            "last_tick_at",
            "running",
            "state_age_s",
        )
        if k in meta
    }
    return clean, meta


def _polling_section() -> dict[str, Any]:
    from continuous_poll import poll_sources_api_get

    catalog_bundle = poll_sources_api_get()
    enabled_map = catalog_bundle.get("enabled") or {}
    catalog = catalog_bundle.get("sources") or []
    state_sources, state_meta = _poll_state_sources()
    rows: list[dict[str, Any]] = []
    stale_no_circuit = 0
    open_circuits = 0
    disabled_count = 0
    now = datetime.now(timezone.utc)
    for row in catalog:
        sid = str(row.get("id") or "")
        enabled = bool(enabled_map.get(sid, row.get("enabled")))
        st = state_sources.get(sid, {})
        circuit = bool(st.get("circuit_open"))
        ratio = st.get("age_interval_ratio")
        status = "disabled"
        if not enabled:
            disabled_count += 1
        else:
            if circuit:
                status = "circuit"
                open_circuits += 1
            elif ratio is not None and ratio > 2.5:
                status = "stale"
                stale_no_circuit += 1
            elif st.get("last_ok_at") or st.get("last_checked_at"):
                status = "ok"
            else:
                status = "unknown"
        rows.append(
            {
                "id": sid,
                "source": sid,
                "label": row.get("label") or sid,
                "kind": row.get("kind"),
                "available": row.get("available"),
                "enabled": enabled,
                "status": status,
                **{k: v for k, v in st.items() if k != "enabled_in_state"},
            }
        )
    inflow = _source_db_inflow()
    _attach_source_inflow(rows, inflow)
    try:
        from poll_supervisor import _continuous_poll_health_snapshot

        snap = _continuous_poll_health_snapshot()
    except Exception:
        snap = {}
    metrics_summary: dict[str, Any] = {}
    try:
        from poll_log import daily_rollup_path, et_calendar_day

        day = et_calendar_day()
        rpath = daily_rollup_path(day)
        if rpath.is_file():
            doc = json.loads(rpath.read_text(encoding="utf-8"))
            totals = (doc.get("totals") or {}) if isinstance(doc, dict) else {}
            probes = int(totals.get("probes") or 0)
            s304 = int(totals.get("skipped_304") or 0)
            metrics_summary = {
                "day": day,
                "probes": probes,
                "skipped_304": s304,
                "304_rate_pct": round(100.0 * s304 / probes, 1) if probes else None,
                "board_checks": totals.get("board_checks"),
                "relevant_new": totals.get("relevant_new"),
                "merge_ok": totals.get("merge_ok"),
            }
    except Exception:
        pass
    return {
        "state_meta": state_meta,
        "db_inflow_sources": len(inflow),
        "enabled_count": sum(1 for r in rows if r.get("enabled")),
        "disabled_count": disabled_count,
        "source_count": len(rows),
        "stale_enabled_no_circuit": stale_no_circuit,
        "open_circuits_count": open_circuits,
        "open_circuits": snap.get("open_circuits") or [],
        "ats_due_count": snap.get("ats_due_count"),
        "last_tick_at": state_meta.get("last_tick_at"),
        "running": state_meta.get("running"),
        "poll_metrics_today": metrics_summary,
        "sources": rows,
        "generated_at": now.isoformat(),
    }


def _ingest_section() -> dict[str, Any]:
    from poll_log import daily_rollup_path, et_calendar_day

    day = et_calendar_day()
    path = daily_rollup_path(day)
    log_path = ROOT / "logs" / "jobhunter-poll.log"
    tail = _read_tail_text(log_path)
    log_stats = _parse_poll_log_tail(tail)
    rollup_merge_fail = None
    rollup_merge_ok = None
    out: dict[str, Any] = {
        "day": day,
        "rollup_file": str(path),
        "rollup": None,
        "_poll_log_tail_text": tail,
        "poll_log_tail": log_stats,
        "relevant_new_by_source": {},
        "recent_events": [],
        "malformed_errors": int(log_stats.get("malformed_errors") or 0),
        "merge_fail_lines": int(log_stats.get("merge_fail_lines") or 0),
        "merge_writer_errors": int(log_stats.get("merge_writer_error_lines") or 0),
    }
    st = _file_stat(path)
    out["file"] = st
    if st.get("exists"):
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                totals = raw.get("totals") or {}
                sources = raw.get("sources") or {}
                by_src = {}
                if isinstance(sources, dict):
                    for sid, rec in sources.items():
                        if isinstance(rec, dict):
                            rn = rec.get("relevant_new")
                            if rn:
                                by_src[str(sid)] = int(rn)
                rollup_merge_ok = totals.get("merge_ok")
                rollup_merge_fail = totals.get("merge_fail")
                source_metrics: dict[str, dict[str, int]] = {}
                if isinstance(sources, dict):
                    for sid, rec in sources.items():
                        if isinstance(rec, dict):
                            source_metrics[str(sid)] = {
                                k: int(rec.get(k) or 0)
                                for k in (
                                    "probes",
                                    "relevant_new",
                                    "merge_ok",
                                    "merge_queued",
                                    "changed",
                                    "failed",
                                )
                            }
                out["rollup"] = {
                    "totals": totals,
                    "source_count": len(sources) if isinstance(sources, dict) else 0,
                    "merge_ok": rollup_merge_ok,
                    "merge_fail": rollup_merge_fail,
                    "source_metrics": source_metrics,
                }
                out["merge_ok"] = rollup_merge_ok
                out["merge_fail"] = rollup_merge_fail
                out["relevant_new_by_source"] = by_src
        except Exception as e:
            out["error"] = str(e)[:120]
    for line in tail.strip().splitlines()[-8:]:
        s = line.strip()
        if any(
            x in s
            for x in (
                "done (total",
                "slim-rev replay",
                "merge writer",
                "url-keys replay",
                "url-keys scanned",
            )
        ):
            out["recent_events"].append(s[-220:])
    return out


def _substring_count(
    path: Path, needle: bytes, *, cap: int = 2_000_000, max_read: int = 4_000_000
) -> int:
    count = 0
    read = 0
    try:
        with open(path, "rb") as fh:
            while read < max_read:
                chunk = fh.read(min(1 << 20, max_read - read))
                if not chunk:
                    break
                read += len(chunk)
                count += chunk.count(needle)
                if count >= cap:
                    return cap
    except OSError:
        return 0
    return count


def _blocked_urls_meta(path: Path) -> dict[str, Any]:
    base = {"path": str(path), **_file_stat(path)}
    key = _file_cache_key(path)
    if key and _BLOCKED_COUNT_CACHE.get("key") == key:
        return {**base, **_BLOCKED_COUNT_CACHE.get("data", {})}
    data: dict[str, Any] = {}
    nbytes = int(base.get("bytes") or 0)
    if not base.get("exists"):
        _BLOCKED_COUNT_CACHE.update({"key": key, "data": data})
        return {**base, **data}
    if nbytes <= _JSON_PARSE_MAX_BYTES:
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(doc, dict):
                urls = doc.get("urls")
                data["url_keys"] = len(urls) if isinstance(urls, (dict, list)) else None
                tombs = doc.get("tombstones")
                data["tombstones"] = len(tombs) if isinstance(tombs, list) else None
                ikeys = doc.get("identity_keys")
                data["identity_keys"] = (
                    len(ikeys) if isinstance(ikeys, list) else None
                )
                data["count_method"] = "json_parse"
        except Exception as e:
            data["error"] = str(e)[:120]
    else:
        data["count_method"] = "substring_estimate"
        data["url_keys_estimate"] = _substring_count(path, b'"http"')
        data["tombstones_estimate"] = _substring_count(path, b'"tombstone"')
    _BLOCKED_COUNT_CACHE["key"] = key
    _BLOCKED_COUNT_CACHE["data"] = data
    return {**base, **data}


def _listings_stats() -> dict[str, Any]:
    now = time.monotonic()
    if (
        _LISTINGS_CACHE.get("data") is not None
        and (now - float(_LISTINGS_CACHE.get("mono") or 0.0)) < _LISTINGS_CACHE_TTL_S
    ):
        out = dict(_LISTINGS_CACHE["data"])
        out["cache_hit"] = True
        return out
    listings_root = ROOT / "listings"
    poll_listings = listings_root / "poll"
    scan_dir = poll_listings if poll_listings.is_dir() else listings_root
    listing_stats: dict[str, Any] = {
        "path": str(listings_root),
        "exists": listings_root.is_dir(),
        "poll_dir": str(poll_listings),
        "cache_hit": False,
    }
    file_count = 0
    total_bytes = 0
    if scan_dir.is_dir():
        try:
            with os.scandir(scan_dir) as it:
                for ent in it:
                    if ent.is_file(follow_symlinks=False):
                        file_count += 1
                        try:
                            total_bytes += ent.stat(follow_symlinks=False).st_size
                        except OSError:
                            pass
        except OSError:
            pass
        listing_stats.update(
            {
                "file_count": file_count,
                "bytes": total_bytes,
                "scan_mode": "poll_dir_flat" if scan_dir == poll_listings else "root_flat",
            }
        )
    _LISTINGS_CACHE["mono"] = now
    _LISTINGS_CACHE["data"] = dict(listing_stats)
    return listing_stats


def _poll_metrics_dir_stats() -> dict[str, Any]:
    root = ROOT / "poll_metrics"
    if not root.is_dir():
        return {"exists": False, "shard_count": 0, "bytes": 0}
    shards = 0
    total = 0
    try:
        for ent in os.scandir(root):
            if ent.is_file(follow_symlinks=False):
                shards += 1
                try:
                    total += ent.stat(follow_symlinks=False).st_size
                except OSError:
                    pass
    except OSError:
        pass
    return {
        "exists": True,
        "path": str(root),
        "shard_count": shards,
        "bytes": total,
        "mb": round(total / (1024 * 1024), 2),
    }


def _dedup_section() -> dict[str, Any]:
    from blocked_urls import BLOCKED_URLS_FILE
    from continuous_poll import SKIP_URLS_FILE

    blocked_path = Path(BLOCKED_URLS_FILE)
    out: dict[str, Any] = {
        "blocked_urls": _blocked_urls_meta(blocked_path),
        "skip_urls": {"path": str(SKIP_URLS_FILE), **_file_stat(Path(SKIP_URLS_FILE))},
        "listings": _listings_stats(),
        "poll_metrics": _poll_metrics_dir_stats(),
    }
    skip_path = Path(SKIP_URLS_FILE)
    skip_bytes = int(out["skip_urls"].get("bytes") or 0)
    if skip_path.is_file() and skip_bytes <= _JSON_PARSE_MAX_BYTES:
        try:
            doc = json.loads(skip_path.read_text(encoding="utf-8"))
            if isinstance(doc, dict):
                jobs = doc.get("jobs") or doc.get("urls") or doc
                if isinstance(jobs, dict):
                    out["skip_urls"]["count"] = len(jobs)
                elif isinstance(jobs, list):
                    out["skip_urls"]["count"] = len(jobs)
        except Exception as e:
            out["skip_urls"]["error"] = str(e)[:120]
    elif skip_path.is_file():
        out["skip_urls"]["counts_skipped"] = "file_too_large"
    log_path = ROOT / "logs" / "jobhunter-poll.log"
    tail_stats = _parse_poll_log_tail(_read_tail_text(log_path))
    out["log_tail"] = tail_stats
    out["listing_retention"] = {
        "prune_mentions_in_tail": int(tail_stats.get("prune_mentions") or 0),
    }
    return out


def _resolve_section() -> dict[str, Any]:
    from jobhunter import queue as work_queue

    out: dict[str, Any] = {
        "needs_url_total": None,
        "needs_url_open": None,
        "work_queue": None,
        "recent_errors": [],
        "backfill": None,
        "pipelines": {},
        "work_queue_by_kind": {},
    }
    out["pipelines"] = _resolve_pipelines_summary()
    conn = None
    try:
        conn, _ = _db_connect()
        if conn is not None:
            try:
                rows = conn.execute(
                    "SELECT error, kind, updated_at FROM work_queue "
                    "WHERE status = 'error' AND error IS NOT NULL "
                    "ORDER BY updated_at DESC LIMIT 10"
                ).fetchall()
                for row in rows:
                    err = str(row["error"] or "")[:200]
                    out["recent_errors"].append(
                        {
                            "kind": row["kind"],
                            "error": err,
                            "updated_at": row["updated_at"],
                        }
                    )
            except sqlite3.OperationalError:
                pass
    except Exception as e:
        out["needs_url_error"] = str(e)[:120]
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
    try:
        stats = work_queue.queue_stats_probe()
        if isinstance(stats, dict):
            now = datetime.now(timezone.utc)
            window_h = _WORK_QUEUE_ERROR_WINDOW_H
            window_start = now - timedelta(hours=window_h)
            try:
                from jobhunter.health import health_payload

                hp = health_payload(role="web")
                started_raw = hp.get("started_at")
                if isinstance(started_raw, (int, float)):
                    started_dt = datetime.fromtimestamp(float(started_raw), tz=timezone.utc)
                    if started_dt > window_start:
                        window_start = started_dt
                        window_h = round((now - window_start).total_seconds() / 3600.0, 2)
            except Exception:
                pass
            err_recent: int | None = None
            conn2 = None
            try:
                conn2, _ = _db_connect()
                if conn2 is not None:
                    row = conn2.execute(
                        "SELECT COUNT(*) AS n FROM work_queue "
                        "WHERE status = 'error' AND updated_at >= ?",
                        (window_start.isoformat(),),
                    ).fetchone()
                    if row is not None:
                        err_recent = int(row["n"] or 0)
            except sqlite3.OperationalError:
                pass
            finally:
                if conn2 is not None:
                    try:
                        conn2.close()
                    except Exception:
                        pass
            enriched = {
                **stats,
                "error_total": int(stats.get("error") or 0),
                "error_recent": err_recent if err_recent is not None else int(stats.get("error") or 0),
                "error_window_h": window_h,
                "error_window_start": window_start.isoformat(),
            }
            out["work_queue"] = enriched
            conn_k = None
            try:
                conn_k, _ = _db_connect()
                if conn_k is not None:
                    by_kind: dict[str, dict[str, int]] = {}
                    for row in conn_k.execute(
                        "SELECT kind, status, COUNT(*) AS n FROM work_queue "
                        "GROUP BY kind, status"
                    ):
                        kind = str(row["kind"] or "unknown")
                        st = str(row["status"] or "unknown")
                        by_kind.setdefault(kind, {})[st] = int(row["n"] or 0)
                    out["work_queue_by_kind"] = by_kind
            except sqlite3.OperationalError:
                pass
            finally:
                if conn_k is not None:
                    try:
                        conn_k.close()
                    except Exception:
                        pass
        else:
            out["work_queue"] = stats
    except Exception as e:
        out["work_queue_error"] = str(e)[:120]
    report_path = ROOT / "logs" / "missing_jd_backfill_report.json"
    if report_path.is_file() and report_path.stat().st_size <= _JSON_PARSE_MAX_BYTES:
        try:
            doc = json.loads(report_path.read_text(encoding="utf-8"))
            if isinstance(doc, dict):
                out["backfill"] = {
                    "path": str(report_path),
                    "finished_at": doc.get("finished_at") or doc.get("ran_at"),
                    "attempted": doc.get("attempted"),
                    "filled": doc.get("filled"),
                    "failed": doc.get("failed"),
                    "timeouts": doc.get("timeouts"),
                    "block_pages": doc.get("block_pages"),
                    **_file_stat(report_path),
                }
        except Exception as e:
            out["backfill"] = {"error": str(e)[:120]}
    else:
        out["backfill"] = {"path": str(report_path), **_file_stat(report_path)}
    return out


def _web_section() -> dict[str, Any]:
    from jobs_list import jobs_list_cache_snapshot

    try:
        from server import dashboard_build_info
    except Exception:
        dashboard_build_info = lambda **_: {"build_id": None}  # noqa: E731
    try:
        from jobhunter.health import uptime_s

        up = round(uptime_s(), 1)
    except Exception:
        up = None
    snap = jobs_list_cache_snapshot()
    deferred = _file_stat(ROOT / "logs" / "poll_batch_deferred.log")
    return {
        "build": dashboard_build_info(),
        "uptime_s": up,
        "jobs_list_cache": snap,
        "http_cache": _http_cache_stats(),
        "deferred_batch_log": deferred,
    }


def _menu_status_from_overall(status: str) -> str:
    if status == "healthy":
        return "green"
    if status == "critical":
        return "red"
    return "amber"


def _poll_source_fresh(s: dict[str, Any]) -> bool:
    if s.get("circuit_open"):
        return False
    if str(s.get("status") or "") != "ok":
        return False
    ratio = s.get("age_interval_ratio")
    if ratio is None:
        ratio = s.get("ratio")
    if ratio is not None:
        return float(ratio) <= 2.5
    age = s.get("last_ok_age_s")
    if age is None:
        age = s.get("age_s")
    interval = s.get("interval_s")
    if age is not None and interval:
        return float(age) <= float(interval) * 2.5
    return bool(s.get("last_ok_at") or s.get("last_checked_at"))


def _poll_source_sparse(s: dict[str, Any]) -> bool:
    interval = int(s.get("interval_s") or 0)
    return interval >= _SPARSE_POLL_INTERVAL_S


def _poll_db_inflow_assessment(
    sections: dict[str, Any],
) -> tuple[bool, bool, str, dict[str, Any]]:
    pol = sections.get("polling") or {}
    ingest = sections.get("ingest") or {}
    db = sections.get("database") or {}
    sources = pol.get("sources") if isinstance(pol.get("sources"), list) else []
    rollup = ingest.get("rollup") if isinstance(ingest.get("rollup"), dict) else {}
    metrics_by_src = rollup.get("source_metrics") if isinstance(rollup.get("source_metrics"), dict) else {}
    integrity_ok = db.get("integrity_ok") is True

    sparse_zero_24h = 0
    high_vol_stalls: list[str] = []
    high_vol_window_zero: list[str] = []

    for s in sources:
        if not s.get("enabled") or not _poll_source_fresh(s):
            continue
        db_24h = int(s.get("db_24h") or 0)
        db_6h = int(s.get("db_6h") if s.get("db_6h") is not None else db_24h)
        sid = str(s.get("id") or "")
        if db_24h > 0:
            continue
        if _poll_source_sparse(s):
            sparse_zero_24h += 1
            continue
        sid_key = sid.lower()
        is_high = sid_key in _HIGH_VOLUME_POLL_SOURCE_IDS
        if not is_high:
            continue
        if db_6h <= 0:
            high_vol_window_zero.append(sid)
            m = metrics_by_src.get(sid) or metrics_by_src.get(sid_key) or {}
            relevant_new = int(m.get("relevant_new") or 0)
            merge_ok = int(m.get("merge_ok") or 0)
            listing_signal = relevant_new > 0 or int(m.get("changed") or 0) > 0
            merge_fail = listing_signal and merge_ok == 0 and int(m.get("probes") or 0) > 0
            if merge_fail:
                high_vol_stalls.append(sid)

    meta = {
        "sparse_ok_zero_db_24h": sparse_zero_24h,
        "high_vol_window_zero": high_vol_window_zero,
        "high_vol_merge_stalls": high_vol_stalls,
        "inflow_window_h": _POLL_INFLOW_WINDOW_H,
    }
    rule = (
        "rule: sparse/COLD (interval≥4h) or low-yield sources with fresh polls are "
        f"not critical on db_24h=0; high-volume only fail when db_{_POLL_INFLOW_WINDOW_H}h=0, "
        "poll fresh, relevant_new>0, merge_ok=0"
    )
    if high_vol_stalls:
        reason = (
            f"merge_stall_sources={','.join(high_vol_stalls)}; "
            f"sparse_ok_zero_db_24h={sparse_zero_24h}; {rule}"
        )
        return False, False, reason, meta
    if high_vol_window_zero and integrity_ok:
        reason = (
            f"high_vol_zero_db_{_POLL_INFLOW_WINDOW_H}h={len(high_vol_window_zero)} "
            f"({','.join(high_vol_window_zero[:6])}{'…' if len(high_vol_window_zero) > 6 else ''}) "
            f"no_merge_stall; sparse_ok_zero_db_24h={sparse_zero_24h}; {rule}"
        )
        return True, len(high_vol_window_zero) >= 2, reason, meta
    reason = (
        f"sparse_ok_zero_db_24h={sparse_zero_24h}; "
        f"enabled_ok_zero_db_24h_nonsparse={len(high_vol_window_zero)}; {rule}"
    )
    return True, sparse_zero_24h >= 12, reason, meta


def _overall_rollup(sections: dict[str, Any]) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    score = 100

    def add_check(
        name: str,
        ok: bool,
        *,
        warn: bool = False,
        reason: str = "",
        penalty: int = 10,
    ) -> None:
        nonlocal score
        level = "pass"
        if not ok:
            level = "warning" if warn else "fail"
            score = max(0, score - penalty)
        checks.append(
            {
                "name": name,
                "level": level,
                "status": level,
                "label": name.replace("_", " ").title(),
                "value": reason or level,
                "detail": reason or level,
                "reason": reason or level,
            }
        )

    hw = sections.get("hardware") or {}
    max_temp = hw.get("max_temp_c")
    if max_temp is not None:
        add_check(
            "pi_thermal",
            max_temp < 75,
            warn=max_temp < 85,
            reason=f"max_temp_c={max_temp}",
            penalty=25 if max_temp >= 85 else (10 if max_temp >= 75 else 0),
        )
    mem = hw.get("mem") or {}
    used_pct = mem.get("used_pct")
    if used_pct is not None:
        add_check(
            "ram",
            used_pct < 85,
            warn=used_pct < 92,
            reason=f"used_pct={used_pct}",
            penalty=15 if used_pct >= 92 else (8 if used_pct >= 85 else 0),
        )
    disk = hw.get("disk_staging") or hw.get("disk_root") or {}
    d_pct = disk.get("used_pct")
    if d_pct is not None:
        add_check(
            "disk",
            d_pct < 85,
            warn=d_pct < 92,
            reason=f"disk_used_pct={d_pct}",
            penalty=20 if d_pct >= 92 else (10 if d_pct >= 85 else 0),
        )

    svc = sections.get("service") or {}
    if svc.get("ok") is False:
        for r in svc.get("degraded_reasons") or ["service_degraded"]:
            add_check("service", False, reason=str(r), penalty=12)
    poll_svc = (svc.get("continuous_poll") or {}) if isinstance(svc.get("continuous_poll"), dict) else {}
    if poll_svc.get("user_poll_enabled") and not poll_svc.get("process_alive") and not poll_svc.get("catchup"):
        add_check("poll_process", False, reason="poll_down", penalty=25)

    pol = sections.get("polling") or {}
    stale = int(pol.get("stale_enabled_no_circuit") or 0)
    if stale:
        add_check(
            "poll_stale_sources",
            stale <= 2,
            warn=stale <= 5,
            reason=f"stale_enabled={stale}",
            penalty=min(30, 5 * stale),
        )
    circuits = int(pol.get("open_circuits_count") or 0)
    if circuits:
        add_check(
            "poll_circuits",
            circuits <= 1,
            warn=True,
            reason=f"open_circuits={circuits}",
            penalty=min(20, 4 * circuits),
        )

    inflow_ok, inflow_warn, inflow_reason, inflow_meta = _poll_db_inflow_assessment(sections)
    if not inflow_ok:
        add_check(
            "poll_zero_db_inflow",
            False,
            reason=inflow_reason,
            penalty=min(25, 8 * len(inflow_meta.get("high_vol_merge_stalls") or [])),
        )
    elif inflow_warn:
        add_check(
            "poll_zero_db_inflow",
            False,
            warn=True,
            reason=inflow_reason,
            penalty=5,
        )

    db = sections.get("database") or {}
    if not (db.get("file") or {}).get("exists"):
        add_check("jobs_db", False, reason="jobs_db_missing", penalty=40)
    integrity_ok = db.get("integrity_ok")
    if integrity_ok is False:
        msg = (db.get("integrity") or {}).get("message") or "quick_check_failed"
        add_check(
            "db_integrity",
            False,
            reason=f"PRAGMA quick_check: {msg}",
            penalty=55,
        )
    elif integrity_ok is True:
        add_check("db_integrity", True, reason="PRAGMA quick_check: ok", penalty=0)

    ingest = sections.get("ingest") or {}
    tail = ingest.get("poll_log_tail") or {}
    wd = ingest.get("poll_log_watchdog") if isinstance(ingest.get("poll_log_watchdog"), dict) else {}
    malformed = int(
        ingest.get("malformed_errors_watchdog")
        if ingest.get("malformed_errors_watchdog") is not None
        else ingest.get("malformed_errors") or tail.get("malformed_errors") or 0
    )
    if malformed > 0:
        tail_total = int(wd.get("malformed_errors_tail") or tail.get("malformed_errors") or 0)
        reason = f"malformed_recent={malformed}"
        if tail_total > malformed:
            reason += f" (tail_historical={tail_total})"
        add_check(
            "db_malformed_log",
            False,
            reason=reason,
            penalty=45,
        )
    merge_fail = int(
        ingest.get("merge_fail_lines_watchdog")
        if ingest.get("merge_fail_lines_watchdog") is not None
        else ingest.get("merge_fail_lines") or tail.get("merge_fail_lines") or 0
    )
    if merge_fail > 0:
        add_check(
            "merge_fail_log",
            False,
            warn=True,
            reason=f"merge_fail_lines={merge_fail}",
            penalty=18,
        )
    merge_err = int(
        ingest.get("merge_writer_errors_watchdog")
        if ingest.get("merge_writer_errors_watchdog") is not None
        else ingest.get("merge_writer_errors") or tail.get("merge_writer_error_lines") or 0
    )
    if merge_err > 0:
        add_check(
            "merge_writer_errors",
            False,
            warn=True,
            reason=f"merge_writer_errors={merge_err}",
            penalty=12,
        )

    fts_lag = (db.get("fts") or {}).get("lag")
    if fts_lag is not None and fts_lag > 500:
        add_check("fts_lag", False, warn=fts_lag > 100, reason=f"lag={fts_lag}", penalty=8)

    resolve = sections.get("resolve") or {}
    wq = resolve.get("work_queue")
    if isinstance(wq, dict):
        err_total = int(wq.get("error_total") if wq.get("error_total") is not None else wq.get("error") or 0)
        err_recent = int(
            wq.get("error_recent") if wq.get("error_recent") is not None else err_total
        )
        window_h = wq.get("error_window_h")
        pending = int(wq.get("pending") or 0)
        if err_recent > 50:
            add_check(
                "work_queue_errors",
                False,
                reason=f"errors_recent={err_recent} (lifetime={err_total}, window_h={window_h})",
                penalty=10,
            )
        elif err_recent > 0:
            add_check(
                "work_queue_errors",
                True,
                warn=True,
                reason=f"errors_recent={err_recent} (lifetime={err_total}, window_h={window_h})",
                penalty=4,
            )
        elif err_total > 50:
            add_check(
                "work_queue_errors",
                True,
                reason=(
                    f"errors_recent=0 (lifetime={err_total}, window_h={window_h}; "
                    "historical-only, not counted for critical)"
                ),
                penalty=0,
            )
        elif pending > 500:
            add_check("work_queue_backlog", False, warn=True, reason=f"pending={pending}", penalty=5)

    fail_count = sum(1 for c in checks if c["level"] == "fail")
    warn_count = sum(1 for c in checks if c["level"] == "warning")
    if fail_count >= 2 or score <= 50:
        status = "critical"
    elif fail_count >= 1 or warn_count >= 1 or score < 85:
        status = "degraded"
    else:
        status = "healthy"
    return {
        "status": status,
        "score": max(0, min(100, score)),
        "checks": checks,
        "fail_count": fail_count,
        "warn_count": warn_count,
    }


def _timed_section(name: str, fn: Callable[[], dict[str, Any]], timings: dict[str, float]) -> dict[str, Any]:
    t0 = time.perf_counter()
    try:
        out = fn()
    except Exception as e:
        out = {"error": str(e)[:200]}
    timings[name] = round((time.perf_counter() - t0) * 1000.0, 1)
    return out


def collect_system_health(*, use_cache: bool = True) -> dict[str, Any]:
    if use_cache:
        cached = _HEALTH_CACHE.get("payload")
        if isinstance(cached, dict):
            age = time.monotonic() - float(_HEALTH_CACHE.get("mono") or 0.0)
            if age < _HEALTH_CACHE_TTL_S:
                out = dict(cached)
                out["cached"] = True
                out["cache_age_s"] = round(age, 2)
                return out
    t0 = time.perf_counter()

    def _sqlite_parts() -> tuple[dict[str, Any], dict[str, float]]:
        local: dict[str, float] = {}
        db = _timed_section("database", _db_section, local)
        resolve = _timed_section("resolve", _resolve_section, local)
        if isinstance(resolve, dict) and isinstance(db, dict):
            resolve["needs_url_total"] = db.get("needs_url_total")
            resolve["needs_url_open"] = db.get("needs_url_open")
        polling = _timed_section("polling", _polling_section, local)
        return {"database": db, "resolve": resolve, "polling": polling}, local

    # Listings/log scans stay off the SQLite thread. systemd overlaps SQL
    # (dbus, not the jobs table). File scans run after that pair.
    def _one(name: str, fn: Callable[[], dict[str, Any]]) -> tuple[dict[str, Any], dict[str, float]]:
        local: dict[str, float] = {}
        return {name: _timed_section(name, fn, local)}, local

    def _disk_parts() -> tuple[dict[str, Any], dict[str, float]]:
        local: dict[str, float] = {}
        return (
            {
                "ingest": _timed_section("ingest", _ingest_section, local),
                "dedup": _timed_section("dedup", _dedup_section, local),
                "web": _timed_section("web", _web_section, local),
            },
            local,
        )

    with ThreadPoolExecutor(max_workers=3) as pool:
        fut_sql = pool.submit(_sqlite_parts)
        fut_svc = pool.submit(_one, "service", _service_section)
        fut_hw = pool.submit(_one, "hardware", _hardware_section)
        sql_parts, sql_times = fut_sql.result()
        svc_parts, svc_times = fut_svc.result()
        hw_parts, hw_times = fut_hw.result()
    disk_parts, disk_times = _disk_parts()
    timings = {**sql_times, **svc_times, **hw_times, **disk_times}
    sections = {
        "hardware": hw_parts["hardware"],
        "service": svc_parts["service"],
        "database": sql_parts["database"],
        "polling": sql_parts["polling"],
        "ingest": disk_parts["ingest"],
        "dedup": disk_parts["dedup"],
        "resolve": sql_parts["resolve"],
        "web": disk_parts["web"],
    }
    _finalize_ingest_watchdog(sections)
    ingest_sec_raw = sections.get("ingest")
    if isinstance(ingest_sec_raw, dict):
        ingest_sec_raw.pop("_poll_log_tail_text", None)
    overall = _overall_rollup(sections)
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
    legacy_status = _menu_status_from_overall(overall["status"])
    reasons = [c["reason"] for c in overall["checks"] if c["level"] != "pass"]
    db_sec = sections.get("database") or {}
    ingest_sec = sections.get("ingest") or {}
    payload = {
        "ok": overall["status"] != "critical",
        "status": legacy_status,
        "integrity_ok": db_sec.get("integrity_ok") is True,
        "malformed_errors": int(
            ingest_sec.get("malformed_errors_watchdog")
            if ingest_sec.get("malformed_errors_watchdog") is not None
            else ingest_sec.get("malformed_errors")
            or (ingest_sec.get("poll_log_tail") or {}).get("malformed_errors")
            or 0
        ),
        "malformed_errors_tail": int(
            (ingest_sec.get("poll_log_tail") or {}).get("malformed_errors") or 0
        ),
        "overall": overall,
        "degraded_reasons": reasons,
        "collected_at": _iso_now(),
        "collect_ms": elapsed_ms,
        "section_ms": timings,
        "cached": False,
        "sections": sections,
    }
    _HEALTH_CACHE["mono"] = time.monotonic()
    _HEALTH_CACHE["payload"] = dict(payload)
    return payload