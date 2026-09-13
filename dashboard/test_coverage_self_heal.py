#!/usr/bin/env python3
"""Coverage self-heal: timeout merges orphans; startup merges; pause clear."""
from __future__ import annotations

import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
# scripts/ must not shadow dashboard/server.py (WSL may have a stale copy).
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "dashboard"))

import server as srv  # noqa: E402
import poll_orchestrator as orch  # noqa: E402

assert Path(srv.__file__).resolve().parent.name == "dashboard"


def _reset(tmp_checkpoint: Path, tmp_listings: Path, *, orch_path: Path | None = None) -> None:
    srv.DISCOVERY_CHECKPOINT_FILE = tmp_checkpoint
    srv.LISTINGS_DIR = tmp_listings
    tmp_listings.mkdir(parents=True, exist_ok=True)
    if tmp_checkpoint.exists():
        tmp_checkpoint.unlink()
    srv._discovery_recovery_started = False
    srv._stale_catchup_heal_active = False
    srv._last_stale_catchup_heal_check_mono = 0.0
    heal_thread = getattr(srv, "_stale_catchup_heal_thread", None)
    if heal_thread is not None and heal_thread.is_alive():
        heal_thread.join(timeout=5.0)
    srv._stale_catchup_heal_thread = None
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
    srv._reset_checkpoint_meta()
    if orch_path is not None:
        srv.CONTINUOUS_POLL_ORCHESTRATOR_FILE = orch_path


def test_timeout_heal_merge_before_checkpoint_clear() -> None:
    """Merge must complete while checkpoint still exists (before heal clears it)."""
    with tempfile.TemporaryDirectory() as td:
        base = Path(td)
        ck = base / "discovery_checkpoint.json"
        listings = base / "listings"
        orch_path = base / "orch.json"
        pause = base / "pause.json"
        _reset(ck, listings, orch_path=orch_path)
        srv.CONTINUOUS_POLL_DISCOVERY_PAUSE_FILE = pause
        today = "2026-09-03"
        orphan = listings / f"{today}-linkedin.json"
        orphan.write_text(
            '[{"job_url": "https://example.com/job/order", "title": "MLE"}]\n',
            encoding="utf-8",
        )
        ck.write_text(json.dumps({
            "version": 2,
            "status": "incomplete",
            "date": today,
            "updated_at": "2026-09-02T10:00:00+00:00",
            "started_at": "2026-09-02T09:00:00+00:00",
            "run_id": "catchup-order",
            "enabled_sources": ["linkedin"],
            "sources": {
                "linkedin": {
                    "status": "stopped",
                    "count": 1,
                    "merged": False,
                    "listing_path": str(orphan),
                },
            },
            "merged_paths": [],
            "merges_ok": 0,
            "completion": {p: False for p in (
                "merge", "dedup_jobs", "backfill_jd", "resolve", "tag", "prune",
            )},
        }), encoding="utf-8")
        orch.mark_intent_on_catchup(orch_path, gap_hours=5.0, lookback_days=1)
        raw = json.loads(orch_path.read_text(encoding="utf-8"))
        raw["catchup_started_at"] = "2026-09-02T10:00:00+00:00"
        orch_path.write_text(json.dumps(raw, indent=2) + "\n", encoding="utf-8")

        call_order: list[str] = []
        ck_existed_at_merge: list[bool] = []

        def fake_batch(items, day, skip_file, *, phase_tag):
            call_order.append("merge")
            ck_existed_at_merge.append(ck.exists())
            return [p for _, p in items]

        real_heal = srv._heal_stranded_discovery_checkpoint

        def tracking_heal(*, reason: str = "poll_off"):
            call_order.append("heal_ck")
            return real_heal(reason=reason)

        with mock.patch.object(srv, "_batch_merge_listings", side_effect=fake_batch):
            with mock.patch.object(
                srv, "_heal_stranded_discovery_checkpoint", side_effect=tracking_heal,
            ):
                with mock.patch.object(srv, "_discovery_actively_running", return_value=False):
                    with mock.patch.object(
                        srv, "_discovery_running_blocks_poll", return_value=False,
                    ):
                        with mock.patch.object(
                            srv, "is_session_running", return_value=False,
                        ):
                            with mock.patch.object(
                                srv, "_read_continuous_poll_pid", return_value=42,
                            ):
                                with mock.patch.object(
                                    srv, "_pid_is_alive", return_value=True,
                                ):
                                    result = srv._heal_stale_catchup_if_needed(
                                        force=True,
                                    )

        assert result is not None
        assert call_order.index("merge") < call_order.index("heal_ck")
        assert ck_existed_at_merge == [True], "checkpoint must exist during merge"
        assert not ck.exists(), "checkpoint must clear after heal"


