"""验证 Tk 工作线程启动握手，无需依赖不可预测的 GC 触发次数。"""
from __future__ import annotations

import gc
import threading
import unittest
from unittest.mock import Mock

from crawler.ui.workers import start_worker


class WorkerTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(gc.enable if gc.isenabled() else gc.disable)
        gc.enable()

    def test_start_window_closes_before_return_and_worker_is_not_joined(self):
        release, done = threading.Event(), threading.Event()
        during = []

        def work():
            release.wait(2)
            done.set()

        class CheckStart(threading.Thread):
            def start(self):
                during.append(gc.isenabled())
                super().start()

        worker = CheckStart(target=work, daemon=True)
        try:
            start_worker(worker)
            self.assertEqual(during, [False])
            self.assertTrue(gc.isenabled())
            self.assertFalse(done.is_set())
        finally:
            release.set()
            worker.join(2)
        self.assertTrue(done.is_set())

    def test_no_policy_override_on_failure(self):
        worker = Mock()
        worker.start.side_effect = RuntimeError("thread unavailable")
        for enabled in (True, False):
            (gc.enable if enabled else gc.disable)()
            with self.assertRaisesRegex(RuntimeError, "thread unavailable"):
                start_worker(worker)
            self.assertEqual(gc.isenabled(), enabled)

    def test_worker_thread_does_not_reconfigure_gc(self):
        observed = []
        child = Mock()
        child.start.side_effect = lambda: observed.append(gc.isenabled())
        thread = threading.Thread(target=start_worker, args=(child,), daemon=True)
        thread.start()
        thread.join(2)
        self.assertEqual(observed, [True])
