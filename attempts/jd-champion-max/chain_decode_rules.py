"""Entity-decode, then copy back dropped dash/equals lines.

One variable versus entity-decode: the rule-line restore.
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

from entity_decode import decode_entities, stratum
from restore_rules import restore
from score_jd import score_job, summarize

ROOT = Path(__file__).resolve().parent
CORPUS = ROOT / "corpus"
RESULTS = ROOT / "results"


def run_p0(path: Path) -> dict[str, str]:
    proc = subprocess.run(
        ["node", str(ROOT / "run_det.js"), "p0", str(path)],
        check=True,
        capture_output=True,
        text=True,
    )
    out = {}
    for line in proc.stdout.splitlines():
        if line.strip():
            row = json.loads(line)
            out[row["id"]] = row["output"]
    return out


def main() -> None:
    split = sys.argv[1] if len(sys.argv) > 1 else "dev"
    jobs = [json.loads(line) for line in (CORPUS / f"{split}.jsonl").read_text().splitlines() if line.strip()]
    decoded = []
    for job in jobs:
        copy = dict(job)
        copy["text"] = decode_entities(job.get("text") or "")
        decoded.append(copy)
    RESULTS.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False, encoding="utf-8") as handle:
        for row in decoded:
            handle.write(json.dumps(row, ensure_ascii=True) + "\n")
        temp_path = Path(handle.name)
    try:
        outputs = run_p0(temp_path)
    finally:
        temp_path.unlink(missing_ok=True)
    scored = []
    for job in jobs:
        html = restore(job.get("text") or "", outputs[job["id"]])
        metrics = score_job(job.get("text") or "", job.get("html") or "", html)
        metrics["id"] = job["id"]
        metrics["stratum"] = stratum(job)
        scored.append(metrics)
    summary = summarize(scored)
    summary["pipeline"] = "chain-decode-rules"
    summary["split"] = split
    by = {}
    for name in ("html_sidecar", "plain_structured", "plain_unstructured"):
        rows = [row for row in scored if row["stratum"] == name]
        part = summarize(rows)
        part["stratum"] = name
        by[name] = part
    summary["by_stratum"] = by
    (RESULTS / f"chain-decode-rules-{split}-summary.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )
    (RESULTS / f"chain-decode-rules-{split}-scores.jsonl").write_text(
        "\n".join(json.dumps(row, ensure_ascii=True) for row in scored) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
