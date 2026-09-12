#!/usr/bin/env python3
"""Sync job-hunter resumes to Mac Desktop for Finder browsing.

Copies ``resumes/<job-id>/resume.pdf`` → ``~/Desktop/Resumes/<job-id>.pdf``
and ``resume.tex`` → ``~/Desktop/Resumes/latex/<job-id>.tex`` on the Mac.

Source of truth is the Windows prod tree (this repo). Destination is always
the Mac Desktop over SSH — never the Windows Desktop.

Usage:
  python sync_resumes_to_mac_desktop.py              # full sync
  python sync_resumes_to_mac_desktop.py --job-id ID  # one job
  python sync_resumes_to_mac_desktop.py --dry-run

Env overrides:
  JH_MAC_HOST   default job@bots-macbook-air.tail393012.ts.net
  JH_MAC_SSH_KEY default %USERPROFILE%\\.ssh\\jobhunter_mac
  JH_MAC_RESUMES_DIR default /Users/job/Desktop/Resumes
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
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


def _ssh_base(host: str, key: Path) -> list[str]:
    return [
        "ssh",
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


def should_skip_job_id(job_id: str) -> bool:
    low = job_id.lower()
    return any(m in low for m in SKIP_NAME_MARKERS)


def iter_job_dirs(resumes_dir: Path, job_id: str | None) -> list[Path]:
    if job_id:
        d = resumes_dir / job_id
        return [d] if d.is_dir() else []
    out: list[Path] = []
    try:
        for child in resumes_dir.iterdir():
            if child.is_dir() and child.name not in ("by_company",):
                out.append(child)
    except OSError as e:
        print(f"error: cannot list {resumes_dir}: {e}", file=sys.stderr)
        return []
    return sorted(out, key=lambda p: p.name.lower())


def collect_pairs(
    resumes_dir: Path, job_id: str | None = None
) -> tuple[list[tuple[str, Path | None, Path | None]], int]:
    """Return ([(stem, pdf|None, tex|None), ...], skipped_fixture_count)."""
    pairs: list[tuple[str, Path | None, Path | None]] = []
    skipped = 0
    for job_dir in iter_job_dirs(resumes_dir, job_id):
        stem = job_dir.name
        if should_skip_job_id(stem):
            skipped += 1
            continue
        pdf = job_dir / "resume.pdf"
        tex = job_dir / "resume.tex"
        pdf_p = pdf if pdf.is_file() else None
        tex_p = tex if tex.is_file() else None
        if pdf_p is None and tex_p is None:
            continue
        pairs.append((stem, pdf_p, tex_p))
    return pairs, skipped


def load_state() -> dict:
    if not STATE_PATH.is_file():
        return {"files": {}}
    try:
        data = json.loads(STATE_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"files": {}}
    if not isinstance(data, dict):
        return {"files": {}}
    files = data.get("files")
    if not isinstance(files, dict):
        data["files"] = {}
    return data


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
    return subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


def ensure_remote_dirs(host: str, key: Path, remote_dir: str, dry_run: bool) -> None:
    latex = f"{remote_dir.rstrip('/')}/latex"
    cmd = _ssh_base(host, key) + [f"mkdir -p {remote_dir!s}/latex"]
    # Prefer unquoted path segments we control.
    cmd[-1] = f"mkdir -p '{remote_dir}' '{latex}'"
    if dry_run:
        print(f"dry-run: {' '.join(cmd)}")
        return
    proc = run(cmd, timeout=60)
    if proc.returncode != 0:
        raise RuntimeError(
            f"mkdir on Mac failed (rc={proc.returncode}): "
            f"{(proc.stderr or proc.stdout or '').strip()}"
        )


def scp_file(key: Path, local: Path, remote_spec: str, dry_run: bool) -> None:
    cmd = _scp_base(key) + [str(local), remote_spec]
    if dry_run:
        print(f"dry-run: {' '.join(cmd)}")
        return
    proc = run(cmd, timeout=180)
    if proc.returncode != 0:
        raise RuntimeError(
            f"scp failed for {local.name} → {remote_spec} "
            f"(rc={proc.returncode}): {(proc.stderr or proc.stdout or '').strip()}"
        )


def sync_via_staging(
    pairs: list[tuple[str, Path | None, Path | None]],
    *,
    host: str,
    key: Path,
    remote_dir: str,
    state: dict,
    force: bool,
    dry_run: bool,
) -> dict:
    """Stage changed files then scp -r once (fast for bulk)."""
    pdf_n = tex_n = skipped = missing_pdf = missing_tex = 0
    to_stage: list[tuple[str, Path, str]] = []  # remote_rel, local, state_key

    for stem, pdf, tex in pairs:
        if pdf is None:
            missing_pdf += 1
        else:
            key_pdf = f"{stem}.pdf"
            if force or needs_upload(state, key_pdf, pdf):
                to_stage.append((key_pdf, pdf, key_pdf))
            else:
                skipped += 1
        if tex is None:
            missing_tex += 1
        else:
            key_tex = f"latex/{stem}.tex"
            state_key = f"{stem}.tex"
            if force or needs_upload(state, state_key, tex):
                to_stage.append((key_tex, tex, state_key))
            else:
                skipped += 1

    if not to_stage and not dry_run:
        return {
            "pdf_copied": 0,
            "tex_copied": 0,
            "skipped_unchanged": skipped,
            "missing_pdf": missing_pdf,
            "missing_tex": missing_tex,
            "errors": 0,
        }

    ensure_remote_dirs(host, key, remote_dir, dry_run)

    with tempfile.TemporaryDirectory(prefix="jh_mac_resumes_") as td:
        stage = Path(td) / "Resumes"
        (stage / "latex").mkdir(parents=True)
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
                print(f"  {local} -> {remote_rel}")
            if len(to_stage) > 20:
                print(f"  … +{len(to_stage) - 20} more")
            return {
                "pdf_copied": pdf_n,
                "tex_copied": tex_n,
                "skipped_unchanged": skipped,
                "missing_pdf": missing_pdf,
                "missing_tex": missing_tex,
                "errors": 0,
            }

        # Push PDFs at top level and latex/ together.
        cmd = _scp_base(key) + ["-r"]
        # Copy contents: scp stage/* is awkward on Windows; push whole tree then
        # flatten with a remote mv. Simpler: two scp calls.
        pdf_files = [p for p in stage.iterdir() if p.is_file()]
        latex_dir = stage / "latex"
        errors = 0
        if pdf_files:
            # Batch scp of many files to remote dir
            batch = _scp_base(key) + [str(p) for p in pdf_files] + [f"{host}:{remote_dir}/"]
            proc = run(batch, timeout=900)
            if proc.returncode != 0:
                # Fallback one-by-one
                for p in pdf_files:
                    try:
                        scp_file(key, p, f"{host}:{remote_dir}/{p.name}", dry_run=False)
                    except RuntimeError as e:
                        print(f"warn: {e}", file=sys.stderr)
                        errors += 1
                        pdf_n = max(0, pdf_n - 1)
        tex_files = list(latex_dir.glob("*.tex")) if latex_dir.is_dir() else []
        if tex_files:
            batch = _scp_base(key) + [str(p) for p in tex_files] + [
                f"{host}:{remote_dir}/latex/"
            ]
            proc = run(batch, timeout=900)
            if proc.returncode != 0:
                for p in tex_files:
                    try:
                        scp_file(
                            key, p, f"{host}:{remote_dir}/latex/{p.name}", dry_run=False
                        )
                    except RuntimeError as e:
                        print(f"warn: {e}", file=sys.stderr)
                        errors += 1
                        tex_n = max(0, tex_n - 1)

        if errors == 0:
            for _, local, state_key in to_stage:
                mark_uploaded(state, state_key, local)

    return {
        "pdf_copied": pdf_n,
        "tex_copied": tex_n,
        "skipped_unchanged": skipped,
        "missing_pdf": missing_pdf,
        "missing_tex": missing_tex,
        "errors": errors,
    }


def sync_one_job(
    job_id: str,
    *,
    host: str,
    key: Path,
    remote_dir: str,
    state: dict,
    force: bool,
    dry_run: bool,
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
    )


def enqueue_background(job_id: str | None = None) -> None:
    """Fire-and-forget sync (safe to call from dashboard / update_job)."""
    py = sys.executable
    script = str(Path(__file__).resolve())
    args = [py, script]
    if job_id:
        args.extend(["--job-id", job_id])
    args.append("--quiet")
    try:
        kwargs: dict = {
            "args": args,
            "cwd": str(ROOT),
            "stdout": subprocess.DEVNULL,
            "stderr": subprocess.DEVNULL,
            "stdin": subprocess.DEVNULL,
        }
        if os.name == "nt":
            # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW
            kwargs["creationflags"] = 0x00000008 | 0x00000200 | 0x08000000
            kwargs["close_fds"] = True
        else:
            kwargs["start_new_session"] = True
        subprocess.Popen(**kwargs)
    except OSError:
        pass


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--job-id", help="Sync only this job folder stem")
    ap.add_argument("--host", default=DEFAULT_HOST)
    ap.add_argument("--key", type=Path, default=DEFAULT_KEY)
    ap.add_argument("--remote-dir", default=DEFAULT_REMOTE_DIR)
    ap.add_argument("--force", action="store_true", help="Ignore mtime state cache")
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

    if not args.key.is_file():
        print(f"error: SSH key not found: {args.key}", file=sys.stderr)
        return 2
    if not RESUMES_DIR.is_dir():
        print(f"error: resumes dir missing: {RESUMES_DIR}", file=sys.stderr)
        return 2

    t0 = time.monotonic()
    state = {} if args.force else load_state()
    if args.job_id:
        stats = sync_one_job(
            args.job_id,
            host=args.host,
            key=args.key,
            remote_dir=args.remote_dir,
            state=state,
            force=args.force,
            dry_run=args.dry_run,
        )
        pairs, skipped_fix = collect_pairs(RESUMES_DIR, args.job_id)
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
        )

    if not args.dry_run and stats.get("errors", 0) == 0:
        state["last_ok_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        state["remote_dir"] = args.remote_dir
        state["host"] = args.host
        save_state(state)

    elapsed = time.monotonic() - t0
    pdf_only = sum(1 for _, p, t in pairs if p and not t)
    tex_only = sum(1 for _, p, t in pairs if t and not p)
    both = sum(1 for _, p, t in pairs if p and t)

    if not args.quiet:
        print(f"remote: {args.host}:{args.remote_dir}")
        print(f"naming: <job-id>.pdf  and  latex/<job-id>.tex")
        print(f"jobs_with_files: {len(pairs)}  (skipped_fixtures={skipped_fix})")
        print(f"pairs: both={both} pdf_only={pdf_only} tex_only={tex_only}")
        print(
            f"copied: pdf={stats['pdf_copied']} tex={stats['tex_copied']} "
            f"unchanged={stats['skipped_unchanged']} errors={stats.get('errors', 0)}"
        )
        print(
            f"missing_pairs: missing_pdf={stats['missing_pdf']} "
            f"missing_tex={stats['missing_tex']}"
        )
        if stats.get("note"):
            print(f"note: {stats['note']}")
        print(f"elapsed_s: {elapsed:.1f}")

    return 1 if stats.get("errors", 0) else 0


if __name__ == "__main__":
    raise SystemExit(main())
