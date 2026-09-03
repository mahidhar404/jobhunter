"""Unit tests for portable JobHunter runtime (lock, queue, doctor, enrich)."""

from __future__ import annotations

import json
import os
import socket
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

from jobhunter.platform.lock import (  # noqa: E402
    LOCK_EX,
    LOCK_NB,
    LOCK_UN,
    LockBusy,
    flock,
    try_flock,
)
from jobhunter.platform.process import port_in_use  # noqa: E402
from jobhunter import doctor as doctor_mod  # noqa: E402
from jobhunter import queue as work_queue  # noqa: E402
from jobhunter import runtime  # noqa: E402
from jobhunter import supervisor as supervisor_mod  # noqa: E402
from jobhunter.worker import process_task  # noqa: E402


class PlatformLockTests(unittest.TestCase):
    def test_exclusive_lock_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "x.lock"
            path.write_text("")
            with open(path, "r+") as fh:
                self.assertTrue(try_flock(fh, exclusive=True))
                flock(fh, LOCK_UN)

    def test_nonblocking_second_lock_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "x.lock"
            path.write_text("")
            fh1 = open(path, "r+")
            fh2 = open(path, "r+")
            try:
                flock(fh1, LOCK_EX)
                self.assertFalse(try_flock(fh2, exclusive=True))
                flock(fh1, LOCK_UN)
                self.assertTrue(try_flock(fh2, exclusive=True))
                flock(fh2, LOCK_UN)
            finally:
                fh1.close()
                fh2.close()

    def test_windows_import_does_not_use_fcntl(self) -> None:
        import jobhunter.platform.lock as lock_mod

        src = Path(lock_mod.__file__).read_text(encoding="utf-8")
        self.assertNotIn("import fcntl\n", src.split("def _posix_flock")[0])
        self.assertIn("import fcntl as _fcntl", src)


class ProcessAdapterTests(unittest.TestCase):
    def test_port_in_use_false_on_closed(self) -> None:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        sock.close()
        self.assertFalse(port_in_use(port, "127.0.0.1"))

    def test_port_in_use_true_when_listening(self) -> None:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("127.0.0.1", 0))
        sock.listen(1)
        port = sock.getsockname()[1]
        try:
            self.assertTrue(port_in_use(port, "127.0.0.1"))
        finally:
            sock.close()

    def test_pids_matching_finds_spawned(self) -> None:
        import subprocess

        from jobhunter.platform.process import pids_matching

        marker = "jh_pid_probe_unique_9f3a"
        proc = subprocess.Popen(
            [sys.executable, "-c", f"import time; time.sleep(12)  # {marker}"]
        )
        try:
            found = pids_matching(marker)
            self.assertIn(proc.pid, found)
        finally:
            proc.kill()
            proc.wait(timeout=3)


class QueueTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.qpath = Path(self._tmpdir.name) / "work_queue.json"
        self._prev = os.environ.get("JOBHUNTER_QUEUE_FILE")
        self._store = os.environ.get("JOBS_STORE")
        os.environ["JOBHUNTER_QUEUE_FILE"] = str(self.qpath)
        os.environ["JOBS_STORE"] = "json"

    def tearDown(self) -> None:
        if self._prev is None:
            os.environ.pop("JOBHUNTER_QUEUE_FILE", None)
        else:
            os.environ["JOBHUNTER_QUEUE_FILE"] = self._prev
        if self._store is None:
            os.environ.pop("JOBS_STORE", None)
        else:
            os.environ["JOBS_STORE"] = self._store
        self._tmpdir.cleanup()

    def test_enqueue_claim_complete(self) -> None:
        tid = work_queue.enqueue("enrich", "job-1", {"force": False})
        self.assertGreaterEqual(tid, 1)
        self.assertEqual(work_queue.depth("pending"), 1)
        task = work_queue.claim_next()
        assert task is not None
        self.assertEqual(task["kind"], "enrich")
        self.assertEqual(task["job_id"], "job-1")
        work_queue.complete(
            tid, ok=True, result={"ok": True, "jd_filled": True}, http_status=200
        )
        got = work_queue.get_task(tid)
        assert got is not None
        self.assertEqual(got["status"], "done")
        self.assertEqual(got["result"]["http_status"], 200)
        self.assertTrue(got["result"]["body"]["jd_filled"])

    def test_wait_for_task_timeout(self) -> None:
        tid = work_queue.enqueue("enrich", "slow", {})
        out = work_queue.wait_for_task(tid, timeout_s=0.15)
        self.assertEqual(out.get("status"), "error")
        self.assertEqual(out.get("error"), "timeout")


class SqliteQueueTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmpdir.name) / "jobs.db"
        import jobs_db

        self._jobs_db = jobs_db
        self._prev_store = os.environ.get("JOBS_STORE")
        self._prev_q = os.environ.get("JOBHUNTER_QUEUE_FILE")
        os.environ["JOBS_STORE"] = "sqlite"
        os.environ.pop("JOBHUNTER_QUEUE_FILE", None)
        jobs_db.set_db_path(self.db_path)
        jobs_db.init_db(self.db_path)

    def tearDown(self) -> None:
        if self._prev_store is None:
            os.environ.pop("JOBS_STORE", None)
        else:
            os.environ["JOBS_STORE"] = self._prev_store
        if self._prev_q is None:
            os.environ.pop("JOBHUNTER_QUEUE_FILE", None)
        else:
            os.environ["JOBHUNTER_QUEUE_FILE"] = self._prev_q
        self._jobs_db.set_db_path(self._jobs_db.DEFAULT_DB_PATH)
        self._tmpdir.cleanup()

    def test_sqlite_enqueue_claim(self) -> None:
        tid = work_queue.enqueue("fetch-jd", "sqlite-job", {"force": True})
        self.assertEqual(work_queue.depth("pending"), 1)
        task = work_queue.claim_next(["fetch-jd"])
        assert task is not None
        self.assertEqual(task["id"], tid)
        self.assertEqual(task["job_id"], "sqlite-job")
        work_queue.complete(tid, ok=True, result={"ok": True}, http_status=200)
        self.assertEqual(work_queue.depth("pending"), 0)
        self.assertEqual(work_queue.get_task(tid)["status"], "done")


class DoctorTests(unittest.TestCase):
    def test_doctor_fails_on_port_venv_db_cdp(self) -> None:
        def boom_venv():
            return doctor_mod.Check("venv", False, "missing venv")

        def boom_db():
            return doctor_mod.Check("db", False, "missing db")

        def boom_port():
            return doctor_mod.Check("port", False, "8787 in use")

        def boom_cdp():
            return doctor_mod.Check("cdp", False, "CDP absent")

        report = doctor_mod.run_doctor(
            [boom_venv, boom_db, boom_port, boom_cdp]
        )
        self.assertFalse(report.ok)
        self.assertEqual(report.fail_names(), ["venv", "db", "port", "cdp"])
        rendered = report.render()
        self.assertIn("FAIL", rendered)
        self.assertIn("venv", rendered)

    def test_doctor_pass(self) -> None:
        report = doctor_mod.run_doctor(
            [lambda: doctor_mod.Check("venv", True, "ok")]
        )
        self.assertTrue(report.ok)


