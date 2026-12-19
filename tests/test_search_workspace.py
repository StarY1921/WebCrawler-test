"""本地检索工作台：仅生成临时的虚构数据，不访问网络或用户配置。"""

from __future__ import annotations

import csv
import io
import json
import os
import tempfile
import threading
import time
import tkinter as tk
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from crawler import cli
from crawler.records import iter_records, read_records
from crawler.search import SearchHit, SearchIndex, default_index_path, parse_query
from crawler.search_workspace import DEMO_QUERIES, export_hits, search_local
from crawler.ui.search_dialog import SearchDialog


class LocalData(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name) / "本地 #1"
        self.folder.mkdir()
        self.path = self.folder / "毕业设计.jsonl"
        self.path.write_text(
            '{"title":"Python 数据分析","url":"https://example.invalid/01","city":"广州"}\n'
            'not a JSON object\n'
            '{"title":"Python 机械设计","city":"佛山","flags":["A","B"]}\n',
            encoding="utf-8-sig",
        )

    def test_demo_in_memory(self):
        with mock.patch("crawler.search_workspace.iter_records", side_effect=AssertionError):
            for query in DEMO_QUERIES:
                with self.subTest(query=query):
                    found, state = search_local(None, query, 10)
                    self.assertTrue(found.hits)
                    self.assertFalse(found.index_path)
                    self.assertIn("示例", state)

    def test_index_reuse_separation_and_rebuild(self):
        other = self.path.with_suffix(".csv")
        other.write_text("title,city\nPython 制图,珠海\n", encoding="utf-8")
        self.assertNotEqual(default_index_path(self.path), default_index_path(other))
        found, state = search_local(self.path, "python", 1)
        self.assertEqual((found.total, len(found.hits)), (2, 1))
        self.assertIn("更新", state)
        self.assertEqual(search_local(other, "python", 10)[0].hits[0].record["city"], "珠海")
        found, state = search_local(self.path, "python city:佛山", 10)
        self.assertIn("复用", state)
        self.assertEqual(found.hits[0].record["flags"], ["A", "B"])
        self.path.write_text('{"title":"Python 教程"}', encoding="utf-8")
        found, state = search_local(self.path, "python", 10)
        self.assertEqual(found.hits[0].title, "Python 教程")
        self.assertIn("更新", state)

    def test_untitled_demo_quotes_and_tags(self):
        row = {"text": "先定目标，再开始练习。", "author": "甲", "tags": ["专注", "节奏"]}
        self.path.write_text(json.dumps(row), encoding="utf-8")
        found, _ = search_local(self.path, "专注", 10)
        self.assertEqual(found.total, 1)
        self.assertIn("先定目标", found.hits[0].title)
        self.assertEqual(found.hits[0].record, row)

    def test_tsv_json_and_legacy_rows(self):
        tsv = self.path.with_suffix(".tsv")
        tsv.write_bytes('title\tdesc\n"数据分析"\t"两个\n段落"\n'.encode("utf-8-sig"))
        self.assertEqual(search_local(tsv, "数据", 10)[0].hits[0].record["desc"], "两个\n段落")
        array = self.path.with_suffix(".json")
        array.write_text('\n [\n {"title":"数据分析"}, 2\n ]', encoding="utf-8")
        self.assertEqual(read_records(array), [{"title": "数据分析"}])
        self.assertEqual(len(list(iter_records(self.path))), 2)
        self.assertEqual(search_local(array, "数据", 10)[0].total, 1)

    def test_invalid_query_and_file_never_create_index(self):
        for bad in ("", "-外包", "city:广州", "!!"):
            with self.assertRaises(ValueError):
                search_local(self.path, bad, 10)
        with self.assertRaises(ValueError):
            search_local(self.path, "python", 0)
        with self.assertRaises(ValueError):
            search_local(self.path.with_suffix(".xlsx"), "python", 10)
        self.path.write_text("invalid", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "没有可索引"):
            search_local(self.path, "python", 10)
        self.assertFalse(default_index_path(self.path).exists())

    def test_cancel_and_source_change_leave_last_index_intact(self):
        cache = default_index_path(self.path)
        index = SearchIndex(cache)
        index.build(self.path, iter_records(self.path))
        old = cache.read_bytes()
        busy = cache.with_name(cache.name + ".building")
        busy.write_text("another process", encoding="utf-8")
        cancel = threading.Event()

        def changed():
            yield {"title": "Python 临时1"}
            self.path.write_text('{"title":"changed content"}', encoding="utf-8")

        def interrupted():
            yield {"title": "Python 临时2"}
            cancel.set()
            yield {"title": "Python 临时3"}

        with self.assertRaisesRegex(ValueError, "变化"):
            index.build(self.path, changed())
        with self.assertRaises(InterruptedError):
            index.build(self.path, interrupted(), cancel=cancel)
        self.assertEqual(old, cache.read_bytes())
        self.assertEqual(index.search(parse_query("python")).total, 2)
        self.assertEqual(busy.read_text(encoding="utf-8"), "another process")
        self.assertEqual(set(self.folder.iterdir()), {self.path, cache, busy})

    def test_cli_rejects_directory_without_traceback(self):
        with redirect_stderr(io.StringIO()), redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(["search", ".", "python"]), 2)

    def test_cli_never_overwrites_source_or_unrelated_data(self):
        cache = default_index_path(self.path)
        cache.write_bytes(b"my file")
        for target in (self.path, cache):
            before = target.read_bytes()
            with redirect_stderr(io.StringIO()), redirect_stdout(io.StringIO()):
                code = cli.main(["search", str(self.path), "python", "--index", str(target), "--rebuild"])
            self.assertNotEqual(code, 0)
            self.assertEqual(target.read_bytes(), before)

    def test_export_displayed_only_new_csv(self):
        result, _ = search_local(self.path, "python", 1)
        output = self.folder / "结果.csv"
        self.assertEqual(export_hits(output, result.hits), 1)
        raw = output.read_bytes()
        self.assertTrue(raw.startswith(b"\xef\xbb\xbf"))
        rows = list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
        self.assertEqual([row["title"] for row in rows], [result.hits[0].title])
        with self.assertRaises(FileExistsError):
            export_hits(output, result.hits)
        self.assertEqual(raw, output.read_bytes())
        with self.assertRaises(ValueError):
            export_hits(self.folder / "wrong.exe", result.hits)
        with self.assertRaises(ValueError):
            export_hits(self.folder / "empty.csv", [])

    def test_export_formula_guards_headers_values_and_lists(self):
        output = self.folder / "results.csv"
        hits = [
            SearchHit("a", "", "", 0.9, {"=a": "\t =cmd", "title": "+1", "n": [1, 2]}),
            SearchHit("b", "", "", 0.1, {"title": "@name", "new": "-text"}),
        ]
        export_hits(output, hits)
        with output.open(encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(rows[0]["'=a"], "'\t =cmd")
        self.assertEqual(rows[0]["n"], "1 | 2")
        self.assertEqual([row["title"] for row in rows], ["'+1", "'@name"])
        self.assertEqual(rows[1]["new"], "'-text")


@unittest.skipUnless(os.environ.get("WEBCRAWLER_TK_TESTS") == "1", "需开启 WEBCRAWLER_TK_TESTS")
class SearchWorkbenchTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        try:
            self.root = tk.Tk()
        except tk.TclError as e:
            self.skipTest(str(e))
        self.addCleanup(self.root.destroy)
        self.addCleanup(self.root.update_idletasks)
        self.root.withdraw()
        self.dialog = SearchDialog(self.root, self.folder)

    def settle(self):
        deadline = time.monotonic() + 8
        while self.dialog._busy and time.monotonic() < deadline:
            self.root.update()
            time.sleep(0.01)
        self.root.update()
        self.assertFalse(self.dialog._busy)

    def test_background_does_not_keep_a_timer_after_close(self):
        from crawler.ui.backdrop import BackdropCanvas

        canvas = BackdropCanvas(self.root, "main")
        canvas.schedule()
        job = canvas._job
        self.assertTrue(job)
        canvas.destroy()
        canvas.schedule()
        self.assertIsNone(canvas._job)
        self.assertNotIn(job, self.root.tk.call("after", "info"))

    def test_closing_during_a_click_cancels_button_paint(self):
        from crawler.ui.widgets import soft_button

        button = soft_button(self.dialog, "示例", lambda: None)
        with mock.patch("crawler.ui.widgets.effects.enabled", return_value=True), \
                mock.patch("crawler.ui.motion.REDUCED_MOTION", False):
            button._activate()
            job = button._ripple_tween._job
            self.assertTrue(job)
            button.destroy()
            self.assertNotIn(job, self.root.tk.call("after", "info"))

    def test_prefill_uses_latest_output_for_current_site_only(self):
        data = self.folder / "data"
        data.mkdir()
        a, b = data / "items.jsonl", data / "items.csv"
        a.write_text("{}", encoding="utf-8")
        os.utime(a, (12, 12))
        b.write_text("title", encoding="utf-8")
        (data / "other.tsv").touch()
        self.assertEqual(self.dialog._default_path(), "")
        self.dialog.site = SimpleNamespace(output="data/items")
        self.assertEqual(self.dialog._default_path(), str(b))

    def test_source_switch_and_selection_are_unambiguous(self):
        d = self.dialog
        self.assertEqual(d._strip.winfo_manager(), "")
        self.assertEqual(d._browse_btn.winfo_manager(), "grid")
        self.assertEqual(d._demo_btn.winfo_manager(), "grid")
        d._path_var.set(str(self.folder / "原资料.csv"))
        d._demo_btn._activate()
        self.settle()
        self.assertEqual(d._browse_btn.winfo_manager(), "")
        self.assertEqual(d._examples.winfo_manager(), "grid")
        self.assertEqual(len(d._hits), 5)
        self.assertNotIn("显示", d._status_var.get())
        self.assertEqual(d._tree.heading("meta", "text"), "城市")
        self.assertEqual(d._tree.set("0", "meta"), d._hits[0].record["city"])
        self.assertEqual(d._focus_results(None), "break")
        self.assertEqual(d._export_btn.winfo_manager(), "pack")
        d._limit_var.set("2")
        d._start()
        self.settle()
        self.assertIn("显示前 2 条", d._status_var.get())
        d._demo_btn._activate()
        self.assertEqual(d._path_var.get(), str(self.folder / "原资料.csv"))
        self.assertEqual(d._browse_btn.winfo_manager(), "grid")
        self.assertEqual(d._examples.winfo_manager(), "")
        self.assertEqual(d._export_btn.winfo_manager(), "")
        self.assertFalse(d._hits)

    def test_small_resize_does_not_reconfigure_the_table_repeatedly(self):
        d = self.dialog
        d._fit_layout(SimpleNamespace(widget=d, height=480))
        self.assertFalse(d._head.winfo_manager())
        with mock.patch.object(d._style, "configure", wraps=d._style.configure) as config:
            d._list_layout = None
            for width in (728, 729, 728, 729):
                d._fit_list(SimpleNamespace(width=width, height=264))
            self.assertEqual(config.call_count, 1)
            self.assertNotIn("meta", d._tree.cget("displaycolumns"))
            d._fit_list(SimpleNamespace(width=1250, height=500))
            self.assertIn("meta", d._tree.cget("displaycolumns"))
        d._fit_layout(SimpleNamespace(widget=d, height=720))
        self.assertEqual(d._head.winfo_manager(), "pack")

    def test_demo_selection_and_export(self):
        d = self.dialog
        d._demo()
        self.settle()
        self.assertIn("示例", d._status_var.get())
        self.assertGreaterEqual(len(d._hits), 2)
        self.assertEqual(list(self.folder.iterdir()), [])
        d._tree.selection_set("1")
        self.root.update()
        hit = d._hits[1]
        self.assertIn(hit.title, d._text.get("1.0", "end"))
        self.assertTrue(d._text.tag_ranges("hit"))
        with mock.patch.object(d, "clipboard_clear"), mock.patch.object(d, "clipboard_append") as write:
            d._copy()
            self.assertIn(hit.key, write.call_args.args[0])
        csv_path = self.folder / "subset.csv"
        with mock.patch("crawler.ui.search_dialog.filedialog.asksaveasfilename", return_value=str(csv_path)):
            d._export()
            self.settle()
            count = len(d._hits)
            self.assertGreater(count, 0)
            with csv_path.open(encoding="utf-8-sig") as f:
                self.assertEqual(len(list(csv.DictReader(f))), count)
            d._export()
            self.settle()
            self.assertIn("已存在", d._status_var.get())
        d._query_var.set("新词")
        self.assertFalse(d._hits)
        self.assertFalse(d._tree.get_children())
        self.assertFalse(d._export_btn._enabled)
        self.assertFalse(d._copy_btn._enabled)

    def test_zero_hits_error_recovery_and_relaxed_search(self):
        d = self.dialog
        source = self.folder / "source.csv"
        d._path_var.set(str(source))
        d._query_var.set("Python")
        d._start()
        self.settle()
        self.assertIn("不存在", d._status_var.get())
        source.write_text("title\nPython 数据\n", encoding="utf-8")
        d._query_var.set("无关")
        d._start()
        self.settle()
        self.assertEqual(d._hits, [])
        self.assertIn("没有命中", d._text.get("1.0", "end"))
        d._query_var.set("Python 无关")
        d._start()
        self.settle()
        self.assertIn("OR", d._status_var.get())
        self.assertIn("Python 数据", d._text.get("1.0", "end"))
        d._limit_var.set("-1")
        d._start()
        self.assertFalse(d._busy)
        self.assertNotIn("Python 数据", d._text.get("1.0", "end"))

    def test_interrupted_search_never_displays_stale_hits(self):
        d = self.dialog
        release = threading.Event()
        self.addCleanup(release.set)

        def delayed(*args, **kwargs):
            release.wait(timeout=2)
            return search_local(None, DEMO_QUERIES[0], 10)

        with mock.patch("crawler.ui.search_dialog.search_local", side_effect=delayed) as run:
            d._demo()
            d._start()
            self.assertTrue(d._busy)
            d._stop()
            release.set()
            self.settle()
            self.assertEqual(run.call_count, 1)
            self.assertFalse(d._hits)
            self.assertFalse(d._export_btn._enabled)
            self.assertIn("停止", d._status_var.get())


@unittest.skipUnless(os.environ.get("WEBCRAWLER_TK_TESTS") == "1", "需开启 WEBCRAWLER_TK_TESTS")
class AppSearchEntryTest(unittest.TestCase):
    def test_header_opens_workbench_without_loading_personal_data(self):
        from crawler.config import load_config
        from crawler.ui.app import CrawlerApp
        from crawler.ui.settings import Settings

        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            config = base / "sites.yaml"
            config.write_text(
                "defaults: {}\nsites:\n  notes:\n    start_urls: [https://example.invalid/]\n"
                "    list: {container: article, fields: {title: h1}}\n    output: data/notes\n",
                encoding="utf-8",
            )
            try:
                root = tk.Tk()
            except tk.TclError as e:
                self.skipTest(str(e))
            root.withdraw()
            try:
                settings = Settings(site="notes", api_enabled=False, update_url="", geometry="1100x840", zoomed=False)
                app = CrawlerApp(root, base, config, load_config(config), settings=settings)
                self.assertFalse(app._metric_strip.winfo_manager())
                self.assertFalse(app._metric_summary.winfo_manager())
                with mock.patch.object(app, "_run_history", return_value=[{"site": "notes", "items": 42}]):
                    app._sync_monitor()
                    app._fit_metric_details(190)
                    self.assertFalse(app._metric_strip.winfo_manager())
                    self.assertEqual(app._metric_summary.winfo_manager(), "grid")
                    self.assertIn("已写入 42", app._metric_summary["text"])
                    app._fit_metric_details(650)
                    self.assertEqual(app._metric_strip.winfo_manager(), "grid")
                    self.assertFalse(app._metric_summary.winfo_manager())
                app._local_search_btn._activate()
                root.update_idletasks()
                dialogs = [w for w in root.winfo_children() if isinstance(w, SearchDialog)]
                self.assertEqual(len(dialogs), 1)
                self.assertEqual(dialogs[0]._path_var.get(), "")
                dialogs[0]._on_close()
                self.assertFalse(dialogs[0].winfo_exists())
                app.shutdown()
            finally:
                root.update_idletasks()
                for job in root.tk.splitlist(root.tk.call("after", "info")):
                    root.tk.call("after", "cancel", job)
                root.destroy()
