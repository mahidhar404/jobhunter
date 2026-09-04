#!/usr/bin/env python3
"""Unit tests: discovery resume skips completed sources from checkpoint."""
from __future__ import annotations

import json
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "dashboard"))

import server as srv  # noqa: E402


def _reset(tmp_checkpoint: Path, tmp_listings: Path | None = None) -> None:
    srv.DISCOVERY_CHECKPOINT_FILE = tmp_checkpoint
    if tmp_listings is not None:
        srv.LISTINGS_DIR = tmp_listings
        tmp_listings.mkdir(parents=True, exist_ok=True)
    if tmp_checkpoint.exists():
        tmp_checkpoint.unlink()
    with srv._discovery_lock:
        srv._discovery_state.update({
            "running": False,
            "phase": None,
            "phase_label": None,
            "started_at": None,
            "finished_at": None,
            "last_finished_at": None,
            "ok": None,
            "error": None,
            "last_outcome": None,
            "last_summary": None,
            "last_jobs_added": None,
            "sources": [],
            "enabled_sources": list(srv.DISCOVERY_SOURCE_IDS),
            "can_abort": False,
            "abort_requested": False,
            "resumed": False,
            "resume_available": False,
            "run_id": None,
        })
        srv._discovery_procs_by_key.clear()
        srv._discovery_source_aborts.clear()
        srv._discovery_protect_proc = False
    srv._reset_checkpoint_meta()


def _write_incomplete_checkpoint(
    path: Path, *, completed: list[str], leftover: list[str],
) -> dict:
    today = srv._today_local_iso()
    sources = {}
    merged = []
    for sid in completed:
        listing = str(srv._source_listing_path(today, sid))
        row = {
            "status": "completed",
            "count": 5,
            "detail": "5 listings",
            "enabled": True,
            "listing_path": listing,
            "merged": True,
        }
        if sid in srv.SCOUT_SOURCE_IDS:
            # Default US-covered so isolated tests are not poisoned by a
            # leftover India-only scout_*.log on the real machine.
            row["regions_scraped"] = ["us"]
        sources[sid] = row
        merged.append(listing)
    for sid in leftover:
        listing = str(srv._source_listing_path(today, sid))
        sources[sid] = {
            "status": "stopped",
            "count": 1,
            "detail": "Interrupted",
            "enabled": True,
            "listing_path": listing,
            "merged": False,
        }
    enabled = completed + leftover
    payload = {
        "version": 1,
        "run_id": "test-run",
        "date": today,
        "started_at": "2026-08-03T12:00:00",
        "updated_at": "2026-08-03T12:30:00",
        "status": "incomplete",
        "enabled_sources": enabled,
        "sources": sources,
        "merged_paths": merged,
        "merges_ok": len(merged),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2))
    return payload


def test_begin_discovery_skips_completed_from_checkpoint() -> None:
    with tempfile.TemporaryDirectory() as td:
        ck = Path(td) / "discovery_checkpoint.json"
        listings = Path(td) / "listings"
        _reset(ck, listings)
        completed = ["indeed", "linkedin"]
        leftover = ["greenhouse", "builtin"]
        _write_incomplete_checkpoint(ck, completed=completed, leftover=leftover)

        enabled = set(completed + leftover)
        assert srv._checkpoint_has_leftover(srv._load_discovery_checkpoint(), enabled)
        assert srv._begin_discovery(enabled)

        status = srv.discovery_status()
        assert status["running"] is True
        assert status["resumed"] is True
        assert status["phase"] == "resuming"
        assert "Continuing" in (status.get("phase_label") or "")
        by_id = {s["id"]: s for s in status["sources"]}
        assert by_id["indeed"]["status"] == "completed"
        assert by_id["linkedin"]["status"] == "completed"
        # Parallel default promotes leftover sources to collecting immediately.
        assert by_id["greenhouse"]["status"] == "collecting"
        assert "Continuing" in (by_id["greenhouse"].get("detail") or "")
        assert by_id["builtin"]["status"] == "collecting"

        # Simulate runner skip set (same logic as run_scout_scrape_then_dedup).
        skip_ids = {
            s["id"] for s in status["sources"]
            if s.get("enabled") and s.get("status") in srv._DISCOVERY_SOURCE_DONE
        }
        assert skip_ids == {"indeed", "linkedin"}

        planned = []
        for sid in srv.SCOUT_SOURCE_IDS:
            if sid in enabled and sid not in skip_ids:
                planned.append(sid)
        for sid in srv.ATS_SOURCE_IDS:
            if sid in enabled and sid not in skip_ids:
                planned.append(sid)
        if "builtin" in enabled and "builtin" not in skip_ids:
            planned.append("builtin")
        assert "indeed" not in planned
        assert "linkedin" not in planned
        assert "greenhouse" in planned
        assert "builtin" in planned

        srv._mark_incomplete_sources_stopped()
        srv._finish_discovery(False, "test end")
        assert ck.exists(), "incomplete finish should keep checkpoint"
        assert srv.discovery_status()["resume_available"] is True


