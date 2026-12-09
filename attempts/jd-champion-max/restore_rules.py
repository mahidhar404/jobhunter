"""P0 plus source lines that are only dashes or equals.

One variable: copy `^[-=]{3,}$` lines back when renderMarkdown dropped them.
Dev is the selection split. Test runs only if dev beats P0.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

from score_jd import score_job, summarize

ROOT = Path(__file__).resolve().parent
CORPUS = ROOT / "corpus"
RESULTS = ROOT / "results"
RULE = re.compile(r"^[-=]{3,}$")


def p0_outputs(split: str) -> dict[str, str]:
    proc = subprocess.run(
        ["node", str(ROOT / "run_det.js"), "p0", str(CORPUS / f"{split}.jsonl")],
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


def restore(source: str, html: str) -> str:
    visible = re.sub(r"<[^>]+>", " ", html or "")
    extra = []
    for line in (source or "").splitlines():
        token = line.strip()
        if RULE.fullmatch(token) and token not in visible:
            extra.append(f'<p class="jd-p">{token}</p>')
            visible += " " + token
    if not extra:
        return html or ""
    return (html or "") + "".join(extra)


def main() -> None:
    split = sys.argv[1] if len(sys.argv) > 1 else "dev"
    if split not in {"dev", "test", "train"}:
        print("split must be dev, test, or train", file=sys.stderr)
        sys.exit(2)
    jobs = [json.loads(line) for line in (CORPUS / f"{split}.jsonl").read_text().splitlines() if line.strip()]
    base = p0_outputs(split)
    scored = []
    restored_n = 0
    for job in jobs:
        raw = base[job["id"]]
        html = restore(job.get("text") or "", raw)
        if html != raw:
            restored_n += 1
        metrics = score_job(job.get("text") or "", job.get("html") or "", html)
        metrics["id"] = job["id"]
        metrics["source"] = job.get("source", "")
        scored.append(metrics)
    summary = summarize(scored)
    summary["pipeline"] = "restore-rules"
    summary["split"] = split
    summary["jobs_restored"] = restored_n
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / f"restore-rules-{split}-summary.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )
    (RESULTS / f"restore-rules-{split}-scores.jsonl").write_text(
        "\n".join(json.dumps(row, ensure_ascii=True) for row in scored) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
