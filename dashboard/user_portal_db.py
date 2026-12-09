"""Isolated SQLite user/auth/application store for the multi-user Portal.

Stored in ``data/user_portal.db`` (separate from ``data/jobs.db``) so continuous
polling on the Orange Pi never contends with portal user writes, and user
actions can never touch Yogesh's personal ``jobs.status`` column.

MicroSD WAL safety PRAGMAs mirror ``scripts/jobs_db.py``:
  - ``PRAGMA journal_mode=WAL``
  - ``PRAGMA synchronous=FULL``
  - ``PRAGMA mmap_size=0``
  - ``PRAGMA foreign_keys=ON``
  - ``PRAGMA journal_size_limit=16777216``
"""

from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
import smtplib
import sqlite3
import threading
import time
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone
from email.message import EmailMessage
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PORTAL_DB_PATH = ROOT / "data" / "user_portal.db"

PORTAL_COOKIE_NAME = "jh_portal_session"
SESSION_TTL_S = 14 * 24 * 3600  # 14 days; enforced on lookup
SESSION_TOUCH_INTERVAL_S = 300  # avoid microSD write on every GET
VERIFY_TOKEN_TTL_S = 24 * 3600

MIN_PASSWORD_LEN = 10
LOGIN_FAIL_LIMIT = 8
LOGIN_FAIL_WINDOW_S = 15 * 60
MAX_PASSWORD_LEN = 128
MAX_EMAIL_LEN = 254

VALID_USER_STATUSES = frozenset({"open", "in_progress", "stuck", "applied"})
STORED_USER_STATUSES = frozenset({"in_progress", "stuck", "applied"})

_EMAIL_RE = re.compile(
    r"^[a-z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
    r"(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+$"
)

# scrypt parameters tuned for ARM SBC (Orange Pi: ~16 MiB RAM, ~30-60ms per hash).
_SCRYPT_N = 16384
_SCRYPT_R = 8
_SCRYPT_P = 1
_SCRYPT_DKLEN = 32
_PBKDF2_ITERS = 200_000

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  email TEXT NOT NULL UNIQUE,
  display_name TEXT NOT NULL DEFAULT '',
  password_hash TEXT NOT NULL,
  role TEXT NOT NULL DEFAULT 'user' CHECK(role = 'user'),
  email_verified INTEGER NOT NULL DEFAULT 0,
  verify_token_hash TEXT,
  verify_expires_at INTEGER,
  state_rev INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  last_login_at TEXT
);

CREATE TABLE IF NOT EXISTS user_sessions (
  token_hash TEXT PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  created_at INTEGER NOT NULL,
  expires_at INTEGER NOT NULL,
  last_seen_at INTEGER NOT NULL,
  ip TEXT NOT NULL DEFAULT '',
  user_agent TEXT NOT NULL DEFAULT ''
);

CREATE INDEX IF NOT EXISTS idx_user_sessions_user_id
  ON user_sessions(user_id);
CREATE INDEX IF NOT EXISTS idx_user_sessions_expires_at
  ON user_sessions(expires_at);

CREATE TABLE IF NOT EXISTS user_applications (
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  job_id TEXT NOT NULL,
  status TEXT NOT NULL CHECK(status IN ('in_progress', 'stuck', 'applied')),
  updated_at TEXT NOT NULL,
  PRIMARY KEY (user_id, job_id)
);

CREATE INDEX IF NOT EXISTS idx_user_apps_user_status
  ON user_applications(user_id, status, updated_at DESC);

