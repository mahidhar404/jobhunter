"""Unit tests for portable JobHunter runtime (lock, queue, doctor, enrich)."""

from __future__ import annotations

import argparse
import contextlib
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

    def test_windows_empty_lock_file_serializes(self) -> None:
        """msvcrt needs a byte to lock; empty files must still serialize."""
        if os.name != "nt":
            self.skipTest("Windows lock-byte path")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "empty.lock"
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

    def test_parse_wmic_and_cim_cmdlines(self) -> None:
        from jobhunter.platform import process as process_mod

        wmic = (
            "CommandLine=C:\\py\\python.exe -m jobhunter start\n"
            "ProcessId=140292\n"
            "\n"
            "CommandLine=C:\\py\\python.exe -u dashboard\\server.py\n"
            "ProcessId=140496\n"
        )
        got = process_mod._parse_wmic_cmdlines(wmic, "-m jobhunter start")
        self.assertEqual(got, [(140292, "C:\\py\\python.exe -m jobhunter start")])

        cim = (
            "120276\tC:\\repo\\.venv-win\\Scripts\\python.exe -m jobhunter start\n"
            "140292\tC:\\Python311\\python.exe -m jobhunter start\n"
            "99\tnotepad.exe\n"
        )
        got = process_mod._parse_cim_cmdlines(cim, "-m jobhunter start")
        self.assertEqual(
            got,
            [
                (120276, "C:\\repo\\.venv-win\\Scripts\\python.exe -m jobhunter start"),
                (140292, "C:\\Python311\\python.exe -m jobhunter start"),
            ],
        )
        pipe = "140292|C:\\Python311\\python.exe -m jobhunter start\n"
        self.assertEqual(
            process_mod._parse_cim_cmdlines(pipe, "-m jobhunter start"),
            [(140292, "C:\\Python311\\python.exe -m jobhunter start")],
        )
        self.assertLessEqual(process_mod._WIN_CIM_TIMEOUT_S, 2.0)
        self.assertGreaterEqual(process_mod._WIN_CIM_TIMEOUT_S, 1.0)

    def test_process_snapshot_single_flight(self) -> None:
        from jobhunter.platform import process as process_mod

        scans = {"n": 0}
        started = threading.Event()
        release = threading.Event()

        def _scan():
            scans["n"] += 1
            started.set()
            release.wait(timeout=2)
            return [(1, "python.exe fast_fill.py")]

        process_mod.invalidate_process_snapshot()
        with mock.patch.object(process_mod, "_scan_all_cmdlines", side_effect=_scan):
            results: list[list] = []

            def _one():
                results.append(process_mod.process_snapshot())

            a = threading.Thread(target=_one)
            b = threading.Thread(target=_one)
            a.start()
            self.assertTrue(started.wait(timeout=1))
            b.start()
            release.set()
            a.join(timeout=2)
            b.join(timeout=2)
        self.assertEqual(scans["n"], 1)
        self.assertEqual(len(results), 2)
        self.assertEqual(results[0], [(1, "python.exe fast_fill.py")])
        self.assertEqual(results[1], [(1, "python.exe fast_fill.py")])
        process_mod.invalidate_process_snapshot()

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
        from jobhunter.platform.process import pid_alive

        self.assertFalse(pid_alive(proc.pid))