def test_timeout_heal_merges_stranded_then_polls() -> None:
    """Catch-up soft timeout must merge listing files before marking polling."""
    with tempfile.TemporaryDirectory() as td:
        base = Path(td)
        ck = base / "discovery_checkpoint.json"
        listings = base / "listings"
        orch_path = base / "orch.json"
        pause = base / "pause.json"
        _reset(ck, listings, orch_path=orch_path)
        srv.CONTINUOUS_POLL_DISCOVERY_PAUSE_FILE = pause
        today = "2026-09-03"
        orphan = listings / f"{today}-linkedin.json"
        orphan.write_text(
            '[{"job_url": "https://example.com/job/1", "title": "MLE"}]\n',
            encoding="utf-8",
        )
        ck.write_text(json.dumps({
            "version": 2,
            "status": "incomplete",
            "date": today,
            "updated_at": "2026-09-02T10:00:00+00:00",
            "started_at": "2026-09-02T09:00:00+00:00",
            "run_id": "catchup-1",
            "enabled_sources": ["linkedin"],
            "sources": {
                "linkedin": {
                    "status": "stopped",
                    "count": 1,
                    "merged": False,
                    "listing_path": str(orphan),
                },
            },
            "merged_paths": [],
            "merges_ok": 0,
            "completion": {p: False for p in (
                "merge", "dedup_jobs", "backfill_jd", "resolve", "tag", "prune",
            )},
        }), encoding="utf-8")
        orch.mark_intent_on_catchup(orch_path, gap_hours=5.0, lookback_days=1)
        # Backdate catch-up start past soft window.
        raw = json.loads(orch_path.read_text(encoding="utf-8"))
        raw["catchup_started_at"] = "2026-09-02T10:00:00+00:00"
        orch_path.write_text(json.dumps(raw, indent=2) + "\n", encoding="utf-8")
        pause.write_text(
            json.dumps({"active": True, "restore": True}), encoding="utf-8",
        )

        merge_calls: list[list] = []

        def fake_batch(items, day, skip_file, *, phase_tag):
            merge_calls.append(list(items))
            return [p for _, p in items]

        with mock.patch.object(srv, "_batch_merge_listings", side_effect=fake_batch):
            with mock.patch.object(srv, "_discovery_actively_running", return_value=False):
                with mock.patch.object(
                    srv, "_discovery_running_blocks_poll", return_value=False,
                ):
                    with mock.patch.object(
                        srv, "is_session_running", return_value=False,
                    ):
                        with mock.patch.object(
                            srv, "_read_continuous_poll_pid", return_value=None,
                        ):
                            with mock.patch.object(
                                srv,
                                "_start_continuous_poll_supervised",
                                return_value=({"ok": True, "pid": 42}, 200),
                            ):
                                with mock.patch.object(
                                    srv, "_pid_is_alive", return_value=False,
                                ):
                                    result = srv._heal_stale_catchup_if_needed(force=True)

        assert result is not None
        assert result.get("ok") is True
        assert merge_calls, "timeout heal must merge stranded listings"
        assert any(p == orphan for _, p in merge_calls[0])
        assert (result.get("merge") or {}).get("merged", 0) >= 1
        orch_out = json.loads(orch_path.read_text(encoding="utf-8"))
        assert orch_out["state"] == "polling"
        assert orch_out["intent"] == "on"
        assert not pause.exists(), "pause_active must clear on timeout heal"
        assert not ck.exists(), "incomplete checkpoint must clear after heal"


