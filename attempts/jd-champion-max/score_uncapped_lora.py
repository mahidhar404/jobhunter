#!/usr/bin/env python3
"""Score an uncapped LoRA jsonl with score_jd.score_job. No model calls."""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

from entity_decode import stratum
from score_jd import score_job, summarize

ROOT = Path(__file__).resolve().parent
CORPUS = ROOT / "corpus" / "test.jsonl"
RESULTS = ROOT / "results"


def full_mean(rows: list[dict], key: str) -> float:
    if not rows:
        return 0.0
    return sum(row[key] for row in rows) / len(rows)


def pack(rows: list[dict], name: str) -> dict:
    summary = summarize(rows)
    summary["name"] = name
    summary["gate_pass_rate_full"] = full_mean(rows, "gate_pass") if rows else None
    summary["mean_fidelity_full"] = full_mean(rows, "fidelity")
    summary["mean_invented_full"] = full_mean(rows, "invented")
    reasons: Counter[str] = Counter()
    for row in rows:
        if not row["gate_pass"]:
            for reason in row["fail_reasons"]:
                reasons[reason] += 1
    summary["fail_reasons"] = dict(reasons)
    return summary


def main() -> None:
    src = Path(sys.argv[1]) if len(sys.argv) > 1 else RESULTS / "lora-uncapped-test.jsonl"
    jobs = {
        json.loads(line)["id"]: json.loads(line)
        for line in CORPUS.read_text(encoding="utf-8").splitlines()
        if line.strip()
    }
    outs = {}
    for line in src.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        item = json.loads(line)
        outs[item["id"]] = item
    scored = []
    missing = []
    for job_id, job in jobs.items():
        item = outs.get(job_id)
        if not item or not item.get("md"):
            missing.append(job_id)
            continue
        metrics = score_job(job.get("text") or "", job.get("html") or "", item["md"])
        metrics["id"] = job_id
        metrics["stratum"] = stratum(job)
        metrics["input_chars"] = item.get("input_chars")
        metrics["sent_chars"] = item.get("sent_chars")
        metrics["uncapped"] = item.get("uncapped")
        metrics["oom_error"] = item.get("oom_error") or ""
        metrics["error"] = item.get("error") or ""
        metrics["latency_s"] = item.get("latency_s")
        scored.append(metrics)
    by = {}
    for name in ("html_sidecar", "plain_structured", "plain_unstructured"):
        by[name] = pack([row for row in scored if row["stratum"] == name], name)
    summary = {
        "kind": "test-uncapped",
        "n_jobs": len(jobs),
        "n_scored": len(scored),
        "missing": missing,
        "uncapped_n": sum(1 for row in scored if row["uncapped"]),
        "oom_n": sum(1 for row in scored if row["oom_error"]),
        "max_sent_chars": max((row["sent_chars"] or 0) for row in scored) if scored else 0,
        "overall": pack(scored, "overall"),
        "by_stratum": by,
        "truncated_lora_mean_fidelity": 0.797027,
        "chain_mean_fidelity": 0.992057,
    }
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / "lora-uncapped-test-scores.jsonl").write_text(
        "\n".join(json.dumps(row, ensure_ascii=True) for row in scored) + "\n",
        encoding="utf-8",
    )
    (RESULTS / "lora-uncapped-test-summary.json").write_text(
        json.dumps(summary, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