def test_hydrate_resume_banner_and_clear_on_full_finish() -> None:
    with tempfile.TemporaryDirectory() as td:
        ck = Path(td) / "discovery_checkpoint.json"
        listings = Path(td) / "listings"
        _reset(ck, listings)
        _write_incomplete_checkpoint(
            ck, completed=["indeed"], leftover=["linkedin"],
        )
        srv._hydrate_discovery_resume_banner()
        st = srv.discovery_status()
        assert st["resume_available"] is True
        assert st["running"] is False
        assert "Incomplete" in (st.get("error") or "")
        assert st.get("last_outcome") in ("interrupted", "partial", "failed")

        # Fresh complete run clears checkpoint.
        assert srv._begin_discovery({"indeed", "linkedin"}, fresh=True)
        # Pretend both completed with nothing left to ingest.
        with srv._discovery_lock:
            for src in srv._discovery_state["sources"]:
                if src.get("enabled"):
                    src["status"] = "completed"
                    src["count"] = 0
                    src["detail"] = "done"
            srv._discovery_state["abort_requested"] = False
        srv._discovery_checkpoint_meta["merged_paths"] = set()
        for phase in srv.COMPLETION_PHASES:
            srv._mark_completion_phase_done(phase)
        srv._finish_discovery(True)
        assert not ck.exists()
        final = srv.discovery_status()
        assert final["resume_available"] is False
        assert final["last_outcome"] == "success"


def test_fresh_begin_clears_checkpoint() -> None:
    with tempfile.TemporaryDirectory() as td:
        ck = Path(td) / "discovery_checkpoint.json"
        listings = Path(td) / "listings"
        _reset(ck, listings)
        _write_incomplete_checkpoint(
            ck, completed=["indeed"], leftover=["linkedin"],
        )
        assert ck.exists()
        assert srv._begin_discovery({"indeed", "linkedin"}, fresh=True)
        st = srv.discovery_status()
        assert st["resumed"] is False
        by_id = {s["id"]: s for s in st["sources"]}
        assert by_id["indeed"]["status"] == "collecting"
        assert by_id["linkedin"]["status"] == "collecting"
        srv._finish_discovery(False, "test")


def test_last_run_outcome_partial_on_abort() -> None:
    with tempfile.TemporaryDirectory() as td:
        ck = Path(td) / "discovery_checkpoint.json"
        last = Path(td) / "discovery_last_run.json"
        prev_last = srv.DISCOVERY_LAST_RUN_FILE
        _reset(ck)
        srv.DISCOVERY_LAST_RUN_FILE = last
        try:
            assert srv._begin_discovery({"indeed", "linkedin"})
            with srv._discovery_lock:
                for src in srv._discovery_state["sources"]:
                    if src["id"] == "indeed":
                        src["status"] = "completed"
                        src["count"] = 3
                    elif src["id"] == "linkedin":
                        src["status"] = "stopped"
                srv._discovery_state["abort_requested"] = True
            srv._discovery_checkpoint_meta["jobs_added"] = 5
            srv._finish_discovery(True)
            st = srv.discovery_status()
            assert st["last_outcome"] in ("partial", "interrupted")
            assert st["resume_available"] is True
            assert "+5 jobs" in (st.get("last_summary") or "")
            data = json.loads(last.read_text())
            assert data["outcome"] == st["last_outcome"]
            assert data["jobs_added"] == 5
        finally:
            srv.DISCOVERY_LAST_RUN_FILE = prev_last