class SpawnAdapterTests(unittest.TestCase):
    def test_kill_process_tree_swallows_missing_killpg(self) -> None:
        from jobhunter.platform import spawn as spawn_mod

        proc = mock.Mock()
        proc.poll.return_value = None
        proc.pid = 4242
        proc.wait.return_value = None
        with mock.patch.object(spawn_mod.os, "name", "posix"), mock.patch.object(
            spawn_mod.os, "killpg", side_effect=AttributeError("killpg"), create=True
        ):
            spawn_mod.kill_process_tree(proc, wait_s=1.0)
        proc.terminate.assert_called()

    def test_terminate_process_group_windows_uses_taskkill_helper(self) -> None:
        from jobhunter.platform import spawn as spawn_mod

        with mock.patch.object(spawn_mod.os, "name", "nt"), mock.patch.object(
            spawn_mod, "terminate_pid", return_value=True
        ) as term:
            self.assertTrue(spawn_mod.terminate_process_group(99))
        term.assert_called_once()

    def test_hidden_child_kwargs_hides_windows_console(self) -> None:
        from jobhunter.platform import spawn as spawn_mod
        import subprocess

        class _FakeStartupInfo:
            def __init__(self) -> None:
                self.dwFlags = 0
                self.wShowWindow = 0

        patches = [mock.patch.object(spawn_mod.os, "name", "nt")]
        if not hasattr(subprocess, "STARTUPINFO"):
            patches.append(
                mock.patch.object(
                    subprocess,
                    "STARTUPINFO",
                    _FakeStartupInfo,
                    create=True,
                )
            )
        with contextlib.ExitStack() as stack:
            for p in patches:
                stack.enter_context(p)
            kw = spawn_mod.hidden_child_kwargs()
        self.assertTrue(kw.get("start_new_session"))
        self.assertTrue(int(kw.get("creationflags") or 0) & 0x08000000)
        self.assertIn("startupinfo", kw)
        prefix = spawn_mod.powershell_hidden_prefix()
        self.assertIn("-WindowStyle", prefix)
        self.assertIn("Hidden", prefix)

    def test_native_start_uses_hidden_wscript_wrapper(self) -> None:
        start_ps1 = (ROOT / "scripts" / "windows_jobhunter_start.ps1").read_text(
            encoding="utf-8"
        )
        start_bat = (ROOT / "scripts" / "windows_jobhunter_start.bat").read_text(
            encoding="utf-8"
        )
        recover = (ROOT / "scripts" / "windows_jobhunter_recover.ps1").read_text(
            encoding="utf-8"
        )
        self.assertTrue((ROOT / "scripts" / "windows_jobhunter_start.vbs").is_file())
        self.assertTrue((ROOT / "scripts" / "windows_jobhunter_recover.vbs").is_file())
        self.assertIn("wscript.exe", start_ps1)
        self.assertIn("WindowStyle Hidden", start_bat)
        self.assertIn("jobhunter-supervisor.log", start_ps1)
        self.assertIn("wscript.exe", recover)
        self.assertIn("WindowStyle", recover)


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


class HealthProbeTests(unittest.TestCase):
    def test_health_payload_is_fast_without_cdp(self) -> None:
        from jobhunter.health import health_payload
        from jobhunter.platform import process as process_mod

        with mock.patch.object(
            process_mod, "cdp_reachable", side_effect=AssertionError("cdp must not run")
        ):
            payload = health_payload(role="web")
        self.assertTrue(payload.get("ok"))
        self.assertIn("pid", payload)
        self.assertIn("uptime_s", payload)
        self.assertIn("web_port_bound", payload)
        self.assertNotIn("cdp", payload)
        self.assertIsInstance(payload["uptime_s"], (int, float))
        self.assertGreaterEqual(payload["uptime_s"], 0.0)

    def test_health_uptime_survives_late_import(self) -> None:
        """uptime_s must be OS process age, not 0.0 from a late health import."""
        import time

        from jobhunter import health as health_mod

        os_up = health_mod._os_process_uptime_s()
        if os_up is None:
            self.skipTest("OS process uptime unavailable")
        # Fake a health.py import that happened just now (the 0.0 lie).
        health_mod._STARTED_MONO = time.monotonic()
        health_mod._STARTED_AT = time.time()
        up = health_mod.uptime_s()
        self.assertGreaterEqual(up, max(0.0, os_up - 1.0))
        if os_up >= 1.0:
            self.assertGreater(up, 0.0)

    def test_health_queue_busy_is_not_ok(self) -> None:
        from jobhunter import health as health_mod

        with mock.patch.object(work_queue, "queue_stats_probe", return_value="busy"):
            payload = health_mod.health_payload(role="web")
        self.assertFalse(payload.get("ok"))
        self.assertEqual(payload.get("queue"), "busy")
        self.assertEqual(payload.get("status"), "degraded")
        self.assertIn("queue_busy", payload.get("degraded_reasons") or [])

    def test_health_missing_db_is_degraded(self) -> None:
        from jobhunter import health as health_mod

        missing = Path(tempfile.mkdtemp()) / "no-such-jobs.db"
        with mock.patch.object(health_mod, "jobs_db_path", return_value=missing), mock.patch.object(
            work_queue, "queue_stats_probe", return_value={"pending": 0}
        ):
            payload = health_mod.health_payload(role="web")
        self.assertFalse(payload.get("ok"))
        self.assertEqual(payload.get("status"), "degraded")
        self.assertIn("jobs_db_missing", payload.get("degraded_reasons") or [])
        self.assertFalse(payload.get("jobs_db_exists"))

    def test_queue_stats_probe_busy_on_locked_db(self) -> None:
        with mock.patch.object(
            work_queue, "_use_sqlite", return_value=True
        ), mock.patch.object(
            work_queue,
            "_sqlite_queue_stats_hot",
            side_effect=OSError("database is locked"),
        ):
            work_queue._QUEUE_PROBE_MEMO["t"] = 0.0
            work_queue._QUEUE_PROBE_MEMO["stats"] = None
            self.assertEqual(work_queue.queue_stats_probe(), "busy")


