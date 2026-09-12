#!/usr/bin/env python3
"""Phase → architecture node mapping (mirrors discovery-pipeline.js PHASE_TO_NODES)."""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PIPELINE_JS = ROOT / "dashboard" / "static" / "discovery-pipeline.js"

sys.path.insert(0, str(ROOT / "dashboard"))
sys.path.insert(0, str(ROOT / "scripts"))

import server as srv  # noqa: E402
from discovery_complete import COMPLETION_PHASES, default_completion  # noqa: E402


def _parse_phase_to_nodes(js_text: str) -> dict[str, list[str]]:
    m = re.search(
        r"const PHASE_TO_NODES = \{([\s\S]*?)\n  \};",
        js_text,
    )
    assert m, "PHASE_TO_NODES block not found in discovery-pipeline.js"
    body = m.group(1)
    out: dict[str, list[str]] = {}
    for line in body.splitlines():
        line = line.strip().rstrip(",")
        if not line or line.startswith("//"):
            continue
        km = re.match(r"([a-z0-9_]+):\s*\[([^\]]*)\]", line)
        if not km:
            continue
        key = km.group(1)
        nodes = [n.strip().strip("\"'") for n in km.group(2).split(",") if n.strip()]
        out[key] = nodes
    return out


def test_phase_to_nodes_matches_architecture() -> None:
    mapping = _parse_phase_to_nodes(PIPELINE_JS.read_text(encoding="utf-8"))

    # Parallel default: scout/scraping/tracker keep ATS lit alongside PRE_ATS.
    assert mapping["scout"] == ["scout", "feeds", "ats", "pre_ats", "ats_pool"]
    assert mapping["scraping"] == ["scout", "feeds", "ats", "pre_ats", "ats_pool"]
    assert mapping["starting"] == ["scout", "feeds", "ats", "pre_ats", "ats_pool"]
    assert mapping["ats"] == ["ats", "ats_pool"]
    assert mapping["builtin"] == ["feeds", "pre_ats"]
    assert mapping["tracker"] == [
        "tracker", "scout", "feeds", "ats", "pre_ats", "ats_pool",
    ]
    assert mapping["dedup"] == ["merge"]
    assert mapping["write"] == ["merge"]
    assert mapping["merge"] == ["merge"]
    assert mapping["dedup_jobs"] == ["dedup_jobs"]
    assert mapping["backfill_jd"] == ["backfill_jd"]
    assert mapping["resolving"] == ["resolve"]
    assert mapping["resolve"] == ["resolve"]
    assert mapping["tag"] == ["tag"]
    assert mapping["prune"] == ["prune"]
    assert mapping["tagging"] == ["tag", "prune"]
    assert "open" not in mapping  # sink — not a server phase
    assert mapping["aborting"] == []


def test_completion_subphase_keys_covered() -> None:
    """Checkpoint completion phases must map to architecture nodes."""
    mapping = _parse_phase_to_nodes(PIPELINE_JS.read_text(encoding="utf-8"))
    for phase in COMPLETION_PHASES:
        assert phase in mapping, f"missing PHASE_TO_NODES[{phase!r}]"
        assert mapping[phase], f"empty nodes for {phase}"


def test_discovery_status_exposes_completion_map() -> None:
    import tempfile

    with tempfile.TemporaryDirectory() as td:
        ck = Path(td) / "discovery_checkpoint.json"
        listings = Path(td) / "listings"
        listings.mkdir()
        srv.DISCOVERY_CHECKPOINT_FILE = ck
        srv.LISTINGS_DIR = listings
        with srv._discovery_lock:
            srv._discovery_state.update({
                "running": False,
                "phase": None,
                "progress": {},
                "sources": [],
            })
        srv._reset_checkpoint_meta()
        srv._mark_completion_phase_done("merge")
        status = srv.discovery_status()
        assert isinstance(status.get("completion"), dict)
        expected = default_completion()
        expected["merge"] = True
        assert status["completion"] == expected
        assert "jobs_open" in (status.get("progress") or {})
        assert "by_reason" in (status.get("progress") or {})
        assert "pipeline_counts" in (status.get("progress") or {})


if __name__ == "__main__":
    test_phase_to_nodes_matches_architecture()
    test_completion_subphase_keys_covered()
    test_discovery_status_exposes_completion_map()
    print("ok")
