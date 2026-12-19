"""只交接本机刚完成的一次采集；测试数据和设置全部在独立临时目录。"""

from __future__ import annotations

import os
from pathlib import Path
import tempfile
import time
import tkinter as tk
import unittest
from unittest.mock import patch

from crawler.config import load_config
from crawler.discovery import MAX_BYTES, MAX_ROWS
from crawler.spider import Stats
from crawler.ui.app import CrawlerApp, _local_output_stamp
from crawler.ui.settings import Settings


class OutputIdentityTests(unittest.TestCase):
    def test_no_stat_for_network_or_relative_paths(self):
        with patch.object(Path, "lstat", side_effect=AssertionError("不应探测此路径")):
            for path in ("//host/share/news.jsonl", r"\\host\share\a.csv", "old/out.csv", "https://host/a.csv"):
                self.assertIsNone(_local_output_stamp(Path(path)))

    @unittest.skipUnless(os.name == "nt", "Windows 盘符")
    def test_mapped_drive_rejected_before_stat(self):
        with patch("ctypes.windll.kernel32.GetDriveTypeW", return_value=4), \
                patch.object(Path, "lstat", side_effect=AssertionError("不应探测共享卷")):
            self.assertIsNone(_local_output_stamp(Path(r"R:\folder\news.csv")))

    def test_only_regular_files_and_ignore_atime(self):
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "新闻.jsonl"
            self.assertIsNone(_local_output_stamp(Path(folder)))
            self.assertIsNone(_local_output_stamp(file))
            file.write_bytes(b"{}\n")
            first = _local_output_stamp(file)
            self.assertIsNotNone(first)
            file.read_bytes()
            self.assertEqual(_local_output_stamp(file), first)
            file.write_bytes(b'{"x":1}\n')
            self.assertNotEqual(_local_output_stamp(file), first)