class SingletonLockTests(unittest.TestCase):
    def test_second_supervisor_lock_raises(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            logs = Path(tmp) / "logs"
            logs.mkdir()
            with mock.patch.object(supervisor_mod, "logs_dir", return_value=logs):
                a = supervisor_mod.Supervisor(roles=())
                a._lock_path = logs / "jobhunter-supervisor.lock"
                a.acquire_singleton()
                b = supervisor_mod.Supervisor(roles=())
                b._lock_path = a._lock_path
                with self.assertRaises(LockBusy):
                    b.acquire_singleton()
                a.release_singleton()
                b.acquire_singleton()
                b.release_singleton()


class EnrichWorkerTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.qpath = Path(self._tmpdir.name) / "work_queue.json"
        self._prev = os.environ.get("JOBHUNTER_QUEUE_FILE")
        self._store = os.environ.get("JOBS_STORE")
        os.environ["JOBHUNTER_QUEUE_FILE"] = str(self.qpath)
        os.environ["JOBS_STORE"] = "json"

    def tearDown(self) -> None:
        if self._prev is None:
            os.environ.pop("JOBHUNTER_QUEUE_FILE", None)
        else:
            os.environ["JOBHUNTER_QUEUE_FILE"] = self._prev
        if self._store is None:
            os.environ.pop("JOBS_STORE", None)
        else:
            os.environ["JOBS_STORE"] = self._store
        self._tmpdir.cleanup()

    def test_worker_enrich_path(self) -> None:
        tid = work_queue.enqueue("enrich", "job-9", {"force": False})
        task = work_queue.claim_next()
        assert task is not None
        with mock.patch(
            "jobhunter.tasks.run_enrich",
            return_value=(200, {"ok": True, "resolved": True, "jd_filled": True}),
        ) as fn:
            process_task(task)
        fn.assert_called_once()
        got = work_queue.get_task(tid)
        assert got is not None
        self.assertEqual(got["status"], "done")
        self.assertTrue(got["result"]["body"]["resolved"])

    def test_enqueue_and_wait_uses_worker_result(self) -> None:
        def _worker() -> None:
            time.sleep(0.05)
            task = work_queue.claim_next()
            assert task is not None
            process_task(task)

        with mock.patch(
            "jobhunter.tasks.run_enrich",
            return_value=(200, {"ok": True, "jd_filled": True, "resolved": False}),
        ):
            t = threading.Thread(target=_worker)
            t.start()
            status, body = runtime.enqueue_and_wait(
                "enrich", "job-wait", {}, timeout_s=3.0
            )
            t.join(timeout=3.0)
        self.assertEqual(status, 200)
        self.assertTrue(body.get("jd_filled"))

    def test_try_dispatch_false_when_inline(self) -> None:
        os.environ["JOBHUNTER_INLINE_WORKER"] = "1"
        try:
            self.assertFalse(runtime.worker_should_handle())
            sent = []

            class H:
                def _send_json(self, body, status=200):
                    sent.append((status, body))

            self.assertFalse(runtime.try_dispatch(H(), "enrich", "x", {}))
            self.assertEqual(sent, [])
        finally:
            os.environ.pop("JOBHUNTER_INLINE_WORKER", None)

    def test_try_dispatch_enqueues_when_separate_worker(self) -> None:
        os.environ["JOBHUNTER_SEPARATE_WORKER"] = "1"
        sent = []

        class H:
            def _send_json(self, body, status=200):
                sent.append((status, body))

        def _worker() -> None:
            deadline = time.monotonic() + 2
            task = None
            while time.monotonic() < deadline:
                task = work_queue.claim_next()
                if task:
                    break
                time.sleep(0.02)
            if task:
                process_task(task)

        try:
            with mock.patch(
                "jobhunter.tasks.run_enrich",
                return_value=(200, {"ok": True, "queued": True}),
            ):
                t = threading.Thread(target=_worker)
                t.start()
                handled = runtime.try_dispatch(H(), "enrich", "job-d", {})
                t.join(timeout=3.0)
            self.assertTrue(handled)
            self.assertEqual(sent[0][0], 200)
            self.assertTrue(sent[0][1].get("queued"))
        finally:
            os.environ.pop("JOBHUNTER_SEPARATE_WORKER", None)


class ServerImportHygieneTests(unittest.TestCase):
    def test_server_has_no_top_level_fcntl(self) -> None:
        src = (ROOT / "dashboard" / "server.py").read_text(encoding="utf-8")
        self.assertNotRegex(src, r"(?m)^import fcntl\s*$")
        self.assertNotIn("import fcntl", src.split("def ", 1)[0])

    def test_server_does_not_import_extract_at_module_header(self) -> None:
        header = (ROOT / "dashboard" / "server.py").read_text(encoding="utf-8")
        header = header.split("def ", 1)[0]
        self.assertNotIn("extract_job_posting", header)
        self.assertNotIn("backfill_missing_jds", header)


if __name__ == "__main__":
    unittest.main()