CREATE TABLE IF NOT EXISTS login_failures (
  email TEXT NOT NULL,
  failed_at INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_login_failures_email_time
  ON login_failures(email, failed_at);
"""

_init_lock = threading.Lock()
_initialized_paths: set[str] = set()


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def portal_db_path() -> Path:
    env = (os.environ.get("JOBHUNTER_PORTAL_DB") or "").strip()
    return Path(env) if env else DEFAULT_PORTAL_DB_PATH


def normalize_email(raw: str | None) -> str:
    return str(raw or "").strip().lower()


def validate_email(email: str) -> str:
    norm = normalize_email(email)
    if not norm or len(norm) > MAX_EMAIL_LEN or not _EMAIL_RE.match(norm):
        raise ValueError("Please enter a valid email address.")
    return norm


def validate_password(password: str | None) -> str:
    if not isinstance(password, str):
        raise ValueError("Password is required.")
    if len(password) < MIN_PASSWORD_LEN:
        raise ValueError(f"Password must be at least {MIN_PASSWORD_LEN} characters.")
    if len(password) > MAX_PASSWORD_LEN:
        raise ValueError(f"Password must be at most {MAX_PASSWORD_LEN} characters.")
    return password


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    pw_bytes = password.encode("utf-8")
    if hasattr(hashlib, "scrypt"):
        dk = hashlib.scrypt(
            pw_bytes,
            salt=salt,
            n=_SCRYPT_N,
            r=_SCRYPT_R,
            p=_SCRYPT_P,
            dklen=_SCRYPT_DKLEN,
            maxmem=64 * 1024 * 1024,
        )
        return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${salt.hex()}${dk.hex()}"
    dk = hashlib.pbkdf2_hmac("sha256", pw_bytes, salt, _PBKDF2_ITERS, dklen=32)
    return f"pbkdf2_sha256${_PBKDF2_ITERS}${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    if not password or not stored_hash:
        return False
    parts = stored_hash.split("$")
    pw_bytes = password.encode("utf-8")
    try:
        if parts[0] == "scrypt" and len(parts) == 6 and hasattr(hashlib, "scrypt"):
            n = int(parts[1])
            r = int(parts[2])
            p = int(parts[3])
            salt = bytes.fromhex(parts[4])
            expected = bytes.fromhex(parts[5])
            derived = hashlib.scrypt(
                pw_bytes,
                salt=salt,
                n=n,
                r=r,
                p=p,
                dklen=len(expected),
                maxmem=128 * 1024 * 1024,
            )
            return hmac.compare_digest(derived, expected)
        if parts[0] == "pbkdf2_sha256" and len(parts) == 4:
            iters = int(parts[1])
            salt = bytes.fromhex(parts[2])
            expected = bytes.fromhex(parts[3])
            derived = hashlib.pbkdf2_hmac(
                "sha256", pw_bytes, salt, iters, dklen=len(expected)
            )
            return hmac.compare_digest(derived, expected)
    except (ValueError, TypeError):
        return False
    return False


# Precomputed dummy hash for constant-time rejection of unknown emails.
_DUMMY_HASH = hash_password("dummy-timing-equalizer-password")


def hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _apply_portal_pragmas(conn: sqlite3.Connection) -> None:
    for stmt in (
        "PRAGMA journal_mode=WAL",
        "PRAGMA synchronous=FULL",
        "PRAGMA mmap_size=0",
        "PRAGMA foreign_keys=ON",
        "PRAGMA busy_timeout=5000",
        "PRAGMA temp_store=MEMORY",
        "PRAGMA cache_size=-4096",
        "PRAGMA journal_size_limit=16777216",
    ):
        try:
            conn.execute(stmt)
        except sqlite3.Error:
            pass


def connect_portal_db(path: Path | None = None) -> sqlite3.Connection:
    db_path = Path(path) if path is not None else portal_db_path()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=5.0, isolation_level=None)
    conn.row_factory = sqlite3.Row
    _apply_portal_pragmas(conn)
    key = str(db_path.resolve())
    if key not in _initialized_paths:
        with _init_lock:
            if key not in _initialized_paths:
                conn.executescript(_SCHEMA_SQL)
                _initialized_paths.add(key)
    _ensure_login_failures(conn)
    return conn


def _ensure_login_failures(conn: sqlite3.Connection) -> None:
    """Create the durable lockout table even if this file was initialized earlier."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS login_failures (
          email TEXT NOT NULL,
          failed_at INTEGER NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_login_failures_email_time
          ON login_failures(email, failed_at)
        """
    )


def init_portal_db(path: Path | None = None) -> Path:
    db_path = Path(path) if path is not None else portal_db_path()
    conn = connect_portal_db(db_path)
    try:
        conn.executescript(_SCHEMA_SQL)
    finally:
        conn.close()
    return db_path


def smtp_configured() -> bool:
    return bool((os.environ.get("JOBHUNTER_SMTP_HOST") or "").strip())


def require_email_verification() -> bool:
    raw = (os.environ.get("JOBHUNTER_PORTAL_REQUIRE_VERIFICATION") or "").strip().lower()
    if raw in ("1", "true", "yes", "on"):
        return True
    if raw in ("0", "false", "no", "off"):
        return False
    return smtp_configured()


def send_verification_email(email: str, verify_token: str) -> tuple[bool, str]:
    """Send verification link via stdlib SMTP when JOBHUNTER_SMTP_HOST is set.

    Works cleanly without external paid dependencies; returns ``(False, "smtp_unconfigured")``
    when SMTP env vars are absent.
    """
    host = (os.environ.get("JOBHUNTER_SMTP_HOST") or "").strip()
    if not host:
        return False, "smtp_unconfigured"
    port = int((os.environ.get("JOBHUNTER_SMTP_PORT") or "587").strip() or "587")
    user = (os.environ.get("JOBHUNTER_SMTP_USER") or "").strip()
    passwd = os.environ.get("JOBHUNTER_SMTP_PASS") or ""
    sender = (os.environ.get("JOBHUNTER_SMTP_FROM") or user or "noreply@localhost").strip()
    use_ssl = (os.environ.get("JOBHUNTER_SMTP_SSL") or "").strip().lower() in ("1", "true", "yes")
    base_url = (os.environ.get("JOBHUNTER_PUBLIC_BASE_URL") or "http://127.0.0.1:8787").rstrip("/")
    verify_url = f"{base_url}/api/u/auth/verify?token={verify_token}"

    msg = EmailMessage()
    msg["Subject"] = "Verify your Job Hunter Portal account"
    msg["From"] = sender
    msg["To"] = email
    msg.set_content(
        "Welcome to the Job Hunter Portal.\n\n"
        f"Click to verify your email address:\n{verify_url}\n\n"
        "This link expires in 24 hours. If you did not register, ignore this message.\n"
    )
    try:
        if use_ssl:
            with smtplib.SMTP_SSL(host, port, timeout=10) as smtp:
                if user:
                    smtp.login(user, passwd)
                smtp.send_message(msg)
        else:
            with smtplib.SMTP(host, port, timeout=10) as smtp:
                smtp.ehlo()
                try:
                    smtp.starttls()
                    smtp.ehlo()
                except smtplib.SMTPException:
                    pass
                if user:
                    smtp.login(user, passwd)
                smtp.send_message(msg)
        return True, "sent"
    except Exception as exc:
        return False, f"smtp_error:{type(exc).__name__}"


@dataclass(frozen=True)
class PortalUser:
    id: int
    email: str
    display_name: str
    role: str
    email_verified: bool
    state_rev: int

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "email": self.email,
            "display_name": self.display_name,
            "role": self.role,
            "email_verified": self.email_verified,
            "state_rev": self.state_rev,
        }


def _row_to_user(row: sqlite3.Row) -> PortalUser:
    return PortalUser(
        id=int(row["id"]),
        email=str(row["email"]),
        display_name=str(row["display_name"] or ""),
        role="user",
        email_verified=bool(row["email_verified"]),
        state_rev=int(row["state_rev"] or 1),
    )


class AuthError(Exception):
    def __init__(self, message: str, status: int = 400, code: str = "auth_error"):
        super().__init__(message)
        self.message = message
        self.status = status
        self.code = code


class AuthRateLimiter:
    """Bounded in-memory sliding-window rate limiter for auth endpoints."""

    def __init__(self, *, max_keys: int = 4096):
        self._lock = threading.Lock()
        self._buckets: dict[str, deque[float]] = {}
        self._max_keys = max(64, int(max_keys))

    def check_and_record(
        self,
        key: str,
        *,
        limit: int,
        window_s: float,
        now: float | None = None,
    ) -> tuple[bool, int]:
        """Return ``(allowed, retry_after_s)``."""
        t = time.monotonic() if now is None else float(now)
        cutoff = t - float(window_s)
        with self._lock:
            if len(self._buckets) >= self._max_keys and key not in self._buckets:
                # Evict stale buckets first to keep RAM strictly bounded on Pi.
                stale = [k for k, dq in self._buckets.items() if not dq or dq[-1] <= cutoff]
                for k in stale[: len(stale) or 1]:
                    self._buckets.pop(k, None)
                if len(self._buckets) >= self._max_keys:
                    self._buckets.pop(next(iter(self._buckets)), None)
            dq = self._buckets.get(key)
            if dq is None:
                dq = deque()
                self._buckets[key] = dq
            while dq and dq[0] <= cutoff:
                dq.popleft()
            if len(dq) >= limit:
                retry_after = max(1, int(dq[0] + window_s - t) + 1)
                return False, retry_after
            dq.append(t)
            return True, 0

    def check_dual(
        self,
        action: str,
        *,
        ip: str,
        email: str = "",
        ip_limit: int,
        email_limit: int,
        window_s: float,
        now: float | None = None,
    ) -> tuple[bool, int, str]:
        """Sliding window keyed by IP and by normalized email, checked together.

        Returns ``(allowed, retry_after_s, scope)`` with scope ``ip`` / ``email``
        on rejection. A rejected attempt records nothing, so one exhausted
        bucket cannot drain the other.
        """
        t = time.monotonic() if now is None else float(now)
        cutoff = t - float(window_s)
        keys: list[tuple[str, int, str]] = [(f"{action}:ip:{ip or 'unknown'}", int(ip_limit), "ip")]
        norm = normalize_email(email)
        if norm:
            keys.append((f"{action}:email:{norm}", int(email_limit), "email"))
        with self._lock:
            dqs: list[deque[float]] = []
            for key, limit, scope in keys:
                dq = self._buckets.get(key)
                if dq is None:
                    if len(self._buckets) >= self._max_keys:
                        stale = [k for k, d in self._buckets.items() if not d or d[-1] <= cutoff]
                        for k in stale or [next(iter(self._buckets))]:
                            self._buckets.pop(k, None)
                    dq = deque()
                    self._buckets[key] = dq
                while dq and dq[0] <= cutoff:
                    dq.popleft()
                if len(dq) >= limit:
                    return False, max(1, int(dq[0] + window_s - t) + 1), scope
                dqs.append(dq)
            for dq in dqs:
                dq.append(t)
        return True, 0, ""

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()


_global_rate_limiter = AuthRateLimiter()


def get_rate_limiter() -> AuthRateLimiter:
    return _global_rate_limiter


def create_session(
    user_id: int,
    *,
    ip: str = "",
    user_agent: str = "",
    ttl_s: int = SESSION_TTL_S,
    path: Path | None = None,
) -> tuple[str, int]:
    """Mint an opaque session token, store only its SHA-256 hash in SQLite."""
    raw_token = secrets.token_urlsafe(32)
    token_hash = hash_token(raw_token)
    now = int(time.time())
    expires_at = now + int(ttl_s)
    conn = connect_portal_db(path)
    try:
        conn.execute("BEGIN IMMEDIATE")
        _delete_expired_sessions(conn, now)
        conn.execute(
            """
            INSERT INTO user_sessions (token_hash, user_id, created_at, expires_at, last_seen_at, ip, user_agent)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                token_hash,
                int(user_id),
                now,
                expires_at,
                now,
                str(ip or "")[:64],
                str(user_agent or "")[:200],
            ),
        )
        conn.execute("COMMIT")
    except Exception:
        try:
            conn.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        raise
    finally:
        conn.close()
    return raw_token, expires_at


