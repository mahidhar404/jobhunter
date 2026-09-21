#!/usr/bin/env python3
"""Per-site ATS account passwords for fastfill (workspace web_keys.json).

Never log raw passwords — callers must mask as *** in prints.
Dummy/test runs use formula passwords; real mode may reuse stored site keys.
Do NOT put passwords in Flash prompts or learned_fields.

Namespacing: dummy/test-mode upserts pass namespace="dummy" and are stored
under a ``dummy:``-prefixed host key so they can never overwrite a possibly
real stored credential. lookup() prefers the real entry and falls back to the
dummy entry (backward compat with existing flat entries).

Passwords: new accounts use HMAC(pepper, company) — the pepper lives in
web_keys.json itself, so the scheme is deterministic per company across runs
but not derivable from source. The legacy ``Pswdpswd@912*`` prefix remains
only for reading pre-existing stored entries.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import sys
import warnings
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from jobhunter.platform.lock import LOCK_EX, LOCK_UN, flock  # noqa: E402
WEB_KEYS_PATH = ROOT / "web_keys.json"
LOCK_FILE = WEB_KEYS_PATH.with_suffix(".json.lock")
CREDENTIALS_PATH = ROOT / "credentials.json"
DESKTOP_DOCS = Path.home() / "Desktop" / "Command Center" / "Documents"
DESKTOP_SYMLINK = DESKTOP_DOCS / "web_keys.json"

# Dummy/test-mode entries live under a prefixed host key so they can never
# overwrite possibly-real stored credentials (dummy runs mint fresh accounts).
_DUMMY_KEY_PREFIX = "dummy:"
_ATS_MAX_PASSWORD_LEN = 64
# Legacy public formula kept only for reading pre-existing stored entries.
_LEGACY_PASSWORD_PREFIX = "Pswdpswd@912*"


def sanitize_company(name: str) -> str:
    """Alphanumerics only; strip spaces and punctuation."""
    return re.sub(r"[^A-Za-z0-9]", "", (name or "").strip())


_PEPPER: bytes | None = None


def _secret_pepper() -> bytes:
    """Host-derived password pepper from web_keys.json (generated on first use).

    Cached per process after first resolution: if the file cannot be written,
    passwords stay consistent within the run instead of silently rotating
    between the create-account fill and its confirm field.
    """
    global _PEPPER
    if _PEPPER is not None:
        return _PEPPER
    data = load_web_keys()
    pepper = str(data.get("password_pepper") or "")
    if not pepper:
        pepper = os.urandom(32).hex()
        try:
            WEB_KEYS_PATH.parent.mkdir(parents=True, exist_ok=True)
            WEB_KEYS_PATH.write_text(json.dumps(data | {"password_pepper": pepper}, indent=2) + "\n", encoding="utf-8")
            try:
                os.chmod(WEB_KEYS_PATH, 0o600)
            except OSError:
                pass
        except OSError as e:
            warnings.warn(
                "web_keys password_pepper persist failed; generated passwords "
                f"are deterministic per-process only ({e})",
                stacklevel=2,
            )
    _PEPPER = pepper.encode("utf-8")
    return _PEPPER


def make_password(company: str) -> str:
    """HMAC(pepper, company) in the legacy charset/length conventions (~64).

    Deterministic per company across runs; not derivable from source because
    the pepper lives only in web_keys.json. Existing stored entries untouched.
    """
    sanitized = sanitize_company(company) or "Company"
    digest = hmac.new(_secret_pepper(), sanitized.encode("utf-8"), hashlib.sha256)
    token = digest.hexdigest()
    prefix = _legacy_prefix()
    budget = max(1, _ATS_MAX_PASSWORD_LEN - len(prefix))
    return f"{prefix}{token[:budget]}"


def _legacy_prefix() -> str:
    return _LEGACY_PASSWORD_PREFIX


def looks_like_legacy_password(pw: str | None) -> bool:
    return bool(pw) and str(pw).startswith(_LEGACY_PASSWORD_PREFIX)


@contextmanager
def _locked_web_keys_for_write() -> Iterator[dict]:
    """Exclusive flock around upsert's read-modify-write (pattern: jobs_lock.py).

    Locks a sibling .lock file so unlocked plain reads of web_keys.json are
    unaffected; released automatically even if the process crashes.
    """
    LOCK_FILE.touch(exist_ok=True)
    with open(LOCK_FILE, "r+") as lockfile:
        flock(lockfile, LOCK_EX)
        try:
            yield load_web_keys_unlocked()
        finally:
            flock(lockfile, LOCK_UN)


def load_web_keys_unlocked() -> dict:
    return load_web_keys()


def company_from_host(host: str | None) -> str:
    """Most-specific label of a hosted ATS hostname (skips wd1..wd6 etc).

    quantiphi from quantiphi.wd1.myworkdayjobs.com; jobs from
    jobs.lever.co; ashbyhq subdomains keep their tenant label. First-label
    extraction collided across every Workday tenant on shared hosts.
    """
    h = (host or "").strip().lower()
    if not h:
        return "Company"
    labels = [p for p in h.split(".") if p]
    if not labels:
        return "Company"
    if len(labels) == 1:
        return labels[0].capitalize()
    _SHARED_LABELS = frozenset(
        {"www", "jobs", "job", "careers", "career", "apply", "applytojob",
         "boards", "board", "jobscore", "recruit", "ashbyhq", "greenhouse",
         "lever", "workable", "bamboohr", "recruitee", "myworkdayjobs",
         "myworkdaysite", "icims", "smartrecruiters", "phenom", "taleo"}
    )
    for label in labels:
        if label not in _SHARED_LABELS:
            return label.capitalize()
    return labels[0].capitalize()


def host_key(host: str, *, namespace: str = "real") -> str:
    """Storage key for a host entry: real → flat (backward compat), dummy → prefixed."""
    h = (host or "").strip().lower()
    return f"{_DUMMY_KEY_PREFIX}{h}" if namespace == "dummy" else h


def lookup(host: str) -> dict | None:
    """Return site entry by hostname, or None.

    Prefers the real (flat) entry; falls back to the dummy-namespaced entry.
    """
    h = (host or "").strip().lower()
    if not h:
        return None
    sites = load_web_keys().get("sites") or {}
    entry = sites.get(h)
    if isinstance(entry, dict):
        return dict(entry)
    dummy_entry = sites.get(f"{_DUMMY_KEY_PREFIX}{h}")
    return dict(dummy_entry) if isinstance(dummy_entry, dict) else None


def lookup_namespace(host: str, *, namespace: str = "real") -> dict | None:
    """Return the site entry stored under exactly this namespace, or None."""
    h = (host or "").strip().lower()
    if not h:
        return None
    sites = load_web_keys().get("sites") or {}
    entry = sites.get(host_key(h, namespace=namespace))
    return dict(entry) if isinstance(entry, dict) else None


def _ensure_desktop_symlink(target: Path) -> None:
    """Symlink ~/Desktop/Command Center/Documents/web_keys.json → workspace file."""
    try:
        DESKTOP_DOCS.mkdir(parents=True, exist_ok=True)
        if DESKTOP_SYMLINK.is_symlink():
            return
        if DESKTOP_SYMLINK.exists():
            warnings.warn(
                f"web_keys desktop path exists and is not a symlink; "
                f"leaving alone: {DESKTOP_SYMLINK}",
                stacklevel=2,
            )
            return
        DESKTOP_SYMLINK.symlink_to(target.resolve())
    except OSError as e:
        warnings.warn(f"web_keys desktop symlink skipped: {e}", stacklevel=2)


def _migrate_from_credentials(data: dict) -> dict:
    """One-time copy of credentials.json sites into empty web_keys (no logging)."""
    sites = data.setdefault("sites", {})
    if sites:
        return data
    if not CREDENTIALS_PATH.is_file():
        return data
    try:
        raw = json.loads(CREDENTIALS_PATH.read_text(encoding="utf-8"))
    except Exception:
        return data
    cred_sites = raw.get("sites") if isinstance(raw, dict) else None
    if not isinstance(cred_sites, dict):
        return data
    for host, entry in cred_sites.items():
        if not isinstance(entry, dict):
            continue
        h = str(host or "").strip().lower()
        if not h:
            continue
        sites[h] = {
            "company": entry.get("company") or company_from_host(h),
            "email": entry.get("email") or "",
            "password": entry.get("password") or "",
            "created_at": entry.get("created_at")
            or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "job_id": entry.get("job_id"),
            "source": entry.get("source") or "credentials_migrate",
        }
    return data


def load_web_keys() -> dict:
    """Load web_keys.json; create empty {"sites": {}} if missing."""
    path = WEB_KEYS_PATH
    default_path = ROOT / "web_keys.json"
    allow_migrate = path.resolve() == default_path.resolve()
    if not path.is_file():
        data: dict[str, Any] = {"sites": {}}
        if allow_migrate:
            data = _migrate_from_credentials(data)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
            try:
                os.chmod(path, 0o600)
            except OSError:
                pass
        except OSError:
            pass
        if allow_migrate:
            _ensure_desktop_symlink(path)
        return data
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        data = {"sites": {}}
    if not isinstance(data, dict):
        data = {"sites": {}}
    data.setdefault("sites", {})
    if allow_migrate and not data["sites"]:
        before = dict(data.get("sites") or {})
        data = _migrate_from_credentials(data)
        if data.get("sites") != before:
            try:
                path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
            except OSError:
                pass
    if allow_migrate:
        _ensure_desktop_symlink(path)
    return data


def upsert(
    host: str,
    *,
    company: str,
    email: str,
    password: str,
    job_id: str | None = None,
    source: str = "fastfill",
    namespace: str = "real",
) -> None:
    """Create or update a site entry (lazy-creates web_keys.json).

    namespace="dummy" stores under a ``dummy:``-prefixed key so test runs can
    never overwrite possibly-real stored credentials for the same host.
    """
    h = (host or "").strip().lower()
    if not h:
        return
    with _locked_web_keys_for_write() as data:
        sites = data.setdefault("sites", {})
        key = host_key(h, namespace=namespace)
        prev = sites.get(key) if isinstance(sites.get(key), dict) else {}
        sites[key] = {
            "company": company or prev.get("company") or company_from_host(h),
            "email": email or prev.get("email") or "",
            "password": password or prev.get("password") or "",
            "created_at": prev.get("created_at")
            or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "job_id": job_id if job_id is not None else prev.get("job_id"),
            "source": source or prev.get("source") or "fastfill",
        }
        if namespace == "dummy":
            sites[key]["namespace"] = "dummy"
        WEB_KEYS_PATH.parent.mkdir(parents=True, exist_ok=True)
        WEB_KEYS_PATH.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    try:
        os.chmod(WEB_KEYS_PATH, 0o600)
    except OSError:
        pass
    if WEB_KEYS_PATH.resolve() == (ROOT / "web_keys.json").resolve():
        _ensure_desktop_symlink(WEB_KEYS_PATH)


def ensure_password_for_company(
    company: str,
    values: dict,
    *,
    host: str | None = None,
    email: str | None = None,
) -> str:
    """Set PASSWORD and PASSWORD_CONFIRM on values; return password.

    Prefers lookup(host) password when present (and email matches when both set).
    Falls back to make_password keyed on the FULL host when available (unique
    per tenant even on shared ATS hosts), else the company label.
    """
    from field_map import EMAIL, PASSWORD, PASSWORD_CONFIRM

    host_n = (host or "").strip().lower() or None
    email_pref = (email or values.get(EMAIL) or "").strip()
    stored = lookup(host_n) if host_n else None
    pw = ""
    if stored and (stored.get("password") or "").strip():
        stored_email = str(stored.get("email") or "").strip()
        if not email_pref or not stored_email or stored_email.lower() == email_pref.lower():
            pw = str(stored["password"]).strip()
    if not pw:
        label = (company or "").strip() or company_from_host(host_n)
        pw = make_password(host_n or label)
    values[PASSWORD] = pw
    values[PASSWORD_CONFIRM] = pw
    return pw


def mask_password(pw: str | None) -> str:
    """Always *** for logs — never echo secrets."""
    return "***" if pw else ""
