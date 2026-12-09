"""Tag the Pi pool and freeze a stratified train/dev/test split.

Seed 20261202. Run before any formatter or model output is read.
Leakage: test ids are assigned here and must not be used to choose prompts,
exemplars, thresholds, or models. Exemplars come from train only.
"""
from __future__ import annotations

import json
import random
import re
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent
POOL = ROOT / "corpus" / "pool.jsonl"
CORPUS = ROOT / "corpus"
SEED = 20261202

EMOJI_RE = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF\u2190-\u21FF✓✔★►▪]")
ENTITY_CHAR_RE = re.compile(r"&(?:amp|nbsp|lt|gt|quot|apos|#\d+|#x[0-9a-fA-F]+);|\u00a0")
HEADING_WORD_RE = re.compile(
    r"(?i)^(responsibilit\w*|requirements?|qualifications?|benefits|about the (?:role|team|job|company)|"
    r"what you.?ll (?:do|bring)|what you will|minimum qualifications?|preferred qualifications?|"
    r"basic qualifications?|nice to have|who we are|who you are|the opportunity|duties|must have|"
    r"key responsibilities|equal opportunity(?: employer)?|we offer|compensation)\b"
)
BULLET_RE = re.compile(r"(?m)^\s*(?:[-*•●]|\d{1,2}[.)])\s+\S")
SALARY_EEO_RE = re.compile(
    r"(?i)(\$\s?\d|\b\d[\d,]*\s*(?:lpa|per annum|per year|/yr|a year)\b|"
    r"equal opportunity|eoe\b|veteran status|without regard to|affirmative action|"
    r"salary range|base pay|compensation range)"
)
NON_LATIN_RE = re.compile(r"[\u0900-\u097F\u4e00-\u9fff\u0600-\u06FF\u0400-\u04FF]")
ES_FR_DE = re.compile(
    r"(?i)\b(experiencia|requisitos|responsabilidades|ofrecemos|qué buscamos|"
    r"buscamos|acerca del rol|nous recherchons|votre mission|description du poste|"
    r"compétences|kenntnisse|anforderungen|verantwortungen|wir suchen|ihre aufgaben|"
    r"stellenbeschreibung|das bieten wir)\b"
)
LI_RE = re.compile(r"<li\b", re.I)
TABLE_RE = re.compile(r"<table\b", re.I)
H_RE = re.compile(r"<h[1-4]\b", re.I)
NESTED_RE = re.compile(r"<li\b[^>]*>[\s\S]{0,400}?<ul\b", re.I)
GLUE_RE = re.compile(
    r"(?i)responsibilit[\s\S]{0,500}?(?:requirements?|qualifications?)|"
    r"(?:requirements?|qualifications?)[\s\S]{0,500}?responsibilit"
)


def visual_heading_line(line: str) -> bool:
    t = line.strip().rstrip(":")
    if len(t) < 3 or len(t) > 60 or re.search(r"[.!?]", t):
        return False
    words = t.split()
    if not (2 <= len(words) <= 8):
        return False
    return all(
        re.match(r"^[A-Z0-9][A-Za-z0-9&/'\u2019-]*$", w)
        or w.lower() in {"of", "the", "and", "for", "to", "a", "an", "in", "on", "with"}
        for w in words
    )


def has_plain_heading(text: str) -> bool:
    for line in text.splitlines():
        s = line.strip()
        if not s:
            continue
        if HEADING_WORD_RE.match(s.rstrip(":")) or visual_heading_line(s):
            return True
    return False


def duplicate_boilerplate(text: str) -> bool:
    parts = re.split(r"[.\n]", text)
    counts: Counter[str] = Counter()
    for part in parts:
        norm = re.sub(r"\s+", " ", part).strip().lower()
        if len(norm) < 40:
            continue
        counts[norm] += 1
        if counts[norm] >= 2:
            return True
    return False


def glued(text: str) -> bool:
    for match in GLUE_RE.finditer(text):
        chunk = match.group(0)
        if chunk.count("\n") < 2:
            return True
    return False


def issue_tags(row: dict) -> list[str]:
    text = row.get("text") or ""
    html = row.get("html") or ""
    n = len(text)
    tags: list[str] = []
    if n < 400:
        tags.append("very_short")
    if n > 8000:
        tags.append("very_long")
    newlines = text.count("\n")
    if n >= 900 and newlines <= 4 and len(BULLET_RE.findall(text)) <= 1:
        tags.append("wall_of_text")
    if LI_RE.search(html):
        tags.append("html_lists")
    if ENTITY_CHAR_RE.search(text) or ENTITY_CHAR_RE.search(html):
        tags.append("broken_entities")
    html_headings = len(H_RE.findall(html))
    if n >= 1500 and not has_plain_heading(text) and html_headings == 0:
        tags.append("missing_headings")
    if duplicate_boilerplate(text):
        tags.append("duplicate_boilerplate")
    if TABLE_RE.search(html):
        tags.append("tables")
    if NESTED_RE.search(html) or re.search(r"(?m)^[ \t]{2,}(?:[-*•]|\d+[.)])\s+", text):
        tags.append("nested_bullets")
    if EMOJI_RE.search(text) or EMOJI_RE.search(html):
        tags.append("emoji_unicode")
    # Non-English content, including mixed postings and Latin-script
    # German/French/Spanish. English "competences" is not a marker.
    if len(NON_LATIN_RE.findall(text)) >= 12 or len(ES_FR_DE.findall(text)) >= 2:
        tags.append("non_english_mix")
    if SALARY_EEO_RE.search(text):
        tags.append("salary_eeo_boilerplate")
    if glued(text):
        tags.append("glued_sections")
    if (html or "").strip():
        tags.append("html_sidecar")
    else:
        tags.append("no_html_sidecar")
    plat = row.get("platform") or ""
    if plat in {"greenhouse", "lever", "ashby"}:
        tags.append(f"{plat}_{'html' if (html or '').strip() else 'plain'}")
    return tags


