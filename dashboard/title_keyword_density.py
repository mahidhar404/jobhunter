"""Title-only keyword density from jobs.db (LLM-free, no JD body reads)."""

from __future__ import annotations

import threading
import time
from collections import Counter
from typing import Any, Callable

import market_stats as ms

CACHE_TTL_S = 120.0
_SCOPES = frozenset({"active", "open", "all"})

_cache_lock = threading.Lock()
_cache: dict[str, Any] = {}


def _pct(num: int, den: int) -> float | None:
    if den <= 0:
        return None
    return round(1000 * num / den) / 10


def build_title_keyword_density(
    jobs: list[dict[str, Any]],
    *,
    scope: str = "active",
    min_count: int = 2,
    top_n: int = 48,
    prepared: bool = False,
) -> dict[str, Any]:
    """Unigram document frequency over job ``title`` strings only."""
    scope = scope if scope in _SCOPES else "active"
    if prepared:
        scoped = [j for j in jobs if isinstance(j, dict)]
    else:
        scoped = [j for j in jobs if isinstance(j, dict) and ms._in_scope(j, scope)]
    doc_freq: Counter[str] = Counter()
    titles_n = 0
    for job in scoped:
        title = str(job.get("title") or "").strip()
        if not title:
            continue
        toks = ms.title_tokens(title)
        if not toks:
            continue
        titles_n += 1
        for tok in set(toks):
            doc_freq[tok] += 1

    rows = [
        {
            "token": tok,
            "doc_count": c,
            "density_pct": _pct(c, titles_n),
        }
        for tok, c in doc_freq.most_common(top_n * 4)
        if c >= min_count
    ][:top_n]
    rows.sort(key=lambda r: (-int(r["doc_count"]), r["token"]))

    ngrams = ms._title_ngram_counts(scoped, min_count=min_count, top_n=min(24, top_n // 2))

    return {
        "ok": True,
        "llm_free": True,
        "scope": scope,
        "titles_in_scope": titles_n,
        "min_count": min_count,
        "keywords": rows,
        "bigrams": ngrams.get("bigrams") or [],
        "trigrams": ngrams.get("trigrams") or [],
        "basis": "job title string ONLY (payload.title); never opens JD files or description bodies",
        "note": "Density = share of in-scope titles containing the token (document frequency). Stop-words removed via market_stats.title_tokens.",
    }


def reset_cache() -> None:
    with _cache_lock:
        _cache.clear()


def cached_payload(
    *,
    scope: str = "active",
    min_count: int = 2,
    top_n: int = 48,
    force: bool = False,
    read_jobs: Callable[[], dict] | None = None,
    clock: Callable[[], float] = time.time,
) -> dict[str, Any]:
    scope = scope if scope in _SCOPES else "active"
    key = f"density:{scope}:{min_count}:{top_n}"
    now = clock()
    with _cache_lock:
        entry = _cache.get(key)
        if entry and not force and now - entry["ts"] < CACHE_TTL_S:
            return entry["payload"]

    data = ms.load_market_data(read_jobs)
    jobs = list(data.get("jobs") or [])
    payload = build_title_keyword_density(
        jobs, scope=scope, min_count=min_count, top_n=top_n
    )
    payload["generated_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    with _cache_lock:
        _cache[key] = {"ts": now, "payload": payload}
    return payload


def title_keyword_density_export_csv(data: dict[str, Any], *, scope: str = "active") -> str:
    """CSV for title unigram document-frequency (titles only)."""
    import io

    buf = io.StringIO()
    w = ms._csv_writer(buf)
    w.writerow(["# job-hunter market title keyword density", f"scope={scope}"])
    w.writerow(["section", "token", "doc_count", "density_pct", "detail"])
    w.writerow(
        [
            "kpi",
            "titles_in_scope",
            data.get("titles_in_scope"),
            "",
            data.get("basis", ""),
        ]
    )
    w.writerow(["kpi", "min_count", data.get("min_count"), "", ""])
    for row in data.get("keywords") or []:
        w.writerow(
            [
                "unigram",
                row.get("token"),
                row.get("doc_count"),
                row.get("density_pct"),
                "",
            ]
        )
    for section, key in (("bigram", "bigrams"), ("trigram", "trigrams")):
        for row in data.get(key) or []:
            w.writerow(
                [
                    section,
                    row.get("ngram"),
                    row.get("count"),
                    row.get("pct"),
                    "",
                ]
            )
    return buf.getvalue()