def test_runner_skips_completed_sources(monkeypatch_style: bool = True) -> None:
    """Integration-ish: run_scout_scrape_then_dedup only schedules leftover sources."""
    with tempfile.TemporaryDirectory() as td:
        ck = Path(td) / "discovery_checkpoint.json"
        listings = Path(td) / "listings"
        _reset(ck, listings)
        completed = ["indeed", "greenhouse"]
        leftover = ["linkedin"]
        _write_incomplete_checkpoint(ck, completed=completed, leftover=leftover)
        enabled = set(completed + leftover)
        assert srv._begin_discovery(enabled)

        ran_cmds: list[list[str]] = []

        def fake_subprocess_step(cmd, log_name, timeout_s, **kwargs):
            ran_cmds.append(list(cmd))
            # tracker.py list-companies
            if "tracker.py" in " ".join(cmd):
                out = Path(cmd[cmd.index("--out") + 1])
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_text("[]\n")
                return 0, Path(td) / log_name
            # scout / ats / builtin scrapes — write empty listing if --out present
            if "--out" in cmd:
                out = Path(cmd[cmd.index("--out") + 1])
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_text("[]\n")
            return 0, Path(td) / log_name

        with mock.patch.object(srv, "_run_subprocess_step", side_effect=fake_subprocess_step):
            with mock.patch.object(srv, "_incremental_merge_listing", return_value=False):
                with mock.patch.object(srv, "_batch_merge_listings", return_value=[]):
                    with mock.patch.object(srv, "run_agent_message", return_value=None):
                        with mock.patch.object(
                            srv, "_run_discovery_apply_resolve", return_value=None,
                        ):
                            with mock.patch.object(
                                srv, "_run_discovery_completion_pipeline", return_value=True,
                            ):
                                srv.run_scout_scrape_then_dedup()

        scrape_cmds = [
            c for c in ran_cmds
            if any(x in " ".join(c) for x in ("scout.py", "scrape_ats.py", "scrape_builtin.py"))
        ]
        joined = [" ".join(c) for c in scrape_cmds]
        assert any("linkedin" in j or "--sites linkedin" in j for j in joined), joined
        assert not any("--sites indeed" in j for j in joined), joined
        assert not any("scrape_ats.py" in j and "greenhouse" in j for j in joined), joined

        final = srv.discovery_status()
        assert final["running"] is False
        by_id = {s["id"]: s for s in final["sources"]}
        assert by_id["indeed"]["status"] == "completed"
        assert by_id["greenhouse"]["status"] == "completed"


def test_soft_fail_zero_listings_marks_failed_not_completed() -> None:
    """0 listings + timeout/error log → failed (resume will re-run)."""
    with tempfile.TemporaryDirectory() as td:
        ck = Path(td) / "discovery_checkpoint.json"
        listings = Path(td) / "listings"
        _reset(ck, listings)
        listing = Path(td) / "indeed.json"
        listing.write_text("[]\n")
        log_path = Path(td) / "scout_indeed.log"
        log_path.write_text(
            "[05:44:16] warn: scrape failed for indeed/'mlops engineer' [us]: "
            "ReadTimeout: HTTPSConnectionPool(host='apis.indeed.com', port=443): "
            "Read timed out. (read timeout=10)\n"
            "[05:44:56] soft-fail: 0 listings after 4 timeout/error(s)\n"
        )
        assert srv._begin_discovery({"indeed", "linkedin"})
        srv._finalize_discovery_source(
            "indeed", 2, listing, aborted=False, log_path=log_path,
        )
        by_id = {s["id"]: s for s in srv.discovery_status()["sources"]}
        assert by_id["indeed"]["status"] == "failed"
        assert "Soft-fail" in (by_id["indeed"].get("detail") or "")
        assert by_id["indeed"]["count"] == 0
        srv._finish_discovery(True)
        assert ck.exists(), "failed source should keep incomplete checkpoint"
        assert srv.discovery_status()["resume_available"] is True


def test_soft_fail_partial_listings_marks_failed_not_completed() -> None:
    """Partial listings + timeout/error → failed so resume re-runs the source."""
    with tempfile.TemporaryDirectory() as td:
        ck = Path(td) / "discovery_checkpoint.json"
        listings = Path(td) / "listings"
        _reset(ck, listings)
        listing = Path(td) / "indeed.json"
        listing.write_text(
            json.dumps([{"company": "Acme", "title": "ML Engineer"}]),
            encoding="utf-8",
        )
        log_path = Path(td) / "scout_indeed.log"
        log_path.write_text(
            "[05:44:56] soft-fail: 1 listing(s) after 2 timeout/error(s)\n",
            encoding="utf-8",
        )
        assert srv._begin_discovery({"indeed", "linkedin"})
        srv._finalize_discovery_source(
            "indeed", -1, listing, aborted=False, log_path=log_path,
        )
        by_id = {s["id"]: s for s in srv.discovery_status()["sources"]}
        assert by_id["indeed"]["status"] == "failed"
        assert "Soft-fail" in (by_id["indeed"].get("detail") or "")
        assert by_id["indeed"]["count"] == 1


