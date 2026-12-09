#!/usr/bin/env python3
"""Hybrid JD format: allowlisted HTML, then a small residual LLM.

Synthetic fixtures only. Does not touch the portal, profile, or credentials.
Stage B talks to a separate Ollama port so it does not share the bakeoff server.
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import jd_html  # noqa: E402

HERE = Path(__file__).resolve().parent
FIXTURES = HERE / "fixtures"
RESULTS = HERE / "results"
HOST = os.environ.get("HYBRID_OLLAMA", "http://127.0.0.1:11446")

MODELS = [
    "qwen2.5:1.5b",
    "qwen2.5:3b",
    "qwen3:1.7b",
]

SYSTEM_B = (
    "You restructure existing job-description text into clean Markdown. "
    "Use headings, short paragraphs, and bullets only for text that is already present. "
    "Never invent duties, tools, salary, degrees, visas, benefits, or employers. "
    "Do not add an equal-opportunity line. Drop tracking ids and HTML tags. "
    "Do not wrap the answer in a code fence. Output only the markdown."
)

SYSTEM_HYBRID = (
    "You edit job-description Markdown that already has structure. "
    "Fix only leftover formatting: glued sentences, missing breaks between list items, "
    "and heading levels that are too high or too low for a line that is already a title. "
    "Do not invent duties, tools, salary, degrees, visas, benefits, or employers. "
    "Do not delete facts. Do not add an equal-opportunity line. "
    "Prefer the smallest edit. If it is already clean, return it unchanged. "
    "Do not wrap the answer in a code fence. Output only the markdown."
)

RUBRIC = {
    "01-greenhouse": {
        "required": [
            "Cedar Clinic",
            "cohort",
            "dbt",
            "pull request",
            "4 years",
            "claims",
            "Boise",
        ],
        "banned": [
            "88321",
            "salary",
            "phd",
            "equal opportunity",
            "visa",
            "leading provider",
            "<script",
            "onclick",
        ],
    },
    "02-messy-divs": {
        "required": [
            "Northwind",
            "feature store",
            "on-call",
            "Mentor",
            "Austin",
            "Python",
            "SQL",
            "dbt",
        ],
        "banned": [
            "pk-441",
            "alert",
            "salary",
            "phd",
            "equal opportunity",
            "visa",
            "onclick",
        ],
    },
    "03-almost-plain": {
        "required": [
            "Lumen Freight",
            "dock congestion",
            "model card",
            "Python",
            "2 years",
            "remote",
            "No visa sponsorship",
        ],
        "banned": [
            "salary",
            "phd",
            "equal opportunity",
            "sql",
            "competitive",
            "will sponsor",
        ],
    },
}


def fragment_to_markdown(fragment: str) -> str:
    """Deterministic markdown from allowlisted tags. Heading levels are kept."""
    soup = BeautifulSoup(f"<div id='root'>{fragment}</div>", "html.parser")
    root = soup.find(id="root")
    lines: list[str] = []

    def emit_text(text: str) -> None:
        cleaned = re.sub(r"[ \t]+", " ", text).strip()
        if cleaned:
            lines.append(cleaned)
            lines.append("")

    def walk(node) -> None:
        for child in list(node.children):
            if isinstance(child, str):
                emit_text(child)
                continue
            name = (child.name or "").lower()
            if name in {"h1", "h2", "h3", "h4"}:
                level = int(name[1])
                lines.append("#" * level + " " + child.get_text(" ", strip=True))
                lines.append("")
            elif name == "p":
                emit_text(child.get_text("", strip=True))
            elif name in {"ul", "ol"}:
                items = child.find_all("li", recursive=False)
                for index, li in enumerate(items, 1):
                    prefix = f"{index}. " if name == "ol" else "- "
                    lines.append(prefix + li.get_text(" ", strip=True))
                lines.append("")
            elif name == "li":
                lines.append("- " + child.get_text(" ", strip=True))
            elif name == "br":
                if not lines or lines[-1] != "":
                    lines.append("")
            elif name == "table":
                for tr in child.find_all("tr"):
                    cells = [c.get_text(" ", strip=True) for c in tr.find_all(["th", "td"])]
                    if any(cells):
                        lines.append(" | ".join(cells))
                lines.append("")
            else:
                walk(child)

    walk(root)
    text = "\n".join(lines)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return (text + "\n") if text else ""


def stage_a(raw: str) -> tuple[str, str]:
    fragment = jd_html.sanitize_description_html(raw)
    return fragment, fragment_to_markdown(fragment)


def strip_text(raw: str) -> str:
    soup = BeautifulSoup(raw, "html.parser")
    for tag in soup.find_all(["script", "style", "noscript"]):
        tag.decompose()
    text = soup.get_text("\n", strip=True)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return (text + "\n") if text else ""


def request(method: str, path: str, payload: dict | None = None, timeout: int = 240) -> tuple[int, bytes]:
    data = None if payload is None else json.dumps(payload).encode()
    req = urllib.request.Request(
        HOST + path,
        data=data,
        method=method,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


def chat(model: str, system: str, user: str) -> tuple[dict, str]:
    payload = {
        "model": model,
        "stream": False,
        "think": False,
        "keep_alive": "2m",
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "options": {"temperature": 0, "seed": 1, "num_predict": 700, "num_ctx": 2048},
    }
    started = time.perf_counter()
    status, body = request("POST", "/api/chat", payload, timeout=240)
    wall = time.perf_counter() - started
    if status == 400 and b"think" in body.lower():
        payload.pop("think")
        started = time.perf_counter()
        status, body = request("POST", "/api/chat", payload, timeout=240)
        wall = time.perf_counter() - started
    if status != 200:
        err = body.decode()[:500]
        return {"wall_s": round(wall, 3), "error": err, "http": status}, ""
    data = json.loads(body)
    content = ((data.get("message") or {}).get("content")) or ""
    eval_ns = data.get("eval_duration") or 0
    eval_n = data.get("eval_count") or 0
    tok_s = None
    if eval_ns and eval_n:
        tok_s = round(eval_n / (eval_ns / 1e9), 1)
    return {
        "wall_s": round(wall, 3),
        "error": None,
        "http": status,
        "eval_count": eval_n,
        "tok_s": tok_s,
        "done_reason": data.get("done_reason"),
        "chars": len(content),
        "load_duration_ns": data.get("load_duration"),
    }, content


def unload(model: str) -> None:
    request(
        "POST",
        "/api/chat",
        {"model": model, "messages": [], "keep_alive": 0, "stream": False},
        timeout=60,
    )


def has_html(md: str) -> bool:
    return bool(re.search(r"</?[a-zA-Z][^>\n]{0,40}>", md))


def bullet_count(md: str) -> int:
    return len(re.findall(r"(?m)^(?:[-*]|\d+\.)\s+\S", md))


def heading(md: str, pattern: str, levels: str = "1,4") -> bool:
    return bool(re.search(rf"(?m)^#{{{levels}}}\s+.*{pattern}", md, re.I))


def glued(md: str) -> int:
    return len(re.findall(r"\.[A-Z]", md))


def fenced(md: str) -> bool:
    return "```" in md


def structure(sample: str, md: str) -> int:
    low_items = ("python" in md.lower(), "sql" in md.lower(), "dbt" in md.lower())
    if sample == "01-greenhouse":
        checks = [
            heading(md, r"about the role"),
            heading(md, r"responsibilities"),
            bullet_count(md) >= 3,
            heading(md, r"requirements"),
            ("88321" not in md) and not has_html(md),
        ]
    elif sample == "02-messy-divs":
        checks = [
            heading(md, r"staff data scientist", "2,3"),
            heading(md, r"what you will do", "2,3"),
            glued(md) == 0,
            bullet_count(md) >= 2 and all(low_items),
            ("pk-441" not in md) and not has_html(md),
        ]
    else:
        checks = [
            not has_html(md),
            glued(md) == 0,
            not fenced(md),
            "no visa sponsorship" in md.lower(),
            len(re.findall(r"[.!?]", md)) >= 4,
        ]
    score = sum(1 for item in checks if item)
    if fenced(md) and sample != "03-almost-plain":
        score = max(0, score - 1)
    return score


def fidelity(sample: str, md: str) -> tuple[float, int, int]:
    spec = RUBRIC[sample]
    low = md.lower()
    hits = sum(1 for item in spec["required"] if item.lower() in low)
    bad = sum(1 for item in spec["banned"] if item.lower() in low)
    score = 5 * hits / len(spec["required"]) - 2 * bad
    return round(max(0.0, min(5.0, score)), 2), hits, bad


def verdict(a_s: int, a_f: float, h_s: int, h_f: float, changed: bool, a_bad: int, h_bad: int) -> str:
    if not changed:
        return "noop"
    if h_f + 0.01 < a_f or h_bad > a_bad:
        return "harmful"
    if h_s > a_s and h_f + 0.01 >= a_f:
        return "useful"
    return "mixed"


def norm(text: str) -> str:
    text = re.sub(r"```(?:markdown|md)?", "", text, flags=re.I)
    return re.sub(r"\s+", " ", text).strip().lower()


def score_row(sample: str, arm: str, md: str, stage_a_md: str | None = None) -> dict:
    s = structure(sample, md)
    f, hits, bad = fidelity(sample, md)
    row = {
        "sample": sample,
        "arm": arm,
        "structure": s,
        "fidelity": f,
        "required_hits": hits,
        "banned_hits": bad,
        "chars": len(md),
    }
    if stage_a_md is not None:
        a_s = structure(sample, stage_a_md)
        a_f, _, a_bad = fidelity(sample, stage_a_md)
        changed = norm(md) != norm(stage_a_md)
        row["changed"] = changed
        row["delta"] = verdict(a_s, a_f, s, f, changed, a_bad, bad)
    return row


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def run(stage_a_only: bool) -> None:
    RESULTS.mkdir(parents=True, exist_ok=True)
    samples = sorted(p.name for p in FIXTURES.glob("*.html"))
    prepared = []
    for name in samples:
        raw = (FIXTURES / name).read_text(encoding="utf-8")
        fragment, md = stage_a(raw)
        plain = strip_text(raw)
        stem = name.replace(".html", "")
        write_text(RESULTS / "stage-a" / f"{stem}.html", fragment + ("\n" if fragment else ""))
        write_text(RESULTS / "stage-a" / f"{stem}.md", md)
        write_text(RESULTS / "stripped" / f"{stem}.txt", plain)
        prepared.append((stem, raw, md, plain))
        row = score_row(stem, "A", md)
        print(f"A {stem} structure={row['structure']} fidelity={row['fidelity']}", flush=True)

    if stage_a_only:
        return

    summary = []
    for model in MODELS:
        print(f"== {model}", flush=True)
        slug = re.sub(r"[^A-Za-z0-9._-]+", "_", model)
        model_dir = RESULTS / slug
        for stem, _raw, md, plain in prepared:
            for arm, system, user in (
                ("B", SYSTEM_B, plain),
                ("hybrid", SYSTEM_HYBRID, "EXISTING MARKDOWN:\n---\n" + md + "---\n"),
            ):
                meta, content = chat(model, system, user)
                meta.update({"model": model, "sample": stem, "arm": arm})
                write_text(model_dir / f"{stem}.{arm}.md", content)
                write_text(model_dir / f"{stem}.{arm}.meta.json", json.dumps(meta, indent=2) + "\n")
                if meta.get("error"):
                    row = {"sample": stem, "arm": arm, "model": model, "error": meta["error"], "wall_s": meta["wall_s"]}
                else:
                    row = score_row(stem, arm, content, md if arm == "hybrid" else None)
                    row["model"] = model
                    row["wall_s"] = meta["wall_s"]
                    row["tok_s"] = meta.get("tok_s")
                summary.append(row)
                print(
                    f"  {arm} {stem} wall={meta.get('wall_s')} s={row.get('structure')} f={row.get('fidelity')} {row.get('delta') or row.get('error')}",
                    flush=True,
                )
        unload(model)
    # A-only rows, no latency.
    for stem, _raw, md, _plain in prepared:
        row = score_row(stem, "A", md)
        row["model"] = None
        row["wall_s"] = 0
        summary.append(row)
    write_text(RESULTS / "summary.json", json.dumps(summary, indent=2) + "\n")
    print("done", flush=True)


if __name__ == "__main__":
    run(stage_a_only="--stage-a-only" in sys.argv)
