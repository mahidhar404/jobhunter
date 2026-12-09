#!/usr/bin/env python3
"""Freeze a stratified JD corpus for skills extraction.

Reads the existing jd-champion pool (itself a read-only Pi jd_full.txt sample).
Does not write jobs.json, jobs.db, or the Pi. Redacts emails and phone numbers.
Split is assigned before any skill lexicon is fit.
"""
from __future__ import annotations

import hashlib
import json
import random
import re
from collections import Counter, defaultdict
from pathlib import Path

POOL = Path("/Users/job/Projects/job-hunter/attempts/jd-champion-max/corpus/pool.jsonl")
OUT = Path("/Users/job/Projects/job-hunter/attempts/skills-extract-champion/corpus")
SEED = 20261203
TARGET = 300

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(
    r"(?<!\d)(?:\+?\d{1,3}[\s.\-]?)?(?:\(\d{3}\)|\d{3})[\s.\-]\d{3}[\s.\-]\d{4}(?!\d)"
)
HEADING_RE = re.compile(
    r"\b(requirements|qualifications|responsibilities|"
    r"what you(?:'|’)ll (?:bring|need|do)|tech(?:nical)? stack|"
    r"must[- ]have|nice to have|required skills|preferred qualifications|"
    r"basic qualifications|minimum qualifications)\b",
    re.I,
)
GLUED_RE = re.compile(
    r"[a-z,;:]\s+(?:Requirements|Qualifications|Responsibilities|"
    r"Minimum Qualifications|Basic Qualifications)\b"
)
AMAZON_RE = re.compile(
    r"Leadership Principles|Bias for Action|Are Right, A Lot|Customer Obsession|Dive Deep",
    re.I,
)
PROXY = (
    "python", "sql", "java", "javascript", "typescript", "scala", "spark", "aws",
    "azure", "gcp", "docker", "kubernetes", "pytorch", "tensorflow", "tableau",
    "excel", "hadoop", "kafka", "airflow", "snowflake", "react", "pandas", "numpy",
    "linux", "git",
)
REPAIR_ISSUES = (
    "wall_of_text",
    "html_lists",
    "very_short",
    "very_long",
    "non_english_mix",
    "glued_requirements",
    "no_skills_heading",
    "amazon_style",
    "skill_dense_proxy",
    "skill_sparse_proxy",
)


def redact(text: str) -> str:
    text = EMAIL_RE.sub("[redacted-email]", text)
    text = PHONE_RE.sub("[redacted-phone]", text)
    return text


def proxy_count(text: str) -> int:
    low = text.lower()
    n = 0
    for word in PROXY:
        if re.search(r"(?<![a-z0-9])" + re.escape(word) + r"(?![a-z0-9])", low):
            n += 1
    return n


def issue_flags(text: str, html: str, company: str) -> list[str]:
    flags = []
    n = len(text)
    newlines = text.count("\n")
    if n > 1500 and newlines <= 2:
        flags.append("wall_of_text")
    if n < 500:
        flags.append("very_short")
    if n > 8000:
        flags.append("very_long")
    if html and "<li" in html.lower():
        flags.append("html_lists")
    latin = re.findall(r"[A-Za-z]", text)
    other_letters = [c for c in text if ord(c) > 127 and c.isalpha()]
    total_letters = len(latin) + len(other_letters)
    if total_letters >= 80 and len(other_letters) / total_letters >= 0.08:
        flags.append("non_english_mix")
    if GLUED_RE.search(text) and newlines <= 5:
        flags.append("glued_requirements")
    if not HEADING_RE.search(text):
        flags.append("no_skills_heading")
    if re.search(r"amazon", company or "", re.I) or AMAZON_RE.search(text):
        flags.append("amazon_style")
    pc = proxy_count(text)
    if pc >= 8:
        flags.append("skill_dense_proxy")
    if pc <= 1 and n > 800:
        flags.append("skill_sparse_proxy")
    return flags