def test_clean_zero_listings_still_completed() -> None:
    """Legitimately empty (no soft-fail signals) stays completed — e.g. all-known."""
    with tempfile.TemporaryDirectory() as td:
        ck = Path(td) / "discovery_checkpoint.json"
        listings = Path(td) / "listings"
        _reset(ck, listings)
        listing = Path(td) / "remoteok.json"
        listing.write_text("[]\n")
        log_path = Path(td) / "scrape_remoteok.log"
        log_path.write_text(
            "[10:00:00] skipped 40 already-known URL(s)\n"
            "[10:00:00] wrote 0 listings -> remoteok.json\n"
        )
        assert srv._begin_discovery({"remoteok", "linkedin"})
        srv._finalize_discovery_source(
            "remoteok", 0, listing, aborted=False, log_path=log_path,
        )
        by_id = {s["id"]: s for s in srv.discovery_status()["sources"]}
        assert by_id["remoteok"]["status"] == "completed"
        srv._mark_incomplete_sources_stopped()
        srv._finish_discovery(False, "test")


def test_soft_fail_source_rerun_on_resume() -> None:
    """Failed soft-fail source is not in skip_ids; completed ones still are."""
    with tempfile.TemporaryDirectory() as td:
        ck = Path(td) / "discovery_checkpoint.json"
        listings = Path(td) / "listings"
        _reset(ck, listings)
        today = srv._today_local_iso()
        payload = {
            "version": 1,
            "run_id": "soft-fail-run",
            "date": today,
            "started_at": "2026-08-24T12:00:00",
            "updated_at": "2026-08-24T12:30:00",
            "status": "incomplete",
            "enabled_sources": ["indeed", "linkedin", "remoteok"],
            "sources": {
                "indeed": {
                    "status": "failed",
                    "count": 0,
                    "detail": "Soft-fail (0 listings)",
                    "enabled": True,
                    "listing_path": str(srv._source_listing_path(today, "indeed")),
                    "merged": False,
                },
                "linkedin": {
                    "status": "completed",
                    "count": 10,
                    "detail": "10 listings",
                    "enabled": True,
                    "listing_path": str(srv._source_listing_path(today, "linkedin")),
                    "merged": True,
                },
                "remoteok": {
                    "status": "completed",
                    "count": 0,
                    "detail": "0 listings",
                    "enabled": True,
                    "listing_path": str(srv._source_listing_path(today, "remoteok")),
                    "merged": True,
                },
            },
            "merged_paths": [
                str(srv._source_listing_path(today, "linkedin")),
                str(srv._source_listing_path(today, "remoteok")),
            ],
            "merges_ok": 2,
        }
        ck.write_text(json.dumps(payload, indent=2))
        enabled = {"indeed", "linkedin", "remoteok"}
        assert srv._checkpoint_has_leftover(srv._load_discovery_checkpoint(), enabled)
        assert srv._begin_discovery(enabled)
        status = srv.discovery_status()
        assert status["resumed"] is True
        by_id = {s["id"]: s for s in status["sources"]}
        assert by_id["indeed"]["status"] == "collecting"
        assert by_id["linkedin"]["status"] == "completed"
        assert by_id["remoteok"]["status"] == "completed"
        skip_ids = {
            s["id"] for s in status["sources"]
            if s.get("enabled") and s.get("status") in srv._DISCOVERY_SOURCE_DONE
        }
        assert skip_ids == {"linkedin", "remoteok"}
        assert "indeed" not in skip_ids
        srv._mark_incomplete_sources_stopped()
        srv._finish_discovery(False, "test")


def test_discovery_log_has_soft_fail_helpers() -> None:
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "x.log"
        p.write_text("all good\nwrote 0 listings\n")
        assert srv.discovery_log_has_soft_fail(p) is False
        p.write_text("warn: scrape failed for indeed/'x': ReadTimeout: boom\n")
        assert srv.discovery_log_has_soft_fail(p) is True
        assert srv.discovery_log_has_soft_fail(None) is False