def _delete_expired_sessions(conn: sqlite3.Connection, now: int) -> None:
    """Drop every expired session row. Read-only when none are expired."""
    hit = conn.execute(
        "SELECT 1 FROM user_sessions WHERE expires_at < ? LIMIT 1",
        (int(now),),
    ).fetchone()
    if hit is not None:
        conn.execute("DELETE FROM user_sessions WHERE expires_at < ?", (int(now),))


def resolve_session(
    raw_token: str | None,
    *,
    path: Path | None = None,
) -> PortalUser | None:
    if not raw_token or not isinstance(raw_token, str):
        return None
    token_hash = hash_token(raw_token.strip())
    now = int(time.time())
    conn = connect_portal_db(path)
    try:
        row = conn.execute(
            """
            SELECT u.id, u.email, u.display_name, u.role, u.email_verified, u.state_rev,
                   s.expires_at, s.last_seen_at
            FROM user_sessions s
            JOIN users u ON u.id = s.user_id
            WHERE s.token_hash = ?
            """,
            (token_hash,),
        ).fetchone()
        if row is None:
            _delete_expired_sessions(conn, now)
            return None
        if int(row["expires_at"]) < now:
            _delete_expired_sessions(conn, now)
            return None
        _delete_expired_sessions(conn, now)
        # Only touch DB every 5 min to keep microSD writes minimal during active browsing.
        if now - int(row["last_seen_at"]) >= SESSION_TOUCH_INTERVAL_S:
            try:
                conn.execute(
                    "UPDATE user_sessions SET last_seen_at = ?, expires_at = ? WHERE token_hash = ?",
                    (now, now + SESSION_TTL_S, token_hash),
                )
            except sqlite3.Error:
                pass
        return _row_to_user(row)
    finally:
        conn.close()