def load_pool() -> list[dict]:
    rows = []
    seen = set()
    with POOL.open(encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            raw = json.loads(line)
            jid = str(raw.get("id") or "").strip()
            text = redact(str(raw.get("text") or ""))
            if not jid or not text or jid in seen:
                continue
            seen.add(jid)
            html = str(raw.get("html") or "")
            company = str(raw.get("company") or "")
            rows.append(
                {
                    "id": jid,
                    "source": str(raw.get("source") or "unknown").strip().lower() or "unknown",
                    "title": str(raw.get("title") or ""),
                    "company": company,
                    "length_bin": str(raw.get("length_bin") or ""),
                    "n_chars": len(text),
                    "issues": issue_flags(text, html, company),
                    "text": text,
                }
            )
    return rows


def allocate(by_source: dict[str, list[dict]]) -> dict[str, int]:
    sources = sorted(by_source)
    total = sum(len(by_source[s]) for s in sources)
    raw = {s: TARGET * len(by_source[s]) / total for s in sources}
    floors = {s: min(len(by_source[s]), int(raw[s])) for s in sources}
    for s in sources:
        if floors[s] == 0 and by_source[s]:
            floors[s] = 1
    need = TARGET - sum(floors.values())
    order = sorted(sources, key=lambda s: (raw[s] - int(raw[s])), reverse=True)
    guard = 0
    while need > 0 and guard < 10000:
        guard += 1
        moved = False
        for s in order:
            if need <= 0:
                break
            if floors[s] < len(by_source[s]):
                floors[s] += 1
                need -= 1
                moved = True
        if not moved:
            break
    guard = 0
    while need < 0 and guard < 10000:
        guard += 1
        moved = False
        for s in reversed(order):
            if need >= 0:
                break
            if floors[s] > 1:
                floors[s] -= 1
                need += 1
                moved = True
        if not moved:
            break
    return floors


def split_source(items: list[dict]) -> dict[str, list[dict]]:
    n = len(items)
    if n <= 1:
        return {"train": list(items), "dev": [], "test": []}
    if n == 2:
        return {"test": [items[0]], "dev": [], "train": [items[1]]}
    if n == 3:
        return {"test": [items[0]], "dev": [items[1]], "train": [items[2]]}
    n_test = max(1, round(n * 0.20))
    n_dev = max(1, round(n * 0.20))
    if n_test + n_dev >= n:
        n_test = max(1, n // 5)
        n_dev = max(1, n // 5)
    return {
        "test": items[:n_test],
        "dev": items[n_test : n_test + n_dev],
        "train": items[n_test + n_dev :],
    }


def repair(splits: dict[str, list[dict]]) -> list[dict]:
    """Move one train row into test when an issue is missing from test."""
    moves = []
    for issue in REPAIR_ISSUES:
        test_n = sum(1 for row in splits["test"] if issue in row["issues"])
        if test_n > 0:
            continue
        donor = next((row for row in splits["train"] if issue in row["issues"]), None)
        if donor is None:
            continue
        splits["train"].remove(donor)
        splits["test"].append(donor)
        moves.append({"issue": issue, "id": donor["id"], "source": donor["source"]})
    return moves


def counts(rows: list[dict], key: str) -> list[list]:
    c = Counter()
    if key == "source":
        for row in rows:
            c[row["source"]] += 1
    else:
        for row in rows:
            for flag in row["issues"]:
                c[flag] += 1
    return sorted(c.items(), key=lambda kv: (-kv[1], kv[0]))


def main() -> None:
    rng = random.Random(SEED)
    pool = load_pool()
    by_source: dict[str, list[dict]] = defaultdict(list)
    for row in pool:
        by_source[row["source"]].append(row)
    for rows in by_source.values():
        rng.shuffle(rows)
    quotas = allocate(by_source)
    picked: list[dict] = []
    for source, n in sorted(quotas.items()):
        picked.extend(by_source[source][:n])
    by_picked: dict[str, list[dict]] = defaultdict(list)
    for row in picked:
        by_picked[row["source"]].append(row)
    splits = {"train": [], "dev": [], "test": []}
    for source in sorted(by_picked):
        part = split_source(by_picked[source])
        for name in splits:
            splits[name].extend(part[name])
    moves = repair(splits)
    OUT.mkdir(parents=True, exist_ok=True)
    id_hash = {}
    for name, rows in splits.items():
        rows.sort(key=lambda r: r["id"])
        path = OUT / f"{name}.jsonl"
        with path.open("w", encoding="utf-8") as handle:
            for row in rows:
                handle.write(json.dumps(row, ensure_ascii=False) + "\n")
        blob = "\n".join(row["id"] for row in rows).encode("utf-8")
        id_hash[name] = hashlib.sha256(blob).hexdigest()
    stats = {
        "seed": SEED,
        "target": TARGET,
        "pool_n": len(pool),
        "corpus_n": sum(len(v) for v in splits.values()),
        "source_pool": len(by_source),
        "leakage_rule": (
            "Split and issue tags assigned before skill lexicon fitting. "
            "Extra lexicon and thresholds may use train and dev only. "
            "Test gold is scored, not used to add patterns."
        ),
        "splits": {name: len(rows) for name, rows in splits.items()},
        "id_sha256": id_hash,
        "repair_moves_test": moves,
        "sources": counts(picked, "source"),
        "issues": counts(picked, "issues"),
        "issues_test": counts(splits["test"], "issues"),
        "issues_dev": counts(splits["dev"], "issues"),
        "issues_train": counts(splits["train"], "issues"),
        "source_test": counts(splits["test"], "source"),
        "redaction": "emails and NANP-like phone numbers replaced; no applicant profile fields",
        "text_origin": "jd-champion-max pool text field, which was read from Pi resumes/<id>/jd_full.txt",
    }
    (OUT / "split_stats.json").write_text(json.dumps(stats, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: stats[k] for k in ("pool_n", "corpus_n", "splits", "repair_moves_test")}, indent=2))


if __name__ == "__main__":
    main()