def test_cross_day_incomplete_checkpoint_is_resumable() -> None:
    """Overnight close must not wipe incomplete scrape/completion progress."""
    with tempfile.TemporaryDirectory() as td:
        ck = Path(td) / "discovery_checkpoint.json"
        listings = Path(td) / "listings"
        _reset(ck, listings)
        yesterday = (datetime.now(timezone.utc).astimezone().date() - timedelta(days=1)).isoformat()
        payload = _write_incomplete_checkpoint(
            ck, completed=["linkedin"], leftover=["indeed"],
        )
        # Rewrite date to yesterday (helper stamps today).
        payload["date"] = yesterday
        for sid, info in (payload.get("sources") or {}).items():
            if isinstance(info, dict) and info.get("listing_path"):
                info["listing_path"] = info["listing_path"].replace(
                    srv._today_local_iso(), yesterday,
                )
        payload["merged_paths"] = [
            p.replace(srv._today_local_iso(), yesterday)
            for p in (payload.get("merged_paths") or [])
        ]
        ck.write_text(json.dumps(payload, indent=2))

        assert srv._checkpoint_still_resumable(payload) is True
        assert srv._checkpoint_has_leftover(payload, {"indeed", "linkedin"}) is True

        srv._hydrate_discovery_resume_banner()
        st = srv.discovery_status()
        assert st["running"] is False
        assert st["resume_available"] is True
        assert ck.exists(), "hydrate must not clear overnight incomplete checkpoint"

        assert srv._begin_discovery({"indeed", "linkedin"})
        st2 = srv.discovery_status()
        assert st2["resumed"] is True
        assert st2["running"] is True
        by_id = {s["id"]: s for s in st2["sources"]}
        assert by_id["linkedin"]["status"] == "completed"
        assert by_id["indeed"]["status"] == "collecting"
        skip_ids = {
            s["id"] for s in st2["sources"]
            if s.get("enabled") and s.get("status") in srv._DISCOVERY_SOURCE_DONE
        }
        assert "linkedin" in skip_ids
        assert "indeed" not in skip_ids
        assert srv._discovery_run_date() == yesterday
        srv._mark_incomplete_sources_stopped()
        srv._finish_discovery(False, "test")


def test_cross_day_completion_only_resume() -> None:
    """Scrape done yesterday, completion incomplete → resume completion today."""
    with tempfile.TemporaryDirectory() as td:
        ck = Path(td) / "discovery_checkpoint.json"
        listings = Path(td) / "listings"
        _reset(ck, listings)
        yesterday = (datetime.now(timezone.utc).astimezone().date() - timedelta(days=1)).isoformat()
        listing = str(listings / f"{yesterday}-linkedin.json")
        listings.mkdir(parents=True, exist_ok=True)
        Path(listing).write_text("[]\n")
        payload = {
            "version": 2,
            "run_id": "overnight-completion",
            "date": yesterday,
            "started_at": f"{yesterday}T12:00:00",
            "updated_at": f"{yesterday}T18:00:00",
            "status": "incomplete",
            "enabled_sources": ["linkedin"],
            "sources": {
                "linkedin": {
                    "status": "merged",
                    "count": 5,
                    "detail": "5 listings · merged",
                    "enabled": True,
                    "listing_path": listing,
                    "merged": True,
                },
            },
            "merged_paths": [listing],
            "merges_ok": 1,
            "jobs_added": 0,
            "completion": {
                "merge": True,
                "dedup_jobs": False,
                "backfill_jd": False,
                "resolve": False,
                "tag": False,
                "prune": False,
            },
        }
        ck.write_text(json.dumps(payload, indent=2))
        assert srv._checkpoint_has_leftover(payload, {"linkedin"}) is False
        assert srv._checkpoint_needs_completion(payload) is True

        srv._hydrate_discovery_resume_banner()
        st = srv.discovery_status()
        assert st["resume_available"] is True
        assert "Completing" in (st.get("error") or "") or "finish" in (
            st.get("last_summary") or ""
        ).lower()

        assert srv._begin_discovery({"linkedin"})
        st2 = srv.discovery_status()
        assert st2["resumed"] is True
        assert st2["phase"] == "completing"
        assert srv._discovery_run_date() == yesterday
        srv._finish_discovery(False, "test")


def test_ancient_checkpoint_cleared_on_hydrate() -> None:
    with tempfile.TemporaryDirectory() as td:
        ck = Path(td) / "discovery_checkpoint.json"
        listings = Path(td) / "listings"
        _reset(ck, listings)
        old = (datetime.now(timezone.utc).astimezone().date() - timedelta(days=10)).isoformat()
        payload = _write_incomplete_checkpoint(
            ck, completed=["indeed"], leftover=["linkedin"],
        )
        payload["date"] = old
        ck.write_text(json.dumps(payload, indent=2))
        assert srv._checkpoint_still_resumable(payload) is False
        srv._hydrate_discovery_resume_banner()
        assert not ck.exists()
        assert srv.discovery_status()["resume_available"] is False

