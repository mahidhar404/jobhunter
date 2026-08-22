#!/usr/bin/env python3
"""NordVPN CLI helper for opt-in batch SERP reresolve (local Mac).

Never touches VPN when ``NORDVPN_ENABLED=0``. Batch wiring is gated separately
by ``NORDVPN_SERP=1`` or ``--nordvpn`` on ``batch_reresolve_serp.py``.

Safety: never route LinkedIn HTTP / li_at through VPN — batch SERP only uses
public HTML/API search backends.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
LOGS = ROOT / "logs"
DEFAULT_LOG = LOGS / "nordvpn_rotate.log"
DEFAULT_COUNTRIES = (
    "United_States,Canada,Germany,Netherlands,United_Kingdom"
)

# Official Linux NordVPN CLI uses underscored names; macOS WireGuard CLI uses ISO codes.
_COUNTRY_ALIASES: dict[str, str] = {
    "united_states": "US",
    "canada": "CA",
    "germany": "DE",
    "netherlands": "NL",
    "united_kingdom": "UK",
    "france": "FR",
    "spain": "ES",
    "italy": "IT",
    "sweden": "SE",
    "norway": "NO",
    "finland": "FI",
    "denmark": "DK",
    "switzerland": "CH",
    "austria": "AT",
    "belgium": "BE",
    "ireland": "IE",
    "poland": "PL",
    "czech_republic": "CZ",
    "romania": "RO",
    "japan": "JP",
    "singapore": "SG",
    "australia": "AU",
    "new_zealand": "NZ",
    "brazil": "BR",
    "mexico": "MX",
    "india": "IN",
}

_CLI_CANDIDATES = (
    Path.home() / ".local" / "bin" / "nordvpn",
    Path("/opt/homebrew/bin/nordvpn"),
    Path("/usr/local/bin/nordvpn"),
)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def nordvpn_enabled() -> bool:
    """Global kill switch — when false, all VPN ops are no-ops."""
    return os.environ.get("NORDVPN_ENABLED", "1").strip().lower() not in (
        "0",
        "false",
        "no",
        "off",
    )


def skip_rotate() -> bool:
    """When true, never call CLI connect/disconnect (manual NordVPN.app VPN)."""
    return os.environ.get("NORDVPN_SKIP_ROTATE", "").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )


def sudo_cached() -> bool:
    """True when ``sudo -n true`` succeeds (batch can run wg-quick non-interactively)."""
    try:
        proc = subprocess.run(
            ["sudo", "-n", "true"],
            capture_output=True,
            text=True,
            timeout=5.0,
            check=False,
        )
        return proc.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def connect_retries() -> int:
    raw = os.environ.get("NORDVPN_CONNECT_RETRIES", "3").strip()
    try:
        return max(1, int(raw))
    except ValueError:
        return 3


def connect_retry_delay_s() -> float:
    raw = os.environ.get("NORDVPN_CONNECT_RETRY_DELAY_S", "5").strip()
    try:
        return max(0.0, float(raw))
    except ValueError:
        return 5.0


def rotation_mode() -> str:
    """``cli_rotate`` | ``manual_skip`` | ``disabled`` | ``unavailable``."""
    if not nordvpn_enabled():
        return "disabled"
    if skip_rotate():
        return "manual_skip"
    if not cli_available():
        return "unavailable"
    return "cli_rotate"


def parse_countries(raw: str | None = None) -> list[str]:
    text = (raw if raw is not None else os.environ.get("NORDVPN_COUNTRIES", "")).strip()
    if not text:
        text = DEFAULT_COUNTRIES
    out: list[str] = []
    seen: set[str] = set()
    for part in text.split(","):
        c = part.strip()
        if not c:
            continue
        key = c.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(c)
    return out


def normalize_country_for_cli(country: str) -> str:
    """Map Nord Linux-style names (United_States) to macOS CLI codes (US)."""
    raw = str(country or "").strip()
    if not raw:
        return raw
    if len(raw) == 2 and raw.isalpha():
        return raw.upper()
    key = raw.lower().replace(" ", "_").replace("-", "_")
    if key in _COUNTRY_ALIASES:
        return _COUNTRY_ALIASES[key]
    return raw


def cli_path() -> str | None:
    override = os.environ.get("NORDVPN_CLI", "").strip()
    if override:
        p = Path(override).expanduser()
        if p.is_file() and os.access(p, os.X_OK):
            return str(p)
    for candidate in _CLI_CANDIDATES:
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    return shutil.which("nordvpn")


def cli_available() -> bool:
    return cli_path() is not None


def _log(msg: str, *, log_file: Path | None = None) -> None:
    line = f"{_now_iso()} nordvpn: {msg}"
    print(line, file=sys.stderr, flush=True)
    path = log_file or DEFAULT_LOG
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except OSError:
        pass


def _run(args: list[str], *, timeout: float = 120.0) -> subprocess.CompletedProcess[str]:
    exe = cli_path()
    if not exe:
        raise FileNotFoundError("nordvpn CLI not found")
    return subprocess.run(
        [exe, *args],
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


def status(*, log_file: Path | None = None) -> dict[str, Any]:
    """Return parsed ``nordvpn status`` fields (best-effort)."""
    if not nordvpn_enabled():
        return {"enabled": False, "connected": False, "country": None, "raw": ""}
    if not cli_available():
        return {"enabled": True, "connected": False, "country": None, "raw": "", "error": "cli_missing"}

    try:
        proc = _run(["status"])
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError) as e:
        return {"enabled": True, "connected": False, "country": None, "error": str(e)[:120]}

    raw = (proc.stdout or "") + (proc.stderr or "")
    blob = raw.lower()
    first_line = raw.splitlines()[0].strip().lower() if raw.splitlines() else ""
    connected = (
        "status: connected" in blob
        or "you are connected" in blob
        or first_line == "connected"
    )
    country = None
    for line in raw.splitlines():
        low = line.lower().strip()
        if low.startswith("country:") or low.startswith("current server:"):
            country = line.split(":", 1)[-1].strip() or None
            break
        if low.startswith("server:"):
            country = line.split(":", 1)[-1].strip() or None
            break
        if low.startswith("hostname:") and "#" in line:
            # e.g. us1234.nordvpn.com (#1234 United States)
            tail = line.split("#", 1)[-1].strip()
            if tail.endswith(")"):
                tail = tail[:-1].strip()
            if tail:
                country = tail
        # macOS WireGuard CLI: " IP: 1.2.3.4 (City, US)"
        if " ip:" in low or low.startswith("ip:"):
            if "(" in line and ")" in line:
                loc = line.rsplit("(", 1)[-1].rsplit(")", 1)[0].strip()
                if "," in loc:
                    country = loc.rsplit(",", 1)[-1].strip() or country
                elif loc:
                    country = loc
    return {
        "enabled": True,
        "connected": connected,
        "country": country,
        "returncode": proc.returncode,
        "raw": raw.strip()[:500],
    }


def _connect_output_transient(output: str) -> bool:
    """Best-effort: SSL/API blips from nordvpn-cli-macos are often retryable."""
    blob = (output or "").lower()
    needles = (
        "handshake operation timed out",
        "failed to fetch servers",
        "failed to fetch countries",
        "connecttimeout",
        "readtimeout",
        "connection reset",
        "temporary failure",
        "name or service not known",
    )
    return any(n in blob for n in needles)


def connect_country(
    country: str,
    *,
    log_file: Path | None = None,
) -> bool:
    """Connect to ``country`` (NordVPN CLI name, e.g. United_States)."""
    if not nordvpn_enabled():
        _log("connect skipped (NORDVPN_ENABLED=0)", log_file=log_file)
        return False
    if skip_rotate():
        _log("connect skipped (NORDVPN_SKIP_ROTATE=1 manual VPN)", log_file=log_file)
        return False
    if not cli_available():
        _log("connect failed: nordvpn CLI not installed", log_file=log_file)
        return False
    c = normalize_country_for_cli(str(country or "").strip())
    if not c:
        return False
    attempts = connect_retries()
    delay_s = connect_retry_delay_s()
    last_tail = ""
    for attempt in range(1, attempts + 1):
        try:
            proc = _run(["connect", c], timeout=180.0)
        except (FileNotFoundError, subprocess.TimeoutExpired, OSError) as e:
            _log(f"connect {c} error attempt={attempt}/{attempts}: {e}", log_file=log_file)
            if attempt < attempts:
                time.sleep(delay_s)
                continue
            return False
        ok = proc.returncode == 0
        last_tail = ((proc.stdout or "") + (proc.stderr or "")).strip().replace("\n", " ")[:240]
        if ok:
            _log(f"connected country={c} | {last_tail}", log_file=log_file)
            return True
        transient = _connect_output_transient(last_tail)
        _log(
            f"connect {c} failed rc={proc.returncode} attempt={attempt}/{attempts}"
            f" transient={transient} | {last_tail}",
            log_file=log_file,
        )
        if transient and attempt < attempts:
            time.sleep(delay_s)
            continue
        return False
    _log(f"connect {c} exhausted retries | {last_tail}", log_file=log_file)
    return False


def disconnect(*, log_file: Path | None = None) -> bool:
    if not nordvpn_enabled():
        _log("disconnect skipped (NORDVPN_ENABLED=0)", log_file=log_file)
        return False
    if not cli_available():
        return False
    try:
        proc = _run(["disconnect"], timeout=60.0)
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError) as e:
        _log(f"disconnect error: {e}", log_file=log_file)
        return False
    ok = proc.returncode == 0
    _log(f"disconnect rc={proc.returncode}", log_file=log_file)
    return ok


class CountryRotator:
    """Cycle through configured NordVPN countries."""

    def __init__(
        self,
        countries: list[str] | None = None,
        *,
        start_index: int = 0,
        log_file: Path | None = None,
    ) -> None:
        self.countries = list(countries or parse_countries())
        self._idx = max(0, int(start_index or 0)) % max(1, len(self.countries) or 1)
        self.last_country: str | None = None
        self.log_file = log_file

    @property
    def index(self) -> int:
        return self._idx

    def rotate(self) -> str | None:
        """Advance to next country and connect. Returns country name or None."""
        if not self.countries:
            _log("rotate skipped: no countries configured", log_file=self.log_file)
            return None
        if not nordvpn_enabled():
            _log("rotate skipped (NORDVPN_ENABLED=0)", log_file=self.log_file)
            return None
        if skip_rotate():
            _log("rotate skipped (NORDVPN_SKIP_ROTATE=1 manual VPN)", log_file=self.log_file)
            return None
        if not cli_available():
            _log("rotate skipped: nordvpn CLI not installed", log_file=self.log_file)
            return None
        country = self.countries[self._idx % len(self.countries)]
        self._idx = (self._idx + 1) % len(self.countries)
        if connect_country(country, log_file=self.log_file):
            self.last_country = country
            return country
        return None


def rotate_countries(
    *,
    countries: list[str] | None = None,
    start_index: int = 0,
    log_file: Path | None = None,
) -> str | None:
    """One-shot rotate helper."""
    rot = CountryRotator(countries, start_index=start_index, log_file=log_file)
    return rot.rotate()