def revoke_session(raw_token: str | None, *, path: Path | None = None) -> bool:
    if not raw_token:
        return False
    token_hash = hash_token(raw_token.strip())
    conn = connect_portal_db(path)
    try:
        cur = conn.execute(
            "DELETE FROM user_sessions WHERE token_hash = ?",
            (token_hash,),
        )
        return cur.rowcount > 0
    finally:
        conn.close()


def register_user(
    email: str,
    password: str,
    *,
    display_name: str = "",
    ip: str = "",
    user_agent: str = "",
    path: Path | None = None,
    send_email: bool = True,
) -> dict[str, Any]:
    """Register a new portal user account.

    When SMTP/verification is not required, the account is immediately ready and
    a session token is returned. When verification is required, a one-time
    verification token is created (and sent via SMTP if configured).
    """
    try:
        norm_email = validate_email(email)
        clean_pw = validate_password(password)
    except ValueError as exc:
        raise AuthError(str(exc), status=400, code="validation_error") from exc

    name = str(display_name or "").strip()[:80]
    pw_hash = hash_password(clean_pw)
    now_iso = _now_iso()
    now_ts = int(time.time())
    need_verify = require_email_verification()
    verify_token = secrets.token_urlsafe(24) if need_verify else None
    verify_hash = hash_token(verify_token) if verify_token else None
    verify_exp = (now_ts + VERIFY_TOKEN_TTL_S) if verify_token else None
    email_verified = 0 if need_verify else 1

    conn = connect_portal_db(path)
    try:
        conn.execute("BEGIN IMMEDIATE")
        existing = conn.execute(
            "SELECT id FROM users WHERE email = ? COLLATE NOCASE", (norm_email,)
        ).fetchone()
        if existing is not None:
            conn.execute("ROLLBACK")
            raise AuthError(
                "An account with this email already exists.",
                status=409,
                code="email_exists",
            )
        cur = conn.execute(
            """
            INSERT INTO users (
              email, display_name, password_hash, role, email_verified,
              verify_token_hash, verify_expires_at, state_rev, created_at, updated_at, last_login_at
            )
            VALUES (?, ?, ?, 'user', ?, ?, ?, 1, ?, ?, ?)
            """,
            (
                norm_email,
                name,
                pw_hash,
                email_verified,
                verify_hash,
                verify_exp,
                now_iso,
                now_iso,
                None if need_verify else now_iso,
            ),
        )
        user_id = int(cur.lastrowid)
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        conn.execute("COMMIT")
    except AuthError:
        raise
    except sqlite3.IntegrityError as exc:
        try:
            conn.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        raise AuthError(
            "An account with this email already exists.",
            status=409,
            code="email_exists",
        ) from exc
    except Exception:
        try:
            conn.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        raise
    finally:
        conn.close()

    user = _row_to_user(row)
    session_token: str | None = None
    expires_at: int | None = None
    smtp_status = "auto_verified"
    if not need_verify:
        session_token, expires_at = create_session(
            user.id, ip=ip, user_agent=user_agent, path=path
        )
    elif verify_token and send_email:
        ok, smtp_status = send_verification_email(user.email, verify_token)
        if not ok and smtp_status == "smtp_unconfigured":
            smtp_status = "pending_manual_verify"

    out: dict[str, Any] = {
        "user": user,
        "session_token": session_token,
        "expires_at": expires_at,
        "verification_required": need_verify,
        "verification_status": smtp_status,
    }
    if verify_token and not smtp_configured():
        # Exposed only when SMTP is not configured (local/test verification mode).
        out["dev_verify_token"] = verify_token
    return out