def test_discovery_busy_flag_ignores_stale_agent_turn() -> None:
    """After reopen, Discover must not stay blocked by a stale agent turn key."""
    with tempfile.TemporaryDirectory() as td:
        ck = Path(td) / "discovery_checkpoint.json"
        _reset(ck)
        with srv._discovery_lock:
            srv._discovery_state["running"] = False
        with mock.patch.object(
            srv.agent_runner, "active_turn_keys",
            return_value={srv.DISCOVERY_SESSION_KEY},
        ):
            assert srv.is_session_running(srv.DISCOVERY_SESSION_KEY) is False
            st = srv.runtime_status()
            assert st["discovery_running"] is False
        with srv._discovery_lock:
            srv._discovery_state["running"] = True
        assert srv.is_session_running(srv.DISCOVERY_SESSION_KEY) is True
        assert srv.runtime_status()["discovery_running"] is True
        with srv._discovery_lock:
            srv._discovery_state["running"] = False


def test_hydrate_leftover_preserves_completion_meta() -> None:
    """Scrape-leftover hydrate must not wipe completion.merge on later flush."""
    with tempfile.TemporaryDirectory() as td:
        ck = Path(td) / "discovery_checkpoint.json"
        listings = Path(td) / "listings"
        _reset(ck, listings)
        today = srv._today_local_iso()
        listing = str(listings / f"{today}-indeed.json")
        Path(listing).write_text('[{"job_url":"https://example.com/a"}]\n')
        payload = {
            "version": 2,
            "run_id": "preserve-completion",
            "date": today,
            "started_at": f"{today}T01:00:00",
            "updated_at": f"{today}T02:00:00",
            "status": "incomplete",
            "enabled_sources": ["indeed", "linkedin"],
            "sources": {
                "indeed": {
                    "status": "merged",
                    "count": 1,
                    "detail": "1 listings · merged",
                    "enabled": True,
                    "listing_path": listing,
                    "merged": True,
                    "regions_scraped": ["us"],
                },
                "linkedin": {
                    "status": "stopped",
                    "count": 0,
                    "detail": "Interrupted",
                    "enabled": True,
                    "listing_path": str(listings / f"{today}-linkedin.json"),
                    "merged": False,
                },
            },
            "merged_paths": [listing],
            "merges_ok": 1,
            "jobs_added": 0,
            "completion": {
                "merge": True,
                "dedup_jobs": False,
                "backfill_jd": False,
                "resolve": False,
                "tag": False,
                "prune": False,
            },
        }
        ck.write_text(json.dumps(payload, indent=2))
        assert srv._checkpoint_has_leftover(payload, {"indeed", "linkedin"}) is True
        srv._hydrate_discovery_resume_banner()
        assert srv._checkpoint_completion()["merge"] is True
        srv._flush_discovery_checkpoint("incomplete")
        disk = json.loads(ck.read_text())
        assert (disk.get("completion") or {}).get("merge") is True


def test_stale_scout_log_does_not_block_completion_resume() -> None:
    """Merged Indeed without regions_scraped + India-only scout log → completion."""
    with tempfile.TemporaryDirectory() as td:
        ck = Path(td) / "discovery_checkpoint.json"
        listings = Path(td) / "listings"
        logs = Path(td) / "logs"
        logs.mkdir(parents=True, exist_ok=True)
        _reset(ck, listings)
        today = srv._today_local_iso()
        listing = str(listings / f"{today}-indeed.json")
        Path(listing).write_text("[]\n")
        (logs / "scout_indeed.log").write_text(
            "[05:06:49] regions: india; hours_old=48\n"
        )
        payload = {
            "version": 2,
            "run_id": "stale-log-completion",
            "date": today,
            "started_at": f"{today}T05:00:00",
            "updated_at": f"{today}T06:00:00",
            "status": "incomplete",
            "enabled_sources": ["indeed"],
            "sources": {
                "indeed": {
                    "status": "merged",
                    "count": 456,
                    "detail": "456 listings · merged",
                    "enabled": True,
                    "listing_path": listing,
                    "merged": True,
                },
            },
            "merged_paths": [listing],
            "merges_ok": 1,
            "jobs_added": 0,
            "completion": {
                "merge": True,
                "dedup_jobs": False,
                "backfill_jd": False,
                "resolve": False,
                "tag": False,
                "prune": False,
            },
        }
        ck.write_text(json.dumps(payload, indent=2))
        settings = Path(td) / "discovery_settings.json"
        settings.write_text(json.dumps({
            "discover_us": True,
            "discover_india": False,
            "builtin_days_since_updated": 7,
            "default_days": None,
            "source_days": {},
        }))
        srv.DISCOVERY_SETTINGS_FILE = settings
        with mock.patch.object(srv, "_discovery_logs_dir", return_value=logs):
            assert srv._checkpoint_has_leftover(payload, {"indeed"}) is False
            assert srv._checkpoint_needs_completion(payload) is True
            srv._hydrate_discovery_resume_banner()
        st = srv.discovery_status()
        assert st["resume_available"] is True
        assert st["resumed"] is True
        assert "dedup" in (st.get("last_summary") or "").lower()


