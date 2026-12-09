"""Deterministic JD fidelity metrics. Thresholds were fixed before pipeline runs.

gate_pass requires, on normalized text:
- char 5-gram recall >= 0.90
- longest invented span <= 40 characters (cap search at 12000 output chars)
- entity recall >= 0.95 when the source has >= 3 entities
- list-item retention >= 0.85 when the source has >= 3 list items
- heading recall >= 0.70 when the HTML sidecar has >= 2 headings

mean_fidelity is the mean of the components that apply. It never overrides a failed gate.
"""
from __future__ import annotations

import re
from html import unescape

from bs4 import BeautifulSoup

GRAM = 5
RECALL_MIN = 0.90
INVENT_MAX = 40
ENTITY_MIN = 0.95
ENTITY_N_MIN = 3
LIST_MIN = 0.85
LIST_N_MIN = 3
HEAD_MIN = 0.70
HEAD_N_MIN = 2
OUT_CAP = 12_000

STOPWORDS = {
    "a", "an", "the", "and", "or", "of", "to", "in", "for", "on", "with", "at",
    "by", "from", "as", "is", "are", "be", "our", "your", "we", "you", "that",
    "this", "it", "its", "will", "can", "may", "not", "into", "over", "per",
    "via", "than", "then", "if", "but", "about", "across", "their", "they",
}

NUM_RE = re.compile(
    r"\$\s?\d[\d,]*(?:\.\d+)?\s*[kmb]?|\b(?:19|20)\d{2}\b|\b\d[\d,]*(?:\.\d+)?%",
    re.I,
)
TOOLS = (
    "python", "sql", "spark", "aws", "azure", "gcp", "pytorch", "tensorflow",
    "pandas", "numpy", "docker", "kubernetes", "tableau", "snowflake", "dbt",
    "airflow", "kafka", "excel", "java", "scala", "hadoop", "linux", "react",
    "looker", "hive", "redshift", "bigquery", "sagemaker", "langchain",
    "huggingface", "mlflow", "power bi", "git",
)
BULLET_RE = re.compile(r"(?m)^\s*(?:[-*•●]|\d{1,2}[.)])\s+\S")
HEADING_WORD_RE = re.compile(
    r"(?i)^(responsibilit\w*|requirements?|qualifications?|benefits|about the (?:role|team|job|company)|"
    r"what you.?ll (?:do|bring)|minimum qualifications?|preferred qualifications?|"
    r"basic qualifications?|nice to have|who we are|who you are|duties|must have|"
    r"key responsibilities|equal opportunity(?: employer)?|compensation)\b"
)


