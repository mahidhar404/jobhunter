#!/usr/bin/env python3
"""Merge pipeline outputs into scores.jsonl and a summary. Local, no GPU."""

from __future__ import annotations

import json
import statistics
from collections import defaultdict
from pathlib import Path

from metrics import gate_rejects, score_pair, strip_model_text

HERE = Path(__file__).resolve().parent
CORPUS = HERE / "corpus"
RESULTS = HERE / "results"


def load_corpus() -> dict[str, dict]:
    rows = {}
    for path in sorted(CORPUS.glob("s*.json")):
        row = json.loads(path.read_text(encoding="utf-8"))
        rows[row["id"]] = row
    return rows


def load_jsonl(path: Path) -> dict[str, dict]:
    rows = {}
    if not path.exists():
        return rows
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            item = json.loads(line)
            rows[item["id"]] = item
    return rows


def score_output(corpus_row: dict, item: dict, pipeline: str) -> dict:
    md = strip_model_text(item.get("md") or "")
    scored = score_pair(corpus_row["text"], md)
    return {
        "id": corpus_row["id"],
        "pipeline": pipeline,
        "source_family": corpus_row["source_family"],
        "source": corpus_row["source"],
        "issue_tags": corpus_row["issue_tags"],
        "has_html": corpus_row["has_html"],
        "synthetic": corpus_row["synthetic"],
        "gold_provenance": corpus_row["gold_provenance"],
        "structure": scored["structure"],
        "fidelity": scored["fidelity"],
        "messy": scored["messy"],
        "latency_s": item.get("latency_s") or 0,
        "max_line": scored["max_line"],
        "headings": scored["headings"],
        "bullets": scored["bullets"],
        "novel4": scored["novel4"],
        "recall": scored["recall"],
        "banned": scored["banned"],
        "error": item.get("error") or "",
    }


def summarize(rows: list[dict]) -> dict:
    if not rows:
        return {"n": 0}
    return {
        "n": len(rows),
        "structure": round(statistics.mean(row["structure"] for row in rows), 3),
        "fidelity": round(statistics.mean(row["fidelity"] for row in rows), 3),
        "messy_rate": round(sum(1 for row in rows if row["messy"]) / len(rows), 4),
        "latency_median_s": round(statistics.median(row["latency_s"] for row in rows), 4),
        "recall": round(statistics.mean(row["recall"] for row in rows), 3),
        "novel4": round(statistics.mean(row["novel4"] for row in rows), 3),
        "banned_rate": round(sum(1 for row in rows if row["banned"]) / len(rows), 4),
    }


def main() -> None:
    corpus = load_corpus()
    holdout = set(json.loads((HERE / "holdout.json").read_text(encoding="utf-8"))) if (HERE / "holdout.json").exists() else set()
    pipelines = {}
    for name in ("P0", "P1", "P2", "P3", "P4", "P4pre"):
        raw = load_jsonl(RESULTS / f"{name}.jsonl")
        scored = []
        for sample_id, row in corpus.items():
            item = raw.get(sample_id)
            if not item:
                continue
            scored.append(score_output(row, item, name))
        if scored:
            pipelines[name] = scored
    if "P2" in pipelines and "P1" in pipelines:
        p1 = {row["id"]: row for row in pipelines["P1"]}
        p2_raw = load_jsonl(RESULTS / "P2.jsonl")
        p1_raw = load_jsonl(RESULTS / "P1.jsonl")
        gated = []
        for row in pipelines["P2"]:
            sample = corpus[row["id"]]
            reject = gate_rejects(row)
            chosen = p1_raw[row["id"]] if reject else p2_raw[row["id"]]
            item = score_output(sample, chosen, "P5")
            item["latency_s"] = round(
                (p2_raw[row["id"]].get("latency_s") or 0) + (p1[row["id"]]["latency_s"] if reject else 0),
                4,
            )
            item["fell_back"] = reject
            gated.append(item)
        pipelines["P5"] = gated
    lines = []
    for name, rows in pipelines.items():
        for row in rows:
            lines.append(row)
    lines.sort(key=lambda row: (row["id"], row["pipeline"]))
    (RESULTS / "scores.jsonl").write_text(
        "\n".join(json.dumps(row, ensure_ascii=False) for row in lines) + "\n",
        encoding="utf-8",
    )
    summary = {}
    by_pipe: dict[str, list] = defaultdict(list)
    for row in lines:
        by_pipe[row["pipeline"]].append(row)
    for name, rows in by_pipe.items():
        summary[name] = summarize(rows)
        summary[name]["by_source"] = {}
        summary[name]["by_tag"] = {}
        grouped: dict[str, list] = defaultdict(list)
        for row in rows:
            grouped[row["source_family"]].append(row)
        for key, group in sorted(grouped.items()):
            summary[name]["by_source"][key] = summarize(group)
        tagged: dict[str, list] = defaultdict(list)
        for row in rows:
            for tag in row["issue_tags"]:
                tagged[tag].append(row)
        for key, group in sorted(tagged.items()):
            summary[name]["by_tag"][key] = summarize(group)
        if name in {"P4", "P4pre"} and holdout:
            held = [row for row in rows if row["id"] in holdout]
            summary[name]["holdout"] = summarize(held)
    if "P5" in by_pipe:
        summary["P5"]["fallback_rate"] = round(
            sum(1 for row in by_pipe["P5"] if row.get("fell_back")) / len(by_pipe["P5"]),
            4,
        )
    (RESULTS / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps({k: {kk: vv for kk, vv in val.items() if kk in {"n", "structure", "fidelity", "messy_rate", "latency_median_s", "fallback_rate"} or kk == "holdout"} for k, val in summary.items()}, indent=2))


if __name__ == "__main__":
    main()