def assign_splits(rows: list[dict]) -> None:
    rng = random.Random(SEED)
    by_source: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        by_source[row["source"]].append(row)
    for source, group in by_source.items():
        rng.shuffle(group)
        n = len(group)
        if n >= 5:
            # 20% test, 20% dev, 60% train, at least one each.
            n_test = max(1, round(n * 0.20))
            n_dev = max(1, round(n * 0.20))
            if n_test + n_dev >= n:
                n_test, n_dev = 1, 1
            for i, row in enumerate(group):
                if i < n_test:
                    row["split"] = "test"
                elif i < n_test + n_dev:
                    row["split"] = "dev"
                else:
                    row["split"] = "train"
        elif n == 1:
            group[0]["split"] = "train"
        elif n == 2:
            group[0]["split"] = "dev"
            group[1]["split"] = "train"
        elif n == 3:
            group[0]["split"] = "test"
            group[1]["split"] = "dev"
            group[2]["split"] = "train"
        else:
            group[0]["split"] = "test"
            group[1]["split"] = "dev"
            group[2]["split"] = "train"
            group[3]["split"] = "train"


def repair(rows: list[dict], split_name: str) -> int:
    """Move train rows so every issue with ≥5 corpus rows appears in split_name."""
    moves = 0
    tags = sorted({t for row in rows for t in row["issues"]})
    for tag in tags:
        members = [r for r in rows if tag in r["issues"]]
        if len(members) < 5:
            continue
        if any(r["split"] == split_name for r in members):
            continue
        donors = [r for r in members if r["split"] == "train"]
        if not donors:
            continue
        donors.sort(key=lambda r: r["id"])
        donors[0]["split"] = split_name
        moves += 1
    return moves


def main() -> None:
    rows = []
    seen_ids: set[str] = set()
    with POOL.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            row = json.loads(line)
            if row["id"] in seen_ids:
                continue
            seen_ids.add(row["id"])
            row["issues"] = issue_tags(row)
            row["char_len"] = len(row.get("text") or "")
            rows.append(row)
    # Stable id order before the seeded shuffle inside each source.
    rows.sort(key=lambda r: r["id"])
    assign_splits(rows)
    moved_test = repair(rows, "test")
    moved_dev = repair(rows, "dev")

    by_split = Counter(r["split"] for r in rows)
    by_source = Counter(r["source"] for r in rows)
    by_issue = Counter(t for r in rows for t in r["issues"])
    issue_test = Counter(t for r in rows if r["split"] == "test" for t in r["issues"])
    issue_dev = Counter(t for r in rows if r["split"] == "dev" for t in r["issues"])
    source_test = Counter(r["source"] for r in rows if r["split"] == "test")

    gaps = []
    for tag, n in by_issue.items():
        if n >= 5 and issue_test[tag] < 1:
            gaps.append({"tag": tag, "corpus": n, "test": issue_test[tag]})
    for src, n in by_source.items():
        if n >= 5 and source_test[src] < 1:
            gaps.append({"source": src, "corpus": n, "test": source_test[src]})

    CORPUS.mkdir(parents=True, exist_ok=True)
    for name in ("train", "dev", "test"):
        path = CORPUS / f"{name}.jsonl"
        with path.open("w", encoding="utf-8") as f:
            for row in rows:
                if row["split"] == name:
                    f.write(json.dumps(row, ensure_ascii=True) + "\n")
    manifest = {
        "seed": SEED,
        "leakage_rule": (
            "Split assigned before any pipeline output. "
            "Prompts, RAG exemplars, thresholds, header lists, and model choice "
            "may use train+dev only. Test is scored once per pipeline. "
            "Exemplars must not be the same job id and must not come from test."
        ),
        "n": len(rows),
        "splits": dict(by_split),
        "repair_moves_test": moved_test,
        "repair_moves_dev": moved_dev,
        "sources": by_source.most_common(),
        "issues": by_issue.most_common(),
        "issues_test": issue_test.most_common(),
        "issues_dev": issue_dev.most_common(),
        "source_test": source_test.most_common(),
        "gaps": gaps,
        "length_bins": Counter(r["length_bin"] for r in rows).most_common(),
        "html_present": sum(1 for r in rows if r.get("html_present")),
    }
    (CORPUS / "split_stats.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(json.dumps({k: manifest[k] for k in ("n", "splits", "gaps", "repair_moves_test", "repair_moves_dev", "html_present")}, indent=2))
    print("SOURCES")
    for s, n in by_source.most_common():
        print(f"  {n:4d}  {s}  test={source_test[s]}")
    print("ISSUES")
    for t, n in by_issue.most_common():
        print(f"  {n:4d}  {t}  test={issue_test[t]}  dev={issue_dev[t]}")


if __name__ == "__main__":
    main()
