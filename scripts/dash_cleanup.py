#!/usr/bin/env python3
"""Normalize em/en dash separators in resume / LaTeX text and display names.

Exact transform rules (never replace with ASCII ``-``; never touch ASCII ``-``):

1. Remove Unicode em ``—``, en ``–``, and minus ``−`` (and optionally LaTeX
   ``---`` / ``--`` ligatures when ``latex_ligatures=True``).
2. If that dash sat between two non-space characters, leave a single space
   so glued forms do not concatenate (``abc—cde`` → ``abc cde``, never
   ``abccde``).
3. Collapse runs of ordinary spaces.

ASCII hyphen ``-`` is never modified (``co-op``, ``abc-cde`` stay as-is).
"""
from __future__ import annotations

import re

_UNICODE_DASHES = ("\u2014", "\u2013", "\u2212")  # em, en, minus


def _remove_token_as_separator(text: str, token: str) -> tuple[str, int]:
    """Remove ``token``; if glued between non-spaces, leave one space."""
    glued_re = re.compile(rf"(?<=\S){re.escape(token)}(?=\S)")
    text, n_glued = glued_re.subn(" ", text)
    n = n_glued
    if token in text:
        c = text.count(token)
        text = text.replace(token, "")
        n += c
    return text, n


def strip_dash_separators(
    text: str,
    *,
    latex_ligatures: bool = False,
) -> tuple[str, int]:
    """Apply em/en dash-separator normalization. Returns ``(text, removals)``."""
    if not text:
        return text, 0
    out = text
    n = 0
    if latex_ligatures:
        # Order matters: em ligature before en ligature.
        for token in ("---", "--"):
            out, c = _remove_token_as_separator(out, token)
            n += c
    for ch in _UNICODE_DASHES:
        out, c = _remove_token_as_separator(out, ch)
        n += c
    if n:
        out = re.sub(r" {2,}", " ", out)
    return out, n