class DoctorTests(unittest.TestCase):
    def test_doctor_fails_on_port_venv_db(self) -> None:
        def boom_venv():
            return doctor_mod.Check("venv", False, "missing venv")

        def boom_db():
            return doctor_mod.Check("db", False, "missing db")

        def boom_port():
            return doctor_mod.Check("port", False, "8787 in use")

        def warn_cdp():
            return doctor_mod.Check("cdp", True, "WARN CDP absent")

        report = doctor_mod.run_doctor(
            [boom_venv, boom_db, boom_port, warn_cdp]
        )
        self.assertFalse(report.ok)
        self.assertEqual(report.fail_names(), ["venv", "db", "port"])
        rendered = report.render()
        self.assertIn("FAIL", rendered)
        self.assertIn("venv", rendered)

    def test_doctor_cdp_warn_does_not_fail(self) -> None:
        report = doctor_mod.run_doctor(
            [
                lambda: doctor_mod.Check("venv", True, "ok"),
                lambda: doctor_mod.Check("cdp", True, "WARN Chrome CDP :18801 absent"),
            ]
        )
        self.assertTrue(report.ok)
        self.assertIn("WARN", report.render())

    def test_doctor_pass(self) -> None:
        report = doctor_mod.run_doctor(
            [lambda: doctor_mod.Check("venv", True, "ok")]
        )
        self.assertTrue(report.ok)

    def test_cmd_start_skips_when_build_ours(self) -> None:
        from jobhunter import cli
        from jobhunter import health as health_mod

        ns = argparse.Namespace(roles="web,poll,worker", no_doctor=False)
        with mock.patch.object(
            health_mod, "dashboard_build_is_ours", return_value=True
        ), mock.patch.object(cli, "run_doctor") as doctor, mock.patch(
            "jobhunter.supervisor.main", side_effect=AssertionError("must not start")
        ):
            rc = cli.cmd_start(ns)
        self.assertEqual(rc, 0)
        doctor.assert_not_called()

    def test_dashboard_build_is_ours_parses_jobhunter_json(self) -> None:
        from jobhunter.health import dashboard_build_is_ours

        class _Resp:
            def read(self):
                return b'{"build_id":"abc","port":8787}'

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        with mock.patch("urllib.request.urlopen", return_value=_Resp()):
            self.assertTrue(dashboard_build_is_ours(port=8787))
        with mock.patch("urllib.request.urlopen", return_value=_Resp()):
            self.assertFalse(dashboard_build_is_ours(port=9999))