def verify_email_token(raw_token: str, *, path: Path | None = None) -> PortalUser:
    tok = str(raw_token or "").strip()
    if not tok:
        raise AuthError("Verification token is required.", status=400, code="missing_token")
    tok_hash = hash_token(tok)
    now_ts = int(time.time())
    now_iso = _now_iso()
    conn = connect_portal_db(path)
    try:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT * FROM users WHERE verify_token_hash = ?",
            (tok_hash,),
        ).fetchone()
        if row is None:
            conn.execute("ROLLBACK")
            raise AuthError("Invalid or already used verification token.", status=400, code="invalid_token")
        exp = int(row["verify_expires_at"] or 0)
        if exp and exp < now_ts:
            conn.execute("ROLLBACK")
            raise AuthError("Verification token has expired.", status=410, code="expired_token")
        conn.execute(
            """
            UPDATE users
            SET email_verified = 1, verify_token_hash = NULL, verify_expires_at = NULL, updated_at = ?
            WHERE id = ?
            """,
            (now_iso, int(row["id"])),
        )
        updated = conn.execute("SELECT * FROM users WHERE id = ?", (int(row["id"]),)).fetchone()
        conn.execute("COMMIT")
        return _row_to_user(updated)
    except AuthError:
        raise
    except Exception:
        try:
            conn.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        raise
    finally:
        conn.close()


