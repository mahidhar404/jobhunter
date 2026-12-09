"""Gzip negotiation for dashboard static files. Dummy bytes only."""

from __future__ import annotations

import gzip
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import http_static  # noqa: E402

APP_JS = HERE / "static" / "app.js"
_IMMUTABLE = "public, max-age=31536000, immutable"
_REVALIDATE = "public, max-age=0, must-revalidate"


class _W:
    def __init__(self, chunks: list[bytes]):
        self._chunks = chunks

    def write(self, data: bytes) -> None:
        self._chunks.append(data)


class _H:
    def __init__(self, path: str = "/app.js", headers: dict | None = None):
        self.path = path
        self.headers = {} if headers is None else headers
        self.code = None
        self.sent: list[tuple[str, str]] = []
        self.chunks: list[bytes] = []
        self.files: list[str] = []
        self.wfile = _W(self.chunks)

    def send_response(self, code: int) -> None:
        self.code = code

    def send_header(self, name: str, value: str) -> None:
        self.sent.append((name, value))

    def end_headers(self) -> None:
        return None

    def header(self, name: str) -> str | None:
        for key, value in reversed(self.sent):
            if key == name:
                return value
        return None

    def _send_file(self, path, content_type, inline_filename=None, *, attachment=False, extra_headers=None):
        data = Path(path).read_bytes()
        self.files.append(Path(path).name)
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        for key, value in (extra_headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(data)

    def _send_json(self, obj=None, status=200, **kwargs):
        self.code = status

    def _serve_login_or_index(self):
        self.files.append("index-gate")


def _reset() -> None:
    http_static.reset_static_gzip_cache()


def test_fingerprint_cache_control_matrix():
    """Portal custom ?v= stamps long-cache; HTML and bare JS revalidate."""
    assert (
        http_static.static_cache_control(
            content_type="application/javascript",
            filename="portal.js",
            query_v="blaze-1",
            build_id="abc",
        )
        == _IMMUTABLE
    )
    assert (
        http_static.static_cache_control(
            content_type="text/css",
            filename="portal.css",
            query_v="portal-resume-1",
            build_id="abc",
        )
        == _IMMUTABLE
    )
    assert (
        http_static.static_cache_control(
            content_type="application/javascript",
            filename="jd_format.js",
            query_v="jd-links-1",
            build_id="abc",
        )
        == _IMMUTABLE
    )
    assert (
        http_static.static_cache_control(
            content_type="application/javascript",
            filename="portal.js",
            query_v="",
            build_id="abc",
        )
        == _REVALIDATE
    )
    assert (
        http_static.static_cache_control(
            content_type="text/html",
            filename="portal.html",
            query_v="blaze-1",
            build_id="abc",
        )
        == _REVALIDATE
    )
    assert "no-store" in http_static.static_cache_control(
        content_type="application/javascript",
        filename="satellite_nav.js",
        query_v="x",
        build_id="x",
    )


def test_app_js_gzip_is_under_40_percent_and_cached_by_stat():
    _reset()
    raw = APP_JS.read_bytes()
    assert len(raw) > 400_000
    key = http_static.static_gzip_cache_key(APP_JS)
    assert key is not None
    assert key[0] == str(APP_JS)
    assert key[2] == len(raw)
    first = http_static.cached_static_gzip(APP_JS)
    second = http_static.cached_static_gzip(APP_JS)
    assert first is not None and first is second
    assert http_static.static_gzip_cached(key) is first
    assert first[:2] == b"\x1f\x8b"
    assert gzip.decompress(first) == raw
    assert len(first) < int(0.4 * len(raw))


def test_suffixes_and_png_skip():
    _reset()
    import tempfile

    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        for name, text in (("a.svg", "<svg/>"), ("a.json", '{"ok":1}'), ("a.css", "body{}")):
            path = root / name
            path.write_text(text, encoding="utf-8")
            gz = http_static.cached_static_gzip(path)
            assert gz is not None
            assert gzip.decompress(gz) == text.encode()
        png = root / "a.png"
        png.write_bytes(b"\x89PNG")
        assert http_static.cached_static_gzip(png) is None


def test_cache_key_changes_when_file_changes():
    _reset()
    import os
    import tempfile

    with tempfile.TemporaryDirectory() as td:
        path = Path(td) / "app.js"
        path.write_bytes(b"var a = 1;\n" * 50)
        os.utime(path, ns=(1_000_000_000, 1_000_000_000))
        first = http_static.cached_static_gzip(path)
        path.write_bytes(b"var b = 2;\n" * 80)
        os.utime(path, ns=(2_000_000_000, 2_000_000_000))
        second = http_static.cached_static_gzip(path)
        assert first is not None and second is not None
        assert first is not second
        assert gzip.decompress(second) == path.read_bytes()


def test_head_gzip_and_identity_headers():
    _reset()
    import tempfile

    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        body = b"function hi(){return 1;}\n" * 40
        (root / "app.js").write_bytes(body)
        gz = _H("/app.js?v=build1", {"Accept-Encoding": "gzip, deflate"})
        assert http_static.try_handle_head(gz, ["app.js"], static_dir=root, build_id="build1")
        assert gz.code == 200
        assert gz.header("Content-Encoding") == "gzip"
        assert gz.header("Vary") == "Accept-Encoding"
        assert gz.header("Cache-Control") == _IMMUTABLE
        payload = http_static.cached_static_gzip(root / "app.js")
        assert payload is not None
        assert gz.header("Content-Length") == str(len(payload))
        assert gz.chunks == []

        raw = _H("/app.js", {})
        assert http_static.try_handle_head(raw, ["app.js"], static_dir=root, build_id="build1")
        assert raw.header("Content-Encoding") is None
        assert raw.header("Vary") == "Accept-Encoding"
        assert raw.header("Content-Length") == str(len(body))
        assert raw.header("Cache-Control") == _REVALIDATE
        assert raw.header("ETag") == '"build1"'

        # Any non-empty ?v= is a fingerprint URL → immutable (HTML bumps v on deploy).
        stale = _H("/app.js?v=old", {"Accept-Encoding": "gzip"})
        assert http_static.try_handle_head(stale, ["app.js"], static_dir=root, build_id="build1")
        assert stale.header("Cache-Control") == _IMMUTABLE
        assert stale.header("Content-Encoding") == "gzip"

        refused = _H("/app.js", {"Accept-Encoding": "gzip;q=0, deflate"})
        assert http_static.try_handle_head(refused, ["app.js"], static_dir=root, build_id="build1")
        assert refused.header("Content-Encoding") is None
        assert refused.header("Content-Length") == str(len(body))
        assert refused.header("Vary") == "Accept-Encoding"


def test_head_304_and_missing():
    import tempfile

    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        (root / "app.js").write_bytes(b"var x = 1;\n" * 30)
        hit = _H("/app.js", {"If-None-Match": '"build1"', "Accept-Encoding": "gzip"})
        assert http_static.try_handle_head(hit, ["app.js"], static_dir=root, build_id="build1")
        assert hit.code == 304
        assert hit.chunks == []
        assert hit.header("Vary") == "Accept-Encoding"
        assert hit.header("Content-Encoding") is None
        assert hit.header("ETag") == '"build1"'
        assert hit.header("Cache-Control") == _REVALIDATE
        assert hit.header("Content-Length") is None

        missing = _H("/job_sort.js", {"Accept-Encoding": "gzip"})
        assert http_static.try_handle_head(missing, ["job_sort.js"], static_dir=root, build_id="build1")
        assert missing.code == 404
        assert missing.header("Vary") == "Accept-Encoding"


def test_get_gzip_writes_payload_and_identity_stays_raw():
    _reset()
    import tempfile

    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        body = b"/* theme */\n" + (b"body{color:#111}\n" * 30)
        (root / "theme.css").write_bytes(body)
        gz = _H("/theme.css?v=build1", {"Accept-Encoding": "gzip"})
        assert http_static.try_handle_get(gz, ["theme.css"], static_dir=root, build_id="build1")
        assert gz.files == []
        assert gz.code == 200
        assert gz.header("Content-Encoding") == "gzip"
        assert gz.header("Vary") == "Accept-Encoding"
        assert gz.header("Cache-Control") == _IMMUTABLE
        assert gz.chunks and gzip.decompress(gz.chunks[0]) == body
        assert gz.header("Content-Length") == str(len(gz.chunks[0]))

        plain = _H("/theme.css", {"Accept-Encoding": "identity"})
        assert http_static.try_handle_get(plain, ["theme.css"], static_dir=root, build_id="build1")
        assert plain.files == ["theme.css"]
        assert plain.header("Content-Encoding") is None
        assert plain.header("Vary") == "Accept-Encoding"
        assert plain.chunks == [body]


def test_get_html_stamp_and_service_worker_and_redirect():
    _reset()
    import tempfile

    import dashboard_auth

    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        (root / "index.html").write_text(
            '<head></head><script src="/app.js"></script><script>boot()</script>',
            encoding="utf-8",
        )

        class _Gate(_H):
            def _serve_login_or_index(self):
                self._send_file(root / "index.html", "text/html")

        page = _Gate("/", {"Accept-Encoding": "gzip"})
        assert http_static.try_handle_get(page, [], static_dir=root, build_id="build9")
        assert page.header("Content-Encoding") == "gzip"
        assert page.header("Vary") == "Accept-Encoding"
        assert page.header("Cache-Control") == _REVALIDATE
        decoded = gzip.decompress(page.chunks[0])
        assert b'src="/app.js?v=build9"' in decoded
        assert b'name="jh-build" content="build9"' in decoded
        assert f'content="{dashboard_auth._dashboard_bound_port}"'.encode() in decoded
        assert b'nonce="' in decoded
        assert b"<script>boot()</script>" not in decoded

        (root / "service-worker.js").write_text("self.addEventListener('fetch',()=>{})\n", encoding="utf-8")
        sw = _H("/service-worker.js", {"Accept-Encoding": "gzip"})
        assert http_static.try_handle_get(sw, ["service-worker.js"], static_dir=root, build_id="build9")
        assert sw.header("Content-Encoding") == "gzip"
        assert sw.header("Service-Worker-Allowed") == "/"
        assert sw.header("Cache-Control") == "no-cache, no-store, must-revalidate"
        assert sw.header("Vary") == "Accept-Encoding"

        classic = _H("/classic", {"Accept-Encoding": "gzip"})
        assert http_static.try_handle_get(classic, ["classic"], static_dir=root, build_id="build9")
        assert classic.code == 302
        assert classic.header("Location") == "/"
        assert classic.header("Vary") == "Accept-Encoding"


def test_existing_static_js_including_omnidex_beta():
    _reset()
    import tempfile

    live = http_static.resolve_static(["omnidex-beta.js"], HERE / "static")
    assert live is not None
    live_path, live_ctype = live
    assert live_path.name == "omnidex-beta.js"
    assert live_ctype == "application/javascript"
    assert live_path.is_file()
    assert live_path.stat().st_size > 0

    assert http_static.resolve_static(["..", "secrets.js"], HERE / "static") is None
    assert http_static.resolve_static([".hidden.js"], HERE / "static") is None
    assert http_static.resolve_static(["missing-widget.js"], HERE / "static") is None
    assert http_static.resolve_static(["index.html"], HERE / "static") is None
    assert http_static.resolve_static(["portal.html"], HERE / "static") is None
    assert "no-store" in http_static.static_cache_control(
        content_type="application/javascript",
        filename="satellite_nav.js",
        query_v="build1",
        build_id="build1",
    )
    assert "no-store" in http_static.static_cache_control(
        content_type="text/css",
        filename="satellite.css",
        query_v="build1",
        build_id="build1",
    )

    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        body = b"window.OmniDexBeta=function(){};\n" * 8
        (root / "omnidex-beta.js").write_bytes(body)
        nested = root / "vendor" / "leaflet"
        nested.mkdir(parents=True)
        (nested / "leaflet.js").write_bytes(b"/* leaflet */\n" * 20)

        gz = _H("/omnidex-beta.js?v=beta2", {"Accept-Encoding": "gzip"})
        assert http_static.try_handle_get(
            gz, ["omnidex-beta.js"], static_dir=root, build_id="build1"
        )
        assert gz.code == 200
        assert gz.header("Content-Type") == "application/javascript"
        assert gz.header("Content-Encoding") == "gzip"
        assert gz.header("Vary") == "Accept-Encoding"
        # Custom fingerprint (?v=beta2) long-caches; HTML must bump v on change.
        assert gz.header("Cache-Control") == _IMMUTABLE
        assert gz.chunks and gzip.decompress(gz.chunks[0]) == body

        pinned = _H("/omnidex-beta.js?v=build1", {"Accept-Encoding": "gzip"})
        assert http_static.try_handle_get(
            pinned, ["omnidex-beta.js"], static_dir=root, build_id="build1"
        )
        assert pinned.header("Cache-Control") == _IMMUTABLE

        unversioned = _H("/omnidex-beta.js", {"Accept-Encoding": "gzip"})
        assert http_static.try_handle_get(
            unversioned, ["omnidex-beta.js"], static_dir=root, build_id="build1"
        )
        assert unversioned.header("Cache-Control") == _REVALIDATE
        assert unversioned.header("ETag") == '"build1"'

        plain = _H("/omnidex-beta.js?v=beta2", {"Accept-Encoding": "identity"})
        assert http_static.try_handle_get(
            plain, ["omnidex-beta.js"], static_dir=root, build_id="build1"
        )
        assert plain.code == 200
        assert plain.files == ["omnidex-beta.js"]
        assert plain.chunks == [body]

        vendor = http_static.resolve_static(["vendor", "leaflet", "leaflet.js"], root)
        assert vendor is not None and vendor[1] == "application/javascript"

        escaped = http_static.try_handle_get(
            _H("/../omnidex-beta.js"), ["..", "omnidex-beta.js"], static_dir=root
        )
        assert escaped is False
