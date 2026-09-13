#!/usr/bin/env python3
"""Wire bytes cost per relevant new job (bytes_wire / relevant_new)."""
from __future__ import annotations

import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "scripts" / "poll_analyze"))

from poll_analyze import load_metrics, print_json  # noqa: E402


def main() -> int:
    metrics = load_metrics()
    bytes_by_source: dict[str, int] = defaultdict(int)
    new_by_source: dict[str, int] = defaultdict(int)

    for row in metrics:
        rtype = row.get("type")
        src = str(row.get("source_id") or row.get("platform") or "unknown")

        if rtype == "request":
            bytes_by_source[src] += int(row.get("bytes_wire") or 0)
        elif rtype == "yield":
            new_by_source[src] += int(row.get("relevant_new") or 0)
        elif rtype == "board":
            plat = str(row.get("platform") or src)
            new_by_source[plat] += int(row.get("relevant_new") or 0)

    sources = sorted(set(bytes_by_source) | set(new_by_source))
    by_source = {}
    total_bytes = 0
    total_new = 0
    for src in sources:
        bw = bytes_by_source.get(src, 0)
        rn = new_by_source.get(src, 0)
        total_bytes += bw
        total_new += rn
        by_source[src] = {
            "bytes_wire": bw,
            "relevant_new": rn,
            "bytes_per_new_job": round(bw / rn, 1) if rn else None,
            "kb_per_new_job": round(bw / rn / 1024, 2) if rn else None,
        }

    out = {
        "bytes_wire_total": total_bytes,
        "relevant_new_total": total_new,
        "bytes_per_new_job_total": round(total_bytes / total_new, 1) if total_new else None,
        "by_source": by_source,
        "note": "Informational — lower is better; zero-yield sources show null.",
    }
    print_json(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
