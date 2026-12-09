"""Read-only length probe for Pi jobs.db + jd_full/jd_html sidecars.

Run on the Pi:
  python3 - < measure_lengths.py
Prints one JSON object. Does not write the Pi tree and does not print JD text.
"""
from __future__ import annotations

import json
import os
import sqlite3
from collections import Counter
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path("/home/yoges/job-hunter-staging")
DB = ROOT / "data" / "jobs.db"
RES = ROOT / "resumes"

HOST_PLATFORM = (
    ("greenhouse.io", "greenhouse"),
    ("lever.co", "lever"),
    ("ashbyhq.com", "ashby"),
    ("smartrecruiters.com", "smartrecruiters"),
    ("myworkdayjobs.com", "workday"),
    ("jobvite.com", "jobvite"),
    ("icims.com", "icims"),
    ("jazz.co", "jazzhr"),
    ("applytojob.com", "jazzhr"),
    ("workable.com", "workable"),
    ("teamtailor.com", "teamtailor"),
    ("bamboohr.com", "bamboohr"),
    ("pinpoint.com", "pinpoint"),
    ("rippling.com", "rippling"),
    ("recruitee.com", "recruitee"),
    ("personio.", "personio"),
    ("breezy.hr", "breezy"),
    ("jobicy.com", "jobicy"),
    ("internshala.com", "internshala"),
    ("expresskaam.com", "expresskaam"),
    ("remoteok.com", "remoteok"),
    ("linkedin.com", "linkedin"),
    ("indeed.com", "indeed"),
    ("builtin.com", "builtin"),
    ("adzuna.com", "adzuna"),
    ("himalayas.app", "himalayas"),
)


def bucket(n: int) -> str:
    if n <= 0:
        return "0"
    if n < 200:
        return "1-199"
    if n < 400:
        return "200-399"
    if n <= 1500:
        return "400-1500"
    if n <= 4000:
        return "1501-4000"
    if n <= 8000:
        return "4001-8000"
    return "8001+"


def platform_of(url: str, source: str) -> str:
    host = ""
    try:
        host = (urlparse(url).hostname or "").lower()
    except Exception:
        host = ""
    for needle, name in HOST_PLATFORM:
        if needle in host:
            return name
    src = (source or "").strip().lower()
    return src or "unknown"


def main() -> None:
    payload_buckets: Counter[str] = Counter()
    full_buckets: Counter[str] = Counter()
    src_counts: Counter[str] = Counter()
    plat_counts: Counter[str] = Counter()
    plat_full: Counter[str] = Counter()
    plat_html: Counter[str] = Counter()
    trunc_marker = 0
    payload_gt_1500 = 0
    full_gt_1500 = 0
    full_n = 0
    html_n = 0
    both_n = 0
    rows = 0
    full_missing_db = 0

    full_bytes: dict[str, int] = {}
    html_bytes: dict[str, int] = {}
    with os.scandir(RES) as it:
        for ent in it:
            if not ent.is_dir(follow_symlinks=False):
                continue
            base = ent.path
            name = ent.name
            fp = os.path.join(base, "jd_full.txt")
            hp = os.path.join(base, "jd_html.txt")
            try:
                if os.path.isfile(fp):
                    full_bytes[name] = os.path.getsize(fp)
            except OSError:
                pass
            try:
                if os.path.isfile(hp):
                    html_bytes[name] = os.path.getsize(hp)
            except OSError:
                pass

    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    sql = (
        "SELECT id, coalesce(source,''), "
        "length(coalesce(json_extract(payload_json, '$.job_description'), '')), "
        "instr(coalesce(json_extract(payload_json, '$.job_description'), ''), 'jd_full.txt'), "
        "coalesce(json_extract(payload_json, '$.job_url'), ''), "
        "coalesce(json_extract(payload_json, '$.source_url'), ''), "
        "coalesce(json_extract(payload_json, '$.apply_url'), '') "
        "FROM jobs"
    )
    seen: set[str] = set()
    index_path = os.environ.get("JD_INDEX_PATH", "")
    index_f = open(index_path, "w", encoding="utf-8") if index_path else None
    try:
        for jid, source, jdlen, marker, job_url, source_url, apply_url in con.execute(sql):
            rows += 1
            jid = jid or ""
            seen.add(jid)
            jdlen = int(jdlen or 0)
            source = (source or "").strip().lower() or "(blank)"
            url = job_url or source_url or apply_url or ""
            plat = platform_of(url, source)
            src_counts[source] += 1
            plat_counts[plat] += 1
            payload_buckets[bucket(jdlen)] += 1
            if jdlen > 1500:
                payload_gt_1500 += 1
            if marker:
                trunc_marker += 1
            fb = full_bytes.get(jid, 0)
            hb = html_bytes.get(jid, 0)
            if fb:
                full_n += 1
                full_buckets[bucket(fb)] += 1
                plat_full[plat] += 1
                if fb > 1500:
                    full_gt_1500 += 1
            if hb:
                html_n += 1
                plat_html[plat] += 1
            if fb and hb:
                both_n += 1
            if index_f and (fb >= 80 or jdlen >= 80):
                index_f.write(
                    json.dumps(
                        {
                            "id": jid,
                            "source": source,
                            "platform": plat,
                            "payload_len": jdlen,
                            "full_bytes": fb,
                            "html_bytes": hb,
                            "trunc": 1 if marker else 0,
                        },
                        ensure_ascii=True,
                    )
                    + "\n"
                )
    finally:
        if index_f:
            index_f.close()
        con.close()

    for jid in full_bytes:
        if jid not in seen:
            full_missing_db += 1

    summary = {
        "rows": rows,
        "payload_buckets": dict(payload_buckets),
        "payload_gt_1500": payload_gt_1500,
        "trunc_marker_rows": trunc_marker,
        "jd_full_files": len(full_bytes),
        "jd_full_matched_db": full_n,
        "jd_full_missing_db": full_missing_db,
        "jd_html_files": len(html_bytes),
        "jd_html_matched_db": html_n,
        "both_full_and_html": both_n,
        "full_buckets_bytes": dict(full_buckets),
        "full_gt_1500_bytes": full_gt_1500,
        "full_gt_1500_share": (full_gt_1500 / full_n) if full_n else 0,
        "sources": src_counts.most_common(),
        "platforms": plat_counts.most_common(),
        "platforms_with_jd_full": plat_full.most_common(),
        "platforms_with_jd_html": plat_html.most_common(),
    }
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
