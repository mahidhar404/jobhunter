"""Unescape plain-text entities, then run the existing P0 formatter.

One variable versus P0. Scores against the original stored text.
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from html import unescape
from pathlib import Path

from score_jd import score_job, source_has_structure, summarize

ROOT = Path(__file__).resolve().parent
CORPUS = ROOT / "corpus"
RESULTS = ROOT / "results"


def stratum(job: dict) -> str:
    html = (job.get("html") or "").strip()
    if job.get("html_present") and html:
        return "html_sidecar"
    if source_has_structure(job.get("text") or "", ""):
        return "plain_structured"
    return "plain_unstructured"


def decode_entities(text: str) -> str:
    cur = text or ""
    for _ in range(3):
        nxt = unescape(cur)
        if nxt == cur:
            break
        cur = nxt
    return cur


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
    changed = 0
    for job in jobs:
        text = job.get("text") or ""
        plain = decode_entities(text)
        if plain != text:
            changed += 1
        copy = dict(job)
        copy["text"] = plain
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
        metrics = score_job(job.get("text") or "", job.get("html") or "", outputs[job["id"]])
        metrics["id"] = job["id"]
        metrics["stratum"] = stratum(job)
        scored.append(metrics)
    summary = summarize(scored)
    summary["pipeline"] = "entity-decode"
    summary["split"] = split
    summary["jobs_decoded"] = changed
    by = {}
    for name in ("html_sidecar", "plain_structured", "plain_unstructured"):
        rows = [row for row in scored if row["stratum"] == name]
        part = summarize(rows)
        part["stratum"] = name
        by[name] = part
    summary["by_stratum"] = by
    (RESULTS / f"entity-decode-{split}-summary.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )
    (RESULTS / f"entity-decode-{split}-scores.jsonl").write_text(
        "\n".join(json.dumps(row, ensure_ascii=True) for row in scored) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
