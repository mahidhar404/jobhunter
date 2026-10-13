"""BM25 index for JD search — title + company + job_description preview."""
from __future__ import annotations

import threading
from typing import Any

_lock = threading.Lock()
_cache: dict[str, Any] = {
    "version": 0,
    "retriever": None,
    "job_ids": [],
    "corpus_len": 0,
    "fingerprint": None,
}


def _corpus_fingerprint(jobs: list[dict] | None) -> tuple:
    """Cheap identity so repeat JD searches skip a full BM25 rebuild."""
    acc = 0
    n = 0
    for job in jobs or []:
        if not isinstance(job, dict):
            continue
        n += 1
        acc = (
            acc * 1000003
            + hash(
                (
                    str(job.get("id") or ""),
                    str(job.get("updated_at") or ""),
                    str(job.get("title") or ""),
                    str(job.get("company") or ""),
                    str(job.get("job_description") or ""),
                )
            )
        ) & 0xFFFFFFFFFFFFFFFF
    return (n, acc)


def _doc_text(job: dict) -> str:
    parts = (
        str(job.get("title") or ""),
        str(job.get("company") or ""),
        str(job.get("job_description") or ""),
    )
    return " ".join(p for p in parts if p).strip()


def rebuild_index(jobs: list[dict]) -> int:
    """Build (or rebuild) the in-memory BM25 index. Returns version counter.

    Unchanged corpus (same ids, titles, description lengths, updated_at)
    reuses the cached retriever.
    """
    fp = _corpus_fingerprint(jobs)
    with _lock:
        if _cache.get("fingerprint") == fp and (
            _cache.get("retriever") is not None or _cache.get("corpus_len") == 0
        ):
            return int(_cache["version"])
    try:
        import bm25s
    except ImportError:
        with _lock:
            _cache["retriever"] = None
            _cache["job_ids"] = []
            _cache["corpus_len"] = 0
            _cache["version"] += 1
            return _cache["version"]

    ids: list[str] = []
    corpus: list[str] = []
    for job in jobs or []:
        jid = str(job.get("id") or "").strip()
        if not jid:
            continue
        text = _doc_text(job)
        if not text:
            continue
        ids.append(jid)
        corpus.append(text)

    with _lock:
        if not corpus:
            _cache["retriever"] = None
            _cache["job_ids"] = []
            _cache["corpus_len"] = 0
            _cache["fingerprint"] = fp
            _cache["version"] += 1
            return _cache["version"]

        tokens = bm25s.tokenize(corpus, stopwords="en")
        retriever = bm25s.BM25()
        retriever.index(tokens)
        _cache["retriever"] = retriever
        _cache["job_ids"] = ids
        _cache["corpus_len"] = len(corpus)
        _cache["fingerprint"] = fp
        _cache["version"] += 1
        return _cache["version"]


def search(query: str, top_k: int = 50) -> list[str]:
    """Return ranked job ids for query, or [] when BM25 unavailable."""
    q = str(query or "").strip()
    if not q:
        return []
    with _lock:
        retriever = _cache.get("retriever")
        ids = list(_cache.get("job_ids") or [])
    if retriever is None or not ids:
        return []
    try:
        import bm25s

        q_tokens = bm25s.tokenize([q], stopwords="en")
        k = max(1, min(int(top_k), len(ids)))
        results, _scores = retriever.retrieve(q_tokens, k=k)
        if results is None or results.size == 0:
            return []
        ranked: list[str] = []
        for idx in results[0]:
            i = int(idx)
            if 0 <= i < len(ids):
                jid = ids[i]
                if jid not in ranked:
                    ranked.append(jid)
        return ranked
    except Exception:
        return []


def cache_version() -> int:
    with _lock:
        return int(_cache.get("version") or 0)
