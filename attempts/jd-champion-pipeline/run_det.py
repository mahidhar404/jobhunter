#!/usr/bin/env python3
"""P0 and P1 on the local corpus. No model calls."""

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "scripts"))
import jd_html  # noqa: E402
from build_corpus import html_to_md  # noqa: E402
from metrics import score_pair, strip_model_text  # noqa: E402

CORPUS = HERE / "corpus"
OUT = HERE / "results"
JS = ROOT / "dashboard" / "static" / "jd_format.js"
BRIDGE = HERE / "format_bridge.js"


def format_batch(texts: list[str]) -> tuple[list[str], float]:
    started = time.perf_counter()
    proc = subprocess.run(
        ["node", str(BRIDGE), str(JS)],
        input=json.dumps(texts),
        text=True,
        capture_output=True,
        check=False,
    )
    elapsed = time.perf_counter() - started
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr[-500:])
    data = json.loads(proc.stdout)
    return [strip_model_text(html_to_md(item)) for item in data], elapsed


def main() -> None:
    files = sorted(CORPUS.glob("s*.json"))
    records = [json.loads(path.read_text(encoding="utf-8")) for path in files]
    rendered, elapsed = format_batch([row["text"] for row in records])
    per = elapsed / max(len(records), 1)
    OUT.mkdir(parents=True, exist_ok=True)
    p0_lines = []
    p1_lines = []
    for row, md0 in zip(records, rendered):
        p1 = md0
        t1 = per
        if row["has_html"] and row.get("html"):
            started = time.perf_counter()
            fragment = jd_html.sanitize_description_html(row["html"])
            p1 = html_to_md(fragment) if fragment else md0
            t1 = time.perf_counter() - started
        for name, md, latency in (("P0", md0, per), ("P1", p1, t1)):
            scored = score_pair(row["text"], md)
            payload = {
                "id": row["id"],
                "pipeline": name,
                "latency_s": round(latency, 6),
                "md": md,
                **{k: scored[k] for k in scored if k != "banned"},
                "banned": scored["banned"],
            }
            (p0_lines if name == "P0" else p1_lines).append(payload)
    (OUT / "P0.jsonl").write_text(
        "\n".join(json.dumps(row, ensure_ascii=False) for row in p0_lines) + "\n",
        encoding="utf-8",
    )
    (OUT / "P1.jsonl").write_text(
        "\n".join(json.dumps(row, ensure_ascii=False) for row in p1_lines) + "\n",
        encoding="utf-8",
    )
    slim = []
    by_id = {row["id"]: row for row in p1_lines}
    for row in records:
        slim.append(
            {
                "id": row["id"],
                "text": row["text"],
                "p1": by_id[row["id"]]["md"],
                "has_html": row["has_html"],
            }
        )
    (OUT / "llm_input.jsonl").write_text(
        "\n".join(json.dumps(row, ensure_ascii=False) for row in slim) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({"n": len(records), "p0_s": round(elapsed, 3)}))


if __name__ == "__main__":
    main()
