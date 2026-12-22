"""用临时状态目录和真实子进程测试队列。"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import json
import os
from pathlib import Path
import select
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import scheduler


@unittest.skipUnless(os.name == "posix", "本机自主执行只支持 POSIX")
class SchedulerTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name) / "state"
        self.path = self.home / "project.sqlite3"
        self.stop = threading.Event()

    def acquire(self, priority="normal", timeout=5):
        return scheduler.slot(self.path, priority, self.stop, timeout)

    def wait_for(self, running, waiting):
        deadline = time.monotonic()+5
        while True:
            row = scheduler.snapshot(self.path)
            if (row["running"], row["waiting"]) == (running, waiting):
                return row
            if time.monotonic() >= deadline:
                self.fail(f"队列未达到 {(running,waiting)}，实际为 {row}")
            time.sleep(.01)

    def test_summary_is_aggregate_and_failed_call_releases_slot(self):
        empty = dict(limit=3, running=0, waiting=0, by_priority=dict(urgent=0, normal=0, low=0))
        self.assertEqual(scheduler.snapshot(self.path), empty)
        self.assertFalse(self.home.exists())
        with self.assertRaisesRegex(OSError, "调用中断"):
            with self.acquire("urgent"):
                row = scheduler.snapshot(self.home/"different.sqlite3")
                self.assertEqual(row, dict(empty, running=1))
                self.assertNotIn("project", json.dumps(row))
                self.assertEqual(scheduler.snapshot(self.home.parent/"other"/"a"), empty)
                raise OSError("调用中断")
        self.assertEqual(scheduler.snapshot(self.path), empty)
        for priority, timeout in (("invalid", 1), ("normal", -1), ("urgent", True), ("low", float("nan"))):
            with self.assertRaises(ValueError), self.acquire(priority, timeout):
                self.fail("不应进入调用")

    def test_cancelled_and_timed_out_waiters_leave_no_tickets(self):
        def job():
            with self.acquire():
                self.fail("取消后不应进入调用")
        with ExitStack() as stack:
            for _ in range(3):
                stack.enter_context(self.acquire())
            with self.assertRaisesRegex(ValueError, "超时"), self.acquire(timeout=.05):
                self.fail("队列已满")
            with ThreadPoolExecutor(1) as pool:
                result = pool.submit(job)
                self.wait_for(3, 1)
                self.stop.set()
                with self.assertRaisesRegex(ValueError, "停止|取消"):
                    result.result(timeout=1)
            self.wait_for(3, 0)
        self.wait_for(0, 0)
        self.assertEqual(list((self.home/".slots").iterdir()), [])

    def test_priority_fifo_and_aging(self):
        order = []
        def job(label):
            with self.acquire(label.split("-")[0]):
                order.append(label)

        for age, expected in ((15_000_000_000, ["urgent", "normal-a", "normal-b", "low"]),
                              (1, ["low", "normal-a", "normal-b", "urgent"])):
            order.clear()
            with patch.object(scheduler, "_AGE_NS", age), ThreadPoolExecutor(4) as pool, ExitStack() as stack:
                for _ in range(2):
                    stack.enter_context(self.acquire())
                with self.acquire():
                    futures = []
                    for label in ("low", "normal-a", "normal-b", "urgent"):
                        futures.append(pool.submit(job, label))
                        row = self.wait_for(3, len(futures))
                    self.assertEqual(row["by_priority"], dict(urgent=1, normal=2, low=1))
                for f in futures:
                    f.result(timeout=5)
            self.assertEqual(order, expected)
            self.wait_for(0, 0)

    def test_contended_threads_across_projects(self):
        gate = threading.Barrier(3, timeout=5)
        lock = threading.Lock()
        active = peak = count = 0

        def job(i):
            nonlocal active, peak, count
            with scheduler.slot(self.home/f"project{i%5}", scheduler.PRIORITIES[i%3], self.stop, 8):
                with lock:
                    count += 1
                    active += 1
                    peak = max(peak, active)
                    first = count <= 3
                if first:
                    gate.wait()
                time.sleep(.003)
                with lock:
                    active -= 1

        with ThreadPoolExecutor(10) as pool:
            list(pool.map(job, range(36)))
        self.assertEqual((active, peak, count), (0, 3, 36))
        self.wait_for(0, 0)

    def test_process_crash_reclaims_holder_and_waiter(self):
        code = """
import sys, threading
sys.path.insert(0, sys.argv[1])
from scheduler import slot
with slot(sys.argv[2], sys.argv[3], threading.Event(), 15):
    print("running", flush=True)
    sys.stdin.read(1)
"""
        def close(p):
            if p.poll() is None:
                p.kill()
            p.communicate(timeout=5)
        def launch(index, priority):
            p = subprocess.Popen([sys.executable, "-I", "-B", "-c", code, str(Path(__file__).resolve().parent),
                                  str(self.home/f"project{index}"), priority],
                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
            self.addCleanup(close, p)
            return p
        def running(p):
            self.assertTrue(select.select([p.stdout], [], [], 5)[0])
            self.assertEqual(p.stdout.readline(), "running\n")
        holders = [launch(i, "normal") for i in range(3)]
        for p in holders:
            running(p)
        low = launch(3, "low")
        self.wait_for(3, 1)
        urgent = launch(4, "urgent")
        self.wait_for(3, 2)
        self.assertFalse(select.select([urgent.stdout, low.stdout], [], [], .05)[0])
        holders[0].kill()
        holders[0].wait(timeout=5)
        running(urgent)
        self.wait_for(3, 1)
        low.kill()
        low.wait(timeout=5)
        self.wait_for(3, 0)
        for p in [urgent, *holders[1:]]:
            p.communicate("x", timeout=5)
            self.assertEqual(p.returncode, 0)
        self.wait_for(0, 0)
        with self.acquire():
            self.wait_for(1, 0)
        self.assertEqual(list((self.home/".slots").iterdir()), [])
