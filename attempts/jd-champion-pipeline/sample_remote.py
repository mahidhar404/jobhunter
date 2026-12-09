#!/usr/bin/env python3
"""Read-only JD sample. Prefer resumes/<id>/jd_full.txt over the 500-char preview."""

from __future__ import annotations

import hashlib
import json
import os
import random
import re
import sqlite3
import sys

DB = "file:/home/yoges/job-hunter-staging/data/jobs.db?mode=ro"
RES = "/home/yoges/job-hunter-staging/resumes"

QUOTA = {
    "greenhouse": 16,
    "lever": 12,
    "ashby": 12,
    "linkedin": 16,
    "adzuna": 14,
    "indeed": 14,
    "builtin": 8,
    "smartrecruiters": 6,
    "himalayas": 6,
    "jazzhr": 5,
    "bamboohr": 4,
    "workable": 4,
    "breezy": 3,
    "rippling": 3,
    "pinpoint": 3,
    "teamtailor": 3,
    "personio": 2,
    "recruitee": 2,
    "internshala": 4,
    "expresskaam": 3,
    "jobicy": 3,
    "recovered": 4,
    "remoteok": 2,
    "rss_feeds": 2,
}

EMAIL = re.compile(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}")
PHONE = re.compile(
    r"(?:\+?\d{1,3}[\s.\-]?)?(?:\(?\d{3}\)?[\s.\-]?)?\d{3}[\s.\-]\d{4}\b"
)
PHONE_IN = re.compile(r"(?:\+91[\s\-]?)?\b[6-9]\d{9}\b")
LI = re.compile(r"https?://(?:[\w.]+\.)?linkedin\.com/in/[^\s)>\]]+", re.I)
CONTACT = re.compile(
    r"\b((?:Contact|Recruiter|Hiring Manager|Posted by|Sourced by|Reach out to)\s*[:\-])\s*[A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2}"
)
STRUCT = re.compile(r"<(?:p|ul|ol|li|h[1-4]|table|br|div)\b", re.I)
PREVIEW = re.compile(r"\s*…?\s*\[full text in resumes/<id>/jd_full\.txt\]\s*$")


def anon(text: str) -> str:
    text = EMAIL.sub("[email]", text)
    text = LI.sub("[profile]", text)
    text = PHONE.sub("[phone]", text)
    text = PHONE_IN.sub("[phone]", text)
    text = CONTACT.sub(r"\1 [name]", text)
    return text


def cap(text: str, limit: int) -> str:
    text = text.strip()
    if len(text) <= limit:
        return text
    cut = text[:limit]
    space = cut.rfind(" ")
    if space > int(limit * 0.8):
        cut = cut[:space]
    return cut


def read_file(path: str, limit: int) -> str:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            return handle.read(limit)
    except OSError:
        return ""


def sidecar_index() -> tuple[dict[str, int], dict[str, int]]:
    full, html = {}, {}
    with os.scandir(RES) as scan:
        for ent in scan:
            if not ent.is_dir(follow_symlinks=False):
                continue
            jid = ent.name
            if "/" in jid or ".." in jid:
                continue
            full_path = os.path.join(ent.path, "jd_full.txt")
            html_path = os.path.join(ent.path, "jd_html.txt")
            try:
                if os.path.isfile(full_path):
                    full[jid] = os.path.getsize(full_path)
            except OSError:
                pass
            try:
                if os.path.isfile(html_path):
                    html[jid] = os.path.getsize(html_path)
            except OSError:
                pass
    return full, html


def lookup(con: sqlite3.Connection, ids: list[str]) -> dict[str, tuple]:
    found = {}
    for start in range(0, len(ids), 400):
        chunk = ids[start : start + 400]
        marks = ",".join("?" for _ in chunk)
        for row in con.execute(
            f"SELECT id, coalesce(source,''), coalesce(company,''), coalesce(title,'') "
            f"FROM jobs WHERE id IN ({marks})",
            chunk,
        ):
            found[str(row[0])] = row
    return found


