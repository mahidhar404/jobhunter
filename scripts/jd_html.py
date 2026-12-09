"""Allowlisted job-description HTML.

Greenhouse, Lever, and Ashby return markup. Search and tailoring keep a
plain-text ``description``. The sidecar is a fragment: p, br, lists,
h1–h4, strong, em, and tables. Scripts, styles, images, iframes, and
event-handler attributes are removed. Output is capped.
"""

from __future__ import annotations

import re
from html import unescape

from bs4 import BeautifulSoup, Comment

ALLOWED = frozenset({
    "p",
    "br",
    "ul",
    "ol",
    "li",
    "h1",
    "h2",
    "h3",
    "h4",
    "strong",
    "em",
    "table",
    "thead",
    "tbody",
    "tr",
    "th",
    "td",
})
DROP = frozenset({
    "script",
    "style",
    "img",
    "iframe",
    "object",
    "embed",
    "svg",
    "math",
    "link",
    "meta",
    "form",
    "input",
    "button",
    "video",
    "audio",
    "canvas",
    "noscript",
    "template",
})
MAX_INPUT = 200_000
MAX_HTML = 80_000
_STRUCT_RE = re.compile(r"<(?:p|ul|ol|li|h[1-4]|table|br)\b", re.I)


def sanitize_description_html(raw: str, *, _capped: bool = False) -> str:
    """Return a safe HTML fragment, or empty when there is nothing to keep."""
    if not isinstance(raw, str) or not raw.strip():
        return ""
    text = raw[:MAX_INPUT]
    for _ in range(3):
        nxt = unescape(text)
        if nxt == text:
            break
        text = nxt
    soup = BeautifulSoup(text, "html.parser")
    for comment in soup.find_all(string=lambda s: isinstance(s, Comment)):
        comment.extract()
    for tag in soup.find_all(list(DROP)):
        tag.decompose()
    for tag in soup.find_all("b"):
        tag.name = "strong"
    for tag in soup.find_all("i"):
        tag.name = "em"
    for tag in list(soup.find_all(True)):
        if tag.name not in ALLOWED:
            tag.unwrap()
            continue
        tag.attrs = {}
    html = soup.decode_contents().strip()
    html = re.sub(r"\n{3,}", "\n\n", html)
    if len(html) > MAX_HTML and not _capped:
        return sanitize_description_html(html[:MAX_HTML], _capped=True)
    if len(html) > MAX_HTML:
        html = html[:MAX_HTML]
    return html


def plain_from_fragment(fragment: str) -> str:
    """Plain search text from a sanitized fragment."""
    if not isinstance(fragment, str) or not fragment.strip():
        return ""
    text = BeautifulSoup(fragment, "html.parser").get_text(separator="\n", strip=True)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def description_html_or_blank(raw: str) -> str:
    """Sanitized fragment only when a structural tag survived."""
    frag = sanitize_description_html(raw)
    if not frag or not _STRUCT_RE.search(frag):
        return ""
    return frag