def _purge_login_failures(conn: sqlite3.Connection, now: int) -> None:
    conn.execute(
        "DELETE FROM login_failures WHERE failed_at <= ?",
        (int(now) - LOGIN_FAIL_WINDOW_S,),
    )


def _recent_login_failures(conn: sqlite3.Connection, email: str) -> int:
    row = conn.execute(
        "SELECT COUNT(*) AS n FROM login_failures WHERE email = ?",
        (email,),
    ).fetchone()
    return int(row["n"] if row is not None else 0)


def authenticate_user(
    email: str,
    password: str,
    *,
    ip: str = "",
    user_agent: str = "",
    path: Path | None = None,
) -> tuple[PortalUser, str, int]:
    norm_email = normalize_email(email)
    pw = str(password or "")
    if not norm_email or not pw:
        raise AuthError("Email and password are required.", status=400, code="missing_credentials")

    now = int(time.time())
    conn = connect_portal_db(path)
    try:
        conn.execute("BEGIN IMMEDIATE")
        _purge_login_failures(conn, now)
        locked = _recent_login_failures(conn, norm_email) >= LOGIN_FAIL_LIMIT
        row = conn.execute(
            "SELECT * FROM users WHERE email = ? COLLATE NOCASE",
            (norm_email,),
        ).fetchone()
        stored_hash = str(row["password_hash"]) if row is not None else _DUMMY_HASH
        password_ok = verify_password(pw, stored_hash) and row is not None
        if locked:
            # Further attempts stay rejected until the failure window passes.
            # The password check above keeps this path on the same scrypt cost.
            conn.execute("COMMIT")
            raise AuthError(
                "Too many sign-in attempts. Please try again later.",
                status=429,
                code="login_locked",
            )
        if not password_ok:
            conn.execute(
                "INSERT INTO login_failures (email, failed_at) VALUES (?, ?)",
                (norm_email, now),
            )
            conn.execute("COMMIT")
            raise AuthError("Invalid email or password.", status=401, code="invalid_credentials")
        if require_email_verification() and not bool(row["email_verified"]):
            conn.execute("COMMIT")
            raise AuthError(
                "Please verify your email address before signing in.",
                status=403,
                code="email_unverified",
            )
        conn.execute("DELETE FROM login_failures WHERE email = ?", (norm_email,))
        now_iso = _now_iso()
        conn.execute(
            "UPDATE users SET last_login_at = ?, updated_at = ? WHERE id = ?",
            (now_iso, now_iso, int(row["id"])),
        )
        conn.execute("COMMIT")
        user = _row_to_user(row)
    except AuthError:
        raise
    except Exception:
        try:
            conn.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        raise
    finally:
        conn.close()

    token, expires_at = create_session(user.id, ip=ip, user_agent=user_agent, path=path)
    return user, token, expires_at