def normalize(raw: str) -> str:
    s = unescape(raw or "")
    s = re.sub(r"<[^>]+>", " ", s)
    s = (
        s.replace("\u00a0", " ")
        .replace("\u2019", "'")
        .replace("\u2018", "'")
        .replace("\u201c", '"')
        .replace("\u201d", '"')
        .replace("•", " ")
        .replace("●", " ")
        .replace("–", "-")
        .replace("—", "-")
    )
    s = s.lower()
    s = re.sub(r"[#*_`]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def gram_recall(src: str, out: str, n: int = GRAM) -> float:
    if len(src) < n:
        if not src:
            return 1.0
        return 1.0 if src in out else 0.0
    if len(out) < n:
        return 0.0
    out_grams = {out[i : i + n] for i in range(len(out) - n + 1)}
    total = len(src) - n + 1
    hit = sum(1 for i in range(total) if src[i : i + n] in out_grams)
    return hit / total


def _tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+(?:'[a-z0-9]+)?|\$\d[\d,]*(?:\.\d+)?%?|\d[\d,]*(?:\.\d+)?%?", text)


def longest_invented(src: str, out: str) -> int:
    """Longest run of novel tokens, stopwords included once a novel token has started.

    A non-stopword that occurs in the source ends the run. Pure stopword runs
    are 0. Character length includes single spaces between tokens in the run.
    Output is capped at OUT_CAP characters before tokenization.
    """
    if not out:
        return 0
    source_words = set(_tokens(src))
    best = 0
    run = 0
    novel = False
    for token in _tokens(out[:OUT_CAP]):
        copied = token in source_words and token not in STOPWORDS
        if copied:
            if novel:
                best = max(best, run)
            run = 0
            novel = False
            continue
        if token in STOPWORDS:
            if novel:
                run += len(token) + 1
            continue
        if token in source_words:
            if novel:
                best = max(best, run)
            run = 0
            novel = False
            continue
        if novel:
            run += len(token) + 1
        else:
            run = len(token)
            novel = True
    if novel:
        best = max(best, run)
    return best


def entities(text: str) -> set[str]:
    found: set[str] = set()
    for match in NUM_RE.finditer(text):
        token = re.sub(r"\s+", "", match.group(0).lower())
        digits = re.sub(r"\D", "", token)
        if token.startswith("$") or token.endswith("%") or re.fullmatch(r"(?:19|20)\d{2}", token) or len(digits) >= 2:
            found.add(token)
    for tool in TOOLS:
        if re.search(rf"\b{re.escape(tool)}\b", text):
            found.add(tool)
    return found


def list_items(source_text: str, html: str) -> list[str]:
    html_items: list[str] = []
    if html and html.strip():
        soup = BeautifulSoup(html, "html.parser")
        for li in soup.find_all("li"):
            item = normalize(li.get_text(" ", strip=True))
            if len(item) >= 8:
                html_items.append(item)
    plain_items: list[str] = []
    for line in (source_text or "").splitlines():
        match = re.match(r"^\s*(?:[-*•●]|\d{1,2}[.)])\s+(.+)$", line)
        if not match:
            continue
        item = normalize(match.group(1))
        if len(item) >= 8:
            plain_items.append(item)
    if len(html_items) >= LIST_N_MIN:
        return html_items
    if len(plain_items) >= len(html_items):
        return plain_items
    return html_items


def headings(html: str) -> list[str]:
    if not html or not html.strip():
        return []
    soup = BeautifulSoup(html, "html.parser")
    out = []
    for tag in soup.find_all(["h1", "h2", "h3", "h4"]):
        text = normalize(tag.get_text(" ", strip=True))
        if len(text) >= 3:
            out.append(text)
    return out


def _visual_heading(line: str) -> bool:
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


def source_has_structure(source_text: str, html: str) -> bool:
    if html and re.search(r"<(?:li|h[1-4]|table|ul|ol)\b", html, re.I):
        return True
    if BULLET_RE.search(source_text or ""):
        return True
    for line in (source_text or "").splitlines():
        s = line.strip()
        if s and (HEADING_WORD_RE.match(s.rstrip(":")) or _visual_heading(s)):
            return True
    return False


def output_has_structure(output_html: str) -> bool:
    return bool(re.search(r"<(?:li|h[1-4]|table|ul|ol)\b", output_html or "", re.I))


def _kept(item: str, out: str) -> bool:
    if item in out:
        return True
    return gram_recall(item, out) >= 0.85


def score_job(source_text: str, html: str, output_html: str) -> dict:
    src = normalize(source_text)
    out = normalize(output_html)
    recall = gram_recall(src, out)
    invented = longest_invented(src, out)
    ents = entities(src)
    ent_hit = sum(1 for e in ents if e in out.replace(" ", "") or e in out)
    ent_rec = (ent_hit / len(ents)) if ents else None
    items = list_items(source_text, html)
    kept = sum(1 for item in items if _kept(item, out))
    list_ret = (kept / len(items)) if items else None
    heads = headings(html)
    head_hit = sum(1 for h in heads if h in out or gram_recall(h, out) >= 0.80)
    head_rec = (head_hit / len(heads)) if heads else None
    fail_reasons = []
    if recall < RECALL_MIN:
        fail_reasons.append("gram5")
    if invented > INVENT_MAX:
        fail_reasons.append("invented")
    if len(ents) >= ENTITY_N_MIN and (ent_rec or 0) < ENTITY_MIN:
        fail_reasons.append("entity")
    if len(items) >= LIST_N_MIN and (list_ret or 0) < LIST_MIN:
        fail_reasons.append("list")
    if len(heads) >= HEAD_N_MIN and (head_rec or 0) < HEAD_MIN:
        fail_reasons.append("heading")
    parts = [recall, 1.0 if invented <= INVENT_MAX else max(0.0, 1.0 - (invented - INVENT_MAX) / 160.0)]
    if ent_rec is not None and len(ents) >= ENTITY_N_MIN:
        parts.append(ent_rec)
    if list_ret is not None and len(items) >= LIST_N_MIN:
        parts.append(list_ret)
    if head_rec is not None and len(heads) >= HEAD_N_MIN:
        parts.append(head_rec)
    src_struct = source_has_structure(source_text, html)
    out_struct = output_has_structure(output_html)
    return {
        "gram5": round(recall, 4),
        "invented": invented,
        "entity_n": len(ents),
        "entity_recall": None if ent_rec is None else round(ent_rec, 4),
        "list_n": len(items),
        "list_retention": None if list_ret is None else round(list_ret, 4),
        "heading_n": len(heads),
        "heading_recall": None if head_rec is None else round(head_rec, 4),
        "fidelity": round(sum(parts) / len(parts), 4),
        "gate_pass": not fail_reasons,
        "fail_reasons": fail_reasons,
        "source_structure": src_struct,
        "output_structure": out_struct,
        "structure_hit": (not src_struct) or out_struct,
        "length_ratio": round(len(out) / len(src), 4) if src else None,
    }


def summarize(scores: list[dict]) -> dict:
    n = len(scores)
    if n == 0:
        return {"n": 0}
    struct_den = sum(1 for s in scores if s["source_structure"])
    struct_num = sum(1 for s in scores if s["source_structure"] and s["output_structure"])
    ratios = [s["length_ratio"] for s in scores if s["length_ratio"] is not None]
    return {
        "n": n,
        "gate_pass_rate": round(sum(1 for s in scores if s["gate_pass"]) / n, 4),
        "gate_pass_n": sum(1 for s in scores if s["gate_pass"]),
        "mean_fidelity": round(sum(s["fidelity"] for s in scores) / n, 4),
        "mean_gram5": round(sum(s["gram5"] for s in scores) / n, 4),
        "mean_invented": round(sum(s["invented"] for s in scores) / n, 2),
        "structure_rate": round(struct_num / struct_den, 4) if struct_den else None,
        "structure_n": struct_den,
        "mean_length_ratio": round(sum(ratios) / len(ratios), 4) if ratios else None,
    }


def _self_check() -> None:
    src = "Build ranking models in Python. Requirements: 3 years SQL. Salary $120,000."
    same = score_job(src, "", f"<p>{src}</p>")
    assert same["gate_pass"] and same["gram5"] >= 0.99 and same["invented"] <= 5, same
    invented = score_job(src, "", "<p>" + src + " You must hold a PhD in astrophysics from Mars University.</p>")
    assert invented["invented"] > 40 and not invented["gate_pass"], invented
    dropped = score_job(src, "", "<p>Build ranking models.</p>")
    assert dropped["gram5"] < 0.90 and not dropped["gate_pass"], dropped
    html = "<h2>Requirements</h2><ul><li>3 years SQL</li><li>Python daily</li><li>Ship models</li></ul><h2>Benefits</h2><p>Salary $120,000.</p>"
    plain = "Requirements 3 years SQL Python daily Ship models Benefits Salary $120,000."
    headed = score_job(plain, html, html)
    assert headed["heading_n"] >= 2 and headed["list_n"] >= 3, headed
    assert headed["gate_pass"], headed


if __name__ == "__main__":
    _self_check()
    print("score_jd self-check ok")
