#!/usr/bin/env python3
"""Focused tests for Mac Desktop resume fast-path (Fit+Recompile)."""
from __future__ import annotations

import importlib.util
import os
import sys
from datetime import date, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
MOD_PATH = HERE / "sync_resumes_to_mac_desktop.py"


def _load_mod():
    spec = importlib.util.spec_from_file_location("jh_mac_desktop_sync", MOD_PATH)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["jh_mac_desktop_sync"] = mod
    spec.loader.exec_module(mod)
    return mod


def _write_job_resume(resumes: Path, job_id: str, *, day: date) -> Path:
    job_dir = resumes / job_id
    job_dir.mkdir(parents=True)
    pdf = job_dir / "resume.pdf"
    tex = job_dir / "resume.tex"
    pdf.write_bytes(b"%PDF-1.4 fixture\n")
    tex.write_text(
        "\\documentclass{article}\\begin{document}FixtureDummy\\end{document}\n",
        encoding="utf-8",
    )
    ts = datetime(day.year, day.month, day.day, 15, 0, 0).timestamp()
    os.utime(pdf, (ts, ts))
    os.utime(tex, (ts, ts))
    return job_dir


def test_plan_applied_root_retires_old_dated_name(tmp_path):
    mod = _load_mod()
    resumes = tmp_path / "resumes"
    job_id = "acme-ml-1"
    today = date(2026, 9, 16)
    _write_job_resume(resumes, job_id, day=today)
    job = {
        "id": job_id,
        "company": "Acme",
        "title": "ML Engineer",
        "status": "applied",
    }
    orig = mod._load_job_meta
    mod._load_job_meta = lambda jid: job if jid == job_id else orig(jid)
    try:
        old_stem = "Acme (ML Engineer 2026-09-14)"
        state = {
            "by_job": {
                job_id: {
                    "stem": old_stem,
                    "pdf": f"{old_stem}.pdf",
                    "tex": f"{old_stem}.tex",
                    "date": "2026-09-14",
                    "applied": True,
                }
            }
        }
        plan = mod.plan_job_fast_sync(
            job_id, resumes_dir=resumes, state=state, today=today
        )
    finally:
        mod._load_job_meta = orig

    assert plan["ok"] is True
    assert plan["applied"] is True
    assert plan["pdf_rel"] == "Acme (ML Engineer 2026-09-16).pdf"
    assert plan["tex_rel"] == "latex/Acme (ML Engineer 2026-09-16).tex"
    assert old_stem in plan["stale_stems"]
    assert f"{old_stem}.pdf" in plan["retire"]
    assert f"latex/{old_stem}.tex" in plan["retire"]
    assert f"archive/{old_stem}.pdf" in plan["retire"]
    assert plan["pdf_rel"] not in plan["retire"]

    desktop = tmp_path / "DesktopResumes"
    (desktop / "latex").mkdir(parents=True)
    (desktop / "archive" / "latex").mkdir(parents=True)
    stale_pdf = desktop / f"{old_stem}.pdf"
    stale_tex = desktop / "latex" / f"{old_stem}.tex"
    live_pdf = desktop / plan["pdf_rel"]
    stale_pdf.write_bytes(b"%PDF-stale\n")
    stale_tex.write_text("% stale\n", encoding="utf-8")
    live_pdf.write_bytes(b"%PDF-live\n")

    stats = mod.retire_stale_desktop_local(
        desktop, plan["retire"], keep_relpaths=set(plan["keep"])
    )
    assert not stale_pdf.is_file()
    assert not stale_tex.is_file()
    assert live_pdf.is_file()
    assert stats["removed_count"] >= 2


def test_plan_non_root_goes_to_archive(tmp_path):
    mod = _load_mod()
    resumes = tmp_path / "resumes"
    job_id = "beta-ds-2"
    today = date(2026, 9, 16)
    _write_job_resume(resumes, job_id, day=today)
    job = {
        "id": job_id,
        "company": "Beta Labs",
        "title": "Data Scientist",
        "status": "ready_for_review",
    }
    orig = mod._load_job_meta
    mod._load_job_meta = lambda jid: job if jid == job_id else orig(jid)
    try:
        plan = mod.plan_job_fast_sync(
            job_id, resumes_dir=resumes, state={"by_job": {}}, today=today
        )
    finally:
        mod._load_job_meta = orig

    assert plan["ok"] is True
    assert plan["applied"] is False
    assert plan["pdf_rel"] == "archive/Beta Labs (Data Scientist 2026-09-16).pdf"
    assert plan["tex_rel"] == "archive/latex/Beta Labs (Data Scientist 2026-09-16).tex"
    # Wrong-tree copies of the live stem should be retired from root.
    assert "Beta Labs (Data Scientist 2026-09-16).pdf" in plan["retire"]
    assert "latex/Beta Labs (Data Scientist 2026-09-16).tex" in plan["retire"]


