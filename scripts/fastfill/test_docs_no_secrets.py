#!/usr/bin/env python3
"""Docs must not contain live credentials. No profile.json / credentials reads."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
_SKIP = {
    ".git",
    ".venv",
    ".venv-win",
    "node_modules",
    "logs",
    "resumes",
    "listings",
    "skyvern_runtime",
    "__pycache__",
}
_PATTERNS = (
    ("aws_access_key", re.compile(r"AKIA[0-9A-Z]{16}")),
    ("github_token", re.compile(r"ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}")),
    ("slack_token", re.compile(r"xox[baprs]-[A-Za-z0-9-]{10,}")),
    ("private_key", re.compile(r"BEGIN (?:RSA |OPENSSH |EC )?PRIVATE KEY")),
    ("provider_key", re.compile(r"sk-[A-Za-z0-9]{20,}")),
    ("bearer", re.compile(r"Bearer [A-Za-z0-9_\-\.]{24,}")),
    (
        "assigned_secret",
        re.compile(
            r"(?i)(?:api[_-]?key|secret|password|token)\s*[:=]\s*"
            r"""['"][^'"]{12,}['"]"""
        ),
    ),
)


_PLACEHOLDER = re.compile(
    r"(?i)pick-a-|your-|example|changeme|placeholder|dummy|replace-me|"
    r"shared-secret|strong-password|todo|xxx+|not-a-real"
)


def _assigned_secret_hits(text: str) -> list[int]:
    """Line numbers of quoted secrets that are not documentation placeholders."""
    cre = _PATTERNS[-1][1]
    lines: list[int] = []
    for match in cre.finditer(text):
        value = match.group(0)
        quoted = re.search(r"""['"]([^'"]+)['"]""", value)
        body = quoted.group(1) if quoted else value
        if _PLACEHOLDER.search(body):
            continue
        if re.fullmatch(r"[a-z0-9-]{8,}", body) and any(
            tok in body for tok in ("password", "secret", "token", "example")
        ):
            continue
        lines.append(text.count("\n", 0, match.start()) + 1)
    return lines


def _docs():
    for path in ROOT.rglob("*.md"):
        if any(part in _SKIP for part in path.parts):
            continue
        yield path


def test_markdown_has_no_live_secrets() -> None:
    hits: list[str] = []
    for path in _docs():
        text = path.read_text(encoding="utf-8", errors="ignore")
        for name, cre in _PATTERNS:
            if name == "assigned_secret":
                for line in _assigned_secret_hits(text):
                    hits.append(f"{name} {path.relative_to(ROOT)}:{line}")
                continue
            for match in cre.finditer(text):
                line = text.count("\n", 0, match.start()) + 1
                hits.append(f"{name} {path.relative_to(ROOT)}:{line}")
    assert not hits, "secret-like material in docs:\n" + "\n".join(hits[:40])


def test_detector_flags_live_assignment_not_placeholder() -> None:
    assert _assigned_secret_hits("export TOKEN='pick-a-strong-password'\n") == []
    assert _assigned_secret_hits("export TOKEN='shared-secret-with-mac'\n") == []
    hits = _assigned_secret_hits("api_key = 'real-looking-value-99'\n")
    assert hits == [1]


if __name__ == "__main__":
    test_markdown_has_no_live_secrets()
    print("test_docs_no_secrets: OK")