class SingletonLockTests(unittest.TestCase):
    def test_second_supervisor_lock_raises(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            logs = Path(tmp) / "logs"
            logs.mkdir()
            with mock.patch.object(supervisor_mod, "logs_dir", return_value=logs):
                a = supervisor_mod.Supervisor(roles=())
                a._lock_path = logs / "jobhunter-supervisor.lock"
                a._pid_path = logs / "jobhunter-supervisor.pid"
                a.acquire_singleton()
                b = supervisor_mod.Supervisor(roles=())
                b._lock_path = a._lock_path
                b._pid_path = a._pid_path
                with self.assertRaises(LockBusy):
                    b.acquire_singleton()
                a.release_singleton()
                b.acquire_singleton()
                b.release_singleton()

    def test_supervisor_pid_prefers_python311_over_stub(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            logs = Path(tmp) / "logs"
            logs.mkdir()
            with mock.patch.object(supervisor_mod, "logs_dir", return_value=logs):
                with mock.patch.object(
                    supervisor_mod,
                    "cmdlines_matching",
                    return_value=[
                        (120276, r"C:\repo\.venv-win\Scripts\python.exe -m jobhunter start"),
                        (140292, r"C:\Users\yoges\AppData\Local\Programs\Python\Python311\python.exe -m jobhunter start"),
                    ],
                ):
                    with mock.patch.object(supervisor_mod, "pid_alive", return_value=True):
                        self.assertEqual(supervisor_mod.supervisor_pid(), 140292)

    def test_stop_supervisor_targets_venv_stub_tree_root(self) -> None:
        with mock.patch.object(
            supervisor_mod,
            "cmdlines_matching",
            return_value=[
                (120276, r"C:\repo\.venv-win\Scripts\python.exe -m jobhunter start"),
                (140292, r"C:\Python311\python.exe -m jobhunter start"),
            ],
        ):
            with mock.patch.object(supervisor_mod, "terminate_pid", return_value=True) as term:
                self.assertTrue(supervisor_mod.stop_supervisor())
                term.assert_called_once_with(120276)

    def test_supervisor_env_marks_children_for_dashboard_yield(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            logs = Path(tmp) / "logs"
            logs.mkdir()
            with mock.patch.object(supervisor_mod, "logs_dir", return_value=logs):
                sup = supervisor_mod.Supervisor(roles=("web",))
                env = sup._env("web")
                self.assertEqual(env.get("JOBHUNTER_SUPERVISOR"), "1")
                self.assertEqual(env.get("JOBHUNTER_ROLE"), "web")

    def test_supervisor_pid_reads_sidecar_when_lock_unreadable(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            logs = Path(tmp) / "logs"
            locks = logs / "run_locks"
            locks.mkdir(parents=True)
            (locks / "jobhunter-supervisor.pid").write_text("4242\n", encoding="utf-8")
            with mock.patch.object(supervisor_mod, "logs_dir", return_value=logs):
                with mock.patch.object(supervisor_mod, "pid_alive", return_value=True):
                    self.assertEqual(supervisor_mod.supervisor_pid(), 4242)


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

    def test_enrich_wait_timeout_matches_cdp_budget(self) -> None:
        """Enrich = LinkedIn CDP resolve + optional JD fetch; keep headroom over ~40s runs."""
        self.assertGreaterEqual(runtime._KIND_TIMEOUT["enrich"], 90.0)
        self.assertLessEqual(runtime._KIND_TIMEOUT["enrich"], 180.0)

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
            with mock.patch("jobhunter.roles.is_alive", return_value=True):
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

    def test_separate_worker_wins_over_inline(self) -> None:
        os.environ["JOBHUNTER_SEPARATE_WORKER"] = "1"
        os.environ["JOBHUNTER_INLINE_WORKER"] = "1"
        try:
            self.assertTrue(runtime.separate_worker_enabled())
            self.assertTrue(runtime.worker_should_handle())
        finally:
            os.environ.pop("JOBHUNTER_SEPARATE_WORKER", None)
            os.environ.pop("JOBHUNTER_INLINE_WORKER", None)

    def test_separate_worker_down_returns_202_no_wait(self) -> None:
        os.environ["JOBHUNTER_SEPARATE_WORKER"] = "1"
        sent = []

        class H:
            def _send_json(self, body, status=200):
                sent.append((status, body))

        try:
            with mock.patch("jobhunter.roles.is_alive", return_value=False):
                with mock.patch("jobhunter.tasks.run_enrich") as enrich:
                    handled = runtime.try_dispatch(H(), "enrich", "job-down", {})
            self.assertTrue(handled)
            self.assertEqual(sent[0][0], 202)
            self.assertTrue(sent[0][1].get("queued"))
            self.assertEqual(sent[0][1].get("reason"), "worker_down")
            enrich.assert_not_called()
            self.assertEqual(work_queue.depth("pending"), 1)
        finally:
            os.environ.pop("JOBHUNTER_SEPARATE_WORKER", None)

    def test_serve_safe_wait_returns_202_when_worker_slow(self) -> None:
        """Long enrich must not hold the HTTP thread past Serve-safe soft wait."""
        os.environ["JOBHUNTER_SEPARATE_WORKER"] = "1"
        sent = []

        class H:
            def _send_json(self, body, status=200):
                sent.append((status, body))

        try:
            with mock.patch("jobhunter.roles.is_alive", return_value=True):
                with mock.patch.object(runtime, "_SERVE_SAFE_WAIT_S", {"enrich": 0.15}):
                    # Do not claim the task — soft wait expires → 202 accepted.
                    handled = runtime.try_dispatch(H(), "enrich", "job-slow", {})
            self.assertTrue(handled)
            self.assertEqual(sent[0][0], 202)
            self.assertTrue(sent[0][1].get("pending"))
            self.assertEqual(sent[0][1].get("reason"), "accepted")
            self.assertIsInstance(sent[0][1].get("task_id"), int)
            self.assertEqual(work_queue.depth("pending"), 1)
        finally:
            os.environ.pop("JOBHUNTER_SEPARATE_WORKER", None)

    def test_public_task_view_hides_payload(self) -> None:
        tid = work_queue.enqueue("enrich", "job-view", {"secret": "nope"})
        task = work_queue.get_task(tid)
        view = work_queue.public_task_view(task)
        assert view is not None
        self.assertEqual(view["id"], tid)
        self.assertEqual(view["status"], "pending")
        self.assertNotIn("payload", view)
        self.assertFalse(view["done"])

    def test_enrich_calls_resolve_before_jd(self) -> None:
        from jobhunter import tasks

        order: list[str] = []

        def _resolve(job_id, payload=None):
            order.append("resolve")
            return 200, {"ok": True, "confidence": "high", "url": "https://boards.greenhouse.io/x/1"}

        def _fetch(job_id, payload=None):
            order.append("fetch-jd")
            return 200, {"ok": True, "job_description": "Requirements\n" + ("Python. " * 40)}

        snap = {
            "id": "ord-1",
            "apply_url": "https://www.linkedin.com/jobs/view/1",
            "job_description": "",
        }
        with mock.patch.object(tasks, "_read_job", return_value=dict(snap)):
            with mock.patch.object(tasks, "job_needs_enrich_resolve", return_value=True):
                with mock.patch(
                    "linkedin_resolve_apply.extract_linkedin_listing",
                    return_value={
                        "ok": False,
                        "jd_text": "",
                        "apply_url": None,
                        "confidence": "low",
                        "captcha": False,
                        "followed_ats": False,
                        "reason": "none",
                    },
                ):
                    with mock.patch.object(tasks, "run_resolve", side_effect=_resolve):
                        with mock.patch.object(tasks, "run_fetch_jd", side_effect=_fetch):
                            with mock.patch(
                                "backfill_missing_jds.needs_jd",
                                return_value=True,
                            ):
                                code, body = tasks.run_enrich("ord-1", {"force": False})
        self.assertEqual(code, 200)
        self.assertEqual(order, ["resolve", "fetch-jd"])
        self.assertTrue(body.get("jd_filled") or body.get("ok"))

    def test_enrich_linkedin_listing_skips_ats_second_hop(self) -> None:
        """LinkedIn CDP extract must not resolve+fetch amazon.jobs as a required hop."""
        from jobhunter import tasks

        snap = {
            "id": "li-amz-1",
            "source": "linkedin",
            "apply_url": "https://www.linkedin.com/jobs/view/4452248501",
            "job_url": "https://www.linkedin.com/jobs/view/4452248501",
            "job_description": "",
        }
        listing = {
            "ok": True,
            "jd_text": "About the job\n" + ("Build applied science models for Stores Finance. " * 30),
            "jd_method": "linkedin_cdp",
            "apply_url": "https://www.amazon.jobs/en/jobs/123",
            "confidence": "high",
            "reason": "linkedin_apply_href",
            "method": "linkedin_cdp",
            "captcha": False,
            "followed_ats": False,
            "score": 1.0,
        }
        slim = {**snap, "apply_url": listing["apply_url"], "has_description": True}
        with mock.patch.object(tasks, "_read_job", return_value=dict(snap)):
            with mock.patch(
                "linkedin_resolve_apply.extract_linkedin_listing",
                return_value=listing,
            ) as extract:
                with mock.patch.object(
                    tasks, "_persist_linkedin_listing", return_value=slim
                ) as persist:
                    with mock.patch.object(tasks, "run_resolve") as resolve:
                        with mock.patch.object(tasks, "run_fetch_jd") as fetch:
                            code, body = tasks.run_enrich("li-amz-1", {"force": False})
        self.assertEqual(code, 200)
        extract.assert_called_once()
        self.assertFalse(extract.call_args.kwargs.get("follow_ats", True))
        persist.assert_called_once()
        resolve.assert_not_called()
        fetch.assert_not_called()
        self.assertTrue(body.get("resolved"))
        self.assertTrue(body.get("jd_filled"))
        self.assertEqual(body.get("jd_method"), "linkedin_cdp")
        self.assertIn("amazon.jobs", body.get("url") or "")
        self.assertFalse(listing.get("followed_ats"))

    def test_enrich_chrome_not_attached_skips_second_hop(self) -> None:
        """Dead CDP must fail immediately — no resolve_job_id / ATS fetch hang."""
        from jobhunter import tasks

        snap = {
            "id": "li-dead-1",
            "source": "linkedin",
            "apply_url": "https://www.linkedin.com/jobs/view/1",
            "job_url": "https://www.linkedin.com/jobs/view/1",
            "job_description": "",
        }
        listing = {
            "ok": False,
            "jd_text": "",
            "apply_url": None,
            "confidence": "low",
            "reason": "chrome_not_attached",
            "message": "Chrome not attached",
            "captcha": False,
            "followed_ats": False,
        }
        with mock.patch.object(tasks, "_read_job", return_value=dict(snap)):
            with mock.patch(
                "linkedin_resolve_apply.extract_linkedin_listing",
                return_value=listing,
            ):
                with mock.patch.object(tasks, "run_resolve") as resolve:
                    with mock.patch.object(tasks, "run_fetch_jd") as fetch:
                        code, body = tasks.run_enrich("li-dead-1", {"force": False})
        self.assertEqual(code, 504)
        resolve.assert_not_called()
        fetch.assert_not_called()
        self.assertIn("Chrome not attached", body.get("error") or "")
        self.assertEqual(body.get("reason"), "chrome_not_attached")

    def test_enrich_easy_apply_prunes_deleted_reason(self) -> None:
        """Resolve & Fetch must soft-delete Easy Apply — not leave Incomplete JD."""
        from jobhunter import tasks

        snap = {
            "id": "li-easy-1",
            "source": "linkedin",
            "status": "discovered",
            "apply_url": "https://www.linkedin.com/jobs/view/999",
            "job_url": "https://www.linkedin.com/jobs/view/999",
            "job_description": "",
            "jd_incomplete": True,
        }
        listing = {
            "ok": False,
            "jd_text": "",
            "apply_url": None,
            "confidence": "low",
            "reason": "easy_apply",
            "message": "Easy Apply only (stays on LinkedIn) — not automating apply.",
            "captcha": False,
            "followed_ats": False,
        }
        pruned = {
            **snap,
            "status": "discovered",
            "easy_apply": True,
            "apply_kind": "easy_apply",
            "apply_resolve_status": "easy_apply",
        }
        with mock.patch.object(tasks, "_read_job", return_value=dict(snap)):
            with mock.patch(
                "linkedin_resolve_apply.extract_linkedin_listing",
                return_value=listing,
            ):
                with mock.patch.object(
                    tasks, "_prune_easy_apply_job", return_value=pruned
                ) as prune:
                    with mock.patch.object(tasks, "run_resolve") as resolve:
                        with mock.patch.object(tasks, "run_fetch_jd") as fetch:
                            with mock.patch.object(
                                tasks, "_persist_linkedin_listing"
                            ) as persist:
                                code, body = tasks.run_enrich(
                                    "li-easy-1", {"force": False}
                                )
        self.assertEqual(code, 200)
        prune.assert_called_once()
        persist.assert_not_called()
        resolve.assert_not_called()
        fetch.assert_not_called()
        self.assertFalse(body.get("pruned"))
        self.assertTrue(body.get("easy_apply"))
        self.assertEqual(body.get("reason"), "easy_apply")
        self.assertEqual((body.get("job") or {}).get("status"), "discovered")
        self.assertFalse(body.get("jd_filled"))


class ServerImportHygieneTests(unittest.TestCase):
    def test_server_has_no_top_level_fcntl(self) -> None:
        src = (ROOT / "dashboard" / "server.py").read_text(encoding="utf-8")
        self.assertNotRegex(src, r"(?m)^import fcntl\s*$")
        self.assertNotIn("import fcntl", src.split("def ", 1)[0])

    def test_web_import_chain_has_no_top_level_fcntl(self) -> None:
        for rel in (
            "scripts/blocked_urls.py",
            "scripts/partyrock_tabs.py",
            "scripts/jobs_lock.py",
            "scripts/listings_write.py",
            "scripts/tracker.py",
            "scripts/ats_board_activity.py",
            "scripts/ats_hot_allowlist_promote.py",
            "scripts/fastfill/field_map.py",
            "scripts/fastfill/address_resolver.py",
            "scripts/fastfill/web_keys.py",
            "scripts/fastfill/fast_fill.py",
            "scripts/fastfill/fill_pause.py",
            "scripts/fastfill/fill_pause_hud.py",
            "dashboard/run_guard.py",
            "dashboard/http_health.py",
            "dashboard/http_jobs.py",
            "dashboard/http_enrich.py",
            "dashboard/dashboard_auth.py",
        ):
            src = (ROOT / rel).read_text(encoding="utf-8")
            header = src.split("def ", 1)[0]
            self.assertNotRegex(src, r"(?m)^import fcntl\s*$", msg=rel)
            self.assertNotRegex(src, r"(?m)^import pwd\s*$", msg=rel)
            self.assertNotIn("import fcntl", header, msg=rel)
            self.assertNotIn("import pwd", header, msg=rel)

    def test_poll_discover_path_imports_without_posix_only_modules(self) -> None:
        """Native Windows: scrape_ats → listings_write must import; tracker too."""
        import listings_write  # noqa: F401
        import scrape_ats  # noqa: F401
        import ats_board_activity  # noqa: F401
        import ats_hot_allowlist_promote  # noqa: F401
        import tracker  # noqa: F401
        from poll_units import load_hot_slugs

        slugs = load_hot_slugs()
        self.assertIsInstance(slugs, list)

    def test_gitignore_ignores_appledouble(self) -> None:
        src = (ROOT / ".gitignore").read_text(encoding="utf-8")
        self.assertIn("._*", src)

    def test_native_start_ps1_fill_env_and_recover_contracts(self) -> None:
        start_src = (ROOT / "scripts" / "windows_jobhunter_start.ps1").read_text(
            encoding="utf-8"
        )
        recover_src = (ROOT / "scripts" / "windows_jobhunter_recover.ps1").read_text(
            encoding="utf-8"
        )
        self.assertIn("Import-JobHunterRuntimeEnv", start_src)
        self.assertIn("fill-worker.env", start_src)
        self.assertIn("JOBHUNTER_FILL_WORKER_URL", start_src)
        self.assertIn("http://100.88.62.64:8791", start_src)
        self.assertIn("JOBHUNTER_FILL_WORKER_CALLBACK_HOST", start_src)
        self.assertIn("100.105.181.12", start_src)
        self.assertIn("fill_worker_token", start_src)
        self.assertIn("stop then start", start_src)
        self.assertIn("Test-BuildOurs", start_src)
        self.assertIn("Test-HttpJobsOk", start_src)
        self.assertIn("skip: :8787 already ours", start_src)
        self.assertIn("/api/jobs", start_src)
        self.assertNotIn("skip: supervisor lock held", start_src)
        self.assertNotRegex(start_src, r"New-TimeSpan -Minutes 5")
        self.assertIn("JobHunterNativeRecover", start_src)
        self.assertIn("Test-BuildOurs", recover_src)
        self.assertIn("Test-HttpJobsOk", recover_src)
        self.assertIn("/api/jobs", recover_src)
        self.assertIn("-Minutes 10", recover_src)
        self.assertNotIn("Test-PortOurs", recover_src)
        self.assertIn("JobHunterWSLWatchdog", recover_src)

    def test_server_does_not_import_extract_at_module_header(self) -> None:
        header = (ROOT / "dashboard" / "server.py").read_text(encoding="utf-8")
        header = header.split("def ", 1)[0]
        self.assertNotIn("extract_job_posting", header)
        self.assertNotIn("backfill_missing_jds", header)


class RoleHeartbeatTests(unittest.TestCase):
    def test_unparseable_heartbeat_is_not_alive(self) -> None:
        from jobhunter import roles

        with mock.patch(
            "jobhunter.roles.read_role",
            return_value={"pid": 123, "updated_at": "not-a-timestamp"},
        ), mock.patch("jobhunter.roles.pid_alive", return_value=True):
            self.assertFalse(roles.is_alive("worker"))


if __name__ == "__main__":
    unittest.main()