def test_plan_in_progress_and_stuck_go_to_root(tmp_path):
    mod = _load_mod()
    resumes = tmp_path / "resumes"
    today = date(2026, 9, 16)
    cases = [
        ("jelly-1", "jellyfish", "Senior Analytics Engineer", "resume_ready"),
        ("jg-1", "jobgether", "Senior Data Warehouse Engineer", "filling"),
        ("stuck-1", "StuckCo", "ML Engineer", "stuck"),
        ("cap-1", "CapCo", "Data Engineer", "blocked_captcha"),
    ]
    orig = mod._load_job_meta
    jobs = {c[0]: {"id": c[0], "company": c[1], "title": c[2], "status": c[3]} for c in cases}

    def _meta(jid):
        return jobs.get(jid) or orig(jid)

    mod._load_job_meta = _meta
    try:
        for job_id, company, title, status in cases:
            _write_job_resume(resumes, job_id, day=today)
            plan = mod.plan_job_fast_sync(
                job_id, resumes_dir=resumes, state={"by_job": {}}, today=today
            )
            assert plan["ok"] is True, status
            assert plan["applied"] is True, status
            stem = f"{company} ({title} 2026-09-16)"
            assert plan["pdf_rel"] == f"{stem}.pdf", status
            assert plan["tex_rel"] == f"latex/{stem}.tex", status
            assert f"archive/{stem}.pdf" in plan["retire"], status
    finally:
        mod._load_job_meta = orig


def test_plan_cancelled_deleted_discovered_archive(tmp_path):
    mod = _load_mod()
    resumes = tmp_path / "resumes"
    today = date(2026, 9, 16)
    for job_id, status in (
        ("c1", "cancelled"),
        ("d1", "deleted"),
        ("o1", "discovered"),
    ):
        _write_job_resume(resumes, job_id, day=today)
        job = {
            "id": job_id,
            "company": "ArchiveCo",
            "title": "Role",
            "status": status,
        }
        orig = mod._load_job_meta
        mod._load_job_meta = lambda jid, j=job: j if jid == job_id else orig(jid)
        try:
            plan = mod.plan_job_fast_sync(
                job_id, resumes_dir=resumes, state={"by_job": {}}, today=today
            )
        finally:
            mod._load_job_meta = orig
        assert plan["ok"] is True, status
        assert plan["applied"] is False, status
        assert plan["pdf_rel"].startswith("archive/"), status


def test_sanitize_desktop_component_strips_em_en_dashes():
    mod = _load_mod()
    assert mod.sanitize_desktop_component("Acme\u2014Corp") == "Acme Corp"
    assert mod.sanitize_desktop_component("ML \u2013 Engineer") == "ML Engineer"
    # Existing ASCII hyphen preserved.
    assert mod.sanitize_desktop_component("co-op") == "co-op"


def test_fast_cli_and_enqueue_flags():
    src = MOD_PATH.read_text(encoding="utf-8")
    assert "--fast" in src
    assert '"--job-id", job_id, "--fast"' in src
    assert "def sync_job_immediate" in src
    assert "def plan_job_fast_sync" in src
    assert "ROOT_DESKTOP_STATUSES" in src
    assert "promote_archived_to_root" in src


if __name__ == "__main__":
    import tempfile

    with tempfile.TemporaryDirectory() as td:
        test_plan_applied_root_retires_old_dated_name(Path(td))
    with tempfile.TemporaryDirectory() as td:
        test_plan_non_root_goes_to_archive(Path(td))
    with tempfile.TemporaryDirectory() as td:
        test_plan_in_progress_and_stuck_go_to_root(Path(td))
    with tempfile.TemporaryDirectory() as td:
        test_plan_cancelled_deleted_discovered_archive(Path(td))
    test_sanitize_desktop_component_strips_em_en_dashes()
    test_fast_cli_and_enqueue_flags()
    print("OK test_sync_resumes_to_mac_desktop")