def record(jid: str, source: str, company: str, title: str, text: str, html: str, origin: str) -> dict:
    return {
        "source": source or "recovered",
        "company": cap(anon(company), 120),
        "title": cap(anon(title), 160),
        "text": cap(anon(PREVIEW.sub("", text)), 3200),
        "html": cap(anon(html), 6000) if html else "",
        "orig_len": len(text),
        "key": hashlib.sha256(jid.encode("utf-8")).hexdigest()[:12],
        "text_origin": origin,
    }


def diversify(cands: list[dict], n: int) -> list[dict]:
    def bucket(item: dict) -> tuple:
        length = item["orig_len"]
        band = "s" if length < 500 else "m" if length < 1800 else "l" if length < 4000 else "x"
        wall = "w" if item["text"].count("\n") < 3 and length > 700 else "n"
        return (band, wall, "h" if item["html"] else "p")

    groups: dict[tuple, list] = {}
    for item in cands:
        groups.setdefault(bucket(item), []).append(item)
    chosen = []
    keys = list(groups)
    random.shuffle(keys)
    while len(chosen) < n and any(groups.values()):
        for key in keys:
            group = groups.get(key) or []
            if group:
                chosen.append(group.pop())
                if len(chosen) >= n:
                    break
    return chosen


def main() -> None:
    random.seed(20261202)
    full_sizes, html_sizes = sidecar_index()
    con = sqlite3.connect(DB, uri=True)
    meta = lookup(con, list(full_sizes))
    by_source: dict[str, list[str]] = {}
    for jid in full_sizes:
        row = meta.get(jid)
        source = row[1] if row else "recovered"
        by_source.setdefault(source, []).append(jid)
    print(
        json.dumps(
            {
                "jd_full": len(full_sizes),
                "jd_html": len(html_sizes),
                "sources_with_full": {k: len(v) for k, v in sorted(by_source.items(), key=lambda kv: -len(kv[1]))[:30]},
            }
        ),
        file=sys.stderr,
    )
    picked = []
    used = set()
    for source, n in QUOTA.items():
        ids = list(by_source.get(source) or [])
        random.shuffle(ids)
        cands = []
        for jid in ids[: max(n * 8, 24)]:
            row = meta.get(jid)
            if not row:
                continue
            text = read_file(os.path.join(RES, jid, "jd_full.txt"), 20000)
            if len(text.strip()) < 80:
                continue
            html = ""
            if jid in html_sizes:
                html = read_file(os.path.join(RES, jid, "jd_html.txt"), 12000)
            if not html and STRUCT.search(text):
                html = text[:12000]
            cands.append(record(jid, source, row[2], row[3], text, html, "jd_full"))
            used.add(jid)
        chosen = diversify(cands, n)
        if len(chosen) < n:
            rows = con.execute(
                "SELECT id, coalesce(company,''), coalesce(title,''), payload_json "
                "FROM jobs WHERE source=? ORDER BY RANDOM() LIMIT ?",
                (source, (n - len(chosen)) * 6),
            ).fetchall()
            for jid, company, title, payload_json in rows:
                if str(jid) in used:
                    continue
                try:
                    payload = json.loads(payload_json or "{}")
                except json.JSONDecodeError:
                    continue
                raw = payload.get("job_description") or ""
                if not isinstance(raw, str):
                    continue
                raw = PREVIEW.sub("", raw).strip()
                if len(raw) < 80:
                    continue
                html = ""
                if str(jid) in html_sizes:
                    html = read_file(os.path.join(RES, str(jid), "jd_html.txt"), 12000)
                chosen.append(record(str(jid), source, company, title, raw, html, "payload_preview"))
                if len(chosen) >= n:
                    break
        picked.extend(chosen[:n])
    print(json.dumps({"kept": len(picked), "full": sum(1 for p in picked if p["text_origin"] == "jd_full")}), file=sys.stderr)
    for obj in picked:
        sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
