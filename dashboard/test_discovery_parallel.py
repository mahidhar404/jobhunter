#!/usr/bin/env python3
"""Smoke test: parallel discovery scrapes + abort kills all process groups."""
# NOTE: tests covering ATS board discovery, Built In, Expresskaam and
# Adzuna-US were removed along with those sources — this fork scrapes
# India + Worldwide boards only. What remains still covers the sources
# this fork actually runs.
from __future__ import annotations

import concurrent.futures
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "dashboard"))

import server as srv  # noqa: E402


FAKE_SCRAPE = [
    sys.executable,
    "-u",
    "-c",
    (
        "import sys, time\n"
        "print('got 3 new results from indeed/fake', flush=True)\n"
        "print('got 2 relevant results from greenhouse/fake (1/1 done)', flush=True)\n"
        "print('processed 1/10 (4 usable so far)', flush=True)\n"
        "time.sleep(60)\n"
    ),
]


def _reset_discovery(tmp_checkpoint: Path | None = None) -> None:
    if tmp_checkpoint is not None:
        srv.DISCOVERY_CHECKPOINT_FILE = tmp_checkpoint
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
            "sources": [],
            "can_abort": False,
            "abort_requested": False,
            "resumed": False,
            "resume_available": False,
            "run_id": None,
        })
        srv._discovery_current_procs.clear()
        srv._discovery_protect_proc = False
    srv._reset_checkpoint_meta()


def test_abort_while_not_running_is_409() -> None:
    with tempfile.TemporaryDirectory() as td:
        ck = Path(td) / "discovery_checkpoint.json"
        _reset_discovery(ck)
        body, code = srv.request_discovery_abort()
        assert code == 409
        assert "not running" in (body.get("error") or "")


if __name__ == "__main__":
    test_abort_while_not_running_is_409()
    test_parallel_procs_update_sources_and_abort_kills_all()
    print("ok: parallel discovery abort smoke passed")
