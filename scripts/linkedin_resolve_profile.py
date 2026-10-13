#!/usr/bin/env python3
"""Dedicated Chrome + CDP browser for LinkedIn apply-URL resolve.

Same *mechanism* as PartyRock (long-lived user-data-dir + CDP attach) —
**separate** profile so LinkedIn cookies never mix with PartyRock/OpenClaw.

Profiles:
  Windows: ``%LOCALAPPDATA%\\JobHunter\\ChromeLinkedInResolve`` (CDP ``:18801``)
  macOS:   ``<job-hunter>/linkedin_resolve_profile`` (legacy CfT)

Override: ``JOB_HUNTER_LINKEDIN_RESOLVE_PROFILE`` /
``JOBHUNTER_LINKEDIN_CHROME_USER_DATA_DIR``.
CDP: ``http://127.0.0.1:18801`` (``JOB_HUNTER_LINKEDIN_RESOLVE_CDP_PORT``;
WSL→Windows: ``JOB_HUNTER_LINKEDIN_RESOLVE_CDP_URL``).

Cookie load: Windows DPAPI + AES-GCM from Chrome ``Local State``; macOS
Keychain + AES-CBC. ``li_at`` *row present* ≠ readable — see
``profile_cookies_readable``.

Never: daily Google Chrome profile, dashboard_ui_profile, PartyRock/OpenClaw
profile (``ChromePartyRock`` / ``:18800``), wipeable fill profiles, CAPTCHA
solve, Easy Apply submit, or applicant PII.

Usage:
  python scripts/linkedin_resolve_profile.py --path
  python scripts/linkedin_resolve_profile.py --status
  python scripts/linkedin_resolve_profile.py --profile-ok
  python scripts/linkedin_resolve_profile.py --login
  scripts\\open_linkedin_windows.ps1   # Windows
  ./open_linkedin_resolve.sh           # macOS / WSL helper
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PROFILE = ROOT / "linkedin_resolve_profile"
# Windows prod Chrome (open_linkedin_windows.ps1) — never PartyRock :18800.
_WIN_DEFAULT_PROFILE = (
    Path(os.environ.get("LOCALAPPDATA") or "") / "JobHunter" / "ChromeLinkedInResolve"
)
LOGIN_URL = "https://www.linkedin.com/login"
FEED_URL = "https://www.linkedin.com/feed/"
DEFAULT_CDP_PORT = 18801
# Brief pause after clean quit so Chromium can flush Cookies to disk (legacy).
COOKIE_FLUSH_WAIT_S = 3.0

sys.path.insert(0, str(Path(__file__).resolve().parent))


def linkedin_resolve_profile_dir() -> Path:
    for key in (
        "JOB_HUNTER_LINKEDIN_RESOLVE_PROFILE",
        "JOBHUNTER_LINKEDIN_CHROME_USER_DATA_DIR",
    ):
        env = (os.environ.get(key) or "").strip()
        if env:
            return Path(env).expanduser().resolve()
    if sys.platform == "win32":
        # Prefer AppData ChromeLinkedInResolve on Windows even before first login
        # creates the folder — matches open_linkedin_windows.ps1 / .bat.
        return _WIN_DEFAULT_PROFILE.resolve()
    return DEFAULT_PROFILE.resolve()


def linkedin_resolve_cdp_port() -> int:
    raw = (os.environ.get("JOB_HUNTER_LINKEDIN_RESOLVE_CDP_PORT") or "").strip()
    if raw:
        try:
            return int(raw)
        except ValueError:
            pass
    return DEFAULT_CDP_PORT


def linkedin_resolve_cdp_http() -> str:
    env = (
        os.environ.get("JOB_HUNTER_LINKEDIN_RESOLVE_CDP_URL")
        or os.environ.get("JOBHUNTER_LINKEDIN_CDP_URL")
        or ""
    ).strip()
    if env:
        return env.rstrip("/")
    return f"http://127.0.0.1:{linkedin_resolve_cdp_port()}"


def linkedin_resolve_cdp_host_port() -> tuple[str, int]:
    from urllib.parse import urlparse

    parsed = urlparse(linkedin_resolve_cdp_http())
    host = parsed.hostname or "127.0.0.1"
    port = parsed.port if parsed.port is not None else linkedin_resolve_cdp_port()
    return host, port


def linkedin_resolve_cdp_ws_endpoint() -> str:
    """Playwright ``connect_over_cdp`` accepts HTTP CDP base URL."""
    return linkedin_resolve_cdp_http()


def login_required_message(profile: Path | None = None) -> str:
    path = profile or linkedin_resolve_profile_dir()
    if sys.platform == "win32":
        return (
            "Open LinkedIn resolve Chrome first: "
            r"scripts\open_linkedin_windows.ps1  or  "
            "python scripts/linkedin_resolve_profile.py --login "
            f"(profile: {path}, CDP :{linkedin_resolve_cdp_port()}). "
            "PartyRock Chrome (:18800) is a different profile."
        )
    return (
        "Open LinkedIn resolve browser first (PartyRock-style CDP): "
        f"./open_linkedin_resolve.sh  or  "
        f"python3 scripts/linkedin_resolve_profile.py --login "
        f"(profile: {path}, CDP :{linkedin_resolve_cdp_port()})"
    )


def profile_in_use_message(profile: Path | None = None) -> str:
    """Legacy message — used when a non-CDP Chromium still holds the profile."""
    path = profile or linkedin_resolve_profile_dir()
    return (
        "A LinkedIn Chromium is using this profile without CDP. "
        f"Quit that window (red X / Cmd+Q), then re-run ./open_linkedin_resolve.sh "
        f"(profile: {path}, CDP :{linkedin_resolve_cdp_port()})."
    )


def profile_looks_initialized(profile: Path | None = None) -> bool:
    """True when Chromium has written a Default profile (cookies may exist)."""
    root = Path(profile) if profile is not None else linkedin_resolve_profile_dir()
    prefs = root / "Default" / "Preferences"
    cookies = root / "Default" / "Cookies"
    network_cookies = root / "Default" / "Network" / "Cookies"
    return prefs.is_file() or cookies.is_file() or network_cookies.is_file()


def _pgrep_user_data_dir(profile: Path) -> list[int]:
    """PIDs whose argv includes this ``--user-data-dir``.

    macOS ``pgrep -f --user-data-dir=...`` treats the pattern as a *flag*
    (illegal option ``--``). Always pass ``pgrep -f -- <pattern>``.
    """
    root = Path(profile).resolve()
    pattern = f"--user-data-dir={root}"
    try:
        out = subprocess.check_output(
            ["/usr/bin/pgrep", "-f", "--", pattern],
            text=True,
            stderr=subprocess.DEVNULL,
        )
    except (subprocess.CalledProcessError, FileNotFoundError, OSError):
        return []
    pids: list[int] = []
    for line in out.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            pids.append(int(line.split(None, 1)[0]))
        except ValueError:
            continue
    return pids


def profile_has_live_browser(profile: Path | None = None) -> bool:
    """True when a Chromium/CfT process holds this user-data-dir."""
    root = Path(profile) if profile is not None else linkedin_resolve_profile_dir()
    return bool(_pgrep_user_data_dir(root))


def cdp_port_open(port: int | None = None, host: str | None = None) -> bool:
    import socket

    default_host, default_port = linkedin_resolve_cdp_host_port()
    h = default_host if host is None else host
    p = default_port if port is None else int(port)
    try:
        with socket.create_connection((h, p), timeout=0.4):
            return True
    except OSError:
        return False


def cdp_http_ready(timeout_s: float = 1.5) -> bool:
    """True if DevTools ``/json/version`` answers. Never kills Chrome."""
    url = linkedin_resolve_cdp_http().rstrip("/") + "/json/version"
    try:
        req = urllib.request.Request(url, method="GET")
        with urllib.request.urlopen(req, timeout=max(0.2, float(timeout_s))) as resp:
            return 200 <= int(resp.status) < 300
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return False


def wait_for_profile_unlock(
    profile: Path | None = None,
    *,
    timeout_s: float = 8.0,
    poll_s: float = 0.5,
) -> bool:
    """Wait until no live browser holds the profile. Never kills that window.

    Returns True if unlocked (or never locked); False if still in use after timeout.
    Kept for legacy callers; PartyRock-style resolve prefers CDP attach instead.
    """
    root = Path(profile) if profile is not None else linkedin_resolve_profile_dir()
    deadline = time.monotonic() + max(0.0, float(timeout_s))
    while True:
        if not profile_has_live_browser(root):
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(max(0.05, float(poll_s)))


def _cookie_db_paths(profile: Path) -> tuple[Path, ...]:
    root = Path(profile)
    return (
        root / "Default" / "Network" / "Cookies",
        root / "Default" / "Cookies",
    )


def profile_has_li_at(profile: Path | None = None) -> bool:
    """True if LinkedIn ``li_at`` session cookie exists (never returns the value)."""
    import sqlite3

    root = Path(profile) if profile is not None else linkedin_resolve_profile_dir()
    for db in _cookie_db_paths(root):
        if not db.is_file():
            continue
        try:
            con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
            try:
                row = con.execute(
                    "SELECT 1 FROM cookies WHERE name = ? LIMIT 1",
                    ("li_at",),
                ).fetchone()
            finally:
                con.close()
            if row:
                return True
        except (sqlite3.Error, OSError):
            continue
    return False


def profile_is_logged_in(profile: Path | None = None) -> bool:
    """Boolean login check for resolve readiness (never prints cookie values)."""
    return profile_cookies_readable(profile)


def cdp_linkedin_cookies(*, cdp_http: str | None = None) -> dict[str, str]:
    """Read LinkedIn cookies from a live Resolve Chrome via CDP.

    Uses browser-level ``Storage.getCookies`` (works while the cookie DB is
    locked or Windows DPAPI cannot decrypt ``Local State``). Returns
    ``{name: value}`` for ``*.linkedin.com`` hosts only. Never logs values.
    Empty dict when CDP is down or ``li_at`` is absent (login page).
    """
    if not cdp_http_ready():
        return {}
    base = (cdp_http or linkedin_resolve_cdp_http()).rstrip("/")
    try:
        from partyrock_tabs import _cdp_browser_call

        result = _cdp_browser_call(
            "Storage.getCookies",
            {},
            cdp_http=base,
            timeout_s=5.0,
        )
    except Exception:
        return {}
    out: dict[str, str] = {}
    for cookie in result.get("cookies") or []:
        if not isinstance(cookie, dict):
            continue
        domain = str(cookie.get("domain") or "").lower()
        if "linkedin" not in domain:
            continue
        name = str(cookie.get("name") or "").strip()
        value = str(cookie.get("value") or "").strip()
        if name and value:
            out[name] = value
    return out


def cdp_has_li_at(*, cdp_http: str | None = None) -> bool:
    """True when live CDP Chrome has a LinkedIn ``li_at`` cookie (never logs it)."""
    return bool(cdp_linkedin_cookies(cdp_http=cdp_http).get("li_at"))


def profile_session_ready(
    profile: Path | None = None,
    *,
    allow_cdp: bool = False,
) -> bool:
    """True when cookies decrypt or a live CDP browser holds a real session.

    ``profile_has_li_at`` only checks the cookie *name* exists — on Windows the
    DB can list ``li_at`` while DPAPI/AES-GCM decrypt fails (wrong profile /
    macOS-only loader). Prefer ``profile_cookies_readable`` for HTTP auth.

    CDP port open + initialized profile is **not** enough (login page still
    answers CDP). Require a live ``li_at`` via ``Storage.getCookies``.
    """
    root = Path(profile) if profile is not None else linkedin_resolve_profile_dir()
    if profile_cookies_readable(root):
        return True
    if allow_cdp and cdp_has_li_at():
        return True
    return False


def _chromium_safe_storage_password() -> bytes | None:
    """macOS Keychain password for Chromium/CfT cookie decryption (never logged)."""
    if sys.platform == "win32":
        return None
    for service in (
        "Chrome for Testing Safe Storage",
        "Chromium Safe Storage",
        "Chrome Safe Storage",
    ):
        try:
            out = subprocess.check_output(
                ["/usr/bin/security", "find-generic-password", "-w", "-s", service],
                text=True,
                stderr=subprocess.DEVNULL,
            )
        except (subprocess.CalledProcessError, FileNotFoundError, OSError):
            continue
        pw = (out or "").strip()
        if pw:
            return pw.encode("utf-8")
    return None


def _windows_dpapi_unprotect(data: bytes) -> bytes | None:
    """Decrypt a DPAPI blob (Local State os_crypt key). Never logs plaintext."""
    if sys.platform != "win32" or not data:
        return None
    import ctypes
    from ctypes import POINTER, byref, c_char, cast, create_string_buffer, string_at
    from ctypes import wintypes

    class DATA_BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", POINTER(c_char))]

    buf = create_string_buffer(data)
    blob_in = DATA_BLOB(len(data), cast(buf, POINTER(c_char)))
    blob_out = DATA_BLOB()
    if not ctypes.windll.crypt32.CryptUnprotectData(
        byref(blob_in), None, None, None, None, 0, byref(blob_out)
    ):
        return None
    try:
        return string_at(blob_out.pbData, blob_out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(blob_out.pbData)


def _chromium_master_key_windows(profile: Path) -> bytes | None:
    """32-byte AES key from Chrome ``Local State`` os_crypt.encrypted_key."""
    import base64

    local_state = Path(profile) / "Local State"
    if not local_state.is_file():
        return None
    try:
        data = json.loads(local_state.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    enc = (data.get("os_crypt") or {}).get("encrypted_key")
    if not enc:
        return None
    try:
        raw = base64.b64decode(enc)
    except (ValueError, TypeError):
        return None
    if not raw.startswith(b"DPAPI"):
        return None
    key = _windows_dpapi_unprotect(raw[5:])
    if not key or len(key) not in (16, 32):
        return None
    return key


def _windows_aes_gcm_decrypt(
    key: bytes, nonce: bytes, ciphertext: bytes, tag: bytes
) -> bytes | None:
    """AES-GCM via Windows BCrypt (no third-party crypto deps)."""
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import byref, c_ulong, c_void_p, create_string_buffer

    class BCRYPT_AUTHENTICATED_CIPHER_MODE_INFO(ctypes.Structure):
        _fields_ = [
            ("cbSize", ctypes.c_ulong),
            ("dwInfoVersion", ctypes.c_ulong),
            ("pbNonce", c_void_p),
            ("cbNonce", ctypes.c_ulong),
            ("pbAuthData", c_void_p),
            ("cbAuthData", ctypes.c_ulong),
            ("pbTag", c_void_p),
            ("cbTag", ctypes.c_ulong),
            ("pbMacContext", c_void_p),
            ("cbMacContext", ctypes.c_ulong),
            ("cbAAD", ctypes.c_ulong),
            ("cbData", ctypes.c_uint64),
            ("dwFlags", ctypes.c_ulong),
        ]

    bcrypt = ctypes.windll.bcrypt
    alg = c_void_p()
    if bcrypt.BCryptOpenAlgorithmProvider(byref(alg), "AES", None, 0):
        return None
    try:
        mode = ctypes.create_unicode_buffer("ChainingModeGCM")
        if bcrypt.BCryptSetProperty(
            alg,
            ctypes.create_unicode_buffer("ChainingMode"),
            mode,
            ctypes.sizeof(mode),
            0,
        ):
            return None
        hkey = c_void_p()
        if bcrypt.BCryptGenerateSymmetricKey(
            alg, byref(hkey), None, 0, key, len(key), 0
        ):
            return None
        try:
            nonce_buf = create_string_buffer(nonce)
            tag_buf = create_string_buffer(tag)
            ct_buf = create_string_buffer(ciphertext)
            out_buf = create_string_buffer(len(ciphertext))
            out_len = c_ulong(0)
            info = BCRYPT_AUTHENTICATED_CIPHER_MODE_INFO()
            info.cbSize = ctypes.sizeof(BCRYPT_AUTHENTICATED_CIPHER_MODE_INFO)
            info.dwInfoVersion = 1
            info.pbNonce = ctypes.cast(nonce_buf, c_void_p)
            info.cbNonce = len(nonce)
            info.pbTag = ctypes.cast(tag_buf, c_void_p)
            info.cbTag = len(tag)
            status = bcrypt.BCryptDecrypt(
                hkey,
                ct_buf,
                len(ciphertext),
                byref(info),
                None,
                0,
                out_buf,
                len(ciphertext),
                byref(out_len),
                0,
            )
            if status:
                return None
            return out_buf.raw[: out_len.value]
        finally:
            bcrypt.BCryptDestroyKey(hkey)
    finally:
        bcrypt.BCryptCloseAlgorithmProvider(alg, 0)


def _plaintext_from_chromium_cookie_bytes(raw: bytes) -> str | None:
    """Strip optional 32-byte domain-bound hash; return printable cookie value."""
    if not raw:
        return None
    if len(raw) > 32:
        try:
            tail = raw[32:].decode("utf-8")
            if tail and all(32 <= ord(c) < 127 for c in tail):
                return tail
        except UnicodeDecodeError:
            pass
    try:
        plain = raw.decode("utf-8")
    except UnicodeDecodeError:
        return None
    if plain and all(32 <= ord(c) < 127 for c in plain):
        return plain
    return None


def _decrypt_chromium_cookie_value_gcm(
    encrypted_value: bytes, *, key: bytes
) -> str | None:
    """Decrypt Windows Chrome v10/v20 AES-GCM cookie blob."""
    if not encrypted_value or len(encrypted_value) < 3 + 12 + 16:
        return None
    if encrypted_value[:3] not in (b"v10", b"v20"):
        return None
    payload = encrypted_value[3:]
    nonce, rest = payload[:12], payload[12:]
    if len(rest) < 17:
        return None
    ciphertext, tag = rest[:-16], rest[-16:]
    raw = _windows_aes_gcm_decrypt(key, nonce, ciphertext, tag)
    if not raw:
        return None
    return _plaintext_from_chromium_cookie_bytes(raw)


def profile_cookies_readable(profile: Path | None = None) -> bool:
    """True when ``li_at`` decrypts to a usable value (HTTP resolve can auth)."""
    try:
        return bool(load_linkedin_cookies(profile).get("li_at"))
    except Exception:
        return False


def _decrypt_chromium_cookie_value(encrypted_value: bytes, *, key: bytes) -> str | None:
    """Decrypt macOS/Linux Chromium v10 AES-CBC cookie blob (never logs value)."""
    import binascii
    import hashlib
    import tempfile

    if not encrypted_value or len(encrypted_value) < 4:
        return None
    if encrypted_value[:3] != b"v10":
        return None
    aes_key = hashlib.pbkdf2_hmac("sha1", key, b"saltysalt", 1003, dklen=16)
    key_hex = binascii.hexlify(aes_key).decode("ascii")
    iv_hex = binascii.hexlify(b" " * 16).decode("ascii")
    payload = encrypted_value[3:]
    path = None
    try:
        with tempfile.NamedTemporaryFile(delete=False) as fh:
            fh.write(payload)
            path = fh.name
        raw = subprocess.check_output(
            [
                "/usr/bin/openssl",
                "enc",
                "-aes-128-cbc",
                "-d",
                "-nopad",
                "-K",
                key_hex,
                "-iv",
                iv_hex,
                "-in",
                path,
            ],
            stderr=subprocess.DEVNULL,
        )
    except (subprocess.CalledProcessError, FileNotFoundError, OSError):
        return None
    finally:
        if path:
            try:
                os.unlink(path)
            except OSError:
                pass
    if not raw:
        return None
    pad = raw[-1]
    if 1 <= pad <= 16 and raw.endswith(bytes([pad]) * pad):
        raw = raw[:-pad]
    return _plaintext_from_chromium_cookie_bytes(raw)


def load_linkedin_cookies(profile: Path | None = None) -> dict[str, str]:
    """Load LinkedIn cookies from the Chromium profile DB for HTTP resolve.

    Returns ``{name: value}`` for ``*.linkedin.com`` hosts. Never prints or
    logs cookie values. Empty dict when the DB is missing / undecryptable.

    Windows uses DPAPI + AES-GCM (Chrome ``Local State`` key). macOS uses
    Keychain + AES-CBC. Presence of an ``li_at`` *row* alone is not enough —
    see ``profile_cookies_readable``.

    Fallback: when the cookie DB is locked or DPAPI cannot unwrap the profile
    key, read from live Resolve Chrome via CDP ``Storage.getCookies`` (same
    profile, port ``:18801``). Still never logs values.
    """
    import sqlite3

    root = Path(profile) if profile is not None else linkedin_resolve_profile_dir()
    win_key = _chromium_master_key_windows(root) if sys.platform == "win32" else None
    mac_key = None if win_key else _chromium_safe_storage_password()
    out: dict[str, str] = {}
    if win_key or mac_key:
        for db in _cookie_db_paths(root):
            if not db.is_file():
                continue
            try:
                con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
            except sqlite3.Error:
                continue
            try:
                rows = con.execute(
                    "SELECT name, value, encrypted_value FROM cookies "
                    "WHERE host_key LIKE '%linkedin%'"
                ).fetchall()
            except sqlite3.Error:
                con.close()
                continue
            try:
                for name, value, encrypted in rows:
                    n = str(name or "").strip()
                    if not n:
                        continue
                    plain = str(value or "").strip()
                    if not plain and encrypted:
                        if win_key:
                            plain = (
                                _decrypt_chromium_cookie_value_gcm(
                                    encrypted, key=win_key
                                )
                                or ""
                            ).strip()
                        elif mac_key:
                            plain = (
                                _decrypt_chromium_cookie_value(
                                    encrypted, key=mac_key
                                )
                                or ""
                            ).strip()
                    if plain:
                        out[n] = plain
            finally:
                con.close()
            if out.get("li_at"):
                break
    if out.get("li_at"):
        return out
    # Disk miss / undecryptable / DB locked while Resolve Chrome holds profile.
    cdp_jar = cdp_linkedin_cookies()
    if cdp_jar.get("li_at"):
        return cdp_jar
    return out


def _clear_stale_singleton(profile: Path) -> None:
    """Remove leftover Singleton* only when no live process holds the profile.

    Never clears while a login/resolve window is open (avoids mid-cookie-flush wipe).
    """
    if not profile.is_dir():
        return
    if profile_has_live_browser(profile):
        return
    for name in ("SingletonLock", "SingletonSocket", "SingletonCookie"):
        try:
            (profile / name).unlink(missing_ok=True)
        except OSError:
            pass


def login_browser_cmd(
    cft: Path,
    profile: Path,
    *,
    url: str | None = LOGIN_URL,
    cdp_port: int | None = None,
) -> list[str]:
    """CfT argv for LinkedIn — headed, persistent profile, CDP (PartyRock-style)."""
    port = linkedin_resolve_cdp_port() if cdp_port is None else int(cdp_port)
    cmd = [
        str(cft),
        f"--user-data-dir={profile}",
        f"--remote-debugging-port={port}",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-sync",
        "--disable-infobars",
    ]
    try:
        from chrome_for_testing import CFT_QUIET_QUIT_ARGS

        cmd.extend(CFT_QUIET_QUIT_ARGS)
    except Exception:
        cmd.extend(
            [
                "--disable-crash-reporter",
                "--disable-breakpad",
                "--disable-features=Crashpad",
                "--hide-crash-restore-bubble",
                "--disable-session-crashed-bubble",
            ]
        )
    if url:
        cmd.append(url)
    else:
        cmd.append("--no-startup-window")
    return cmd


def _is_linkedin_page_url(url: str | None) -> bool:
    return "linkedin.com" in (url or "").lower()


def _linkedin_keep_rank(url: str | None, keep_url: str | None = None) -> int:
    """Lower is better. Prefer current resolve target, then one feed/session tab."""
    low = (url or "").lower()
    keep = (keep_url or "").lower().rstrip("/")
    if keep and keep in low.rstrip("/"):
        return 0
    if any(x in low for x in ("/jobs/view/", "/jobs/collections/", "/jobs/search")):
        return 1
    if "/feed" in low:
        return 2
    if any(x in low for x in ("/login", "/checkpoint/", "/uas/login", "authwall")):
        return 3
    if "linkedin.com" in low:
        return 4
    return 9


def _pick_linkedin_keep_tab(
    tabs: list[dict],
    *,
    keep_url: str | None = None,
) -> dict | None:
    ranked = [t for t in tabs if isinstance(t, dict) and t.get("id")]
    if not ranked:
        return None
    ranked.sort(key=lambda t: (_linkedin_keep_rank(str(t.get("url") or ""), keep_url), str(t.get("id"))))
    return ranked[0]


def reuse_linkedin_session_tab(
    *,
    url: str | None = None,
    cdp_http: str | None = None,
    create_if_missing: bool = True,
) -> dict:
    """Activate one LinkedIn tab on :18801. Never open another if one exists.

    If more than one LinkedIn page is open, close the extras (keep current
    resolve target or a single feed/login). Does not create a tab when
    listing fails — that is how drip ticks piled Feed tabs.
    """
    from partyrock_tabs import close_tab, create_tab, cdp_json, list_page_targets

    base = (cdp_http or linkedin_resolve_cdp_http()).rstrip("/")
    out: dict = {
        "ok": False,
        "reused": False,
        "created": False,
        "kept_id": None,
        "closed": [],
        "linkedin_tabs": 0,
    }
    try:
        pages = list_page_targets(cdp_http=base)
    except Exception as e:
        out["error"] = f"list_failed:{e}"[:200]
        return out
    if not isinstance(pages, list):
        out["error"] = "list_failed:not_a_list"
        return out

    linkedin_tabs = [
        t
        for t in pages
        if isinstance(t, dict) and _is_linkedin_page_url(str(t.get("url") or ""))
    ]
    out["linkedin_tabs"] = len(linkedin_tabs)

    if not linkedin_tabs:
        if not create_if_missing:
            out["ok"] = True
            return out
        try:
            info = create_tab(
                url or FEED_URL,
                cdp_http=base,
                background=True,
                place=False,
            )
        except Exception as e:
            out["error"] = f"create_failed:{e}"[:200]
            return out
        kept = str((info or {}).get("id") or "").strip()
        if not kept:
            out["error"] = "create_failed:no_id"
            return out
        out["ok"] = True
        out["created"] = True
        out["kept_id"] = kept
        return out

    keep = _pick_linkedin_keep_tab(linkedin_tabs, keep_url=url)
    if keep is None:
        out["ok"] = True
        return out
    kept_id = str(keep.get("id") or "").strip()
    out["kept_id"] = kept_id
    try:
        cdp_json(f"/json/activate/{urllib.parse.quote(kept_id, safe='')}", cdp_http=base)
    except Exception:
        pass

    remaining = len(pages)
    closed: list[str] = []
    for tab in linkedin_tabs:
        tid = str(tab.get("id") or "").strip()
        if not tid or tid == kept_id:
            continue
        if remaining <= 1:
            break
        try:
            if close_tab(tid, cdp_http=base):
                closed.append(tid)
                remaining -= 1
        except Exception:
            continue
    out["closed"] = closed
    out["ok"] = True
    out["reused"] = True
    return out


def open_url_via_cdp(
    url: str,
    *,
    cdp_http: str | None = None,
    background: bool = True,
) -> bool:
    """Show *url* in the one LinkedIn session tab (reuse; create only if none).

    Default ``background=True`` is kept for callers; reuse never raises Chrome.
    Interactive ``--login`` still passes ``background=False`` (activate only).
    Never uses osascript / Activate. Never ``/json/new`` when a LinkedIn tab
    already exists.
    """
    del background  # reuse vs create is decided by live tab list, not focus
    out = reuse_linkedin_session_tab(
        url=url,
        cdp_http=cdp_http,
        create_if_missing=True,
    )
    return bool(out.get("ok") and (out.get("reused") or out.get("created") or out.get("kept_id")))


def launch_cft_linkedin_resolve(
    cft: Path,
    *,
    profile: Path | None = None,
    cdp_port: int | None = None,
    url: str | None = None,
) -> None:
    """Start CfT against the LinkedIn resolve profile + CDP (leave running).

    Resolve/ensure with ``url=None`` uses ``--no-startup-window`` (no focus steal).
    Interactive login may pass a URL (Chromium may raise once — intentional).
    Never osascript-activates the CfT app.
    """
    root = Path(profile) if profile is not None else linkedin_resolve_profile_dir()
    port = linkedin_resolve_cdp_port() if cdp_port is None else int(cdp_port)
    root.mkdir(parents=True, exist_ok=True)
    _clear_stale_singleton(root)
    cmd = login_browser_cmd(cft, root, url=url, cdp_port=port)
    assert "--headless" not in cmd and "--incognito" not in cmd
    assert any(a.startswith("--user-data-dir=") for a in cmd)
    assert any(a.startswith("--remote-debugging-port=") for a in cmd)
    # No `open -a` / AppleScript activate — Popen only.
    env = os.environ.copy()
    try:
        from chrome_for_testing import cft_quiet_quit_env

        env.update(cft_quiet_quit_env())
    except Exception:
        pass
    subprocess.Popen(
        cmd,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
        env=env,
    )


def ensure_linkedin_resolve_browser(
    *,
    url: str | None = None,
    wait_s: float = 25.0,
    profile: Path | None = None,
    steal_focus: bool = False,
) -> dict:
    """Ensure LinkedIn resolve CfT+CDP is up (mirror PartyRock ``ensure_*_direct``).

    Leaves the browser running. Reuses an existing CDP instance when possible.
    Never touches PartyRock's ``:18800`` / OpenClaw user-data.
    Never osascript-activates CfT. Opening an extra URL uses a background CDP
    tab unless ``steal_focus=True`` (interactive ``--login`` only).
    """
    from chrome_for_testing import is_daily_google_chrome, resolve_chrome_for_testing

    root = Path(profile) if profile is not None else linkedin_resolve_profile_dir()
    port = linkedin_resolve_cdp_port()
    cdp_http = linkedin_resolve_cdp_http()
    cft = resolve_chrome_for_testing()
    result: dict = {
        "ok": False,
        "profile": str(root),
        "cft": str(cft) if cft else None,
        "cdp_port": port,
        "cdp_http": cdp_http,
        "started": False,
        "via": None,
        "error": None,
        "li_at": False,
        "steal_focus": bool(steal_focus),
    }

    session0_only = False
    try:
        from chrome_ondemand import linkedin_is_session0_only

        session0_only = bool(linkedin_is_session0_only())
    except Exception:
        session0_only = False

    if cdp_port_open() and not session0_only:
        result["via"] = "already_running"
        result["started"] = True
        if url:
            result["opened_url"] = open_url_via_cdp(
                url,
                cdp_http=cdp_http,
                background=not steal_focus,
            )
        result["ok"] = True
        result["li_at"] = profile_has_li_at(root)
        try:
            from chrome_ondemand import LINKEDIN, mark_used

            mark_used(LINKEDIN)
        except Exception:
            pass
        return result

    # Non-CDP Chromium holding the profile blocks attach (old --login without CDP).
    if profile_has_live_browser(root) and not cdp_port_open():
        result["error"] = profile_in_use_message(root)
        result["already_open_no_cdp"] = True
        return result

    if sys.platform == "win32":
        try:
            from chrome_ondemand import start_linkedin_noschtask

            launched = start_linkedin_noschtask(url=url)
        except Exception as e:
            launched = {"ok": False, "error": str(e)[:300]}
        if launched.get("ok") or cdp_port_open():
            deadline = time.monotonic() + wait_s
            while time.monotonic() < deadline and not cdp_port_open():
                time.sleep(0.25)
            if cdp_port_open():
                result["ok"] = True
                result["started"] = True
                result["via"] = launched.get("via") or "noschtask"
                result["li_at"] = profile_has_li_at(root)
                if url and result["via"] == "already_running":
                    result["opened_url"] = open_url_via_cdp(
                        url,
                        cdp_http=cdp_http,
                        background=not steal_focus,
                    )
                return result
            result["error"] = launched.get("error") or (
                f"LinkedIn resolve CDP :{port} did not come up"
            )
            return result
        result["error"] = launched.get("error") or "LinkedIn NoSchTask launch failed"
        return result

    if cft is None:
        result["error"] = (
            "Chrome for Testing / Chromium not found. "
            "Install with: python3 -m playwright install chromium"
        )
        return result
    if is_daily_google_chrome(cft):
        result["error"] = "Refusing daily Google Chrome.app — use Chrome for Testing"
        return result

    # Non-CDP Chromium holding the profile blocks attach (old --login without CDP).
    if profile_has_live_browser(root) and not cdp_port_open():
        result["error"] = profile_in_use_message(root)
        result["already_open_no_cdp"] = True
        return result

    if cdp_port_open():
        result["via"] = "already_running"
        result["started"] = True
    else:
        # Resolve path: url=None → --no-startup-window (no raise). Login may pass url.
        launch_cft_linkedin_resolve(cft, profile=root, cdp_port=port, url=url)
        result["via"] = "cft_direct"
        deadline = time.monotonic() + wait_s
        started = False
        while time.monotonic() < deadline:
            if cdp_port_open(port):
                started = True
                break
            time.sleep(0.25)
        result["started"] = started

    if not cdp_port_open(port):
        result["error"] = f"LinkedIn resolve CDP :{port} did not come up"
        return result

    if url and result["via"] == "already_running":
        result["opened_url"] = open_url_via_cdp(
            url,
            cdp_http=linkedin_resolve_cdp_http(),
            background=not steal_focus,
        )

    result["ok"] = True
    result["li_at"] = profile_has_li_at(root)
    return result


def launch_login_browser(
    *,
    url: str = LOGIN_URL,
    wait: bool = False,
    flush_wait_s: float = COOKIE_FLUSH_WAIT_S,
) -> dict:
    """Open LinkedIn login in the long-lived CfT+CDP browser (PartyRock-style).

    Default leaves the browser running (``wait=False``). ``wait=True`` is a
    legacy path that blocks until the process exits (cookie flush) — prefer
    leaving CDP up so Resolve can attach without relaunch.
    """
    if not wait:
        out = ensure_linkedin_resolve_browser(url=url, steal_focus=True)
        # Normalize keys for callers that expect launch_login_browser shape.
        out.setdefault("waited", False)
        out.setdefault("url", url)
        if out.get("already_open_no_cdp"):
            out["already_open"] = True
        return out

    # Legacy: one-shot headed window that exits when user quits (no CDP attach).
    from chrome_for_testing import is_daily_google_chrome, resolve_chrome_for_testing

    cft = resolve_chrome_for_testing()
    result: dict = {
        "ok": False,
        "profile": str(linkedin_resolve_profile_dir()),
        "cft": str(cft) if cft else None,
        "url": url,
        "waited": True,
        "li_at": False,
        "error": None,
        "cdp_port": linkedin_resolve_cdp_port(),
    }
    if cft is None:
        result["error"] = (
            "Chrome for Testing / Chromium not found. "
            "Install with: python3 -m playwright install chromium"
        )
        return result
    if is_daily_google_chrome(cft):
        result["error"] = "Refusing daily Google Chrome.app — use Chrome for Testing"
        return result

    profile = linkedin_resolve_profile_dir()
    profile.mkdir(parents=True, exist_ok=True)

    if profile_has_live_browser(profile):
        result["error"] = profile_in_use_message(profile)
        result["already_open"] = True
        return result

    _clear_stale_singleton(profile)
    # Legacy wait path still enables CDP so a later Resolve can attach if the
    # user leaves the window open instead of quitting.
    cmd = login_browser_cmd(cft, profile, url=url)
    assert "--headless" not in cmd and "--incognito" not in cmd

    try:
        env = os.environ.copy()
        try:
            from chrome_for_testing import cft_quiet_quit_env

            env.update(cft_quiet_quit_env())
        except Exception:
            pass
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
            env=env,
        )
    except OSError as e:
        result["error"] = str(e)[:300]
        return result

    result["pid"] = proc.pid
    try:
        proc.wait()
    except KeyboardInterrupt:
        result["error"] = (
            "Interrupted while waiting — leave the LinkedIn CDP browser open "
            "(PartyRock-style) or quit with red X / Cmd+Q so cookies flush."
        )
        return result

    if flush_wait_s > 0:
        time.sleep(float(flush_wait_s))
    result["ok"] = True
    result["li_at"] = profile_has_li_at(profile)
    return result


def status_dict() -> dict:
    profile = linkedin_resolve_profile_dir()
    ready = profile_looks_initialized(profile)
    has_li_at_row = profile_has_li_at(profile) if ready else False
    cookies_ok = profile_cookies_readable(profile) if ready else False
    in_use = profile_has_live_browser(profile)
    cdp_up = cdp_port_open()
    cdp_li = cdp_has_li_at() if cdp_up else False
    session_ready = profile_session_ready(profile, allow_cdp=True)
    return {
        "profile": str(profile),
        "exists": profile.is_dir(),
        "initialized": ready,
        "li_at": has_li_at_row,
        "cookies_readable": cookies_ok,
        "logged_in": session_ready,
        "session_ready": session_ready,
        "in_use": in_use,
        "cdp_port": linkedin_resolve_cdp_port(),
        "cdp_up": cdp_up,
        "cdp_li_at": cdp_li,
        "login_hint": (
            login_required_message(profile)
            if not session_ready
            else (
                None
                if cdp_li or cookies_ok
                else (
                    profile_in_use_message(profile)
                    if in_use and not cdp_up
                    else login_required_message(profile)
                )
            )
        ),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    g = parser.add_mutually_exclusive_group(required=True)
    g.add_argument("--path", action="store_true", help="Print profile directory path")
    g.add_argument("--status", action="store_true", help="JSON status (initialized?)")
    g.add_argument(
        "--profile-ok",
        action="store_true",
        help="Print yes/no whether logged_in (li_at present); never print cookie values",
    )
    g.add_argument(
        "--login",
        action="store_true",
        help="Ensure CfT+CDP LinkedIn browser is up and open login (leave running)",
    )
    g.add_argument(
        "--ensure",
        action="store_true",
        help="Ensure LinkedIn resolve CDP is up (no URL); JSON with --json",
    )
    parser.add_argument(
        "--wait",
        action="store_true",
        help="With --login: legacy block until Chrome quits (prefer leave CDP open)",
    )
    parser.add_argument(
        "--no-wait",
        action="store_true",
        help="Deprecated no-op (default already leaves browser running)",
    )
    parser.add_argument("--json", action="store_true", help="JSON for --login/--ensure")
    parser.add_argument(
        "--open-url",
        default=None,
        help="With --ensure/--login: URL to open (default login for --login)",
    )
    args = parser.parse_args(argv)

    if args.path:
        print(linkedin_resolve_profile_dir())
        return 0
    if args.status:
        print(json.dumps(status_dict(), indent=2))
        return 0
    if args.profile_ok:
        # Boolean only — never cookie values.
        print("yes" if profile_is_logged_in() else "no")
        return 0 if profile_is_logged_in() else 1

    if args.ensure:
        url = args.open_url
        out = ensure_linkedin_resolve_browser(url=url)
        if args.json:
            print(json.dumps(out, indent=2))
        elif out.get("ok"):
            print(
                f"LinkedIn resolve CDP ok via={out.get('via')} "
                f"port={out.get('cdp_port')} cft={out.get('cft')}"
            )
        else:
            print(f"error: {out.get('error')}", file=sys.stderr)
        return 0 if out.get("ok") else 1

    # --login (PartyRock-style: leave browser running)
    profile = linkedin_resolve_profile_dir()
    port = linkedin_resolve_cdp_port()
    print(f"LinkedIn resolve profile: {profile}")
    print(f"CDP: http://127.0.0.1:{port}  (same mechanism as PartyRock :18800)")
    print("Sign into LinkedIn in that window; leave it open for Resolve ATS.")
    print("Never use daily Chrome, dashboard UI, PartyRock, or fill profiles.")

    url = args.open_url or LOGIN_URL
    if args.wait:
        out = launch_login_browser(url=url, wait=True)
    else:
        out = ensure_linkedin_resolve_browser(url=url, steal_focus=True)

    if args.json:
        print(json.dumps(out, indent=2))
        return 0 if out.get("ok") else 1

    if out.get("already_open_no_cdp") or out.get("already_open"):
        print(f"error: {out.get('error')}", file=sys.stderr)
        return 2
    if not out.get("ok"):
        print(f"error: {out.get('error')}", file=sys.stderr)
        return 1

    print(f"LinkedIn CDP ok via={out.get('via')} cft={out.get('cft')}")
    if out.get("waited"):
        print(
            "Window closed. logged_in="
            + ("yes" if out.get("li_at") else "no")
            + " (check: python3 scripts/linkedin_resolve_profile.py --profile-ok)"
        )
        return 0 if out.get("li_at") else 1
    print(
        "Browser left running. After feed/home loads, confirm with:\n"
        "  python3 scripts/linkedin_resolve_profile.py --profile-ok\n"
        "Then use Resolve ATS (attaches via CDP — do not quit the window)."
    )
    if out.get("li_at"):
        print("logged_in=yes (li_at present)")
    else:
        print("logged_in=no yet — finish signing in in the open window.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