def get_user_state(
    user_id: int,
    *,
    path: Path | None = None,
) -> tuple[int, dict[str, dict[str, str]]]:
    """Return ``(state_rev, {job_id: {"status": s, "updated_at": ts}})`` in one indexed read."""
    conn = connect_portal_db(path)
    try:
        u = conn.execute(
            "SELECT state_rev FROM users WHERE id = ?", (int(user_id),)
        ).fetchone()
        state_rev = int(u["state_rev"]) if u is not None else 1
        rows = conn.execute(
            """
            SELECT job_id, status, updated_at
            FROM user_applications
            WHERE user_id = ?
            ORDER BY updated_at DESC
            """,
            (int(user_id),),
        ).fetchall()
        statuses: dict[str, dict[str, str]] = {}
        for r in rows:
            statuses[str(r["job_id"])] = {
                "status": str(r["status"]),
                "updated_at": str(r["updated_at"]),
            }
        return state_rev, statuses
    finally:
        conn.close()


def set_user_job_status(
    user_id: int,
    job_id: str,
    status: str,
    *,
    path: Path | None = None,
) -> tuple[int, str, str]:
    """Fast single-row upsert/delete in ``user_applications`` + bump ``users.state_rev``.

    Setting ``status == 'open'`` removes the sparse override row so the user's
    status map stays minimal and microSD writes stay small.
    """
    jid = str(job_id or "").strip()
    if not jid:
        raise ValueError("job_id is required")
    st = str(status or "").strip().lower()
    if st not in VALID_USER_STATUSES:
        raise ValueError(
            f"invalid status {status!r}; expected one of: open, in_progress, stuck, applied"
        )
    now_iso = _now_iso()
    conn = connect_portal_db(path)
    try:
        conn.execute("BEGIN IMMEDIATE")
        if st == "open":
            conn.execute(
                "DELETE FROM user_applications WHERE user_id = ? AND job_id = ?",
                (int(user_id), jid),
            )
        else:
            conn.execute(
                """
                INSERT INTO user_applications (user_id, job_id, status, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(user_id, job_id) DO UPDATE SET
                  status = excluded.status,
                  updated_at = excluded.updated_at
                """,
                (int(user_id), jid, st, now_iso),
            )
        conn.execute(
            "UPDATE users SET state_rev = state_rev + 1, updated_at = ? WHERE id = ?",
            (now_iso, int(user_id)),
        )
        row = conn.execute(
            "SELECT state_rev FROM users WHERE id = ?", (int(user_id),)
        ).fetchone()
        new_rev = int(row["state_rev"]) if row is not None else 1
        conn.execute("COMMIT")
        return new_rev, st, now_iso
    except Exception:
        try:
            conn.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        raise
    finally:
        conn.close()


