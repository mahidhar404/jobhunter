#!/usr/bin/env python3
"""JD view toggle: champion chain and one-job raw text. Dummy strings only."""

from __future__ import annotations

import json
import subprocess
import sys
from html import unescape
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from http_jobs import try_handle_detail_get  # noqa: E402

JS = HERE / "static" / "jd_format.js"
FIXTURE = "A&amp;nbsp;B\n---\nKeep\n<script>alert(1)</script>\n======\n"

_NODE = r"""
const fs = require("fs");
let buf = "";
process.stdin.on("data", (d) => { buf += d; });
process.stdin.on("end", () => {
  const payload = JSON.parse(buf);
  const mod = require(payload.js);
  const src = fs.readFileSync(payload.js, "utf8");
  const start = src.indexOf("function formatJdHtml(");
  const fn = src.slice(start, src.indexOf("\n  function ", start));
  const champion = mod.formatJdChampionHtml(payload.fixture);
  const formatted = mod.formatJdHtml(payload.decoded);
  process.stdout.write(JSON.stringify({
    champion,
    formatted,
    plain: mod.formatJdHtml(payload.fixture),
    championCallsDefault: fn.indexOf("formatJdChampionHtml") !== -1,
    hasControl: src.indexOf("jd-view-btn") !== -1 && src.indexOf("description/raw") !== -1 && src.indexOf('"current"') !== -1,
    modes: ["Super original", "Current", "Champion"].filter((label) => src.indexOf(label) !== -1)
  }));
});
"""


def _decode(text: str) -> str:
    cur = text
    for _ in range(3):
        nxt = unescape(cur)
        if nxt == cur:
            break
        cur = nxt
    return cur


def _restore(source: str, html: str) -> str:
    import re

    visible = re.sub(r"<[^>]+>", " ", html or "")
    extra = []
    for line in (source or "").splitlines():
        token = line.strip()
        if re.fullmatch(r"[-=]{3,}", token) and token not in visible:
            extra.append(f'<p class="jd-p">{token}</p>')
            visible += " " + token
    if not extra:
        return html or ""
    return (html or "") + "".join(extra)


class _Handler:
    def __init__(self, *, reject=False):
        self.reject = reject
        self.payload = None
        self.status = 200
        self.headers = None

    def _reject_if_unauthenticated(self):
        if not self.reject:
            return False
        self.payload = {"error": "forbidden"}
        self.status = 403
        return True

    def _send_json(self, payload, status=200, headers=None):
        self.payload = payload
        self.status = status
        self.headers = headers


def _detail(handler, parts, fetch, sanitize):
    return try_handle_detail_get(
        handler,
        parts,
        None,
        search_jobs=lambda *a, **k: [],
        read_job_list=lambda: [],
        fetch_description=fetch,
        sanitize_description=sanitize,
        load_job=lambda job_id: None,
        copy_kit=lambda *a, **k: {},
        parse_test_mode=lambda q: True,
        resume_latex=lambda job: {},
        slim_job=lambda job: job,
        job_activity=lambda *a, **k: [],
    )


