#!/usr/bin/env python3
"""Process-lifetime continuous_poll singleton: second instance, stale reclaim."""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

from jobhunter import poll_singleton as ps  # noqa: E402
from jobhunter import supervisor as supervisor_mod  # noqa: E402


class PollSingletonTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.logs = Path(self._tmp.name) / "logs"
        self.logs.mkdir()
        self.db = Path(self._tmp.name) / "jobs.db"
        self.db.write_bytes(b"")
        self._prev_logs = os.environ.get("JOBHUNTER_LOGS_DIR")
        self._prev_db = os.environ.get("JOBHUNTER_JOBS_DB")
        os.environ["JOBHUNTER_LOGS_DIR"] = str(self.logs)
        os.environ["JOBHUNTER_JOBS_DB"] = str(self.db)
        ps.reset_for_tests()
        # Live prod poll must not steal the unit-test slot (scan is process-wide;
        # Windows named mutex is scoped to jobs.db — isolate both).
        self._live_pids = mock.patch.object(ps, "find_live_poll_pids", return_value=[])
        self._live_pids.start()
        self._live_mutex = mock.patch.object(ps, "_try_win_mutex", return_value=None)
        self._live_mutex.start()

    def tearDown(self) -> None:
        ps.reset_for_tests()
        self._live_mutex.stop()
        self._live_pids.stop()
        if self._prev_logs is None:
            os.environ.pop("JOBHUNTER_LOGS_DIR", None)
        else:
            os.environ["JOBHUNTER_LOGS_DIR"] = self._prev_logs
        if self._prev_db is None:
            os.environ.pop("JOBHUNTER_JOBS_DB", None)
        else:
            os.environ["JOBHUNTER_JOBS_DB"] = self._prev_db
        self._tmp.cleanup()

    def test_second_acquire_fails_while_held(self) -> None:
        first = ps.acquire_poll_singleton(logs=self.logs, jobs_db=self.db)
        self.assertIsNotNone(first)
        assert first is not None
        # In-process re-acquire returns the same holder (same process).
        again = ps.acquire_poll_singleton(logs=self.logs, jobs_db=self.db)
        self.assertIs(again, first)
        first.release()
        # After release a new acquire must succeed.
        ps.reset_for_tests()
        second = ps.acquire_poll_singleton(logs=self.logs, jobs_db=self.db)
        self.assertIsNotNone(second)
        assert second is not None
        second.release()

    def test_second_process_exits_zero(self) -> None:
        holder = ps.acquire_poll_singleton(logs=self.logs, jobs_db=self.db)
        self.assertIsNotNone(holder)
        env = os.environ.copy()
        env["JOBHUNTER_LOGS_DIR"] = str(self.logs)
        env["JOBHUNTER_JOBS_DB"] = str(self.db)
        env["PYTHONPATH"] = os.pathsep.join(
            [str(ROOT), env.get("PYTHONPATH") or ""]
        ).rstrip(os.pathsep)
        script = (
            "from jobhunter.poll_singleton import acquire_poll_singleton, "
            "live_poll_holder\n"
            "held = acquire_poll_singleton()\n"
            "print('held', held is not None)\n"
            "print('other', live_poll_holder())\n"
            "raise SystemExit(0 if held is None else 3)\n"
        )
        proc = subprocess.run(
            [sys.executable, "-c", script],
            cwd=str(ROOT),
            env=env,
            capture_output=True,
            text=True,
            timeout=15,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stdout + proc.stderr)
        self.assertIn("held False", proc.stdout)
        assert holder is not None
        holder.release()

    def test_stale_pidfile_from_dead_process_is_reclaimable(self) -> None:
        lock_path, pid_path = ps.poll_lock_paths(self.logs, self.db)
        lock_path.write_text(
            '{"pid": 999999, "jobs_db": "gone"}\n', encoding="utf-8"
        )
        pid_path.write_text("999999\n", encoding="utf-8")
        self.assertIsNone(
            ps.live_poll_holder(
                logs=self.logs, jobs_db=self.db, scan_processes=False
            )
        )
        held = ps.acquire_poll_singleton(logs=self.logs, jobs_db=self.db)
        self.assertIsNotNone(held)
        assert held is not None
        self.assertEqual(held.pid, os.getpid())
        self.assertEqual(
            ps.live_poll_holder(logs=self.logs, jobs_db=self.db, scan_processes=False),
            os.getpid(),
        )
        held.release()
        self.assertIsNone(
            ps.live_poll_holder(
                logs=self.logs, jobs_db=self.db, scan_processes=False
            )
        )

    def test_legacy_pid_txt_dead_pid_is_removed(self) -> None:
        legacy = self.logs / "continuous_poll_pid.txt"
        legacy.write_text("562768\n", encoding="utf-8")
        self.assertTrue(ps.clear_stale_legacy_poll_pidfile(self.logs))
        self.assertFalse(legacy.is_file())
        # Live PID must not be deleted (health could still be reading it).
        live = self.logs / "continuous_poll_pid.txt"
        live.write_text(f"{os.getpid()}\n", encoding="utf-8")
        self.assertFalse(ps.clear_stale_legacy_poll_pidfile(self.logs))
        self.assertTrue(live.is_file())

    def test_dead_supervised_pid_is_replaced_then_cleared(self) -> None:
        path = self.logs / "continuous_poll_supervised.pid"
        path.write_text("785764\n", encoding="utf-8")
        held = ps.acquire_poll_singleton(logs=self.logs, jobs_db=self.db)
        self.assertIsNotNone(held)
        self.assertEqual(path.read_text(encoding="utf-8").strip(), str(os.getpid()))
        assert held is not None
        held.release()
        self.assertFalse(path.is_file())

    def test_live_foreign_supervised_pid_is_kept(self) -> None:
        foreign = os.getppid()
        self.assertTrue(ps.pid_alive(foreign))
        path = self.logs / "continuous_poll_supervised.pid"
        path.write_text(f"{foreign}\n", encoding="utf-8")
        held = ps.acquire_poll_singleton(logs=self.logs, jobs_db=self.db)
        self.assertIsNotNone(held)
        self.assertEqual(int(path.read_text(encoding="utf-8").strip()), foreign)
        assert held is not None
        held.release()
        self.assertTrue(path.is_file())
        self.assertEqual(int(path.read_text(encoding="utf-8").strip()), foreign)

    def test_continuous_poll_main_skips_when_lock_held(self) -> None:
        holder = ps.acquire_poll_singleton(logs=self.logs, jobs_db=self.db)
        self.assertIsNotNone(holder)
        env = os.environ.copy()
        env["JOBHUNTER_LOGS_DIR"] = str(self.logs)
        env["JOBHUNTER_JOBS_DB"] = str(self.db)
        env["JOBHUNTER_CONTINUOUS_POLL"] = "1"
        env["PYTHONPATH"] = os.pathsep.join(
            [str(ROOT), str(ROOT / "scripts"), env.get("PYTHONPATH") or ""]
        ).rstrip(os.pathsep)
        proc = subprocess.run(
            [
                sys.executable,
                "-u",
                str(ROOT / "scripts" / "continuous_poll.py"),
                "--force",
                "--once",
            ],
            cwd=str(ROOT),
            env=env,
            capture_output=True,
            text=True,
            timeout=20,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stdout + proc.stderr)
        self.assertIn("already running", proc.stdout)
        assert holder is not None
        holder.release()

    def test_dry_run_does_not_take_singleton(self) -> None:
        import continuous_poll as cp

        holder = ps.acquire_poll_singleton(logs=self.logs, jobs_db=self.db)
        self.assertIsNotNone(holder)
        with mock.patch.object(cp, "poll_once", return_value=[]) as once:
            cp.run_loop(
                dry_run=True,
                once=True,
                force=True,
                state_path=self.logs / "continuous_poll_state.json",
            )
        once.assert_called()
        assert holder is not None
        self.assertFalse(holder._released)
        holder.release()


class SupervisorPollSingletonTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.logs = Path(self._tmp.name) / "logs"
        self.logs.mkdir()
        self._prev_logs = os.environ.get("JOBHUNTER_LOGS_DIR")
        os.environ["JOBHUNTER_LOGS_DIR"] = str(self.logs)
        ps.reset_for_tests()

    def tearDown(self) -> None:
        ps.reset_for_tests()
        if self._prev_logs is None:
            os.environ.pop("JOBHUNTER_LOGS_DIR", None)
        else:
            os.environ["JOBHUNTER_LOGS_DIR"] = self._prev_logs
        self._tmp.cleanup()

    def test_supervisor_skips_spawn_when_live_holder(self) -> None:
        from jobhunter.poll_pref import write_poll_enabled

        write_poll_enabled(True, logs=self.logs)
        with mock.patch.object(supervisor_mod, "logs_dir", return_value=self.logs):
            sup = supervisor_mod.Supervisor(roles=("poll",))
            with mock.patch.object(sup, "_foreign_poll_holder", return_value=4242):
                with mock.patch.object(
                    supervisor_mod.subprocess, "Popen"
                ) as popen:
                    self.assertIsNone(sup.spawn("poll"))
                    popen.assert_not_called()
                    sup._sync_poll_pref()
                    popen.assert_not_called()

    def test_supervisor_does_not_respawn_when_singleton_still_held(self) -> None:
        from jobhunter.poll_pref import write_poll_enabled

        write_poll_enabled(True, logs=self.logs)
        dead = mock.Mock()
        dead.poll.return_value = 0
        dead.pid = 111
        with mock.patch.object(supervisor_mod, "logs_dir", return_value=self.logs):
            sup = supervisor_mod.Supervisor(roles=("poll",))
            sup.children["poll"] = dead
            with mock.patch.object(sup, "_foreign_poll_holder", return_value=4242):
                with mock.patch.object(sup, "spawn") as spawn:
                    # _sync_poll_pref sees dead child + foreign holder → no spawn
                    sup._reap_and_restart()
                    spawn.assert_not_called()
            self.assertNotIn("poll", sup.children)

    def test_supervisor_spawns_when_slot_free_and_pref_on(self) -> None:
        from jobhunter.poll_pref import write_poll_enabled

        write_poll_enabled(True, logs=self.logs)
        proc = mock.Mock()
        proc.pid = 222
        proc.poll.return_value = None
        with mock.patch.object(supervisor_mod, "logs_dir", return_value=self.logs):
            sup = supervisor_mod.Supervisor(roles=("poll",))
            with mock.patch.object(sup, "_foreign_poll_holder", return_value=None):
                with mock.patch.object(sup, "spawn", return_value=proc) as spawn:
                    sup._sync_poll_pref()
                    spawn.assert_called_once_with("poll")

    def test_recover_path_is_supervisor_start(self) -> None:
        """NativeRecover only execs hidden start.ps1 — singleton is enforced there."""
        recover = (
            ROOT / "scripts" / "windows_jobhunter_recover.ps1"
        ).read_text(encoding="utf-8")
        start = (
            ROOT / "scripts" / "windows_jobhunter_start.ps1"
        ).read_text(encoding="utf-8")
        self.assertIn("windows_jobhunter_start.ps1", recover)
        self.assertIn("-m jobhunter start", start)
        self.assertIn("poll_singleton", recover)
        src = Path(supervisor_mod.__file__).read_text(encoding="utf-8")
        self.assertIn("live_poll_holder", src)
        self.assertIn("poll spawn skipped", src)


class ContinuousPollEntryTests(unittest.TestCase):
    def test_run_loop_exits_zero_message_when_busy(self) -> None:
        import continuous_poll as cp

        with mock.patch(
            "jobhunter.poll_singleton.acquire_poll_singleton", return_value=None
        ):
            with mock.patch(
                "jobhunter.poll_singleton.live_poll_holder", return_value=77
            ):
                with mock.patch.object(cp, "_run_loop_body") as body:
                    with mock.patch("builtins.print") as printer:
                        cp.run_loop(force=True, once=True)
        body.assert_not_called()
        printed = " ".join(
            str(c.args[0]) for c in printer.call_args_list if c.args
        )
        self.assertIn("already running", printed)
        self.assertIn("77", printed)


if __name__ == "__main__":
    unittest.main()