def update_display_name(
    user_id: int,
    display_name: str,
    *,
    path: Path | None = None,
) -> PortalUser:
    name = str(display_name or "").replace("\x00", "").strip()
    if any(ord(ch) < 32 for ch in name):
        raise AuthError(
            "Name cannot include line breaks.",
            status=400,
            code="validation_error",
        )
    if len(name) > 80:
        raise AuthError(
            "Name must be at most 80 characters.",
            status=400,
            code="validation_error",
        )
    now_iso = _now_iso()
    conn = connect_portal_db(path)
    try:
        cur = conn.execute(
            "UPDATE users SET display_name = ?, updated_at = ? WHERE id = ?",
            (name, now_iso, int(user_id)),
        )
        if cur.rowcount < 1:
            raise AuthError("Account not found.", status=404, code="not_found")
        row = conn.execute("SELECT * FROM users WHERE id = ?", (int(user_id),)).fetchone()
    finally:
        conn.close()
    if row is None:
        raise AuthError("Account not found.", status=404, code="not_found")
    return _row_to_user(row)


def change_password(
    user_id: int,
    current_password: str,
    new_password: str,
    *,
    keep_raw_token: str | None = None,
    path: Path | None = None,
) -> dict[str, Any]:
    """Replace the password after the current one verifies. Other sessions are revoked."""
    try:
        clean_new = validate_password(new_password)
    except ValueError as exc:
        raise AuthError(str(exc), status=400, code="validation_error") from exc
    if not isinstance(current_password, str) or not current_password:
        raise AuthError("Current password is required.", status=400, code="validation_error")
    if current_password == clean_new:
        raise AuthError("Choose a different password.", status=400, code="validation_error")
    conn = connect_portal_db(path)
    try:
        row = conn.execute(
            "SELECT password_hash FROM users WHERE id = ?",
            (int(user_id),),
        ).fetchone()
    finally:
        conn.close()
    stored = str(row["password_hash"]) if row is not None else _DUMMY_HASH
    if row is None or not verify_password(current_password, stored):
        raise AuthError(
            "Current password is incorrect.",
            status=401,
            code="invalid_credentials",
        )
    pw_hash = hash_password(clean_new)
    now_iso = _now_iso()
    conn = connect_portal_db(path)
    try:
        conn.execute(
            "UPDATE users SET password_hash = ?, updated_at = ? WHERE id = ?",
            (pw_hash, now_iso, int(user_id)),
        )
    finally:
        conn.close()
    revoked = revoke_user_sessions(
        int(user_id), keep_raw_token=keep_raw_token, path=path
    )
    return {"ok": True, "sessions_revoked": revoked}


def revoke_user_sessions(
    user_id: int,
    *,
    keep_raw_token: str | None = None,
    path: Path | None = None,
) -> int:
    """Delete portal sessions for this user. Pass ``keep_raw_token`` to leave one cookie valid."""
    keep_hash = hash_token(keep_raw_token.strip()) if keep_raw_token else None
    conn = connect_portal_db(path)
    try:
        if keep_hash:
            cur = conn.execute(
                "DELETE FROM user_sessions WHERE user_id = ? AND token_hash != ?",
                (int(user_id), keep_hash),
            )
        else:
            cur = conn.execute(
                "DELETE FROM user_sessions WHERE user_id = ?",
                (int(user_id),),
            )
        return int(cur.rowcount or 0)
    finally:
        conn.close()