def test_india_only_scout_not_skipped_when_us_enabled() -> None:
    """Indeed marked merged after India-only scrape must re-run when US is on."""
    with tempfile.TemporaryDirectory() as td:
        ck = Path(td) / "discovery_checkpoint.json"
        listings = Path(td) / "listings"
        logs = Path(td) / "logs"
        logs.mkdir(parents=True, exist_ok=True)
        _reset(ck, listings)
        today = srv._today_local_iso()
        listing = str(listings / f"{today}-indeed.json")
        Path(listing).write_text("[]\n")
        (logs / "scout_indeed.log").write_text(
            "[05:06:49] regions: india; hours_old=48\n"
            "[05:07:14] done: 456 listings\n"
        )
        payload = {
            "version": 2,
            "run_id": "india-only-indeed",
            "date": today,
            "started_at": f"{today}T05:00:00",
            "updated_at": f"{today}T06:00:00",
            "status": "incomplete",
            "regions": ["india"],
            "enabled_sources": ["indeed", "linkedin"],
            "sources": {
                "indeed": {
                    "status": "merged",
                    "count": 456,
                    "detail": "456 listings · merged",
                    "enabled": True,
                    "listing_path": listing,
                    "merged": True,
                    "regions_scraped": ["india"],
                },
                "linkedin": {
                    "status": "merged",
                    "count": 10,
                    "detail": "10 listings · merged",
                    "enabled": True,
                    "listing_path": str(listings / f"{today}-linkedin.json"),
                    "merged": True,
                    "regions_scraped": ["us"],
                },
            },
            "merged_paths": [listing, str(listings / f"{today}-linkedin.json")],
            "merges_ok": 2,
            "completion": {
                "merge": True,
                "dedup_jobs": False,
                "backfill_jd": False,
                "resolve": False,
                "tag": False,
                "prune": False,
            },
        }
        ck.write_text(json.dumps(payload, indent=2))
        settings = Path(td) / "discovery_settings.json"
        settings.write_text(json.dumps({
            "discover_us": True,
            "discover_india": False,
            "builtin_days_since_updated": 7,
            "default_days": None,
            "source_days": {},
        }))
        srv.DISCOVERY_SETTINGS_FILE = settings
        # Point scout log inference at our temp logs dir via monkeypatch helper.
        with mock.patch.object(srv, "_discovery_logs_dir", return_value=logs):
            assert srv._checkpoint_has_leftover(
                payload, {"indeed", "linkedin"},
            ) is True
            gaps = srv._checkpoint_scout_region_gaps(
                payload, {"indeed", "linkedin"}, regions=["us"],
            )
            assert gaps == {"indeed": ["us"]}
            assert srv._begin_discovery({"indeed", "linkedin"})
        st = srv.discovery_status()
        assert st["resumed"] is True
        assert st["phase"] == "resuming"
        by_id = {s["id"]: s for s in st["sources"]}
        assert by_id["indeed"]["status"] == "collecting"
        assert "region" in (by_id["indeed"].get("detail") or "").lower()
        assert by_id["linkedin"]["status"] == "merged"
        skip_ids = {
            s["id"] for s in st["sources"]
            if s.get("enabled") and s.get("status") in srv._DISCOVERY_SOURCE_DONE
        }
        assert "indeed" not in skip_ids
        assert "linkedin" in skip_ids
        srv._mark_incomplete_sources_stopped()
        srv._finish_discovery(False, "test")


def test_soft_fail_detects_fetch_json_and_rate_limit_lines() -> None:
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "x.log"
        p.write_text("warn: fetch_json failed for https://x: HTTP Error 404\n")
        assert srv.discovery_log_has_soft_fail(p) is True
        p.write_text("soft-fail: 2 board fetch(es) rate-limited/transient\n")
        assert srv.discovery_log_has_soft_fail(p) is True


