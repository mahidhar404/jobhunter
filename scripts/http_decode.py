"""Decode gzip/deflate HTTP bodies. No validators, no conditional GET.

Discover listing and detail fetches must send ``Accept-Encoding: gzip, deflate``
and decompress here. Do not route Discover through ``fetch_conditional``.
"""
from __future__ import annotations

import gzip
import zlib

ACCEPT_ENCODING = "gzip, deflate"


def decode_http_body(raw: bytes, encoding: str | None) -> bytes:
    """Return decompressed body; pass through on missing/unknown encoding."""
    if not raw:
        return raw
    enc = (encoding or "").lower()
    try:
        if "gzip" in enc:
            return gzip.decompress(raw)
        if "deflate" in enc:
            try:
                return zlib.decompress(raw)
            except zlib.error:
                return zlib.decompress(raw, -zlib.MAX_WBITS)
    except Exception:
        return raw
    return raw