def test_champion_matches_chain_and_default_formatter_is_unchanged():
    decoded = _decode(FIXTURE)
    proc = subprocess.run(
        ["node", "-e", _NODE],
        input=json.dumps({"js": str(JS), "fixture": FIXTURE, "decoded": decoded}),
        text=True,
        capture_output=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    out = json.loads(proc.stdout)
    assert out["champion"] == out["formatted"]
    assert "nbsp" not in out["champion"]
    assert "<h2" in out["champion"]
    assert '<p class="jd-p">---</p>' not in out["champion"]
    assert '<p class="jd-p">======</p>' not in out["champion"]
    assert "<script>" not in out["champion"]
    assert "&lt;script&gt;" in out["champion"]
    assert out["plain"] == out["champion"]
    assert out["championCallsDefault"] is False
    assert out["modes"] == ["Super original", "Current", "Champion"]
    assert out["hasControl"] is True


def test_raw_route_is_one_job_and_description_stays_sanitized():
    raw = FIXTURE
    calls = []

    def fetch(job_id):
        calls.append(job_id)
        if job_id == "dummy-view":
            return raw, "jd_full.txt"
        return None, "none"

    raw_h = _Handler()
    assert _detail(
        raw_h,
        ["api", "jobs", "dummy-view", "description", "raw"],
        fetch,
        lambda text: "SANITIZED",
    )
    assert raw_h.status == 200
    assert raw_h.payload["raw"] == raw
    assert raw_h.payload["source"] == "jd_full.txt"
    assert "job_description" not in raw_h.payload
    assert "description_html" not in raw_h.payload
    assert raw_h.headers["Cache-Control"] == "private, no-store"
    assert calls == ["dummy-view"]

    desc = _Handler()
    assert _detail(
        desc,
        ["api", "jobs", "dummy-view", "description"],
        fetch,
        lambda text: "SANITIZED",
    )
    assert desc.payload["job_description"] == "SANITIZED"
    assert "raw" not in desc.payload

    bad = _Handler()
    assert _detail(
        bad,
        ["api", "jobs", "..", "description", "raw"],
        lambda job_id: (_ for _ in ()).throw(AssertionError("fetch")),
        lambda text: text,
    )
    assert bad.status == 400

    missing = _Handler()
    assert _detail(
        missing,
        ["api", "jobs", "missing-dummy", "description", "raw"],
        fetch,
        lambda text: text,
    )
    assert missing.status == 404

    blocked = _Handler(reject=True)
    assert _detail(
        blocked,
        ["api", "jobs", "dummy-view", "description", "raw"],
        fetch,
        lambda text: text,
    )
    assert blocked.status == 403
    assert calls.count("dummy-view") == 2


def test_jd_format_etag_follows_file_bytes():
    import os
    import tempfile

    import http_static

    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        jd = root / "jd_format.js"
        jd.write_text("var a = 1;\n", encoding="utf-8")
        os.utime(jd, ns=(2_000_000_000, 2_000_000_000))
        first = http_static._etag_for("application/javascript", "build1", jd)
        jd.write_text("var a = 22;\n", encoding="utf-8")
        os.utime(jd, ns=(3_000_000_000, 3_000_000_000))
        second = http_static._etag_for("application/javascript", "build1", jd)
        assert first != second
        assert first.startswith('"build1.')
        app = root / "app.js"
        app.write_text("var a = 1;\n", encoding="utf-8")
        assert http_static._etag_for("application/javascript", "build1", app) == '"build1"'


def test_champion_keeps_html_lists_and_patches_current():
    html = (
        "<p>About Acme</p><ul>"
        "<li>Build radar models for the team.</li>"
        "<li>Test prototypes in the lab.</li>"
        "<li>Share results with the group.</li>"
        "</ul><h3>About the Job</h3>"
        "<p>Turn a mission question into a tractable problem. A&amp;nbsp;B</p>"
    )
    plain = (
        "About Acme\n"
        "Build radar models for the team.\n"
        "Test prototypes in the lab.\n"
        "Share results with the group.\n"
        "About the Job\n"
        "Turn a mission question into a tractable problem. A&amp;nbsp;B\n"
        "---\n"
    )
    wall = "A&amp;nbsp;B " + ("radar research stays one paragraph " * 30)
    spaced = (
        "First sentence about the work.\n\n"
        "Second sentence about the team.\n\n"
        "Third sentence about the mission."
    )
    proc = subprocess.run(
        ["node", "-e", _CHOICE],
        input=json.dumps({
            "js": str(JS),
            "html": html,
            "plain": plain,
            "wall": wall,
            "spaced": spaced,
        }),
        text=True,
        capture_output=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    out = json.loads(proc.stdout)
    assert out["plainLi"] == 0
    assert out["currentLi"] == 3
    assert out["currentHeads"] >= 1
    assert out["li"] >= 3
    assert out["heads"] >= 1
    assert out["source"] == "current"
    assert "nbsp" not in out["html"]
    assert "---" in out["html"]
    assert out["keptListText"] is True
    assert out["wallSource"] == "plain"
    assert out["wallHtml"] == out["wallChain"]
    assert out["spacedSource"] == "current"
    assert out["spacedLi"] >= out["spacedCurrentLi"]
    assert out["callsDefault"] is False
    assert out["defaultMode"] is True


_CHOICE = r"""
const fs = require("fs");
let buf = "";
process.stdin.on("data", (d) => { buf += d; });
process.stdin.on("end", () => {
  const payload = JSON.parse(buf);
  const mod = require(payload.js);
  const src = fs.readFileSync(payload.js, "utf8");
  const start = src.indexOf("function formatJdHtml(");
  const fn = src.slice(start, src.indexOf("\n  function ", start));
  const current = mod.renderStoredJdHtml(payload.html);
  const choice = mod.selectJdChampion({
    plain: payload.plain,
    html: payload.html,
    currentHtml: current
  });
  const plainChain = mod.formatJdChampionHtml(payload.plain);
  const wallCurrent = mod.formatJdHtml(payload.wall);
  const wallChoice = mod.selectJdChampion({
    plain: payload.wall,
    html: "",
    currentHtml: wallCurrent
  });
  const spacedCurrent = mod.formatJdHtml(payload.spaced);
  const spacedChoice = mod.selectJdChampion({
    plain: payload.spaced,
    html: "",
    currentHtml: spacedCurrent
  });
  const count = (html, re) => (String(html || "").match(re) || []).length;
  process.stdout.write(JSON.stringify({
    li: count(choice.html, /<li\b/gi),
    heads: count(choice.html, /<h[1-4]\b/gi),
    currentLi: count(current, /<li\b/gi),
    currentHeads: count(current, /<h[1-4]\b/gi),
    plainLi: count(plainChain, /<li\b/gi),
    source: choice.source,
    note: choice.note,
    html: choice.html,
    keptListText: choice.html.indexOf("Build radar models for the team.") >= 0,
    wallSource: wallChoice.source,
    wallHtml: wallChoice.html,
    wallChain: mod.formatJdChampionHtml(payload.wall),
    spacedSource: spacedChoice.source,
    spacedLi: count(spacedChoice.html, /<li\b/gi),
    spacedCurrentLi: count(spacedCurrent, /<li\b/gi),
    callsDefault: fn.indexOf("formatJdChampionHtml") !== -1 || fn.indexOf("selectJdChampion") !== -1,
    defaultMode: src.indexOf('var mode = "current"') !== -1
  }));
});
"""


if __name__ == "__main__":
    test_champion_matches_chain_and_default_formatter_is_unchanged()
    test_champion_keeps_html_lists_and_patches_current()
    test_raw_route_is_one_job_and_description_stays_sanitized()
    test_jd_format_etag_follows_file_bytes()
    print("ok")