def test_failed_merged_source_not_rescraped_on_resume() -> None:
    """Soft-fail + merged listing must not re-enter scrape queue on resume."""
    with tempfile.TemporaryDirectory() as td:
        ck = Path(td) / "discovery_checkpoint.json"
        listings = Path(td) / "listings"
        _reset(ck, listings)
        today = srv._today_local_iso()
        listing = listings / f"{today}-ats-recruitee.json"
        listing.parent.mkdir(parents=True, exist_ok=True)
        listing.write_text('[{"job_url":"https://example.com/r1"}]\n')
        linkedin = str(listings / f"{today}-linkedin.json")
        Path(linkedin).write_text("[]\n")
        from discovery_complete import default_completion as dc
        payload = {
            "version": 2,
            "run_id": "failed-merged",
            "date": today,
            "started_at": f"{today}T01:00:00",
            "updated_at": f"{today}T02:00:00",
            "status": "incomplete",
            "enabled_sources": ["recruitee", "linkedin"],
            "sources": {
                "recruitee": {
                    "status": "failed",
                    "count": 1,
                    "detail": "Soft-fail (partial, 1 listing(s))",
                    "enabled": True,
                    "listing_path": str(listing),
                    "merged": True,
                },
                "linkedin": {
                    "status": "stopped",
                    "count": 0,
                    "detail": "Interrupted",
                    "enabled": True,
                    "listing_path": linkedin,
                    "merged": False,
                },
            },
            "merged_paths": [str(listing)],
            "merges_ok": 1,
            "completion": dc(),
        }
        ck.write_text(json.dumps(payload, indent=2))
        assert srv._checkpoint_has_leftover(payload, {"recruitee", "linkedin"}) is True
        assert srv._begin_discovery({"recruitee", "linkedin"})
        st = srv.discovery_status()
        by_id = {s["id"]: s for s in st["sources"]}
        assert by_id["recruitee"]["status"] == "failed"
        assert by_id["recruitee"].get("merged") is True
        assert by_id["linkedin"]["status"] == "collecting"
        skip_ids = {
            s["id"] for s in st["sources"]
            if s.get("enabled") and (
                s.get("status") in srv._DISCOVERY_SOURCE_DONE
                or (s.get("status") == "failed" and s.get("merged"))
            )
        }
        assert "recruitee" in skip_ids
        assert "linkedin" not in skip_ids
        srv._mark_incomplete_sources_stopped()
        srv._finish_discovery(False, "test")


def test_heal_clears_stale_incomplete_cta_without_checkpoint() -> None:
    """Orch heal / no-disk-ck must not leave Incomplete — click Discover in memory."""
    with tempfile.TemporaryDirectory() as td:
        ck = Path(td) / "discovery_checkpoint.json"
        _reset(ck)
        with srv._discovery_lock:
            srv._discovery_state["resume_available"] = True
            srv._discovery_state["ok"] = False
            srv._discovery_state["error"] = "Incomplete — click Discover to continue"
            srv._discovery_state["last_outcome"] = "interrupted"
        heal = srv._heal_stranded_discovery_checkpoint(reason="catchup_partial")
        assert heal.get("ok") is True
        assert heal.get("reason") == "no_checkpoint"
        st = srv.discovery_status()
        assert st["resume_available"] is False
        assert st.get("error") in (None, "")
        # Status reconcile also drops CTA if memory was poisoned again.
        with srv._discovery_lock:
            srv._discovery_state["resume_available"] = True
            srv._discovery_state["error"] = "Incomplete — will auto-resume on reopen"
        st2 = srv.discovery_status()
        assert st2["resume_available"] is False
        assert st2.get("error") in (None, "")


if __name__ == "__main__":
    test_begin_discovery_skips_completed_from_checkpoint()
    test_hydrate_resume_banner_and_clear_on_full_finish()
    test_fresh_begin_clears_checkpoint()
    test_last_run_outcome_partial_on_abort()
    test_runner_skips_completed_sources()
    test_soft_fail_zero_listings_marks_failed_not_completed()
    test_clean_zero_listings_still_completed()
    test_soft_fail_source_rerun_on_resume()
    test_discovery_log_has_soft_fail_helpers()
    test_cross_day_incomplete_checkpoint_is_resumable()
    test_cross_day_completion_only_resume()
    test_ancient_checkpoint_cleared_on_hydrate()
    test_discovery_busy_flag_ignores_stale_agent_turn()
    test_hydrate_leftover_preserves_completion_meta()
    test_stale_scout_log_does_not_block_completion_resume()
    test_india_only_scout_not_skipped_when_us_enabled()
    test_soft_fail_detects_fetch_json_and_rate_limit_lines()
    test_failed_merged_source_not_rescraped_on_resume()
    test_heal_clears_stale_incomplete_cta_without_checkpoint()
    print("ok: discovery resume tests passed")
