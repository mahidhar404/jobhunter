"""Read-only stratified JD pool from the Pi. Prints JSONL on stdout.

Seed 20261202. Does not write the Pi tree. Public posting text only.
"""
from __future__ import annotations

import json
import os
import random
import re
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path("/home/yoges/job-hunter-staging")
DB = ROOT / "data" / "jobs.db"
RES = ROOT / "resumes"
SEED = 20261202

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

BLOCK_RE = re.compile(
    r"(sign\s*in\s+to\s+(?:view|continue|apply|see|access)"
    r"|please\s+(?:sign|log)\s*in\s+to"
    r"|enable javascript"
    r"|just a moment"
    r"|attention required)",
    re.I,
)
TABLE_RE = re.compile(r"<table\b", re.I)
NESTED_RE = re.compile(r"<li\b[^>]*>[^<]{0,80}<ul\b", re.I)
EMOJI_RE = re.compile(
    r"[\U0001F300-\U0001FAFF\u2600-\u27BF\u2190-\u21FF]"
)


def platform_of(url: str, source: str) -> str:
    host = ""
    try:
        host = (urlparse(url).hostname or "").lower()
    except Exception:
        host = ""
    for needle, name in HOST_PLATFORM:
        if needle in host:
            return name
    return (source or "").strip().lower() or "unknown"


def length_bin(n: int) -> str:
    if n < 400:
        return "short"
    if n <= 1500:
        return "mid"
    if n <= 4000:
        return "typ"
    if n <= 8000:
        return "long"
    return "xlong"


def read_text(path: str, limit: int = 200_000) -> str:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return f.read(limit)
    except OSError:
        return ""


def usable_text(text: str) -> bool:
    t = (text or "").strip()
    if len(t) < 40:
        return False
    if len(t) < 900 and BLOCK_RE.search(t):
        return False
    return True


def pick_stratified(rows: list[dict], rng: random.Random, html_per: int, plain_per: int) -> list[dict]:
    html_rows = [r for r in rows if r["html_bytes"] > 0]
    plain_rows = [r for r in rows if r["html_bytes"] <= 0]
    picked: list[dict] = []
    seen: set[str] = set()

    def take(group: list[dict], per_bin: int) -> None:
        bins: dict[str, list[dict]] = defaultdict(list)
        for r in group:
            bins[r["bin"]].append(r)
        for name in ("short", "mid", "typ", "long", "xlong"):
            bucket = bins.get(name, [])
            rng.shuffle(bucket)
            for r in bucket[:per_bin]:
                if r["id"] not in seen:
                    picked.append(r)
                    seen.add(r["id"])

    take(html_rows, html_per)
    take(plain_rows, plain_per)
    if len(picked) < 12:
        rest = [r for r in rows if r["id"] not in seen]
        rng.shuffle(rest)
        for r in rest:
            if len(picked) >= 12:
                break
            picked.append(r)
            seen.add(r["id"])
    return picked


