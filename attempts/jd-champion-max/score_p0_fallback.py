#!/usr/bin/env python3
"""Score phi4-mini with the existing fidelity gate, falling back to P0.

One variable versus the scored P5 rule: the fallback is pipeline P0
(formatJdHtml, then markdown), not the HTML sidecar (P1).
Uses the 163-job pipeline outputs already on disk. No model calls.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

PIPE = Path(__file__).resolve().parents[1] / "jd-champion-pipeline"
sys.path.insert(0, str(PIPE))

from metrics import gate_rejects, score_pair, strip_model_text  # noqa: E402

HERE = Path(__file__).resolve().parent
RESULTS = HERE / "results"
CORPUS = PIPE / "corpus"
PIPE_RESULTS = PIPE / "results"


def load_corpus() -> dict[str, dict]:
    rows = {}
    for path in sorted(CORPUS.glob("s*.json")):
        row = json.loads(path.read_text(encoding="utf-8"))
        rows[row["id"]] = row
    return rows


def load_jsonl(path: Path) -> dict[str, dict]:
    rows = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            item = json.loads(line)
            rows[item["id"]] = item
    return rows


def score_item(sample: dict, item: dict) -> dict:
    md = strip_model_text(item.get("md") or "")
    scored = score_pair(sample["text"], md)
    scored["id"] = sample["id"]
    return scored


def summarize(rows: list[dict]) -> dict:
    n = len(rows)
    if n == 0:
        return {"n": 0}
    return {
        "n": n,
        "structure": round(sum(row["structure"] for row in rows) / n, 6),
        "fidelity": round(sum(row["fidelity"] for row in rows) / n, 6),
        "messy_rate": round(sum(1 for row in rows if row["messy"]) / n, 6),
        "recall": round(sum(row["recall"] for row in rows) / n, 6),
        "novel4": round(sum(row["novel4"] for row in rows) / n, 6),
        "banned_rate": round(sum(1 for row in rows if row["banned"]) / n, 6),
        "fallback_n": sum(1 for row in rows if row.get("fell_back")),
        "fallback_rate": round(sum(1 for row in rows if row.get("fell_back")) / n, 6),
    }


def main() -> None:
    corpus = load_corpus()
    raw = {name: load_jsonl(PIPE_RESULTS / f"{name}.jsonl") for name in ("P0", "P1", "P2")}
    missing = [sid for sid in corpus if any(sid not in raw[name] for name in raw)]
    if missing:
        raise SystemExit(f"missing outputs: {len(missing)}")
    detail = []
    buckets = {"P0": [], "P1": [], "P2": [], "P5_P1": [], "P2_else_P0": []}
    for sid, sample in corpus.items():
        scored = {name: score_item(sample, raw[name][sid]) for name in ("P0", "P1", "P2")}
        for name in ("P0", "P1", "P2"):
            row = dict(scored[name])
            row["fell_back"] = False
            buckets[name].append(row)
        reject = gate_rejects(scored["P2"])
        for label, fallback in (("P5_P1", "P1"), ("P2_else_P0", "P0")):
            chosen = scored[fallback] if reject else scored["P2"]
            row = dict(chosen)
            row["fell_back"] = reject
            row["pipeline"] = label
            buckets[label].append(row)
        detail.append(
            {
                "id": sid,
                "fell_back": reject,
                "p2_fidelity": scored["P2"]["fidelity"],
                "p2_messy": scored["P2"]["messy"],
                "p2_novel4": scored["P2"]["novel4"],
                "p2_recall": scored["P2"]["recall"],
                "p2_banned": scored["P2"]["banned"],
                "out_fidelity": buckets["P2_else_P0"][-1]["fidelity"],
                "out_messy": buckets["P2_else_P0"][-1]["messy"],
                "out_structure": buckets["P2_else_P0"][-1]["structure"],
                "out_recall": buckets["P2_else_P0"][-1]["recall"],
                "out_novel4": buckets["P2_else_P0"][-1]["novel4"],
            }
        )
    summary = {
        "set": "pipeline-163",
        "gate": "metrics.gate_rejects (banned or novel4>0.12 or recall<0.75)",
        "fallback": "existing P0.jsonl (formatJdHtml then markdown), not P1 HTML sidecar",
        "n": len(corpus),
        "pipelines": {name: summarize(rows) for name, rows in buckets.items()},
    }
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / "p0-fallback-gate-summary.json").write_text(
        json.dumps(summary, indent=2) + "\n", encoding="utf-8"
    )
    (RESULTS / "p0-fallback-gate-scores.jsonl").write_text(
        "\n".join(json.dumps(row, ensure_ascii=True) for row in detail) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
