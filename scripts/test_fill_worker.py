#!/usr/bin/env python3
"""HTTP/protocol unit tests for scripts/fill_worker.py (dummy-only; no real fill)."""
from __future__ import annotations

import json
import os
import sys
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock
from urllib import error, request

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import fill_worker as fw  # noqa: E402


class FillWorkerHTTPTests(unittest.TestCase):
    def setUp(self) -> None:
        self._prev_token = fw.WORKER_TOKEN
        fw.WORKER_TOKEN = "test-fill-worker-secret"
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), fw.FillWorkerHandler)
        self.port = self.server.server_address[1]
        self.base = f"http://127.0.0.1:{self.port}"
        self._thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self._thread.start()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        fw.WORKER_TOKEN = self._prev_token

    def _json(self, method: str, path: str, *, token: str | None = None, body: dict | None = None):
        data = None if body is None else json.dumps(body).encode()
        headers = {"Content-Type": "application/json"}
        if token is not None:
            headers["Authorization"] = f"Bearer {token}"
        req = request.Request(
            self.base + path,
            data=data,
            method=method,
            headers=headers,
        )
        try:
            with request.urlopen(req, timeout=5) as resp:
                raw = resp.read()
                return resp.status, json.loads(raw.decode() or "{}")
        except error.HTTPError as exc:
            raw = exc.read()
            try:
                payload = json.loads(raw.decode() or "{}")
            except json.JSONDecodeError:
                payload = {"raw": raw.decode(errors="replace")}
            return exc.code, payload

    def test_health_ok_without_auth(self):
        status, body = self._json("GET", "/health")
        self.assertEqual(status, 200)
        self.assertTrue(body.get("ok"))
        self.assertEqual(body.get("service"), "fill_worker")

    def test_unknown_get_404(self):
        status, body = self._json("GET", "/nope")
        self.assertEqual(status, 404)
        self.assertIn("error", body)

    def test_fill_forbidden_without_token(self):
        status, body = self._json(
            "POST",
            "/fill",
            body={"job_id": "j1", "apply_url": "https://example.com/a", "callback_url": "http://127.0.0.1/cb"},
        )
        self.assertEqual(status, 403)
        self.assertEqual(body.get("error"), "forbidden")

    def test_fill_forbidden_wrong_token(self):
        status, body = self._json(
            "POST",
            "/fill",
            token="wrong",
            body={"job_id": "j1", "apply_url": "https://example.com/a", "callback_url": "http://127.0.0.1/cb"},
        )
        self.assertEqual(status, 403)

    def test_fill_requires_job_id(self):
        status, body = self._json(
            "POST",
            "/fill",
            token=fw.WORKER_TOKEN,
            body={"apply_url": "https://example.com/a", "callback_url": "http://127.0.0.1/cb"},
        )
        self.assertEqual(status, 400)
        self.assertEqual(body.get("error"), "job_id required")

    def test_fill_bad_json(self):
        req = request.Request(
            self.base + "/fill",
            data=b"{not-json",
            method="POST",
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {fw.WORKER_TOKEN}",
            },
        )
        with self.assertRaises(error.HTTPError) as cm:
            request.urlopen(req, timeout=5)
        self.assertEqual(cm.exception.code, 400)

    def test_fill_accepts_and_spawns_job(self):
        started = threading.Event()
        captured: dict = {}

        def fake_run(payload, *, worker_token: str):
            captured["payload"] = payload
            captured["token"] = worker_token
            started.set()

        with mock.patch.object(fw, "_run_fill_job", side_effect=fake_run):
            status, body = self._json(
                "POST",
                "/fill",
                token=fw.WORKER_TOKEN,
                body={
                    "job_id": "dummy-job-1",
                    "apply_url": "https://example.com/apply",
                    "callback_url": "http://127.0.0.1:9/cb",
                    "test_mode": True,
                    "headed": False,
                },
            )
            self.assertEqual(status, 202)
            self.assertTrue(body.get("accepted"))
            self.assertEqual(body.get("job_id"), "dummy-job-1")
            self.assertTrue(started.wait(timeout=3), "worker thread did not start")
            self.assertEqual(captured["token"], fw.WORKER_TOKEN)
            self.assertEqual(captured["payload"]["job_id"], "dummy-job-1")
            self.assertTrue(captured["payload"]["test_mode"])

    def test_post_callback_sends_bearer(self):
        seen: dict = {}

        class FakeResp:
            def read(self):
                return b"{}"

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def fake_urlopen(req, timeout=15):
            seen["url"] = req.full_url
            seen["auth"] = req.headers.get("Authorization") or req.get_header("Authorization")
            seen["method"] = req.get_method()
            seen["body"] = json.loads(req.data.decode())
            return FakeResp()

        with mock.patch.object(fw.urllib.request, "urlopen", side_effect=fake_urlopen):
            fw._post_callback(
                "http://dashboard.example/api/fill_progress",
                "shared-secret",
                {"job_id": "j1", "event": "fill", "detail": "hi"},
            )
        self.assertEqual(seen["method"], "POST")
        self.assertEqual(seen["auth"], "Bearer shared-secret")
        self.assertEqual(seen["body"]["job_id"], "j1")

    def test_main_requires_token(self):
        prev = os.environ.get("JOBHUNTER_FILL_WORKER_TOKEN")
        os.environ.pop("JOBHUNTER_FILL_WORKER_TOKEN", None)
        fw.WORKER_TOKEN = ""
        try:
            with mock.patch.object(sys, "argv", ["fill_worker.py"]):
                with self.assertRaises(SystemExit) as cm:
                    fw.main()
            self.assertNotEqual(cm.exception.code, 0)
        finally:
            if prev is None:
                os.environ.pop("JOBHUNTER_FILL_WORKER_TOKEN", None)
            else:
                os.environ["JOBHUNTER_FILL_WORKER_TOKEN"] = prev


if __name__ == "__main__":
    unittest.main()