def main() -> None:
    rng = random.Random(SEED)
    full_bytes: dict[str, int] = {}
    html_bytes: dict[str, int] = {}
    with os.scandir(RES) as it:
        for ent in it:
            if not ent.is_dir(follow_symlinks=False):
                continue
            jid = ent.name
            fp = os.path.join(ent.path, "jd_full.txt")
            hp = os.path.join(ent.path, "jd_html.txt")
            try:
                if os.path.isfile(fp):
                    full_bytes[jid] = os.path.getsize(fp)
            except OSError:
                pass
            try:
                if os.path.isfile(hp):
                    html_bytes[jid] = os.path.getsize(hp)
            except OSError:
                pass

    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    sql = (
        "SELECT id, coalesce(source,''), coalesce(title,''), coalesce(company,''), "
        "length(coalesce(json_extract(payload_json, '$.job_description'), '')), "
        "coalesce(json_extract(payload_json, '$.job_url'), ''), "
        "coalesce(json_extract(payload_json, '$.source_url'), ''), "
        "coalesce(json_extract(payload_json, '$.apply_url'), '') "
        "FROM jobs"
    )
    by_source: dict[str, list[dict]] = defaultdict(list)
    by_platform_extra: dict[str, list[dict]] = defaultdict(list)
    for jid, source, title, company, jdlen, job_url, source_url, apply_url in con.execute(sql):
        fb = full_bytes.get(jid or "", 0)
        if fb < 40:
            continue
        source_n = (source or "").strip().lower() or "(blank)"
        url = job_url or source_url or apply_url or ""
        plat = platform_of(url, source_n)
        row = {
            "id": jid,
            "source": source_n,
            "platform": plat,
            "title": title or "",
            "company": company or "",
            "payload_len": int(jdlen or 0),
            "full_bytes": fb,
            "html_bytes": html_bytes.get(jid, 0),
            "bin": length_bin(fb),
        }
        by_source[source_n].append(row)
        if plat != source_n and plat in {"workday", "icims", "jobvite"}:
            by_platform_extra[plat].append(row)
    con.close()

    selected: list[dict] = []
    seen: set[str] = set()

    def add(rows: list[dict]) -> None:
        for r in rows:
            if r["id"] in seen:
                continue
            selected.append(r)
            seen.add(r["id"])

    for source, rows in sorted(by_source.items()):
        if len(rows) <= 14:
            add(rows)
        else:
            add(pick_stratified(rows, rng, html_per=2, plain_per=3))

    for plat, rows in sorted(by_platform_extra.items()):
        rng.shuffle(rows)
        add(rows[:8])

    # Rare HTML structures from sidecars not already selected.
    rare_table: list[str] = []
    rare_nested: list[str] = []
    for jid, hb in html_bytes.items():
        if jid in seen or hb < 40:
            continue
        frag = read_text(os.path.join(RES, jid, "jd_html.txt"), 80_000)
        if not frag:
            continue
        if len(rare_table) < 12 and TABLE_RE.search(frag):
            rare_table.append(jid)
        elif len(rare_nested) < 12 and NESTED_RE.search(frag):
            rare_nested.append(jid)
        if len(rare_table) >= 12 and len(rare_nested) >= 12:
            break

    meta = {r["id"]: r for r in selected}
    # Attach rare ids if we can find their SQL row fields from a small lookup.
    need = [j for j in rare_table + rare_nested if j not in seen and j in full_bytes]
    if need:
        con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
        qmarks = ",".join("?" for _ in need)
        sql2 = (
            "SELECT id, coalesce(source,''), coalesce(title,''), coalesce(company,''), "
            "length(coalesce(json_extract(payload_json, '$.job_description'), '')), "
            "coalesce(json_extract(payload_json, '$.job_url'), ''), "
            "coalesce(json_extract(payload_json, '$.source_url'), ''), "
            "coalesce(json_extract(payload_json, '$.apply_url'), '') "
            f"FROM jobs WHERE id IN ({qmarks})"
        )
        for jid, source, title, company, jdlen, job_url, source_url, apply_url in con.execute(sql2, need):
            source_n = (source or "").strip().lower() or "(blank)"
            url = job_url or source_url or apply_url or ""
            meta[jid] = {
                "id": jid,
                "source": source_n,
                "platform": platform_of(url, source_n),
                "title": title or "",
                "company": company or "",
                "payload_len": int(jdlen or 0),
                "full_bytes": full_bytes.get(jid, 0),
                "html_bytes": html_bytes.get(jid, 0),
                "bin": length_bin(full_bytes.get(jid, 0)),
                "rare": "table" if jid in rare_table else "nested",
            }
            seen.add(jid)
        con.close()

    # Emoji / non-ascii hunt on a shuffled slice of jd_full not yet selected.
    hunt_ids = [j for j in full_bytes if j not in seen and full_bytes[j] >= 80]
    rng.shuffle(hunt_ids)
    emoji_ids: list[str] = []
    for jid in hunt_ids[:4000]:
        text = read_text(os.path.join(RES, jid, "jd_full.txt"), 20_000)
        if EMOJI_RE.search(text):
            emoji_ids.append(jid)
            if len(emoji_ids) >= 15:
                break
    if emoji_ids:
        con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
        qmarks = ",".join("?" for _ in emoji_ids)
        sql3 = (
            "SELECT id, coalesce(source,''), coalesce(title,''), coalesce(company,''), "
            "length(coalesce(json_extract(payload_json, '$.job_description'), '')), "
            "coalesce(json_extract(payload_json, '$.job_url'), ''), "
            "coalesce(json_extract(payload_json, '$.source_url'), ''), "
            "coalesce(json_extract(payload_json, '$.apply_url'), '') "
            f"FROM jobs WHERE id IN ({qmarks})"
        )
        for jid, source, title, company, jdlen, job_url, source_url, apply_url in con.execute(sql3, emoji_ids):
            source_n = (source or "").strip().lower() or "(blank)"
            url = job_url or source_url or apply_url or ""
            meta[jid] = {
                "id": jid,
                "source": source_n,
                "platform": platform_of(url, source_n),
                "title": title or "",
                "company": company or "",
                "payload_len": int(jdlen or 0),
                "full_bytes": full_bytes.get(jid, 0),
                "html_bytes": html_bytes.get(jid, 0),
                "bin": length_bin(full_bytes.get(jid, 0)),
                "rare": "emoji",
            }
        con.close()

    print(
        json.dumps(
            {
                "pool_ids": len(meta),
                "sources": len({r["source"] for r in meta.values()}),
                "rare_table": len(rare_table),
                "rare_nested": len(rare_nested),
                "emoji": len(emoji_ids),
            }
        ),
        file=sys.stderr,
    )

    kept = 0
    for jid, row in meta.items():
        text = read_text(os.path.join(RES, jid, "jd_full.txt"), 200_000)
        if not usable_text(text):
            continue
        html = ""
        if row["html_bytes"] > 0:
            html = read_text(os.path.join(RES, jid, "jd_html.txt"), 80_000)
        out = {
            "id": jid,
            "source": row["source"],
            "platform": row["platform"],
            "title": row["title"][:180],
            "company": row["company"][:120],
            "payload_len": row["payload_len"],
            "full_bytes": row["full_bytes"],
            "full_chars": len(text),
            "html_bytes": row["html_bytes"],
            "html_present": bool(html.strip()),
            "length_bin": row["bin"],
            "text": text,
            "html": html,
        }
        sys.stdout.write(json.dumps(out, ensure_ascii=True) + "\n")
        kept += 1
    print(json.dumps({"kept": kept}), file=sys.stderr)


if __name__ == "__main__":
    main()