@unittest.skipUnless(os.environ.get("WEBCRAWLER_TK_TESTS") == "1", "需要隔离 Tk 桌面")
class CollectorBridgeTests(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.home = Path(home.name)
        self.base = self.home / "data" / "本轮.v2"
        self.base.parent.mkdir()
        self.jsonl = self.base.with_name("本轮.v2.jsonl")
        self.csv = self.base.with_name("本轮.v2.csv")
        self.jsonl.write_text('{"title": "本地快讯", "author": "本组"}\n', encoding="utf8")
        self.csv.write_text("title,author\n本地快讯,本组\n", encoding="utf-8-sig")
        config = self.home / "sites.yaml"
        config.write_text(
            "defaults: {}\nsites:\n  first:\n    start_urls: ['https://example.invalid/']\n"
            "    list: {container: article, fields: {title: h1}}\n    output: data/本轮.v2\n"
            "  other:\n    start_urls: ['https://example.invalid/']\n"
            "    list: {container: article, fields: {title: h1}}\n    output: data/other\n",
            encoding="utf8",
        )
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            raise unittest.SkipTest(str(exc)) from exc
        self.root.withdraw()
        self.root.attributes("-alpha", 0.)
        self.errors = []
        self.root.report_callback_exception = lambda typ, exc, tb: self.errors.append(str(exc))
        self.addCleanup(self.destroy)
        self.app = CrawlerApp(
            self.root, self.home, config, load_config(config), bundled_dir=Path(__file__).resolve().parents[1],
            settings=Settings(site="first", effects="off", motion="off", geometry="960x640+9500+9000"),
            defer_zoom=True,
        )
        self.addCleanup(self.app.shutdown)
        self.app.install_navigator(still=True)
        self.app.show_discovery()
        self.root.deiconify()
        self.root.update()
        self.browser = self.app.browser
        self.app._switch_view("collect")
        self.root.update()

    def destroy(self):
        self.root.update_idletasks()
        for name in self.root.tk.splitlist(self.root.tk.call("after", "info")):
            self.root.tk.call("after", "cancel", name)
        self.root.destroy()
        self.assertEqual(self.errors, [])

    def until(self, condition):
        end = time.monotonic() + 7.
        while time.monotonic() < end:
            self.root.update()
            if condition():
                return
            time.sleep(.008)
        self.fail((self.errors, self.app.status_var.get(), self.browser.message.get()))

    def done(self, paths=None, *, stopped=False, queued=False, db_target=None, **kwargs):
        app = self.app
        app._queue_active = queued
        app._retry_ctx = {"site": "first", "out_base": str(self.base)}
        app._set_running(True)
        app.stop_event.clear()
        if stopped:
            app.stop_event.set()
        stats = Stats(items=kwargs.pop("items", 1), pages=1, elapsed=.5, **kwargs)
        paths = [self.csv, self.jsonl] if paths is None else paths
        app._on_done(stats, [str(p) for p in paths], self.base, db_target=db_target)
        self.root.update()

    def test_not_for_stopped_partial_empty_oversized_or_other_outputs(self):
        app = self.app
        self.assertFalse(app._read_collected_btn.winfo_manager())
        unrelated = self.home / "older.csv"
        unrelated.write_bytes(self.csv.read_bytes())
        for params in (
            {"stopped": True}, {"queued": True}, {"errors": 1}, {"download_errors": 1}, {"aborted": True},
            {"items": 0}, {"items": MAX_ROWS + 1}, {"paths": []}, {"paths": [unrelated]},
            {"paths": [self.base.with_suffix(".sqlite3")]}, {"db_target": "local-table"},
        ):
            with self.subTest(params=params):
                self.done(**params)
                self.assertFalse(app._read_collected_btn.winfo_manager())
        self.jsonl.write_bytes(b"a" * (MAX_BYTES + 1))
        self.done([self.jsonl])
        self.assertFalse(app._read_collected_btn.winfo_manager())
        self.jsonl.write_bytes(b"")
        self.done([self.jsonl])
        self.assertFalse(app._read_collected_btn.winfo_manager())
        self.assertFalse(self.browser.recents)
        self.assertFalse(app._in_discovery)

    def test_jsonl_wins_once_and_old_preview_still_opens(self):
        app = self.app
        with patch.object(self.browser, "import_paths", return_value=True) as submit:
            self.done([self.csv, self.jsonl, self.jsonl])
            self.assertTrue(app._view_results_btn.winfo_ismapped())
            self.assertTrue(app._read_collected_btn.winfo_ismapped())
            self.assertEqual(app._read_collected_btn.winfo_width(), app._read_collected_btn.winfo_reqwidth())
            app._view_results_btn._activate()
            self.assertEqual(app._view, "result")
            app._switch_view("collect")
            submit.assert_not_called()
            app._read_collected_btn._activate()
            app._read_collected()
            submit.assert_called_once_with([self.jsonl])
            self.assertTrue(app._in_discovery)
            self.assertEqual(len(self.browser.tabs), 1)
            self.assertFalse(app._read_collected_btn.winfo_manager())

    def test_click_rechecks_file_and_never_falls_back_to_other_output(self):
        app = self.app
        with patch.object(self.browser, "import_paths") as submit:
            self.done()
            self.jsonl.write_bytes(b"changed\n")
            app._read_collected()
            self.assertFalse(app._read_collected_btn.winfo_manager())
            self.assertTrue(app._toast_label.cget("text"))
            self.done([self.csv])
            self.csv.unlink()
            app._read_collected()
            self.assertFalse(app._in_discovery)
            self.assertFalse(app._read_collected_btn.winfo_manager())
            submit.assert_not_called()

    def test_site_change_and_new_collection_clear_the_shortcut(self):
        app = self.app
        self.done()
        self.assertTrue(app._read_collected_btn.winfo_manager())
        app._reload_sites("other")
        self.assertFalse(app._read_collected_btn.winfo_manager())
        self.done()  # 切站后迟来的原站消息
        self.assertFalse(app._read_collected_btn.winfo_manager())
        app._reload_sites("first")
        self.done()
        app._set_running(True)
        self.assertFalse(app._read_collected_btn.winfo_manager())
        app._on_error("测试失败")
        self.assertFalse(app._read_collected_btn.winfo_manager())

    def test_csv_only_no_scan_and_keep_draft(self):
        app, browser = self.app, self.browser
        app.show_discovery()
        old = browser._current
        browser.address.set("未提交的检索")
        browser.entry.icursor(2)
        browser.entry.selection_range(1, 3)
        app._switch_view("collect")
        self.done([self.csv])
        with patch.object(browser, "import_paths", return_value=True) as submit:
            app._read_collected()
            submit.assert_called_once_with([self.csv])
        self.assertEqual(len(browser.tabs), 2)
        self.assertIsNot(browser._current, old)
        browser.show(old)
        self.assertEqual(browser.address.get(), "未提交的检索")
        self.assertEqual(browser.entry.index("insert"), 2)
        self.assertEqual(browser.entry.index("sel.first"), 1)
        self.assertEqual(browser.entry.index("sel.last"), 3)

    def test_tab_cap_and_failed_submission_do_not_consume_result(self):
        app, browser = self.app, self.browser
        app.show_discovery()
        for _ in range(browser._limit - 1):
            browser.new_tab()
        browser.address.set("保留")
        app._switch_view("collect")
        self.done()
        with patch.object(browser, "import_paths", return_value=False) as submit:
            app._read_collected()
            submit.assert_not_called()
            self.assertTrue(app._read_collected_btn.winfo_manager())
            self.assertEqual(browser.address.get(), "保留")
            app.show_discovery()
            browser.close_tab(browser.tabs[0])
            app._switch_view("collect")
            app._read_collected()
            submit.assert_called_once_with([self.jsonl])
        self.assertTrue(app._read_collected_btn.winfo_manager())

    def test_demo_real_collector_to_reader(self):
        app, browser = self.app, self.browser
        with patch("crawler.ui.navigator.webbrowser.open") as outside:
            app._quick_demo()
            self.until(lambda: app._read_collected_btn.winfo_ismapped() and not app.worker.is_alive())
            self.assertEqual(app.preview.rows, 3)
            self.assertEqual(browser.recents, [])
            app._read_collected_btn.event_generate("<ButtonPress-1>", x=5, y=5)
            app._read_collected_btn.event_generate("<ButtonRelease-1>", x=5, y=5)
            self.until(lambda: app._in_discovery and browser._current.pending is None and bool(browser.recents))
            self.assertEqual(len(browser.recents), 1)
            self.assertEqual(len(browser.recents[0].rows), 3)
            self.assertEqual(browser.active.edition, browser.recents[0])
            browser.back()
            self.assertEqual(browser._current.trail.current.kind, "home")
            outside.assert_not_called()
