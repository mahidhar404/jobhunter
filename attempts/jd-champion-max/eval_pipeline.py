"""Score one pipeline on one frozen split. Does not refit anything."""
from __future__ import annotations

import json
import subprocess
import sys
from collections import Counter
from pathlib import Path

from score_jd import score_job, summarize

ROOT = Path(__file__).resolve().parent
CORPUS = ROOT / "corpus"
RESULTS = ROOT / "results"


def load_jsonl(path: Path) -> list[dict]:
    rows = []
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def run_node(mode: str, split: str) -> list[dict]:
    proc = subprocess.run(
        ["node", str(ROOT / "run_det.js"), mode, str(CORPUS / f"{split}.jsonl")],
        check=True,
        capture_output=True,
        text=True,
    )
    return [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]


def score_outputs(split: str, outputs: list[dict]) -> tuple[list[dict], dict]:
    jobs = {row["id"]: row for row in load_jsonl(CORPUS / f"{split}.jsonl")}
    scored = []
    for out in outputs:
        job = jobs[out["id"]]
        metrics = score_job(job.get("text") or "", job.get("html") or "", out.get("output") or "")
        metrics["id"] = out["id"]
        metrics["arm"] = out.get("arm", "")
        metrics["source"] = job.get("source", "")
        metrics["issues"] = job.get("issues", [])
        scored.append(metrics)
    summary = summarize(scored)
    summary["fail_reasons"] = dict(Counter(r for row in scored for r in row["fail_reasons"]))
    summary["split"] = split
    return scored, summary


def main() -> None:
    if len(sys.argv) != 3:
        print("usage: eval_pipeline.py p0|p1 dev|test", file=sys.stderr)
        sys.exit(2)
    mode, split = sys.argv[1], sys.argv[2]
    RESULTS.mkdir(parents=True, exist_ok=True)
    outputs = run_node(mode, split)
    scored, summary = score_outputs(split, outputs)
    summary["pipeline"] = mode
    (RESULTS / f"{mode}-{split}-scores.jsonl").write_text(
        "\n".join(json.dumps(row, ensure_ascii=True) for row in scored) + "\n",
        encoding="utf-8",
    )
    (RESULTS / f"{mode}-{split}-summary.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
