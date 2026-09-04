"""Atomic text writes under listings/ with sane ownership after elevated runs."""
from __future__ import annotations

import os
import sys
from pathlib import Path

DEFAULT_OWNER = "yoges"


def _owner_ids_for_elevated_run() -> tuple[int, int] | None:
    """When uid 0, chown outputs to SUDO_USER / JOBHUNTER_OWNER / DEFAULT_OWNER.

    Native Windows has no ``pwd`` / ``getuid`` / ``chown`` — skip ownership
    rewrite (the listing file is already writable by the dashboard user).
    """
    if os.name == "nt":
        return None
    getuid = getattr(os, "getuid", None)
    if getuid is None or getuid() != 0:
        return None
    name = (os.environ.get("SUDO_USER") or os.environ.get("JOBHUNTER_OWNER") or DEFAULT_OWNER).strip()
    if not name:
        return None
    try:
        import pwd
    except ImportError:
        return None
    try:
        ent = pwd.getpwnam(name)
    except KeyError:
        print(f"warn: listings_write: unknown owner {name!r}", file=sys.stderr)
        return None
    return ent.pw_uid, ent.pw_gid


def write_listing_text(path: Path, text: str) -> None:
    """Write ``path``, replacing an unwritable file when possible (e.g. stale root-owned)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and not os.access(path, os.W_OK):
        try:
            path.unlink()
        except OSError as exc:
            raise PermissionError(
                f"cannot write {path}: existing file not writable (often root-owned); "
                f"on WSL: wsl -u root -- chown yoges:yoges {path}"
            ) from exc
    path.write_text(text, encoding="utf-8")
    ids = _owner_ids_for_elevated_run()
    chown = getattr(os, "chown", None)
    if ids and chown is not None:
        chown(path, ids[0], ids[1])
