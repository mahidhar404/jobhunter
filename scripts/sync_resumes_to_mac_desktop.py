#!/usr/bin/env python3
"""Sync job-hunter resumes to Mac Desktop for Finder browsing.

**Mac Desktop naming** (Finder ``~/Desktop/Resumes`` via SSH — not Windows disk)::

    Company (Title YYYY-MM-DD).pdf
    latex/Company (Title YYYY-MM-DD).tex   # same stem; lives under latex/ only

Example: ``LawPro (AI Engineer 2026-09-15).pdf``

**Root vs archive** (matches OmniDex UI buckets)::

  Root (``Resumes/`` + ``latex/``): **In Progress**, **Stuck**, **Applied**
    - progress: ``tailoring``, ``navigating``, ``filling``, ``resuming``,
      ``resume_ready``
    - stuck: ``stuck``, ``blocked_captcha``
    - applied: ``applied``

  Archive (``archive/`` + ``archive/latex/``): **cancelled**, **deleted**,
  and everything else (``discovered`` / Open, ``ready_for_review`` / Ready,
  legacy skipped, unknown).

Post-sync cleanup moves any root PDF not in the root allow-set into
``archive/`` (paired ``.tex`` follows), and promotes allow-set PDFs from
``archive/`` back to root. Never deletes.

Date = local calendar date from ``resume.pdf`` mtime (regenerates get a new
dated name when the PDF mtime day changes). Fallbacks: PDF birth time, then
job ``resume_ready_at`` / ``created_at``, then today.

**Not the same as** Windows ``resumes/by_company/`` (OmniDex / tracker), which
keeps ``Company_resume_#####.pdf``. This sync never writes into by_company;
Mac cleanup only removes old Desktop dual copies (kebab ``<job-id>.pdf`` and
leftover ``Company_resume_#####.pdf`` under Desktop/Resumes) for Applied jobs.

Source of truth is the Windows prod tree (this repo). Destination is always
the Mac Desktop over SSH — never the Windows Desktop.

Usage:
  python sync_resumes_to_mac_desktop.py              # full sync
  python sync_resumes_to_mac_desktop.py --job-id ID  # one job
  python sync_resumes_to_mac_desktop.py --job-id ID --fast  # push now, no listdir
  python sync_resumes_to_mac_desktop.py --dry-run
  python sync_resumes_to_mac_desktop.py --force      # ignore mtime state cache

Env overrides:
  JH_MAC_HOST   default job@bots-macbook-air.tail393012.ts.net
  JH_MAC_SSH_KEY default %USERPROFILE%\\.ssh\\jobhunter_mac
  JH_MAC_RESUMES_DIR default /Users/job/Desktop/Resumes
  JH_MAC_SYNC_ALL_ROOT default 1 — every real resume at Desktop root (not archive/)
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RESUMES_DIR = ROOT / "resumes"
DEFAULT_HOST = os.environ.get(
    "JH_MAC_HOST", "job@bots-macbook-air.tail393012.ts.net"
)
DEFAULT_KEY = Path(
    os.environ.get(
        "JH_MAC_SSH_KEY",
        str(Path.home() / ".ssh" / "jobhunter_mac"),
    )
)
DEFAULT_REMOTE_DIR = os.environ.get(
    "JH_MAC_RESUMES_DIR", "/Users/job/Desktop/Resumes"
)
STATE_PATH = ROOT / "locks" / "mac_desktop_resume_sync.json"
SKIP_NAME_MARKERS = ("dummy", "fixture")
# Filesystem-illegal on Windows + common Mac restrictions; keep spaces + ().
_ILLEGAL_FS_CHARS = re.compile(r'[\\/:*?"<>|]')
_RESUME_BY_COMPANY_RE = re.compile(
    r"^(.+)_resume_(\d{5})\.pdf$", re.IGNORECASE
)
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
NAMING_RULE = "Company (Title YYYY-MM-DD).{pdf,tex}"
DATE_SOURCE = "resume.pdf mtime (local day); fallbacks: birth, job timestamps, today"

# Desktop root visibility — aligned with dashboard queueBucket progress/stuck/applied.
# See dashboard/stats_aggregate.py PROGRESS_STATUSES / STUCK_STATUSES.
ROOT_PROGRESS_STATUSES = frozenset(
    {"tailoring", "navigating", "filling", "resuming", "resume_ready"}
)
ROOT_STUCK_STATUSES = frozenset({"stuck", "blocked_captcha"})
ROOT_APPLIED_STATUSES = frozenset({"applied"})
ROOT_DESKTOP_STATUSES = (
    ROOT_PROGRESS_STATUSES | ROOT_STUCK_STATUSES | ROOT_APPLIED_STATUSES
)

_SKIP_JOB_DIR_NAMES = frozenset({"by_company"})


def sync_all_at_root() -> bool:
    """When true, Finder ``~/Desktop/Resumes`` shows every synced resume at root.

    Set ``JH_MAC_SYNC_ALL_ROOT=0`` to restore status-bucket root vs ``archive/``.
    """
    raw = os.environ.get("JH_MAC_SYNC_ALL_ROOT", "1").strip().lower()
    return raw not in ("0", "false", "no", "off")


def _is_job_resume_dir(name: str) -> bool:
    if name in _SKIP_JOB_DIR_NAMES or name.startswith("by_company."):
        return False
    return bool(name)


def _ssh_base(host: str, key: Path) -> list[str]:
    return [
        "ssh",
        "-n",  # do not read stdin (prevents Windows OpenSSH hang-after-exit)
        "-T",  # no tty — also helps OpenSSH on Windows exit cleanly
        "-i",
        str(key),
        "-o",
        "BatchMode=yes",
        "-o",
        "StrictHostKeyChecking=accept-new",
        "-o",
        "ConnectTimeout=15",
        "-o",
        "ServerAliveInterval=5",
        "-o",
        "ServerAliveCountMax=3",
        host,
    ]


def _scp_base(key: Path) -> list[str]:
    return [
        "scp",
        "-i",
        str(key),
        "-o",
        "BatchMode=yes",
        "-o",
        "StrictHostKeyChecking=accept-new",
        "-o",
        "ConnectTimeout=15",
        "-o",
        "ServerAliveInterval=5",
        "-o",
        "ServerAliveCountMax=3",
    ]


def sanitize_desktop_component(text: str | None) -> str:
    """Strip filesystem-illegal chars; keep spaces and parentheses.

    Illegal set: ``\\ / : * ? " < > |``. Replaced with a space, then
    whitespace collapsed. Em/en/minus are deleted (not hyphenated): glued
    ``foo—bar`` becomes ``foo bar``. ASCII hyphen is never modified.
    """
    from dash_cleanup import strip_dash_separators

    cleaned = str(text or "")
    cleaned, _ = strip_dash_separators(cleaned, latex_ligatures=False)
    cleaned = _ILLEGAL_FS_CHARS.sub(" ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    # Avoid trailing dots/spaces that some FS treat as awkward.
    cleaned = cleaned.rstrip(" .")
    return cleaned


def resume_date_yyyy_mm_dd(
    pdf_path: Path | None = None,
    job: dict | None = None,
    *,
    today: date | None = None,
) -> str:
    """Return ``YYYY-MM-DD`` for the Desktop stem date part.

    **Choice (documented):** prefer ``resume.pdf`` **mtime** so each generate
    day is identifiable (regenerates on a new calendar day get a new name).
    Fallbacks: birth/creation time when present, then job
    ``resume_ready_at`` / ``resume_created_at`` / ``created_at``, then today.
    """
    if pdf_path is not None:
        try:
            if pdf_path.is_file():
                st = pdf_path.stat()
                ts = float(st.st_mtime)
                birth = getattr(st, "st_birthtime", None)
                # Prefer mtime (content write); birth only if mtime missing.
                if ts <= 0 and birth:
                    ts = float(birth)
                if ts > 0:
                    return datetime.fromtimestamp(ts).strftime("%Y-%m-%d")
        except OSError:
            pass
    if isinstance(job, dict):
        for key in ("resume_ready_at", "resume_created_at", "created_at"):
            raw = str(job.get(key) or "").strip()
            if not raw:
                continue
            # Accept ISO prefixes.
            day = raw[:10]
            if _DATE_RE.match(day):
                return day
    return (today or date.today()).strftime("%Y-%m-%d")


def desktop_resume_stem(
    company: str | None,
    title: str | None,
    date_str: str,
    job_id: str,
    *,
    disambiguator: str | None = None,
) -> str:
    """Build ``Company (Title YYYY-MM-DD)`` or fall back to sanitized job-id."""
    company_s = sanitize_desktop_component(company)
    title_s = sanitize_desktop_component(title)
    day = str(date_str or "").strip()
    if not _DATE_RE.match(day):
        day = date.today().strftime("%Y-%m-%d")
    jid = sanitize_desktop_component(job_id) or str(job_id or "job").strip() or "job"
    if not company_s and not title_s:
        stem = jid
    else:
        if not company_s:
            company_s = "Company"
        if not title_s:
            title_s = "Role"
        stem = f"{company_s} ({title_s} {day})"
    if disambiguator:
        extra = sanitize_desktop_component(disambiguator)
        if extra:
            stem = f"{stem} [{extra}]"
    # Soft length cap for Finder / path comfort (Mac allows long names).
    if len(stem) > 180:
        stem = stem[:177].rstrip(" .") + "..."
    return stem


def is_legacy_kebab_pdf_name(name: str) -> bool:
    """True for old sync names like ``acme-ml-engineer.pdf`` (no new format)."""
    if not name.lower().endswith(".pdf"):
        return False
    stem = name[:-4]
    if " (" in stem and stem.endswith(")"):
        return False
    if _RESUME_BY_COMPANY_RE.match(name):
        return False
    # job-id style: mostly lowercase/digits/hyphens, has a hyphen
    if "-" not in stem:
        return False
    return bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", stem))


def is_legacy_by_company_resume_name(name: str) -> bool:
    return bool(_RESUME_BY_COMPANY_RE.match(name))


def should_skip_job_id(job_id: str) -> bool:
    low = job_id.lower()
    return any(m in low for m in SKIP_NAME_MARKERS)


def iter_job_dirs(resumes_dir: Path, job_id: str | None) -> list[Path]:
    if job_id:
        d = resumes_dir / job_id
        return [d] if d.is_dir() else []
    # Glob only dirs with resume artifacts — not ~80k empty slug folders.
    by_name: dict[str, Path] = {}
    try:
        for pattern in ("*/resume.pdf", "*/resume.tex"):
            for artifact in resumes_dir.glob(pattern):
                parent = artifact.parent
                if parent.is_dir() and _is_job_resume_dir(parent.name):
                    by_name[parent.name] = parent
    except OSError as e:
        print(f"error: cannot glob {resumes_dir}: {e}", file=sys.stderr)
        return []
    return sorted(by_name.values(), key=lambda p: p.name.lower())


def collect_by_company_pdfs(resumes_dir: Path) -> list[Path]:
    """Windows ``resumes/by_company/*.pdf`` for Mac ``Resumes/by_company/`` mirror."""
    bc = resumes_dir / "by_company"
    if not bc.is_dir():
        return []
    return sorted(p for p in bc.glob("*.pdf") if p.is_file())


def _load_job_meta(job_id: str) -> dict | None:
    """Resolve company/title/file_id from jobs.db when available."""
    try:
        from jobs_db import get_job  # type: ignore
    except ImportError:
        scripts = Path(__file__).resolve().parent
        if str(scripts) not in sys.path:
            sys.path.insert(0, str(scripts))
        try:
            from jobs_db import get_job  # type: ignore
        except ImportError:
            return None
    try:
        return get_job(job_id, readonly=True, fast=True)
    except Exception:
        return None


def resolve_desktop_names(
    job_id: str,
    pdf: Path | None,
    tex: Path | None,
    *,
    job: dict | None = None,
    used_stems: set[str] | None = None,
) -> dict:
    """Return naming info for one job folder.

    Keys: job_id, stem, pdf_name, tex_name, company, title, date,
    file_id, legacy_pdf_names, legacy_tex_names.
    """
    meta = job if isinstance(job, dict) else _load_job_meta(job_id)
    company = str((meta or {}).get("company") or "").strip() or None
    title = str((meta or {}).get("title") or "").strip() or None
    file_id = str((meta or {}).get("file_id") or "").strip()
    day = resume_date_yyyy_mm_dd(pdf, meta)
    stem = desktop_resume_stem(company, title, day, job_id)
    used = used_stems if used_stems is not None else set()
    if stem in used:
        stem = desktop_resume_stem(
            company, title, day, job_id, disambiguator=job_id
        )
    used.add(stem)

    legacy_pdf: list[str] = [f"{job_id}.pdf"]
    legacy_tex: list[str] = [f"{job_id}.tex"]
    if file_id:
        # by_company leftovers that may have landed on Mac Desktop.
        try:
            from resume_publish import sanitize_filename  # type: ignore
        except ImportError:
            scripts = Path(__file__).resolve().parent
            if str(scripts) not in sys.path:
                sys.path.insert(0, str(scripts))
            from resume_publish import sanitize_filename  # type: ignore

        co = sanitize_filename(company or "company")
        legacy_pdf.append(f"{co}_resume_{file_id}.pdf")
        legacy_tex.append(f"{co}_resume_{file_id}.tex")
        # Also match published path basename if present.
        pub = str((meta or {}).get("resume_by_company_path") or "").strip()
        if pub:
            base = Path(pub).name
            if base.lower().endswith(".pdf") and base not in legacy_pdf:
                legacy_pdf.append(base)
                legacy_tex.append(base[:-4] + ".tex")

    return {
        "job_id": job_id,
        "stem": stem,
        "pdf_name": f"{stem}.pdf",
        "tex_name": f"{stem}.tex",
        "company": company,
        "title": title,
        "date": day,
        "file_id": file_id or None,
        # ``applied`` key = belongs at Desktop root (progress/stuck/applied).
        "applied": job_belongs_at_root(meta if isinstance(meta, dict) else None),
        "legacy_pdf_names": legacy_pdf,
        "legacy_tex_names": legacy_tex,
    }


def job_status(job: dict | None) -> str:
    return str((job or {}).get("status") or "").strip().lower()


def job_is_applied(job: dict | None) -> bool:
    """True only for status=applied (not the broader root-visibility set)."""
    return job_status(job) in ROOT_APPLIED_STATUSES


def job_belongs_at_root(job: dict | None) -> bool:
    """True when resume should live at Resumes root (In Progress / Stuck / Applied)."""
    return job_status(job) in ROOT_DESKTOP_STATUSES


def load_root_desktop_jobs() -> list[dict]:
    """Load full payloads for root-visible statuses from jobs.db."""
    try:
        from jobs_db import list_stamps  # type: ignore
    except ImportError:
        scripts = Path(__file__).resolve().parent
        if str(scripts) not in sys.path:
            sys.path.insert(0, str(scripts))
        try:
            from jobs_db import list_stamps  # type: ignore
        except ImportError:
            return []
    try:
        rows = list_stamps(
            statuses=sorted(ROOT_DESKTOP_STATUSES),
            readonly=True,
            fast=True,
        )
    except Exception:
        return []
    out: list[dict] = []
    for job in rows or []:
        if isinstance(job, dict) and str(job.get("id") or "").strip():
            out.append(job)
    return out


def load_applied_jobs() -> list[dict]:
    """Backward-compat alias: root-visible jobs (progress + stuck + applied)."""
    return load_root_desktop_jobs()


def _applied_new_format_names(
    names: set[str] | list[str] | None, *, ext: str = ".pdf"
) -> set[str]:
    """Filter to Desktop ``Company (Title DATE).{pdf,tex}`` basenames only.

    Legacy kebab / ``*_resume_#####`` names are excluded so dual-copy cleanup
    can still remove them while keeping every root-visible new-format stem —
    even when this sync run only uploaded a subset (``--job-id``).
    """
    out: set[str] = set()
    ext_l = ext.lower()
    for raw in names or ():
        name = str(raw or "").strip()
        if not name.lower().endswith(ext_l):
            continue
        stem = name[: -len(ext)]
        if " (" in stem and stem.endswith(")"):
            out.add(name)
    return out


def build_root_allow_names(
    resumes_dir: Path,
    root_jobs: list[dict] | None = None,
) -> dict:
    """Build basename allow-sets for resumes that belong at Desktop root.

    Returns dict with keys: applied_count (root-visible count), allow_pdf,
    allow_tex, applied_ids (root-visible job ids). Includes current Desktop
    stems plus legacy job-id and by_company names.
    """
    jobs = root_jobs if root_jobs is not None else load_root_desktop_jobs()
    allow_pdf: set[str] = set()
    allow_tex: set[str] = set()
    applied_ids: set[str] = set()
    used_stems: set[str] = set()
    for job in jobs:
        jid = str(job.get("id") or "").strip()
        if not jid or should_skip_job_id(jid):
            continue
        if not job_belongs_at_root(job):
            continue
        applied_ids.add(jid)
        pdf = resumes_dir / jid / "resume.pdf"
        tex = resumes_dir / jid / "resume.tex"
        pdf_p = pdf if pdf.is_file() else None
        tex_p = tex if tex.is_file() else None
        naming = resolve_desktop_names(
            jid, pdf_p, tex_p, job=job, used_stems=used_stems
        )
        allow_pdf.add(naming["pdf_name"])
        allow_tex.add(naming["tex_name"])
        for n in naming.get("legacy_pdf_names") or []:
            allow_pdf.add(n)
        for n in naming.get("legacy_tex_names") or []:
            allow_tex.add(n)
    # Also keep prior Desktop stems recorded in sync state for root jobs.
    try:
        state = load_state()
        by_job = state.get("by_job") if isinstance(state, dict) else None
        if isinstance(by_job, dict):
            for jid in applied_ids:
                prev = by_job.get(jid)
                if not isinstance(prev, dict):
                    continue
                pdf_n = str(prev.get("pdf") or "").strip()
                tex_n = str(prev.get("tex") or "").strip()
                stem = str(prev.get("stem") or "").strip()
                if pdf_n.lower().endswith(".pdf"):
                    allow_pdf.add(pdf_n)
                elif stem:
                    allow_pdf.add(f"{stem}.pdf")
                if tex_n.lower().endswith(".tex"):
                    allow_tex.add(tex_n)
                elif stem:
                    allow_tex.add(f"{stem}.tex")
    except Exception:
        pass
    return {
        "applied_count": len(applied_ids),
        "allow_pdf": allow_pdf,
        "allow_tex": allow_tex,
        "applied_ids": applied_ids,
    }


def build_applied_allow_names(
    resumes_dir: Path,
    applied_jobs: list[dict] | None = None,
) -> dict:
    """Backward-compat alias for :func:`build_root_allow_names`."""
    return build_root_allow_names(resumes_dir, root_jobs=applied_jobs)


def archive_non_applied_local(
    root_dir: Path,
    allow_pdf: set[str],
    *,
    allow_tex: set[str] | None = None,
) -> dict:
    """Move root PDFs not in allow_pdf into archive/ (paired tex follows).

    Never deletes. Creates ``archive/`` and ``archive/latex/`` as needed.
    ``.tex`` at root or under ``latex/`` with the same stem as a moved PDF
    is moved to ``archive/latex/``. Extra root/latex ``.tex`` whose stem.pdf
    is also not allowed are archived too (keeps pairing).
    """
    root_dir = Path(root_dir)
    archive = root_dir / "archive"
    archive_latex = archive / "latex"
    latex = root_dir / "latex"
    archive.mkdir(parents=True, exist_ok=True)
    archive_latex.mkdir(parents=True, exist_ok=True)
    allow_pdf_l = {str(n) for n in allow_pdf}
    allow_tex_l = (
        {str(n) for n in allow_tex}
        if allow_tex is not None
        else {n[:-4] + ".tex" for n in allow_pdf_l if n.lower().endswith(".pdf")}
    )
    moved_pdf = 0
    moved_tex = 0
    moved_names: list[str] = []
    skipped_dirs = {"archive", "latex", "by_company"}

    def _replace(src: Path, dest: Path) -> bool:
        try:
            dest.parent.mkdir(parents=True, exist_ok=True)
            os.replace(src, dest)
            return True
        except OSError:
            return False

    try:
        root_names = list(root_dir.iterdir())
    except OSError:
        return {
            "moved_pdf": 0,
            "moved_tex": 0,
            "moved_names": [],
            "root_pdf_after": -1,
            "archive_pdf_after": -1,
        }

    # Pass 1: non-root-allow PDFs at root -> archive/
    for p in root_names:
        if not p.is_file() or p.suffix.lower() != ".pdf":
            continue
        name = p.name
        if name in allow_pdf_l:
            continue
        if p.parent.name in skipped_dirs:
            continue
        if _replace(p, archive / name):
            moved_pdf += 1
            moved_names.append(name)
            stem = name[:-4]
            # Paired tex from latex/ or root
            for src_tex in (latex / f"{stem}.tex", root_dir / f"{stem}.tex"):
                if src_tex.is_file() and _replace(src_tex, archive_latex / f"{stem}.tex"):
                    moved_tex += 1
                    moved_names.append(f"latex/{stem}.tex")
                    break

    # Pass 2: leftover latex/tex at root whose stem.pdf is not allowed
    try:
        latex_files = list(latex.iterdir()) if latex.is_dir() else []
    except OSError:
        latex_files = []
    for p in latex_files:
        if not p.is_file() or p.suffix.lower() != ".tex":
            continue
        name = p.name
        if name in allow_tex_l:
            continue
        stem_pdf = name[:-4] + ".pdf"
        if stem_pdf in allow_pdf_l:
            continue
        # Already archived with PDF, or orphan non-root tex
        if _replace(p, archive_latex / name):
            moved_tex += 1
            moved_names.append(f"latex/{name}")

    try:
        root_pdf_after = sum(
            1
            for q in root_dir.iterdir()
            if q.is_file() and q.suffix.lower() == ".pdf"
        )
    except OSError:
        root_pdf_after = -1
    try:
        archive_pdf_after = sum(
            1
            for q in archive.iterdir()
            if q.is_file() and q.suffix.lower() == ".pdf"
        )
    except OSError:
        archive_pdf_after = -1

    return {
        "moved_pdf": moved_pdf,
        "moved_tex": moved_tex,
        "moved_names": moved_names,
        "root_pdf_after": root_pdf_after,
        "archive_pdf_after": archive_pdf_after,
    }


def promote_archived_to_root_local(
    root_dir: Path,
    allow_pdf: set[str],
    *,
    allow_tex: set[str] | None = None,
) -> dict:
    """Move allow-set PDFs from archive/ back to root (paired tex → latex/).

    Needed when a job enters In Progress / Stuck / Applied after a prior
    sync left the file under ``archive/``. Never deletes. Overwrites root
    copies of the same basename.
    """
    root_dir = Path(root_dir)
    archive = root_dir / "archive"
    archive_latex = archive / "latex"
    latex = root_dir / "latex"
    latex.mkdir(parents=True, exist_ok=True)
    allow_pdf_l = {str(n) for n in allow_pdf}
    allow_tex_l = (
        {str(n) for n in allow_tex}
        if allow_tex is not None
        else {n[:-4] + ".tex" for n in allow_pdf_l if n.lower().endswith(".pdf")}
    )
    moved_pdf = 0
    moved_tex = 0
    moved_names: list[str] = []

    def _replace(src: Path, dest: Path) -> bool:
        try:
            dest.parent.mkdir(parents=True, exist_ok=True)
            os.replace(src, dest)
            return True
        except OSError:
            return False

    if not archive.is_dir():
        return {
            "moved_pdf": 0,
            "moved_tex": 0,
            "moved_names": [],
            "root_pdf_after": -1,
            "archive_pdf_after": -1,
        }

    try:
        arch_names = list(archive.iterdir())
    except OSError:
        arch_names = []

    for p in arch_names:
        if not p.is_file() or p.suffix.lower() != ".pdf":
            continue
        name = p.name
        if name not in allow_pdf_l:
            continue
        if _replace(p, root_dir / name):
            moved_pdf += 1
            moved_names.append(name)
            stem = name[:-4]
            for src_tex in (
                archive_latex / f"{stem}.tex",
                archive / f"{stem}.tex",
            ):
                if src_tex.is_file() and _replace(src_tex, latex / f"{stem}.tex"):
                    moved_tex += 1
                    moved_names.append(f"latex/{stem}.tex")
                    break

    # Promote orphan allow tex left in archive/latex/
    try:
        arch_tex_files = list(archive_latex.iterdir()) if archive_latex.is_dir() else []
    except OSError:
        arch_tex_files = []
    for p in arch_tex_files:
        if not p.is_file() or p.suffix.lower() != ".tex":
            continue
        name = p.name
        if name not in allow_tex_l:
            continue
        if _replace(p, latex / name):
            moved_tex += 1
            moved_names.append(f"latex/{name}")

    try:
        root_pdf_after = sum(
            1
            for q in root_dir.iterdir()
            if q.is_file() and q.suffix.lower() == ".pdf"
        )
    except OSError:
        root_pdf_after = -1
    try:
        archive_pdf_after = sum(
            1
            for q in archive.iterdir()
            if q.is_file() and q.suffix.lower() == ".pdf"
        )
    except OSError:
        archive_pdf_after = -1

    return {
        "moved_pdf": moved_pdf,
        "moved_tex": moved_tex,
        "moved_names": moved_names,
        "root_pdf_after": root_pdf_after,
        "archive_pdf_after": archive_pdf_after,
    }


def collect_pairs(
    resumes_dir: Path, job_id: str | None = None
) -> tuple[list[tuple[str, Path | None, Path | None, dict]], int]:
    """Return ([(job_id, pdf|None, tex|None, naming), ...], skipped_fixture_count)."""
    pairs: list[tuple[str, Path | None, Path | None, dict]] = []
    skipped = 0
    used_stems: set[str] = set()
    for job_dir in iter_job_dirs(resumes_dir, job_id):
        jid = job_dir.name
        if should_skip_job_id(jid):
            skipped += 1
            continue
        pdf = job_dir / "resume.pdf"
        tex = job_dir / "resume.tex"
        pdf_p = pdf if pdf.is_file() else None
        tex_p = tex if tex.is_file() else None
        if pdf_p is None and tex_p is None:
            continue
        naming = resolve_desktop_names(
            jid, pdf_p, tex_p, used_stems=used_stems
        )
        pairs.append((jid, pdf_p, tex_p, naming))
    return pairs, skipped


def load_state() -> dict:
    if not STATE_PATH.is_file():
        return {"files": {}, "by_job": {}}
    try:
        data = json.loads(STATE_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return {"files": {}, "by_job": {}}
    if not isinstance(data, dict):
        return {"files": {}, "by_job": {}}
    if not isinstance(data.get("files"), dict):
        data["files"] = {}
    if not isinstance(data.get("by_job"), dict):
        data["by_job"] = {}
    return data


def migrate_state_keys(state: dict) -> int:
    """Drop legacy job-id state keys so a full sync re-uploads under new names.

    Returns number of file keys removed. Keeps signatures only for keys that
    look like the new ``Company (Title DATE).{pdf,tex}`` form (or any key
    containing `` (`` + ``)``), plus drops orphan keys listed in by_job that
    no longer match current stems.
    """
    files = state.setdefault("files", {})
    if not isinstance(files, dict):
        state["files"] = {}
        return 0
    removed = 0
    for key in list(files.keys()):
        name = str(key)
        # New format PDF/TEX stems contain " (" and end with date before ).
        base = name[:-4] if name.lower().endswith((".pdf", ".tex")) else name
        looks_new = " (" in base and ")" in base
        looks_legacy_kebab = (
            "-" in base
            and " (" not in base
            and not base.lower().endswith("_resume_" + base[-5:])
            and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", base)
        )
        looks_by_company = bool(
            re.search(r"_resume_\d{5}$", base, re.IGNORECASE)
        )
        if looks_legacy_kebab or looks_by_company or not looks_new:
            # Keep only clearly new-format keys; force re-upload otherwise.
            if not looks_new:
                files.pop(key, None)
                removed += 1
    return removed


def save_state(state: dict) -> None:
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, STATE_PATH)


def file_sig(path: Path) -> str:
    st = path.stat()
    return f"{st.st_mtime_ns}:{st.st_size}"


def needs_upload(state: dict, remote_name: str, path: Path) -> bool:
    prev = state.get("files", {}).get(remote_name)
    return prev != file_sig(path)


def mark_uploaded(state: dict, remote_name: str, path: Path) -> None:
    state.setdefault("files", {})[remote_name] = file_sig(path)


def run(cmd: list[str], *, timeout: int = 600) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
            # Without this, OpenSSH on Windows can hang after the remote cmd
            # finishes (waits forever on an open stdin pipe).
            stdin=subprocess.DEVNULL,
        )
    except subprocess.TimeoutExpired as e:
        # Best-effort: ensure the timed-out OpenSSH child is dead on Windows.
        try:
            if e.process is not None:
                e.process.kill()
                e.process.wait(timeout=5)
        except Exception:
            pass
        raise


def ensure_remote_dirs(
    host: str, key: Path, remote_dir: str, dry_run: bool, *, timeout: int = 60
) -> None:
    latex = f"{remote_dir.rstrip('/')}/latex"
    archive = f"{remote_dir.rstrip('/')}/archive"
    archive_latex = f"{remote_dir.rstrip('/')}/archive/latex"
    by_company = f"{remote_dir.rstrip('/')}/by_company"
    cmd = _ssh_base(host, key) + [
        f"mkdir -p '{remote_dir}' '{latex}' '{archive}' '{archive_latex}' '{by_company}'"
    ]
    if dry_run:
        print(f"dry-run: {' '.join(cmd)}")
        return
    proc = run(cmd, timeout=timeout)
    if proc.returncode != 0:
        raise RuntimeError(
            f"mkdir on Mac failed (rc={proc.returncode}): "
            f"{(proc.stderr or proc.stdout or '').strip()}"
        )


def cleanup_root_tex_local(root_dir: Path) -> dict:
    """Move any ``*.tex`` at Resumes root into ``latex/`` (overwrite same stem).

    PDFs are never touched. Used for unit tests and as the remote cleanup body.
    """
    root_dir = Path(root_dir)
    latex = root_dir / "latex"
    latex.mkdir(parents=True, exist_ok=True)
    moved = 0
    names: list[str] = []
    try:
        candidates = sorted(
            p for p in root_dir.iterdir() if p.is_file() and p.suffix.lower() == ".tex"
        )
    except OSError:
        return {"moved": 0, "names": [], "root_tex_after": -1, "latex_tex_after": -1}
    for src in candidates:
        dest = latex / src.name
        try:
            os.replace(src, dest)
            moved += 1
            names.append(src.name)
        except OSError:
            continue
    try:
        root_after = sum(
            1 for p in root_dir.iterdir() if p.is_file() and p.suffix.lower() == ".tex"
        )
    except OSError:
        root_after = -1
    try:
        latex_after = sum(
            1 for p in latex.iterdir() if p.is_file() and p.suffix.lower() == ".tex"
        )
    except OSError:
        latex_after = -1
    return {
        "moved": moved,
        "names": names,
        "root_tex_after": root_after,
        "latex_tex_after": latex_after,
    }


def cleanup_legacy_names_local(
    root_dir: Path,
    *,
    keep_pdf: set[str],
    keep_tex: set[str],
    delete_pdf: set[str],
    delete_tex: set[str],
    sweep_orphans: bool = True,
) -> dict:
    """Local/unit-test cleanup of legacy Desktop dual-copy names.

    Deletes exact legacy names when the replacement exists (in keep_*), and
    optionally sweeps remaining kebab / ``*_resume_#####`` orphans.
    Never deletes files whose basename is in keep_*.
    """
    root_dir = Path(root_dir)
    latex = root_dir / "latex"
    removed_pdf = 0
    removed_tex = 0
    removed_names: list[str] = []

    def _unlink(path: Path) -> bool:
        try:
            if path.is_file():
                path.unlink()
                return True
        except OSError:
            return False
        return False

    # Exact deletes only when keep target exists (or always if keep empty? no —
    # require keep to contain the new name for that job — caller passes union).
    for name in sorted(delete_pdf):
        if name in keep_pdf:
            continue
        # Only delete if at least one keep_pdf exists (sync produced new names)
        # OR the specific new file for this stem isn't required for exact job-id
        # deletes: job-id deletes are safe once any keep set is non-empty after sync.
        if keep_pdf and _unlink(root_dir / name):
            removed_pdf += 1
            removed_names.append(name)

    for name in sorted(delete_tex):
        if name in keep_tex:
            continue
        if keep_tex or keep_pdf:
            if latex.is_dir() and _unlink(latex / name):
                removed_tex += 1
                removed_names.append(f"latex/{name}")
            elif _unlink(root_dir / name):
                removed_tex += 1
                removed_names.append(name)

    if sweep_orphans and keep_pdf:
        try:
            for p in list(root_dir.iterdir()):
                if not p.is_file() or p.suffix.lower() != ".pdf":
                    continue
                name = p.name
                if name in keep_pdf:
                    continue
                if is_legacy_kebab_pdf_name(name) or is_legacy_by_company_resume_name(
                    name
                ):
                    if _unlink(p):
                        removed_pdf += 1
                        removed_names.append(name)
        except OSError:
            pass
        if latex.is_dir():
            try:
                for p in list(latex.iterdir()):
                    if not p.is_file() or p.suffix.lower() != ".tex":
                        continue
                    name = p.name
                    if name in keep_tex:
                        continue
                    stem_pdf = name[:-4] + ".pdf"
                    # Matching old tex stems: kebab or by_company resume stem
                    if is_legacy_kebab_pdf_name(stem_pdf) or is_legacy_by_company_resume_name(
                        stem_pdf
                    ):
                        if _unlink(p):
                            removed_tex += 1
                            removed_names.append(f"latex/{name}")
            except OSError:
                pass

    return {
        "removed_pdf": removed_pdf,
        "removed_tex": removed_tex,
        "removed_names": removed_names,
    }


def archive_remote_non_applied(
    host: str,
    key: Path,
    remote_dir: str,
    *,
    allow_pdf: set[str],
    allow_tex: set[str] | None = None,
    dry_run: bool,
) -> dict:
    """SSH: move non-Applied root PDFs (+ paired tex) into archive/.

    Writes result JSON on the Mac and pulls it back (Windows OpenSSH hang-safe).
    Uses listdir once; never deletes.
    """
    payload = {
        "allow_pdf": sorted(allow_pdf),
        "allow_tex": sorted(allow_tex)
        if allow_tex is not None
        else sorted(
            n[:-4] + ".tex" for n in allow_pdf if str(n).lower().endswith(".pdf")
        ),
    }
    remote_py = r"""\
import json, os, sys
root = sys.argv[1]
payload_path = sys.argv[2]
out_path = sys.argv[3]
with open(payload_path, encoding="utf-8") as f:
    cfg = json.load(f)
allow_pdf = set(cfg.get("allow_pdf") or [])
allow_tex = set(cfg.get("allow_tex") or [])
archive = os.path.join(root, "archive")
archive_latex = os.path.join(archive, "latex")
latex = os.path.join(root, "latex")
os.makedirs(archive_latex, exist_ok=True)
moved_pdf = moved_tex = 0
moved = []

def replace(src, dest):
    try:
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        os.replace(src, dest)
        return True
    except OSError:
        return False

def write_out():
    tmp = out_path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({
            "moved_pdf": moved_pdf,
            "moved_tex": moved_tex,
            "moved_count": moved_pdf + moved_tex,
            "moved_names": moved[:100],
            "root_pdf_after": root_pdf_after,
            "archive_pdf_after": archive_pdf_after,
        }, f)
        f.write("\n")
    os.replace(tmp, out_path)

root_pdf_after = -1
archive_pdf_after = -1
try:
    root_names = list(os.listdir(root))
except OSError:
    root_names = []
for name in root_names:
    if not name.lower().endswith(".pdf"):
        continue
    if name in allow_pdf:
        continue
    src = os.path.join(root, name)
    if replace(src, os.path.join(archive, name)):
        moved_pdf += 1
        moved.append(name)
        stem = name[:-4]
        for cand in (
            os.path.join(latex, stem + ".tex"),
            os.path.join(root, stem + ".tex"),
        ):
            if replace(cand, os.path.join(archive_latex, stem + ".tex")):
                moved_tex += 1
                moved.append("latex/" + stem + ".tex")
                break

try:
    latex_names = list(os.listdir(latex)) if os.path.isdir(latex) else []
except OSError:
    latex_names = []
for name in latex_names:
    if not name.lower().endswith(".tex"):
        continue
    if name in allow_tex:
        continue
    stem_pdf = name[:-4] + ".pdf"
    if stem_pdf in allow_pdf:
        continue
    if replace(os.path.join(latex, name), os.path.join(archive_latex, name)):
        moved_tex += 1
        moved.append("latex/" + name)

try:
    root_pdf_after = sum(
        1 for n in os.listdir(root) if n.lower().endswith(".pdf")
    )
except OSError:
    root_pdf_after = -1
try:
    archive_pdf_after = sum(
        1 for n in os.listdir(archive) if n.lower().endswith(".pdf")
    )
except OSError:
    archive_pdf_after = -1
write_out()
print(f"MOVED_PDF={moved_pdf}")
print(f"MOVED_TEX={moved_tex}")
print(f"MOVED_COUNT={moved_pdf + moved_tex}")
"""
    if dry_run:
        print(
            f"dry-run: archive non-applied keep_pdf={len(allow_pdf)} "
            f"on {host}:{remote_dir}"
        )
        return {
            "moved_pdf": 0,
            "moved_tex": 0,
            "moved_count": 0,
            "moved_names": [],
            "dry_run": True,
        }

    remote_script = "/tmp/jh_mac_archive_non_applied.py"
    remote_payload = "/tmp/jh_mac_archive_non_applied.json"
    remote_out = "/tmp/jh_mac_archive_non_applied_out.json"
    with tempfile.TemporaryDirectory(prefix="jh_mac_archive_") as td:
        td_path = Path(td)
        local_script = td_path / "archive.py"
        local_payload = td_path / "payload.json"
        local_out = td_path / "out.json"
        local_script.write_text(remote_py, encoding="utf-8", newline="\n")
        local_payload.write_text(
            json.dumps(payload, indent=2) + "\n", encoding="utf-8"
        )
        scp_file(key, local_script, f"{host}:{remote_script}", dry_run=False)
        scp_file(key, local_payload, f"{host}:{remote_payload}", dry_run=False)
        cmd = _ssh_base(host, key) + [
            f"python3 {remote_script} {remote_dir!r} {remote_payload!r} {remote_out!r}"
        ]
        timed_out = False
        proc_out = ""
        try:
            proc = run(cmd, timeout=90)
            proc_out = (proc.stdout or "") + (proc.stderr or "")
        except subprocess.TimeoutExpired:
            timed_out = True
            print(
                "warn: remote archive SSH timed out; pulling result file",
                file=sys.stderr,
            )
        try:
            pull = _scp_base(key) + [f"{host}:{remote_out}", str(local_out)]
            pull_proc = run(pull, timeout=60)
            if pull_proc.returncode == 0 and local_out.is_file():
                data = json.loads(local_out.read_text(encoding="utf-8"))
                stats = {
                    "moved_pdf": int(data.get("moved_pdf") or 0),
                    "moved_tex": int(data.get("moved_tex") or 0),
                    "moved_count": int(data.get("moved_count") or 0),
                    "moved_names": list(data.get("moved_names") or []),
                    "root_pdf_after": data.get("root_pdf_after"),
                    "archive_pdf_after": data.get("archive_pdf_after"),
                }
                if timed_out:
                    stats["ssh_timeout"] = True
                return stats
        except Exception as e:
            print(f"warn: could not pull archive result: {e}", file=sys.stderr)

    stats = {
        "moved_pdf": 0,
        "moved_tex": 0,
        "moved_count": 0,
        "moved_names": [],
    }
    if timed_out:
        stats["timeout"] = True
        return stats
    for line in proc_out.splitlines():
        line = line.strip()
        if line.startswith("MOVED_PDF="):
            try:
                stats["moved_pdf"] = int(line.split("=", 1)[1])
            except ValueError:
                pass
        elif line.startswith("MOVED_TEX="):
            try:
                stats["moved_tex"] = int(line.split("=", 1)[1])
            except ValueError:
                pass
        elif line.startswith("MOVED_COUNT="):
            try:
                stats["moved_count"] = int(line.split("=", 1)[1])
            except ValueError:
                pass
    if not stats["moved_count"]:
        stats["moved_count"] = int(stats["moved_pdf"]) + int(stats["moved_tex"])
    return stats


def promote_archived_to_root_remote(
    host: str,
    key: Path,
    remote_dir: str,
    *,
    allow_pdf: set[str],
    allow_tex: set[str] | None = None,
    dry_run: bool,
) -> dict:
    """SSH: move root-allow PDFs from archive/ back to Resumes root.

    Paired ``.tex`` moves to ``latex/``. Never deletes.
    """
    payload = {
        "allow_pdf": sorted(allow_pdf),
        "allow_tex": sorted(allow_tex)
        if allow_tex is not None
        else sorted(
            n[:-4] + ".tex" for n in allow_pdf if str(n).lower().endswith(".pdf")
        ),
    }
    remote_py = r"""\
import json, os, sys
root = sys.argv[1]
payload_path = sys.argv[2]
out_path = sys.argv[3]
with open(payload_path, encoding="utf-8") as f:
    cfg = json.load(f)
allow_pdf = set(cfg.get("allow_pdf") or [])
allow_tex = set(cfg.get("allow_tex") or [])
archive = os.path.join(root, "archive")
archive_latex = os.path.join(archive, "latex")
latex = os.path.join(root, "latex")
os.makedirs(latex, exist_ok=True)
moved_pdf = moved_tex = 0
moved = []

def replace(src, dest):
    try:
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        os.replace(src, dest)
        return True
    except OSError:
        return False

def write_out():
    tmp = out_path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({
            "moved_pdf": moved_pdf,
            "moved_tex": moved_tex,
            "moved_count": moved_pdf + moved_tex,
            "moved_names": moved[:100],
            "root_pdf_after": root_pdf_after,
            "archive_pdf_after": archive_pdf_after,
        }, f)
        f.write("\n")
    os.replace(tmp, out_path)

root_pdf_after = -1
archive_pdf_after = -1
if not os.path.isdir(archive):
    write_out()
    print("MOVED_PDF=0")
    print("MOVED_TEX=0")
    print("MOVED_COUNT=0")
    raise SystemExit(0)

try:
    arch_names = list(os.listdir(archive))
except OSError:
    arch_names = []
for name in arch_names:
    if not name.lower().endswith(".pdf"):
        continue
    if name not in allow_pdf:
        continue
    src = os.path.join(archive, name)
    if replace(src, os.path.join(root, name)):
        moved_pdf += 1
        moved.append(name)
        stem = name[:-4]
        for cand in (
            os.path.join(archive_latex, stem + ".tex"),
            os.path.join(archive, stem + ".tex"),
        ):
            if replace(cand, os.path.join(latex, stem + ".tex")):
                moved_tex += 1
                moved.append("latex/" + stem + ".tex")
                break

try:
    arch_tex_names = (
        list(os.listdir(archive_latex)) if os.path.isdir(archive_latex) else []
    )
except OSError:
    arch_tex_names = []
for name in arch_tex_names:
    if not name.lower().endswith(".tex"):
        continue
    if name not in allow_tex:
        continue
    if replace(os.path.join(archive_latex, name), os.path.join(latex, name)):
        moved_tex += 1
        moved.append("latex/" + name)

try:
    root_pdf_after = sum(
        1 for n in os.listdir(root) if n.lower().endswith(".pdf")
    )
except OSError:
    root_pdf_after = -1
try:
    archive_pdf_after = sum(
        1 for n in os.listdir(archive) if n.lower().endswith(".pdf")
    )
except OSError:
    archive_pdf_after = -1
write_out()
print(f"MOVED_PDF={moved_pdf}")
print(f"MOVED_TEX={moved_tex}")
print(f"MOVED_COUNT={moved_pdf + moved_tex}")
"""
    if dry_run:
        print(
            f"dry-run: promote archived→root keep_pdf={len(allow_pdf)} "
            f"on {host}:{remote_dir}"
        )
        return {
            "moved_pdf": 0,
            "moved_tex": 0,
            "moved_count": 0,
            "moved_names": [],
            "dry_run": True,
        }

    remote_script = "/tmp/jh_mac_promote_root.py"
    remote_payload = "/tmp/jh_mac_promote_root.json"
    remote_out = "/tmp/jh_mac_promote_root_out.json"
    with tempfile.TemporaryDirectory(prefix="jh_mac_promote_") as td:
        td_path = Path(td)
        local_script = td_path / "promote.py"
        local_payload = td_path / "payload.json"
        local_out = td_path / "out.json"
        local_script.write_text(remote_py, encoding="utf-8", newline="\n")
        local_payload.write_text(
            json.dumps(payload, indent=2) + "\n", encoding="utf-8"
        )
        scp_file(key, local_script, f"{host}:{remote_script}", dry_run=False)
        scp_file(key, local_payload, f"{host}:{remote_payload}", dry_run=False)
        cmd = _ssh_base(host, key) + [
            f"python3 {remote_script} {remote_dir!r} {remote_payload!r} {remote_out!r}"
        ]
        timed_out = False
        proc_out = ""
        try:
            proc = run(cmd, timeout=90)
            proc_out = (proc.stdout or "") + (proc.stderr or "")
        except subprocess.TimeoutExpired:
            timed_out = True
            print(
                "warn: remote promote SSH timed out; pulling result file",
                file=sys.stderr,
            )
        try:
            pull = _scp_base(key) + [f"{host}:{remote_out}", str(local_out)]
            pull_proc = run(pull, timeout=60)
            if pull_proc.returncode == 0 and local_out.is_file():
                data = json.loads(local_out.read_text(encoding="utf-8"))
                stats = {
                    "moved_pdf": int(data.get("moved_pdf") or 0),
                    "moved_tex": int(data.get("moved_tex") or 0),
                    "moved_count": int(data.get("moved_count") or 0),
                    "moved_names": list(data.get("moved_names") or []),
                    "root_pdf_after": data.get("root_pdf_after"),
                    "archive_pdf_after": data.get("archive_pdf_after"),
                }
                if timed_out:
                    stats["ssh_timeout"] = True
                return stats
        except Exception as e:
            print(f"warn: could not pull promote result: {e}", file=sys.stderr)

    stats = {
        "moved_pdf": 0,
        "moved_tex": 0,
        "moved_count": 0,
        "moved_names": [],
    }
    if timed_out:
        stats["timeout"] = True
        return stats
    for line in proc_out.splitlines():
        line = line.strip()
        if line.startswith("MOVED_PDF="):
            try:
                stats["moved_pdf"] = int(line.split("=", 1)[1])
            except ValueError:
                pass
        elif line.startswith("MOVED_TEX="):
            try:
                stats["moved_tex"] = int(line.split("=", 1)[1])
            except ValueError:
                pass
        elif line.startswith("MOVED_COUNT="):
            try:
                stats["moved_count"] = int(line.split("=", 1)[1])
            except ValueError:
                pass
    if not stats["moved_count"]:
        stats["moved_count"] = int(stats["moved_pdf"]) + int(stats["moved_tex"])
    return stats


def cleanup_remote_root_tex(
    host: str, key: Path, remote_dir: str, dry_run: bool
) -> dict:
    """SSH: move leftover root ``*.tex`` into ``latex/`` on the Mac."""
    remote_py = """\
import os, sys
root = sys.argv[1]
latex = os.path.join(root, "latex")
os.makedirs(latex, exist_ok=True)
moved = 0
# listdir + endswith only — avoid isfile() (iCloud hydrate hangs on Desktop).
try:
    names = sorted(os.listdir(root))
except OSError as e:
    print(f"MOVED=0")
    print(f"ROOT_TEX_AFTER=-1")
    print(f"LATEX_TEX_AFTER=-1")
    print(f"ERROR={e}")
    raise SystemExit(0)
for name in names:
    if not name.lower().endswith(".tex"):
        continue
    src = os.path.join(root, name)
    dest = os.path.join(latex, name)
    try:
        os.replace(src, dest)
        moved += 1
    except OSError:
        continue
try:
    root_after = sum(1 for n in os.listdir(root) if n.lower().endswith(".tex"))
except OSError:
    root_after = -1
try:
    latex_after = sum(1 for n in os.listdir(latex) if n.lower().endswith(".tex"))
except OSError:
    latex_after = -1
print(f"MOVED={moved}")
print(f"ROOT_TEX_AFTER={root_after}")
print(f"LATEX_TEX_AFTER={latex_after}")
"""
    if dry_run:
        print(f"dry-run: cleanup root *.tex -> latex/ on {host}:{remote_dir}")
        return {
            "moved": 0,
            "root_tex_after": None,
            "latex_tex_after": None,
            "dry_run": True,
        }
    # SCP a tiny script then run it — more reliable than python -c quoting over ssh,
    # and avoids iCloud-heavy shell globs on Desktop.
    remote_script = "/tmp/jh_mac_root_tex_cleanup.py"
    with tempfile.NamedTemporaryFile(
        "w", suffix=".py", encoding="utf-8", delete=False, newline="\n"
    ) as tf:
        tf.write(remote_py)
        local_script = Path(tf.name)
    try:
        scp_file(key, local_script, f"{host}:{remote_script}", dry_run=False)
        cmd = _ssh_base(host, key) + [f"python3 {remote_script} {remote_dir!r}"]
        try:
            proc = run(cmd, timeout=20)
        except subprocess.TimeoutExpired:
            print(
                "warn: remote root-tex cleanup timed out (Desktop/iCloud?); continuing",
                file=sys.stderr,
            )
            return {
                "moved": 0,
                "root_tex_after": None,
                "latex_tex_after": None,
                "timeout": True,
            }
    finally:
        try:
            local_script.unlink(missing_ok=True)
        except OSError:
            pass
    out = (proc.stdout or "") + (proc.stderr or "")
    if proc.returncode != 0:
        print(
            f"warn: remote root-tex cleanup rc={proc.returncode}: {out.strip()}",
            file=sys.stderr,
        )
        return {
            "moved": 0,
            "root_tex_after": None,
            "latex_tex_after": None,
            "error": out.strip(),
        }
    stats = {"moved": 0, "root_tex_after": None, "latex_tex_after": None}
    for line in out.splitlines():
        line = line.strip()
        if line.startswith("MOVED="):
            try:
                stats["moved"] = int(line.split("=", 1)[1])
            except ValueError:
                pass
        elif line.startswith("ROOT_TEX_AFTER="):
            try:
                stats["root_tex_after"] = int(line.split("=", 1)[1])
            except ValueError:
                pass
        elif line.startswith("LATEX_TEX_AFTER="):
            try:
                stats["latex_tex_after"] = int(line.split("=", 1)[1])
            except ValueError:
                pass
    return stats


def cleanup_remote_legacy_names(
    host: str,
    key: Path,
    remote_dir: str,
    *,
    keep_pdf: set[str],
    keep_tex: set[str],
    delete_pdf: set[str],
    delete_tex: set[str],
    sweep_orphans: bool,
    dry_run: bool,
) -> dict:
    """SSH: remove old kebab / by_company dual copies after new names exist.

    Exact deletes try ``os.remove`` on known paths (no Desktop listdir).
    Optional orphan sweep lists once; results are written to a remote JSON
    file and pulled back so Windows OpenSSH hang-after-exit cannot lose them.
    """
    payload = {
        "keep_pdf": sorted(keep_pdf),
        "keep_tex": sorted(keep_tex),
        "delete_pdf": sorted(delete_pdf),
        "delete_tex": sorted(delete_tex),
        "sweep_orphans": bool(sweep_orphans),
    }
    remote_py = r"""\
import json, os, re, sys
root = sys.argv[1]
payload_path = sys.argv[2]
out_path = sys.argv[3]
with open(payload_path, encoding="utf-8") as f:
    cfg = json.load(f)
keep_pdf = set(cfg.get("keep_pdf") or [])
keep_tex = set(cfg.get("keep_tex") or [])
delete_pdf = set(cfg.get("delete_pdf") or [])
delete_tex = set(cfg.get("delete_tex") or [])
sweep = bool(cfg.get("sweep_orphans"))
latex = os.path.join(root, "latex")
by_co_re = re.compile(r"^.+_resume_\d{5}\.pdf$", re.I)
removed_pdf = removed_tex = 0
removed = []

def is_kebab(name):
    if not name.lower().endswith(".pdf"):
        return False
    stem = name[:-4]
    if " (" in stem and stem.endswith(")"):
        return False
    if by_co_re.match(name):
        return False
    if "-" not in stem:
        return False
    return re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", stem) is not None

def unlink(path):
    try:
        os.remove(path)
        return True
    except OSError:
        return False

def write_out():
    payload = {
        "removed_pdf": removed_pdf,
        "removed_tex": removed_tex,
        "removed_count": removed_pdf + removed_tex,
        "removed_names": removed[:80],
    }
    tmp = out_path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f)
        f.write("\n")
    os.replace(tmp, out_path)

# Exact deletes — no listdir (avoids iCloud Desktop hangs).
# Always attempt known paths; keep_* only prevents deleting the live name.
for name in sorted(delete_pdf):
    if name in keep_pdf:
        continue
    if unlink(os.path.join(root, name)):
        removed_pdf += 1
        removed.append(name)
    elif unlink(os.path.join(root, "archive", name)):
        removed_pdf += 1
        removed.append("archive/" + name)
for name in sorted(delete_tex):
    if name in keep_tex:
        continue
    if unlink(os.path.join(latex, name)):
        removed_tex += 1
        removed.append("latex/" + name)
    elif unlink(os.path.join(root, "archive", "latex", name)):
        removed_tex += 1
        removed.append("archive/latex/" + name)
    elif unlink(os.path.join(root, name)):
        removed_tex += 1
        removed.append(name)
write_out()
if sweep and keep_pdf:
    try:
        root_names = list(os.listdir(root))
    except OSError:
        root_names = []
    try:
        latex_names = list(os.listdir(latex)) if os.path.isdir(latex) else []
    except OSError:
        latex_names = []
    for name in root_names:
        if not name.lower().endswith(".pdf"):
            continue
        if name in keep_pdf:
            continue
        if is_kebab(name) or by_co_re.match(name):
            if unlink(os.path.join(root, name)):
                removed_pdf += 1
                removed.append(name)
    for name in latex_names:
        if not name.lower().endswith(".tex"):
            continue
        if name in keep_tex:
            continue
        stem_pdf = name[:-4] + ".pdf"
        if is_kebab(stem_pdf) or by_co_re.match(stem_pdf):
            if unlink(os.path.join(latex, name)):
                removed_tex += 1
                removed.append("latex/" + name)
    write_out()

write_out()
print(f"REMOVED_PDF={removed_pdf}")
print(f"REMOVED_TEX={removed_tex}")
print(f"REMOVED_COUNT={removed_pdf + removed_tex}")
"""
    if dry_run:
        print(
            f"dry-run: legacy cleanup keep_pdf={len(keep_pdf)} "
            f"delete_pdf={len(delete_pdf)} sweep={sweep_orphans}"
        )
        return {
            "removed_pdf": 0,
            "removed_tex": 0,
            "removed_count": 0,
            "dry_run": True,
        }

    remote_script = "/tmp/jh_mac_legacy_resume_cleanup.py"
    remote_payload = "/tmp/jh_mac_legacy_resume_cleanup.json"
    remote_out = "/tmp/jh_mac_legacy_resume_cleanup_out.json"
    with tempfile.TemporaryDirectory(prefix="jh_mac_cleanup_") as td:
        td_path = Path(td)
        local_script = td_path / "cleanup.py"
        local_payload = td_path / "payload.json"
        local_out = td_path / "out.json"
        local_script.write_text(remote_py, encoding="utf-8", newline="\n")
        local_payload.write_text(
            json.dumps(payload, indent=2) + "\n", encoding="utf-8"
        )
        scp_file(key, local_script, f"{host}:{remote_script}", dry_run=False)
        scp_file(key, local_payload, f"{host}:{remote_payload}", dry_run=False)
        cmd = _ssh_base(host, key) + [
            f"python3 {remote_script} {remote_dir!r} {remote_payload!r} {remote_out!r}"
        ]
        timed_out = False
        proc_out = ""
        try:
            proc = run(cmd, timeout=120)
            proc_out = (proc.stdout or "") + (proc.stderr or "")
        except subprocess.TimeoutExpired:
            timed_out = True
            print(
                "warn: remote legacy cleanup SSH timed out; pulling result file",
                file=sys.stderr,
            )
        # Pull result file even if SSH hung after success (Windows OpenSSH).
        try:
            pull = _scp_base(key) + [f"{host}:{remote_out}", str(local_out)]
            pull_proc = run(pull, timeout=60)
            if pull_proc.returncode == 0 and local_out.is_file():
                data = json.loads(local_out.read_text(encoding="utf-8"))
                stats = {
                    "removed_pdf": int(data.get("removed_pdf") or 0),
                    "removed_tex": int(data.get("removed_tex") or 0),
                    "removed_count": int(data.get("removed_count") or 0),
                    "removed_names": list(data.get("removed_names") or []),
                }
                if timed_out:
                    stats["ssh_timeout"] = True
                return stats
        except Exception as e:
            print(f"warn: could not pull cleanup result: {e}", file=sys.stderr)

    # Fallback: parse stdout if present
    stats: dict = {
        "removed_pdf": 0,
        "removed_tex": 0,
        "removed_count": 0,
        "removed_names": [],
    }
    if timed_out:
        stats["timeout"] = True
        return stats
    for line in proc_out.splitlines():
        line = line.strip()
        if line.startswith("REMOVED_PDF="):
            try:
                stats["removed_pdf"] = int(line.split("=", 1)[1])
            except ValueError:
                pass
        elif line.startswith("REMOVED_TEX="):
            try:
                stats["removed_tex"] = int(line.split("=", 1)[1])
            except ValueError:
                pass
        elif line.startswith("REMOVED_COUNT="):
            try:
                stats["removed_count"] = int(line.split("=", 1)[1])
            except ValueError:
                pass
        elif line.startswith("REMOVED_NAME="):
            stats["removed_names"].append(line.split("=", 1)[1])
    if not stats["removed_count"]:
        stats["removed_count"] = int(stats["removed_pdf"]) + int(stats["removed_tex"])
    return stats


def scp_file(
    key: Path, local: Path, remote_spec: str, dry_run: bool, *, timeout: int = 180
) -> None:
    cmd = _scp_base(key) + [str(local), remote_spec]
    if dry_run:
        print(f"dry-run: {' '.join(cmd)}")
        return
    proc = run(cmd, timeout=timeout)
    if proc.returncode != 0:
        raise RuntimeError(
            f"scp failed for {local.name} → {remote_spec} "
            f"(rc={proc.returncode}): {(proc.stderr or proc.stdout or '').strip()}"
        )


def sync_via_staging(
    pairs: list[tuple[str, Path | None, Path | None, dict]],
    *,
    host: str,
    key: Path,
    remote_dir: str,
    state: dict,
    force: bool,
    dry_run: bool,
    skip_cleanup: bool = False,
) -> dict:
    """Stage changed files then scp -r once (fast for bulk).

    Root-visible jobs (In Progress / Stuck / Applied) → Resumes root / latex/.
    All others → archive/ / archive/latex/.
    """
    pdf_n = tex_n = skipped = missing_pdf = missing_tex = 0
    to_stage: list[tuple[str, Path, str]] = []  # remote_rel, local, state_key
    keep_pdf: set[str] = set()
    keep_tex: set[str] = set()
    delete_pdf: set[str] = set()
    delete_tex: set[str] = set()
    applied_pdf: set[str] = set()
    applied_tex: set[str] = set()
    applied_keep_pdf: set[str] = set()
    applied_keep_tex: set[str] = set()
    by_job = state.setdefault("by_job", {})
    if not isinstance(by_job, dict):
        by_job = {}
        state["by_job"] = by_job

    # Prefer DB root-visible allow-set (covers legacy names + prior stems).
    allow_info = build_root_allow_names(RESUMES_DIR)
    applied_pdf |= set(allow_info.get("allow_pdf") or ())
    applied_tex |= set(allow_info.get("allow_tex") or ())
    applied_ids = set(allow_info.get("applied_ids") or ())
    all_root = sync_all_at_root()

    for job_id, pdf, tex, naming in pairs:
        stem = naming["stem"]
        pdf_name = naming["pdf_name"]
        tex_name = naming["tex_name"]
        is_applied = all_root or bool(naming.get("applied")) or job_id in applied_ids
        keep_pdf.add(pdf_name)
        keep_tex.add(tex_name)
        if is_applied:
            applied_pdf.add(pdf_name)
            applied_tex.add(tex_name)
            applied_keep_pdf.add(pdf_name)
            applied_keep_tex.add(tex_name)
            for legacy in naming.get("legacy_pdf_names") or []:
                applied_pdf.add(legacy)
            for legacy in naming.get("legacy_tex_names") or []:
                applied_tex.add(legacy)
        for legacy in naming.get("legacy_pdf_names") or []:
            if legacy != pdf_name:
                delete_pdf.add(legacy)
        for legacy in naming.get("legacy_tex_names") or []:
            if legacy != tex_name:
                delete_tex.add(legacy)
        prev = by_job.get(job_id) if isinstance(by_job.get(job_id), dict) else {}
        prev_stem = str(prev.get("stem") or "").strip()
        if prev_stem and prev_stem != stem:
            delete_pdf.add(f"{prev_stem}.pdf")
            delete_tex.add(f"{prev_stem}.tex")

        pdf_rel = pdf_name if is_applied else f"archive/{pdf_name}"
        tex_rel = (
            f"latex/{tex_name}" if is_applied else f"archive/latex/{tex_name}"
        )

        if pdf is None:
            missing_pdf += 1
        else:
            state_key = pdf_name  # basename as state key
            if force or needs_upload(state, state_key, pdf):
                to_stage.append((pdf_rel, pdf, state_key))
            else:
                skipped += 1
        if tex is None:
            missing_tex += 1
        else:
            state_key = tex_name
            if force or needs_upload(state, state_key, tex):
                to_stage.append((tex_rel, tex, state_key))
            else:
                skipped += 1

    for bc_pdf in collect_by_company_pdfs(RESUMES_DIR):
        state_key = f"by_company/{bc_pdf.name}"
        if force or needs_upload(state, state_key, bc_pdf):
            to_stage.append((f"by_company/{bc_pdf.name}", bc_pdf, state_key))

    root_allow_pdf = keep_pdf if all_root else applied_pdf
    root_allow_tex = keep_tex if all_root else applied_tex
    legacy_keep_pdf = (
        _applied_new_format_names(root_allow_pdf) | keep_pdf
        if all_root
        else _applied_new_format_names(applied_pdf) | applied_keep_pdf
    )
    legacy_keep_tex = (
        _applied_new_format_names(root_allow_tex, ext=".tex") | keep_tex
        if all_root
        else _applied_new_format_names(applied_tex, ext=".tex") | applied_keep_tex
    )

    # Always mkdir first, then copy. Never listdir-sweep before SCP —
    # iCloud Desktop listings hang OpenSSH and leave Finder on a stale PDF.
    ensure_remote_dirs(host, key, remote_dir, dry_run)
    cleanup_pre: dict = {
        "moved": 0,
        "root_tex_after": None,
        "latex_tex_after": None,
    }
    moved_total = 0
    cleanup_final = cleanup_pre
    legacy_stats: dict = {
        "removed_pdf": 0,
        "removed_tex": 0,
        "removed_count": 0,
    }
    archive_stats: dict = {
        "moved_pdf": 0,
        "moved_tex": 0,
        "moved_count": 0,
    }
    promote_stats: dict = {
        "moved_pdf": 0,
        "moved_tex": 0,
        "moved_count": 0,
    }

    empty_stats = {
            "pdf_copied": 0,
            "tex_copied": 0,
            "skipped_unchanged": skipped,
            "missing_pdf": missing_pdf,
            "missing_tex": missing_tex,
            "errors": 0,
        "root_tex_moved": moved_total,
        "root_tex_after": cleanup_pre.get("root_tex_after"),
        "latex_tex_after": cleanup_pre.get("latex_tex_after"),
        "legacy_removed_pdf": 0,
        "legacy_removed_tex": 0,
        "legacy_removed_count": 0,
        "archived_pdf": 0,
        "archived_tex": 0,
        "archived_count": 0,
        "promoted_pdf": 0,
        "promoted_tex": 0,
        "promoted_count": 0,
        "applied_count": int(allow_info.get("applied_count") or 0),
        "root_pdf_after": None,
        "example_names": [n["pdf_name"] for _, _, _, n in pairs[:5]],
    }

    if not to_stage and not dry_run:
        if not skip_cleanup:
            try:
                archive_stats = archive_remote_non_applied(
                    host,
                    key,
                    remote_dir,
                    allow_pdf=root_allow_pdf,
                    allow_tex=root_allow_tex,
                    dry_run=False,
                )
            except RuntimeError as e:
                print(f"warn: archive non-applied: {e}", file=sys.stderr)
            try:
                promote_stats = promote_archived_to_root_remote(
                    host,
                    key,
                    remote_dir,
                    allow_pdf=root_allow_pdf,
                    allow_tex=root_allow_tex,
                    dry_run=False,
                )
            except RuntimeError as e:
                print(f"warn: promote archived→root: {e}", file=sys.stderr)
            try:
                # Keep ALL root-visible new-format stems (not only this sync batch)
                # so `--job-id` legacy sweep cannot treat other root PDFs as orphans.
                legacy_stats = cleanup_remote_legacy_names(
                    host,
                    key,
                    remote_dir,
                    keep_pdf=legacy_keep_pdf,
                    keep_tex=legacy_keep_tex,
                    delete_pdf=delete_pdf,
                    delete_tex=delete_tex,
                    sweep_orphans=True,
                    dry_run=False,
                )
            except RuntimeError as e:
                print(f"warn: legacy cleanup: {e}", file=sys.stderr)
        empty_stats.update(
            {
                "legacy_removed_pdf": legacy_stats.get("removed_pdf", 0),
                "legacy_removed_tex": legacy_stats.get("removed_tex", 0),
                "legacy_removed_count": legacy_stats.get("removed_count", 0),
                "archived_pdf": archive_stats.get("moved_pdf", 0),
                "archived_tex": archive_stats.get("moved_tex", 0),
                "archived_count": archive_stats.get("moved_count", 0),
                "promoted_pdf": promote_stats.get("moved_pdf", 0),
                "promoted_tex": promote_stats.get("moved_tex", 0),
                "promoted_count": promote_stats.get("moved_count", 0),
                "root_pdf_after": promote_stats.get("root_pdf_after")
                if promote_stats.get("root_pdf_after") is not None
                else archive_stats.get("root_pdf_after"),
            }
        )
        return empty_stats

    with tempfile.TemporaryDirectory(prefix="jh_mac_resumes_") as td:
        stage = Path(td) / "Resumes"
        (stage / "latex").mkdir(parents=True)
        (stage / "archive" / "latex").mkdir(parents=True)
        (stage / "by_company").mkdir(parents=True)
        for remote_rel, local, _ in to_stage:
            dest = stage / remote_rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(local, dest)
            if remote_rel.endswith(".pdf"):
                pdf_n += 1
            else:
                tex_n += 1

        if dry_run:
            print(f"dry-run: would stage {len(to_stage)} files -> {host}:{remote_dir}")
            for remote_rel, local, _ in to_stage[:20]:
                print(f"  {local.name} -> {remote_rel}")
            if len(to_stage) > 20:
                print(f"  … +{len(to_stage) - 20} more")
            print(
                f"dry-run: legacy delete_pdf={len(delete_pdf)} "
                f"delete_tex={len(delete_tex)} applied_pdf={len(applied_pdf)}"
            )
            return {
                "pdf_copied": pdf_n,
                "tex_copied": tex_n,
                "skipped_unchanged": skipped,
                "missing_pdf": missing_pdf,
                "missing_tex": missing_tex,
                "errors": 0,
                "root_tex_moved": moved_total,
                "root_tex_after": cleanup_pre.get("root_tex_after"),
                "latex_tex_after": cleanup_pre.get("latex_tex_after"),
                "legacy_removed_pdf": 0,
                "legacy_removed_tex": 0,
                "legacy_removed_count": 0,
                "archived_pdf": 0,
                "archived_tex": 0,
                "archived_count": 0,
                "promoted_pdf": 0,
                "promoted_tex": 0,
                "promoted_count": 0,
                "applied_count": int(allow_info.get("applied_count") or 0),
                "root_pdf_after": None,
                "example_names": [n["pdf_name"] for _, _, _, n in pairs[:5]],
            }

        # Push PDFs / tex to root, latex/, archive/, archive/latex/.
        # Never scp *.tex to Resumes root — only files at stage root are PDFs.
        pdf_files = [p for p in stage.iterdir() if p.is_file()]
        if any(p.suffix.lower() == ".tex" for p in pdf_files):
            raise RuntimeError(
                "refusing to sync: staged .tex at Resumes root "
                "(must live under latex/ or archive/latex/)"
            )
        latex_dir = stage / "latex"
        archive_dir = stage / "archive"
        archive_latex_dir = archive_dir / "latex"
        errors = 0

        def _scp_batch(files: list[Path], remote_subdir: str) -> None:
            nonlocal errors, pdf_n, tex_n
            if not files:
                return
            if remote_subdir:
                dest = f"{host}:{remote_dir.rstrip('/')}/{remote_subdir}/"
            else:
                dest = f"{host}:{remote_dir}/"
            batch = _scp_base(key) + [str(p) for p in files] + [dest]
            proc = run(batch, timeout=900)
            if proc.returncode != 0:
                for p in files:
                    try:
                        remote_name = (
                            f"{remote_dir}/{p.name}"
                            if not remote_subdir
                            else f"{remote_dir}/{remote_subdir}/{p.name}"
                        )
                        scp_file(key, p, f"{host}:{remote_name}", dry_run=False)
                    except RuntimeError as e:
                        print(f"warn: {e}", file=sys.stderr)
                        errors += 1
                        if p.suffix.lower() == ".pdf":
                            pdf_n = max(0, pdf_n - 1)
                        else:
                            tex_n = max(0, tex_n - 1)

        _scp_batch(pdf_files, "")
        tex_files = list(latex_dir.glob("*.tex")) if latex_dir.is_dir() else []
        _scp_batch(tex_files, "latex")
        arch_pdfs = (
            [
                p
                for p in archive_dir.iterdir()
                if p.is_file() and p.suffix.lower() == ".pdf"
            ]
            if archive_dir.is_dir()
            else []
        )
        _scp_batch(arch_pdfs, "archive")
        arch_tex = (
            list(archive_latex_dir.glob("*.tex")) if archive_latex_dir.is_dir() else []
        )
        _scp_batch(arch_tex, "archive/latex")
        by_co_dir = stage / "by_company"
        by_co_files = (
            [p for p in by_co_dir.iterdir() if p.is_file() and p.suffix.lower() == ".pdf"]
            if by_co_dir.is_dir()
            else []
        )
        _scp_batch(by_co_files, "by_company")

        if errors == 0:
            for _, local, state_key in to_stage:
                mark_uploaded(state, state_key, local)
            for job_id, pdf, tex, naming in pairs:
                by_job[job_id] = {
                    "stem": naming["stem"],
                    "pdf": naming["pdf_name"],
                    "tex": naming["tex_name"],
                    "date": naming["date"],
                    "applied": bool(
                        naming.get("applied") or job_id in applied_ids
                    ),
                }

        # Second sweep after upload in case anything landed at root.
        if not skip_cleanup:
            cleanup_post = cleanup_remote_root_tex(host, key, remote_dir, dry_run=False)
            moved_total += int(cleanup_post.get("moved") or 0)
            cleanup_final = cleanup_post
            try:
                archive_stats = archive_remote_non_applied(
                    host,
                    key,
                    remote_dir,
                    allow_pdf=root_allow_pdf,
                    allow_tex=root_allow_tex,
                    dry_run=False,
                )
            except RuntimeError as e:
                print(f"warn: archive non-applied: {e}", file=sys.stderr)
            try:
                promote_stats = promote_archived_to_root_remote(
                    host,
                    key,
                    remote_dir,
                    allow_pdf=root_allow_pdf,
                    allow_tex=root_allow_tex,
                    dry_run=False,
                )
            except RuntimeError as e:
                print(f"warn: promote archived→root: {e}", file=sys.stderr)
            try:
                legacy_stats = cleanup_remote_legacy_names(
                    host,
                    key,
                    remote_dir,
                    keep_pdf=legacy_keep_pdf,
                    keep_tex=legacy_keep_tex,
                    delete_pdf=delete_pdf,
                    delete_tex=delete_tex,
                    sweep_orphans=True,
                    dry_run=False,
                )
            except RuntimeError as e:
                print(f"warn: legacy cleanup: {e}", file=sys.stderr)
        else:
            keep_rels = {rel for rel, _, _ in to_stage}
            rels: list[str] = []
            for name in delete_pdf:
                rels.extend((name, f"archive/{name}"))
            for name in delete_tex:
                rels.extend((f"latex/{name}", f"archive/latex/{name}", name))
            for job_id, _pdf, _tex, naming in pairs:
                is_applied = bool(naming.get("applied")) or job_id in applied_ids
                if is_applied:
                    rels.append(f"archive/{naming['pdf_name']}")
                    rels.append(f"archive/latex/{naming['tex_name']}")
                else:
                    rels.append(naming["pdf_name"])
                    rels.append(f"latex/{naming['tex_name']}")
            try:
                retire_stats = unlink_known_remote_relpaths(
                    host,
                    key,
                    remote_dir,
                    rels,
                    keep_relpaths=keep_rels,
                    dry_run=False,
                )
                legacy_stats = {
                    "removed_pdf": retire_stats.get("removed_pdf", 0),
                    "removed_tex": retire_stats.get("removed_tex", 0),
                    "removed_count": retire_stats.get("removed_count", 0),
                }
            except RuntimeError as e:
                print(f"warn: exact-path retire: {e}", file=sys.stderr)

    return {
        "pdf_copied": pdf_n,
        "tex_copied": tex_n,
        "skipped_unchanged": skipped,
        "missing_pdf": missing_pdf,
        "missing_tex": missing_tex,
        "errors": errors,
        "root_tex_moved": moved_total,
        "root_tex_after": cleanup_final.get("root_tex_after"),
        "latex_tex_after": cleanup_final.get("latex_tex_after"),
        "legacy_removed_pdf": legacy_stats.get("removed_pdf", 0),
        "legacy_removed_tex": legacy_stats.get("removed_tex", 0),
        "legacy_removed_count": legacy_stats.get("removed_count", 0),
        "archived_pdf": archive_stats.get("moved_pdf", 0),
        "archived_tex": archive_stats.get("moved_tex", 0),
        "archived_count": archive_stats.get("moved_count", 0),
        "promoted_pdf": promote_stats.get("moved_pdf", 0),
        "promoted_tex": promote_stats.get("moved_tex", 0),
        "promoted_count": promote_stats.get("moved_count", 0),
        "applied_count": int(allow_info.get("applied_count") or 0),
        "root_pdf_after": promote_stats.get("root_pdf_after")
        if promote_stats.get("root_pdf_after") is not None
        else archive_stats.get("root_pdf_after"),
        "example_names": [n["pdf_name"] for _, _, _, n in pairs[:5]],
    }


def _posix_quote(value: str) -> str:
    return "'" + str(value).replace("'", "'\\''") + "'"


def _stem_date_suffix(stem: str) -> str | None:
    match = re.search(r"(\d{4}-\d{2}-\d{2})\)\s*$", str(stem or ""))
    if match and _DATE_RE.match(match.group(1)):
        return match.group(1)
    return None


def compute_stale_stems(
    naming: dict,
    *,
    job_id: str,
    state: dict | None = None,
    today: date | None = None,
    extra_days: int = 3,
) -> list[str]:
    """Stems to retire when mtime mints a new ``Company (Title DATE)`` name."""
    current = str(naming.get("stem") or "").strip()
    stems: set[str] = set()
    by_job = (state or {}).get("by_job") if isinstance(state, dict) else None
    prev = by_job.get(job_id) if isinstance(by_job, dict) else None
    if not isinstance(prev, dict):
        prev = {}
    prev_stem = str(prev.get("stem") or "").strip()
    if prev_stem and prev_stem != current:
        stems.add(prev_stem)

    dates: set[str] = set()
    prev_date = str(prev.get("date") or "").strip()
    if _DATE_RE.match(prev_date):
        dates.add(prev_date)
    extracted = _stem_date_suffix(prev_stem)
    if extracted:
        dates.add(extracted)
    day0 = today or date.today()
    for delta in range(1, max(1, extra_days) + 1):
        dates.add((day0 - timedelta(days=delta)).strftime("%Y-%m-%d"))

    company = naming.get("company")
    title = naming.get("title")
    current_date = str(naming.get("date") or "").strip()
    for day in dates:
        if day == current_date:
            continue
        stems.add(desktop_resume_stem(company, title, day, job_id))
    stems.discard(current)
    return sorted(s for s in stems if s)


def retire_relpaths_for_plan(
    naming: dict,
    *,
    stale_stems: list[str],
) -> list[str]:
    """Exact Desktop relative paths to unlink (root + archive, no listdir)."""
    rels: set[str] = set()
    current_pdf = str(naming.get("pdf_name") or "")
    current_tex = str(naming.get("tex_name") or "")
    applied = bool(naming.get("applied"))
    if applied:
        rels.add(f"archive/{current_pdf}")
        rels.add(f"archive/latex/{current_tex}")
    else:
        rels.add(current_pdf)
        rels.add(f"latex/{current_tex}")
        rels.add(current_tex)

    for stem in stale_stems:
        if not stem or stem == naming.get("stem"):
            continue
        rels.add(f"{stem}.pdf")
        rels.add(f"latex/{stem}.tex")
        rels.add(f"archive/{stem}.pdf")
        rels.add(f"archive/latex/{stem}.tex")
        rels.add(f"{stem}.tex")

    for legacy in naming.get("legacy_pdf_names") or []:
        if legacy and legacy != current_pdf:
            rels.add(legacy)
            rels.add(f"archive/{legacy}")
    for legacy in naming.get("legacy_tex_names") or []:
        if legacy and legacy != current_tex:
            rels.add(legacy)
            rels.add(f"latex/{legacy}")
            rels.add(f"archive/latex/{legacy}")
            rels.add(f"archive/{legacy}")
    rels.discard(current_pdf if applied else f"archive/{current_pdf}")
    rels.discard(
        f"latex/{current_tex}" if applied else f"archive/latex/{current_tex}"
    )
    return sorted(r for r in rels if r)


def retire_stale_desktop_local(
    root_dir: Path,
    retire_relpaths: list[str],
    *,
    keep_relpaths: set[str] | None = None,
) -> dict:
    """Unlink known relative paths under a local Desktop/Resumes stand-in."""
    root_dir = Path(root_dir)
    keep = set(keep_relpaths or ())
    removed: list[str] = []
    for rel in retire_relpaths:
        if not rel or rel in keep:
            continue
        # Refuse path escape.
        dest = (root_dir / rel).resolve()
        try:
            dest.relative_to(root_dir.resolve())
        except ValueError:
            continue
        try:
            if dest.is_file():
                dest.unlink()
                removed.append(rel)
        except OSError:
            continue
    pdf_n = sum(1 for n in removed if n.lower().endswith(".pdf"))
    tex_n = sum(1 for n in removed if n.lower().endswith(".tex"))
    return {
        "removed": removed,
        "removed_count": len(removed),
        "removed_pdf": pdf_n,
        "removed_tex": tex_n,
    }


def unlink_known_remote_relpaths(
    host: str,
    key: Path,
    remote_dir: str,
    relpaths: list[str],
    *,
    keep_relpaths: set[str] | None = None,
    dry_run: bool = False,
    timeout: int = 20,
) -> dict:
    """``rm -f`` exact Desktop paths only — never ``listdir``."""
    keep = set(keep_relpaths or ())
    targets: list[str] = []
    seen: set[str] = set()
    root = remote_dir.rstrip("/")
    for rel in relpaths:
        rel_n = str(rel or "").replace("\\", "/").lstrip("/")
        if not rel_n or rel_n in keep or rel_n in seen:
            continue
        if rel_n.startswith("/") or ".." in Path(rel_n).parts:
            continue
        seen.add(rel_n)
        targets.append(f"{root}/{rel_n}")
    empty = {
        "removed_pdf": 0,
        "removed_tex": 0,
        "removed_count": 0,
        "removed_names": [],
    }
    if not targets:
        return empty
    if dry_run:
        print(f"dry-run: rm -f {len(targets)} known Desktop path(s)")
        empty["removed_names"] = list(seen)
        empty["dry_run"] = True
        return empty
    quoted = " ".join(_posix_quote(p) for p in targets)
    cmd = _ssh_base(host, key) + [f"rm -f {quoted}"]
    try:
        proc = run(cmd, timeout=timeout)
    except subprocess.TimeoutExpired:
        print("warn: exact-path retire SSH timed out", file=sys.stderr)
        empty["timeout"] = True
        return empty
    if proc.returncode != 0:
        raise RuntimeError(
            f"remote rm failed (rc={proc.returncode}): "
            f"{(proc.stderr or proc.stdout or '').strip()}"
        )
    # rm -f does not report counts; treat as requested.
    pdf_n = sum(1 for n in seen if n.lower().endswith(".pdf"))
    tex_n = sum(1 for n in seen if n.lower().endswith(".tex"))
    return {
        "removed_pdf": pdf_n,
        "removed_tex": tex_n,
        "removed_count": len(seen),
        "removed_names": sorted(seen),
    }


def plan_job_fast_sync(
    job_id: str,
    *,
    resumes_dir: Path | None = None,
    state: dict | None = None,
    today: date | None = None,
) -> dict:
    """Plan a per-job Desktop push (root if progress/stuck/applied, else archive/)."""
    resumes_dir = Path(resumes_dir) if resumes_dir is not None else RESUMES_DIR
    pairs, _ = collect_pairs(resumes_dir, job_id)
    if not pairs:
        return {
            "ok": False,
            "error": f"no resume.pdf/tex for {job_id!r}",
            "job_id": job_id,
        }
    jid, pdf, tex, naming = pairs[0]
    applied = sync_all_at_root() or bool(naming.get("applied"))
    pdf_rel = naming["pdf_name"] if applied else f"archive/{naming['pdf_name']}"
    tex_rel = (
        f"latex/{naming['tex_name']}" if applied else f"archive/latex/{naming['tex_name']}"
    )
    stale = compute_stale_stems(
        naming, job_id=jid, state=state, today=today
    )
    retire = retire_relpaths_for_plan(naming, stale_stems=stale)
    keep = {p for p in (pdf_rel, tex_rel) if p}
    retire = [r for r in retire if r not in keep]
    return {
        "ok": True,
        "job_id": jid,
        "applied": applied,
        "stem": naming["stem"],
        "date": naming.get("date"),
        "pdf_local": str(pdf) if pdf else None,
        "tex_local": str(tex) if tex else None,
        "pdf_rel": pdf_rel,
        "tex_rel": tex_rel,
        "stale_stems": stale,
        "retire": retire,
        "keep": sorted(keep),
        "naming": naming,
    }


def sync_job_immediate(
    job_id: str,
    *,
    host: str | None = None,
    key: Path | None = None,
    remote_dir: str | None = None,
    dry_run: bool = False,
    timeout_s: float = 40.0,
    resumes_dir: Path | None = None,
    quiet: bool = False,
) -> dict:
    """Push this job's latest PDF+tex now; skip Desktop listdir cleanup.

    Fit+Recompile waits on this so Finder shows the new file before the
    HTTP response returns. Stale dated copies are removed by exact path.
    """
    host = host or DEFAULT_HOST
    key = Path(key) if key is not None else DEFAULT_KEY
    remote_dir = remote_dir or DEFAULT_REMOTE_DIR
    deadline = time.monotonic() + max(8.0, float(timeout_s))

    def budget() -> int:
        return max(5, int(deadline - time.monotonic()))

    state = load_state()
    plan = plan_job_fast_sync(
        job_id, resumes_dir=resumes_dir, state=state
    )
    if not plan.get("ok"):
        return plan
    if dry_run:
        plan["dry_run"] = True
        if not quiet:
            print(
                f"dry-run fast: {plan['pdf_rel']} applied={plan['applied']} "
                f"retire={len(plan['retire'])}"
            )
        return plan
    if not key.is_file():
        return {"ok": False, "error": f"SSH key not found: {key}", **plan}

    pdf_local = Path(plan["pdf_local"]) if plan.get("pdf_local") else None
    tex_local = Path(plan["tex_local"]) if plan.get("tex_local") else None
    copied_pdf = copied_tex = 0
    try:
        ensure_remote_dirs(host, key, remote_dir, False, timeout=min(20, budget()))
        dest_root = f"{host}:{remote_dir.rstrip('/')}"
        if pdf_local is not None and pdf_local.is_file():
            rel = str(plan["pdf_rel"])
            parent = str(Path(rel).parent).replace("\\", "/")
            remote_dir_spec = (
                f"{dest_root}/"
                if parent in (".", "")
                else f"{dest_root}/{parent}/"
            )
            scp_file(
                key,
                pdf_local,
                f"{remote_dir_spec}{Path(rel).name}",
                False,
                timeout=min(30, budget()),
            )
            copied_pdf = 1
        if tex_local is not None and tex_local.is_file():
            rel = str(plan["tex_rel"])
            parent = str(Path(rel).parent).replace("\\", "/")
            remote_dir_spec = f"{dest_root}/{parent}/"
            scp_file(
                key,
                tex_local,
                f"{remote_dir_spec}{Path(rel).name}",
                False,
                timeout=min(30, budget()),
            )
            copied_tex = 1
        retire_stats = unlink_known_remote_relpaths(
            host,
            key,
            remote_dir,
            plan.get("retire") or [],
            keep_relpaths=set(plan.get("keep") or []),
            dry_run=False,
            timeout=min(15, budget()),
        )
    except subprocess.TimeoutExpired as exc:
        return {
            "ok": False,
            "error": f"SSH/SCP timed out: {exc}",
            "pdf_copied": copied_pdf,
            "tex_copied": copied_tex,
            **{k: plan[k] for k in ("job_id", "applied", "stem", "pdf_rel", "tex_rel") if k in plan},
        }
    except RuntimeError as exc:
        return {
            "ok": False,
            "error": str(exc),
            "pdf_copied": copied_pdf,
            "tex_copied": copied_tex,
            **{k: plan[k] for k in ("job_id", "applied", "stem", "pdf_rel", "tex_rel") if k in plan},
        }

    if copied_pdf and pdf_local is not None:
        mark_uploaded(state, plan["naming"]["pdf_name"], pdf_local)
    if copied_tex and tex_local is not None:
        mark_uploaded(state, plan["naming"]["tex_name"], tex_local)
    state.setdefault("by_job", {})[job_id] = {
        "stem": plan["stem"],
        "pdf": plan["naming"]["pdf_name"],
        "tex": plan["naming"]["tex_name"],
        "date": plan.get("date"),
        "applied": bool(plan.get("applied")),
    }
    try:
        save_state(state)
    except OSError as exc:
        print(f"warn: could not save mac desktop sync state: {exc}", file=sys.stderr)

    out = {
        "ok": True,
        "job_id": job_id,
        "applied": plan["applied"],
        "stem": plan["stem"],
        "pdf_rel": plan["pdf_rel"],
        "tex_rel": plan["tex_rel"],
        "pdf_copied": copied_pdf,
        "tex_copied": copied_tex,
        "skipped_unchanged": 0,
        "missing_pdf": 0 if copied_pdf else 1,
        "missing_tex": 0 if copied_tex else 1,
        "errors": 0,
        "retired": retire_stats.get("removed_count", 0),
        "example_names": [plan["naming"]["pdf_name"]],
        "legacy_removed_count": retire_stats.get("removed_count", 0),
        "legacy_removed_pdf": retire_stats.get("removed_pdf", 0),
        "legacy_removed_tex": retire_stats.get("removed_tex", 0),
        "root_tex_moved": 0,
        "archived_count": 0,
        "archived_pdf": 0,
        "archived_tex": 0,
        "applied_count": 1 if plan["applied"] else 0,
        "root_pdf_after": None,
    }
    if not quiet:
        where = "Resumes/" if plan["applied"] else "Resumes/archive/"
        print(f"fast-sync: {plan['pdf_rel']} → {host}:{where}")
    return out


def sync_one_job(
    job_id: str,
    *,
    host: str,
    key: Path,
    remote_dir: str,
    state: dict,
    force: bool,
    dry_run: bool,
    skip_cleanup: bool = False,
) -> dict:
    pairs, _ = collect_pairs(RESUMES_DIR, job_id)
    if not pairs:
        return {
            "pdf_copied": 0,
            "tex_copied": 0,
            "skipped_unchanged": 0,
            "missing_pdf": 1,
            "missing_tex": 1,
            "errors": 0,
            "note": f"no resume.pdf/tex for {job_id!r}",
        }
    return sync_via_staging(
        pairs,
        host=host,
        key=key,
        remote_dir=remote_dir,
        state=state,
        force=force,
        dry_run=dry_run,
        skip_cleanup=skip_cleanup,
    )


def enqueue_background(job_id: str | None = None) -> None:
    """Fire-and-forget sync (safe to call from dashboard / update_job).

    Per-job enqueues use ``--fast`` so Finder is not blocked on a Desktop
    listdir sweep. Full sync (no job id) still does the complete pass.
    """
    py = sys.executable
    script = str(Path(__file__).resolve())
    args = [py, script]
    if job_id:
        args.extend(["--job-id", job_id, "--fast"])
    # Keep a short trail so silent SCP failures are diagnosable.
    log_path = ROOT / "logs" / "mac_desktop_resume_sync.log"
    try:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log_f = open(log_path, "a", encoding="utf-8")
        log_f.write(
            f"\n===== enqueue job_id={job_id or '*'} "
            f"{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())} =====\n"
        )
        log_f.flush()
    except OSError:
        log_f = subprocess.DEVNULL
    try:
        kwargs: dict = {
            "args": args,
            "cwd": str(ROOT),
            "stdout": log_f if log_f is not subprocess.DEVNULL else subprocess.DEVNULL,
            "stderr": log_f if log_f is not subprocess.DEVNULL else subprocess.DEVNULL,
            "stdin": subprocess.DEVNULL,
        }
        if os.name == "nt":
            # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW
            kwargs["creationflags"] = 0x00000008 | 0x00000200 | 0x08000000
            kwargs["close_fds"] = log_f is subprocess.DEVNULL
        else:
            kwargs["start_new_session"] = True
        subprocess.Popen(**kwargs)
    except OSError:
        if log_f is not subprocess.DEVNULL:
            try:
                log_f.close()
            except Exception:
                pass
        return
    # Child owns the handle when close_fds is False; parent must not close early
    # on Windows or the pipe breaks. Leave open for DETACHED child.
    if log_f is not subprocess.DEVNULL and os.name != "nt":
        try:
            log_f.close()
        except Exception:
            pass


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--job-id", help="Sync only this job folder stem")
    ap.add_argument("--host", default=DEFAULT_HOST)
    ap.add_argument("--key", type=Path, default=DEFAULT_KEY)
    ap.add_argument("--remote-dir", default=DEFAULT_REMOTE_DIR)
    ap.add_argument("--force", action="store_true", help="Ignore mtime state cache")
    ap.add_argument(
        "--skip-cleanup",
        action="store_true",
        help="Skip remote root-tex / legacy cleanup (faster; avoids Desktop/iCloud hangs)",
    )
    ap.add_argument(
        "--fast",
        action="store_true",
        help="Per-job push: SCP this resume now, exact-path retire only (no listdir)",
    )
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument(
        "--enqueue",
        action="store_true",
        help="Spawn detached sync and exit immediately",
    )
    args = ap.parse_args()

    if args.enqueue:
        enqueue_background(args.job_id)
        return 0

    if args.fast and not args.job_id:
        print("error: --fast requires --job-id", file=sys.stderr)
        return 2

    if not args.dry_run and not args.key.is_file():
        print(f"error: SSH key not found: {args.key}", file=sys.stderr)
        return 2
    if not RESUMES_DIR.is_dir():
        print(f"error: resumes dir missing: {RESUMES_DIR}", file=sys.stderr)
        return 2

    t0 = time.monotonic()
    if args.fast:
        stats = sync_job_immediate(
            args.job_id,
            host=args.host,
            key=args.key,
            remote_dir=args.remote_dir,
            dry_run=args.dry_run,
            quiet=args.quiet,
        )
        pairs, skipped_fix = collect_pairs(RESUMES_DIR, args.job_id)
        if not stats.get("ok") and stats.get("error") and not args.quiet:
            print(f"error: {stats['error']}", file=sys.stderr)
        # Fast path already saved state; skip the force-wipe / full save below.
        state = None
    else:
        state = {} if args.force else load_state()
        if args.force:
            state = {"files": {}, "by_job": {}}
        else:
            migrated = migrate_state_keys(state)
            if migrated and not args.quiet:
                print(f"state_migrate: dropped {migrated} legacy file key(s)")

        if args.job_id:
            pairs, skipped_fix = collect_pairs(RESUMES_DIR, args.job_id)
            stats = sync_one_job(
                args.job_id,
                host=args.host,
                key=args.key,
                remote_dir=args.remote_dir,
                state=state,
                force=args.force,
                dry_run=args.dry_run,
                skip_cleanup=args.skip_cleanup,
            )
        else:
            pairs, skipped_fix = collect_pairs(RESUMES_DIR, None)
            stats = sync_via_staging(
                pairs,
                host=args.host,
                key=args.key,
                remote_dir=args.remote_dir,
                state=state,
                force=args.force,
                dry_run=args.dry_run,
                skip_cleanup=args.skip_cleanup,
            )

    if state is not None and not args.dry_run and stats.get("errors", 0) == 0:
        state["last_ok_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        state["remote_dir"] = args.remote_dir
        state["host"] = args.host
        state["naming_rule"] = NAMING_RULE
        state["date_source"] = DATE_SOURCE
        save_state(state)

    elapsed = time.monotonic() - t0
    pdf_only = sum(1 for _, p, t, _ in pairs if p and not t)
    tex_only = sum(1 for _, p, t, _ in pairs if t and not p)
    both = sum(1 for _, p, t, _ in pairs if p and t)

    if not args.quiet:
        print(f"remote: {args.host}:{args.remote_dir}")
        print(f"naming: {NAMING_RULE}")
        print(f"date_source: {DATE_SOURCE}")
        print(f"jobs_with_files: {len(pairs)}  (skipped_fixtures={skipped_fix})")
        print(f"pairs: both={both} pdf_only={pdf_only} tex_only={tex_only}")
        print(
            f"copied: pdf={stats.get('pdf_copied', 0)} tex={stats.get('tex_copied', 0)} "
            f"unchanged={stats.get('skipped_unchanged', 0)} errors={stats.get('errors', 0)}"
        )
        if stats.get("root_tex_moved") is not None:
            print(
                f"root_tex_cleanup: moved={stats.get('root_tex_moved', 0)} "
                f"root_after={stats.get('root_tex_after')} "
                f"latex_after={stats.get('latex_tex_after')}"
            )
        if stats.get("legacy_removed_count") is not None:
            print(
                f"legacy_cleanup: removed_pdf={stats.get('legacy_removed_pdf', 0)} "
                f"removed_tex={stats.get('legacy_removed_tex', 0)} "
                f"total={stats.get('legacy_removed_count', 0)}"
            )
        if stats.get("archived_count") is not None:
            print(
                f"archive_non_root: moved_pdf={stats.get('archived_pdf', 0)} "
                f"moved_tex={stats.get('archived_tex', 0)} "
                f"total={stats.get('archived_count', 0)} "
                f"root_visible={stats.get('applied_count')} "
                f"root_pdf_after={stats.get('root_pdf_after')}"
            )
        if stats.get("promoted_count") is not None:
            print(
                f"promote_to_root: moved_pdf={stats.get('promoted_pdf', 0)} "
                f"moved_tex={stats.get('promoted_tex', 0)} "
                f"total={stats.get('promoted_count', 0)}"
            )
        examples = stats.get("example_names") or []
        if examples:
            print("examples:")
            for ex in examples:
                print(f"  {ex}")
        print(
            f"missing_pairs: missing_pdf={stats.get('missing_pdf', 0)} "
            f"missing_tex={stats.get('missing_tex', 0)}"
        )
        if stats.get("note"):
            print(f"note: {stats['note']}")
        print(f"elapsed_s: {elapsed:.1f}")

    if stats.get("ok") is False:
        return 1
    return 1 if stats.get("errors", 0) else 0


if __name__ == "__main__":
    raise SystemExit(main())
