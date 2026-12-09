#!/usr/bin/env python3
"""Mac-side HTTP worker: runs fast_fill locally (headed Chrome).

Windows dashboard delegates POST /fill when JOBHUNTER_FILL_WORKER_URL is set.
Reports progress to the dashboard callback URL with Bearer token auth.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FASTFILL_SCRIPT = ROOT / "scripts" / "fastfill" / "fast_fill.py"
PYTHON_BIN = ROOT / ".venv" / "bin" / "python3"

WORKER_TOKEN = (os.environ.get("JOBHUNTER_FILL_WORKER_TOKEN") or "").strip()
WORKER_HOST = (os.environ.get("JOBHUNTER_FILL_WORKER_HOST") or "127.0.0.1").strip()
WORKER_PORT = int((os.environ.get("JOBHUNTER_FILL_WORKER_PORT") or "8791").strip() or "8791")


def _post_callback(callback_url: str, token: str, payload: dict) -> None:
    body = json.dumps(payload).encode()
    req = urllib.request.Request(
        callback_url,
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {token}",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            resp.read()
    except Exception as e:
        print(f"warn: fill worker callback failed: {e}", file=sys.stderr)


def _run_fill_job(payload: dict, *, worker_token: str) -> None:
    job_id = str(payload.get("job_id") or "").strip()
    apply_url = str(payload.get("apply_url") or "").strip()
    callback_url = str(payload.get("callback_url") or "").strip()
    test_mode = bool(payload.get("test_mode", True))
    headed = bool(payload.get("headed", True))
    timeout_s = int(payload.get("timeout_s") or 900)
    log_name = str(payload.get("log_name") or f"fill_worker_{job_id}.log")

    if not job_id or not apply_url or not callback_url:
        return

    log_path = ROOT / "logs" / log_name
    log_path.parent.mkdir(parents=True, exist_ok=True)

    _post_callback(
        callback_url,
        worker_token,
        {"job_id": job_id, "event": "fill", "detail": "Mac fill worker started fast_fill"},
    )

    py = PYTHON_BIN if PYTHON_BIN.is_file() else Path(sys.executable)
    cmd = [
        str(py),
        "-u",
        str(FASTFILL_SCRIPT),
        apply_url,
        "--job-id",
        job_id,
        "--out",
        str(ROOT / "logs" / f"fastfill_report_{job_id}.json"),
    ]
    if test_mode:
        cmd.append("--test-mode")
    if headed:
        cmd.append("--headed")
        cmd.append("--force-live")

    env = os.environ.copy()
    env.setdefault("TEST_MODE", "1" if test_mode else "0")

    exit_code = -1
    timed_out = False
    try:
        with open(log_path, "w", encoding="utf-8") as log_file:
            proc = subprocess.Popen(
                cmd,
                cwd=str(ROOT),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                env=env,
                text=True,
                bufsize=1,
                start_new_session=True,
            )
            assert proc.stdout is not None
            deadline = __import__("time").monotonic() + max(1, timeout_s)
            for line in proc.stdout:
                log_file.write(line)
                log_file.flush()
                detail = line.strip()
                if detail:
                    _post_callback(
                        callback_url,
                        worker_token,
                        {"job_id": job_id, "event": "fill", "detail": detail[:500]},
                    )
                if __import__("time").monotonic() >= deadline:
                    timed_out = True
                    proc.kill()
                    break
            try:
                exit_code = proc.wait(timeout=10)
            except Exception:
                exit_code = -1
    except Exception as e:
        _post_callback(
            callback_url,
            worker_token,
            {"job_id": job_id, "event": "error", "detail": str(e)[:500]},
        )

    _post_callback(
        callback_url,
        worker_token,
        {
            "job_id": job_id,
            "event": "run_end",
            "detail": f"fast_fill exit {exit_code}",
            "exit_code": exit_code,
            "timed_out": timed_out,
        },
    )


class FillWorkerHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def _send_json(self, obj: dict, status: int = 200) -> None:
        body = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _authorized(self) -> bool:
        if not WORKER_TOKEN:
            return False
        hdr = (self.headers.get("Authorization") or "").strip()
        return hdr == f"Bearer {WORKER_TOKEN}"

    def do_GET(self):
        if self.path.rstrip("/") == "/health":
            self._send_json({"ok": True, "service": "fill_worker"})
            return
        self._send_json({"error": "not found"}, 404)

    def do_POST(self):
        if self.path.rstrip("/") != "/fill":
            self._send_json({"error": "not found"}, 404)
            return
        if not self._authorized():
            self._send_json({"error": "forbidden"}, 403)
            return
        length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(length) if length else b"{}"
        try:
            payload = json.loads(raw) if raw.strip() else {}
        except json.JSONDecodeError:
            self._send_json({"error": "bad json"}, 400)
            return
        if not isinstance(payload, dict):
            self._send_json({"error": "bad json"}, 400)
            return
        job_id = str(payload.get("job_id") or "").strip()
        if not job_id:
            self._send_json({"error": "job_id required"}, 400)
            return
        threading.Thread(
            target=_run_fill_job,
            args=(payload,),
            kwargs={"worker_token": WORKER_TOKEN},
            daemon=True,
            name=f"fill-worker-{job_id}",
        ).start()
        self._send_json({"ok": True, "accepted": True, "job_id": job_id}, 202)


def main() -> None:
    parser = argparse.ArgumentParser(description="Mac fill worker HTTP server")
    parser.add_argument("--host", default=WORKER_HOST)
    parser.add_argument("--port", type=int, default=WORKER_PORT)
    args = parser.parse_args()
    if not WORKER_TOKEN:
        raise SystemExit(
            "JOBHUNTER_FILL_WORKER_TOKEN is required — set a shared secret "
            "matching the Windows dashboard."
        )
    server = ThreadingHTTPServer((args.host, args.port), FillWorkerHandler)
    print(f"fill worker listening on http://{args.host}:{args.port}")
    server.serve_forever()


if __name__ == "__main__":
    main()