def test_startup_heal_merges_stranded_file() -> None:
    """Startup recovery merges orphan listing even when auto-resume is off."""
    with tempfile.TemporaryDirectory() as td:
        base = Path(td)
        ck = base / "discovery_checkpoint.json"
        listings = base / "listings"
        orch_path = base / "orch.json"
        _reset(ck, listings, orch_path=orch_path)
        today = srv._today_local_iso()
        orphan = listings / f"{today}-indeed.json"
        orphan.write_text(
            '[{"job_url": "https://example.com/job/2", "title": "DE"}]\n',
            encoding="utf-8",
        )
        # No checkpoint — orphan must still be found via date scan.
        merge_calls: list = []

        def fake_ingest(*, reason: str = "heal"):
            merge_calls.append(reason)
            return {"ok": True, "merged": 1, "paths": [str(orphan)], "reason": reason}

        with mock.patch.dict(os.environ, {"JOBHUNTER_DISCOVERY_AUTO_RESUME": "0"}):
            with mock.patch.object(srv, "_ingest_stranded_listings", side_effect=fake_ingest):
                with mock.patch.object(srv, "_heal_stale_catchup_if_needed", return_value=None):
                    with mock.patch.object(srv, "_run_coverage_self_heal_once") as mock_self:
                        mock_self.return_value = {"ok": True}
                        srv._startup_discovery_recovery()
        assert "startup" in merge_calls


def test_coverage_self_heal_clears_pause_when_no_live_discover() -> None:
    """Periodic heal clears orphaned pause_active when Discover is not live."""
    with tempfile.TemporaryDirectory() as td:
        base = Path(td)
        ck = base / "discovery_checkpoint.json"
        listings = base / "listings"
        orch_path = base / "orch.json"
        pause = base / "pause.json"
        _reset(ck, listings, orch_path=orch_path)
        srv.CONTINUOUS_POLL_DISCOVERY_PAUSE_FILE = pause
        pause.write_text(
            json.dumps({"active": True, "restore": True}), encoding="utf-8",
        )
        orch.mark_polling(orch_path)

        reconciled: list[bool] = []

        def fake_reconcile():
            reconciled.append(True)
            # Mimic real reconcile: clear pause when Discover not running.
            if pause.is_file():
                pause.unlink()

        with mock.patch.object(srv, "_ingest_stranded_listings", return_value={
            "ok": True, "merged": 0, "reason": "none",
        }):
            with mock.patch.object(
                srv, "_reconcile_continuous_poll_discovery_pause",
                side_effect=fake_reconcile,
            ):
                with mock.patch.object(
                    srv, "_heal_stale_catchup_if_needed", return_value=None,
                ):
                    with mock.patch.object(
                        srv, "_discovery_actively_running", return_value=False,
                    ):
                        with mock.patch.object(
                            srv, "_discovery_running_blocks_poll", return_value=False,
                        ):
                            out = srv._run_coverage_self_heal_once(reason="test")
        assert reconciled
        assert out.get("pause_reconciled") is True
        assert not pause.exists()


def test_ingest_stranded_listings_uses_batch_merge() -> None:
    """Direct ingest helper finds orphan and calls batch merge."""
    with tempfile.TemporaryDirectory() as td:
        base = Path(td)
        ck = base / "discovery_checkpoint.json"
        listings = base / "listings"
        _reset(ck, listings)
        today = "2026-09-03"
        orphan = listings / f"{today}-builtin.json"
        orphan.write_text(
            '[{"job_url": "https://example.com/job/3", "title": "DS"}]\n',
            encoding="utf-8",
        )
        ck.write_text(json.dumps({
            "version": 2,
            "status": "incomplete",
            "date": today,
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "merged_paths": [],
            "sources": {},
            "completion": {"merge": False},
        }), encoding="utf-8")
        srv._reset_checkpoint_meta(date=today, merged_paths=set(), merges_ok=0)

        seen: list = []

        def fake_batch(items, day, skip_file, *, phase_tag):
            seen.append((phase_tag, [(s, str(p)) for s, p in items]))
            return [p for _, p in items]

        with mock.patch.object(srv, "_batch_merge_listings", side_effect=fake_batch):
            with mock.patch.object(srv, "_discovery_actively_running", return_value=False):
                with mock.patch.object(
                    srv, "_discovery_running_blocks_poll", return_value=False,
                ):
                    out = srv._ingest_stranded_listings(reason="unit")
        assert out["ok"] is True
        assert out["merged"] >= 1
        assert seen
        assert any("builtin" in str(p) for _, pairs in seen for _, p in pairs)


def test_collect_stranded_includes_prior_day_orphans() -> None:
    """Day-roll must not strand yesterday's Discover listing files."""
    with tempfile.TemporaryDirectory() as td:
        base = Path(td)
        ck = base / "discovery_checkpoint.json"
        listings = base / "listings"
        stamp = base / "listings_merged_stamp.json"
        _reset(ck, listings)
        srv.LISTINGS_MERGED_STAMP_FILE = stamp
        today = "2026-09-03"
        prior = "2026-09-02"
        orphan = listings / f"{prior}-linkedin.json"
        orphan.write_text(
            '[{"job_url": "https://example.com/job/sep2", "title": "MLE"}]\n',
            encoding="utf-8",
        )
        # Today stamp must not hide prior-day orphans.
        stamp.write_text(json.dumps({
            "date": today,
            "merged_paths": [str(listings / f"{today}-builtin.json")],
            "by_date": {today: [str(listings / f"{today}-builtin.json")]},
        }), encoding="utf-8")
        srv._reset_checkpoint_meta(date=today, merged_paths=set(), merges_ok=0)
        with mock.patch.object(srv, "_today_local_iso", return_value=today):
            with mock.patch.object(
                srv, "_discovery_enabled_set", return_value={"linkedin", "builtin"},
            ):
                day, pending = srv._collect_stranded_listing_pairs(today=today)
        assert day == today
        assert any(prior in str(p) and "linkedin" in str(p) for _, p in pending)


def test_coverage_self_heal_runs_cleanup_after_merge() -> None:
    """Successful stranded merge must kick dedup + Nest prune."""
    with tempfile.TemporaryDirectory() as td:
        base = Path(td)
        ck = base / "discovery_checkpoint.json"
        listings = base / "listings"
        _reset(ck, listings)
        cleanup_calls: list[str] = []

        def fake_ingest(*, reason: str = "heal"):
            return {"ok": True, "reason": reason, "merged": 2, "paths": ["a", "b"]}

        def fake_cleanup(*, reason: str = "heal"):
            cleanup_calls.append(reason)
            return {"ok": True, "reason": reason, "prune": {"moved": 1}}

        with mock.patch.object(srv, "_ingest_stranded_listings", side_effect=fake_ingest):
            with mock.patch.object(
                srv, "_run_post_ingest_cleanup", side_effect=fake_cleanup,
            ):
                with mock.patch.object(
                    srv, "_reconcile_continuous_poll_discovery_pause",
                ):
                    with mock.patch.object(
                        srv, "_heal_stale_catchup_if_needed", return_value=None,
                    ):
                        with mock.patch.object(
                            srv, "_discovery_actively_running", return_value=False,
                        ):
                            with mock.patch.object(
                                srv, "_discovery_running_blocks_poll",
                                return_value=False,
                            ):
                                out = srv._run_coverage_self_heal_once(reason="unit")
        assert cleanup_calls == ["unit"]
        assert (out.get("cleanup") or {}).get("ok") is True


if __name__ == "__main__":
    test_timeout_heal_merge_before_checkpoint_clear()
    print("ok: timeout heal merge before checkpoint clear")
    test_timeout_heal_merges_stranded_then_polls()
    print("ok: timeout heal merges then polls")
    test_startup_heal_merges_stranded_file()
    print("ok: startup heal merges stranded")
    test_coverage_self_heal_clears_pause_when_no_live_discover()
    print("ok: pause cleared when no live discover")
    test_ingest_stranded_listings_uses_batch_merge()
    print("ok: ingest stranded uses batch merge")
    test_collect_stranded_includes_prior_day_orphans()
    print("ok: prior-day orphans collected")
    test_coverage_self_heal_runs_cleanup_after_merge()
    print("ok: heal kicks post-ingest cleanup")
    print("ok: coverage self-heal tests passed")
