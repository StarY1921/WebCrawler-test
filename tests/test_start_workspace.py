"""首页、采集文摘、无关键词浏览、对读操作，均在隔离本机资料中完成。"""
from __future__ import annotations

import os
import tempfile
import time
import tkinter as tk
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from crawler.discovery import Edition, Record, parse_data
from crawler.ui.navigator import Navigator


@unittest.skipUnless(os.environ.get("WEBCRAWLER_TK_TESTS") == "1", "需要隔离 Tk 桌面")
class StartWorkspaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            cls.root = tk.Tk()
        except tk.TclError as exc:
            raise unittest.SkipTest(str(exc)) from exc
        cls.addClassCleanup(cls.root.destroy)
        cls.root.withdraw()
        cls.root.attributes("-alpha", 0.)
        cls.root.geometry("960x640+6100+7200")
        cls.root.tk.call("tk", "scaling", 1.6 * 96 / 72)

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root, folder = self.root, Path(directory.name)
        self.errors, self.calls = [], []
        root.report_callback_exception = lambda cls, exc, tb: self.errors.append((cls, str(exc)))
        self.shell = Navigator(root, workspace=folder, still=True, research_dir=folder/"shelf",
                               on_search=lambda: self.calls.append("find"),
                               on_collect=lambda: self.calls.append("collect"))
        self.shell.pack(fill="both", expand=True)
        root.deiconify()
        root.update()
        self.addCleanup(self.finish)

    def finish(self):
        self.shell.destroy()
        self.root.update()
        self.root.withdraw()
        self.assertFalse(self.errors)

    @property
    def page(self):
        return self.shell._current.panel

    def texts(self):
        p = self.page
        return " ".join(p.itemcget(i, "text") for i in p.find_all() if p.type(i) == "text")

    def click(self, key, control=False):
        p = self.page
        x, y, r, b, _ = p.actions[key]
        for sequence in ("<ButtonPress-1>", "<ButtonRelease-1>"):
            p.event_generate(sequence, x=int((x+r)/2), y=int((y+b)/2), state=4 if control else 0)
            self.root.update()

    def populate(self):
        data = parse_data("时间,指标,数值,单位,来源\n2024,模具,42,套,样本\n2025,模具,50,套,样本\n".encode(),
                          "产量.csv")
        digest = Edition("news", "采集文摘", "课堂记录.jsonl", (
            Record("", "模具排产", "本地示例", summary="交付前核实口径。"),))
        for ed in (data, digest):
            self.shell._remember(ed)
        self.page.request()
        self.root.update()
        return data, digest

    def test_home_exposes_collection_files_and_separate_full_text_search(self):
        for word in ("打开采集结果", "JSONL", "Ctrl+O", "批量打开", "切换通用采集", "全文查找"):
            self.assertIn(word, self.texts())
        with patch("crawler.ui.navigator.filedialog.askopenfilename", return_value="") as single, \
             patch("crawler.ui.navigator.filedialog.askopenfilenames", return_value=()) as many:
            self.click(5)
            self.click(11)
        single.assert_called_once()
        many.assert_called_once()
        self.click(6)
        self.click(7)
        self.assertEqual(self.calls, ["find", "collect"])

    def settle_online(self):
        page = self.shell._current
        end = time.monotonic() + 3
        while page.desk.busy and time.monotonic() < end:
            self.root.update()
            time.sleep(.005)
        self.root.update()
        self.assertFalse(page.desk.busy)
        return page.desk

    def test_online_only_by_explicit_home_action_and_same_snapshot_does_not_accumulate(self):
        demo = self.shell._samples["data"]
        first = replace(demo, label="在线采集", fetched_at="2026-12-15 14:16", payload_bytes=13006)
        later = replace(first, fetched_at="2026-12-15 15:16")
        workspace = self.shell.workspace
        before = set(workspace.rglob("*"))
        with patch("crawler.ui.discovery.fetch_official", side_effect=(first, later)) as fetch:
            self.assertIn("在线读世行", self.texts())
            self.assertIn("在线读公报", self.texts())
            fetch.assert_not_called()
            self.click(3)
            self.assertFalse(self.shell.active.edition.fetched_at)
            self.shell.back()
            self.root.update()
            fetch.assert_not_called()
            self.click(14)
            d = self.settle_online()
            fetch.assert_called_once_with("data")
            self.assertEqual(d.edition.fetched_at, first.fetched_at)
            self.assertIn("12.7 KiB", d.status.get())
            self.assertIn("未写入磁盘", d.status.get())
            self.assertIn("北京时间", d.status.get())
            self.assertEqual(len(self.shell._current.trail.nodes), 2)
            d.query.set("人口")
            d._render()
            d._window(5)
            d._choose(0)
            selected = d._selected
            d.fetch()
            self.settle_online()
            self.assertEqual(fetch.call_count, 2)
            self.assertEqual(d.edition.fetched_at, later.fetched_at)
            self.assertEqual(d.query.get(), "人口")
            self.assertEqual(d._range, 5)
            self.assertEqual(d._selected, selected)
            self.assertIn("在线核对无变化", d.status.get())
            self.assertEqual(len(self.shell._current.trail.nodes), 2)
            self.shell.back()
            self.root.update()
            self.assertEqual(self.page.visit.kind, "home")
            self.assertEqual(set(workspace.rglob("*")), before)

    def test_failed_official_reload_keeps_latest_real_content_and_offline_alternative(self):
        demo = self.shell._samples["news"]
        live = replace(demo, label="在线采集", fetched_at="2026-12-15 15:16", payload_bytes=2613)
        self.shell._remember(live)
        with patch("crawler.ui.discovery.fetch_official", side_effect=ValueError("证书校验失败。")) as fetch:
            self.click(15)
            d = self.settle_online()
            fetch.assert_called_once_with("news")
            self.assertIs(d.edition, live)
            self.assertIn("证书校验失败", d.status.get())
            self.assertIn("保留原结果", d.status.get())
            self.shell.back()
            self.root.update()
            self.click(44 if 44 in self.page.actions else 4)
            self.assertIs(self.shell.active.edition, demo)
            fetch.assert_called_once()

    def test_browse_keeps_demo_separate_and_source_on_back(self):
        data, digest = self.populate()
        self.click(13)
        self.assertEqual(self.page.visit.audience, "loaded")
        self.assertEqual(self.page.counts, {"all": 3, "data": 2, "news": 1})
        self.assertEqual(self.page.results[0], (digest, digest.rows[0]))
        self.assertIn("课堂记录.jsonl", self.texts())
        self.assertIn("采集文摘", self.texts())
        self.assertNotIn("新闻  ·  采集文摘", self.texts())
        self.click(-4)
        self.click(1)
        self.assertIs(self.shell.active.edition, data)
        self.shell.back()
        self.root.update()
        self.assertEqual(self.page.visit.index, 1)
        self.assertEqual(self.page.visit.category, "data")
        self.assertEqual(self.page.visit.audience, "loaded")
        self.shell.back()
        self.root.update()
        self.assertEqual(self.page.visit.kind, "home")

    def test_open_loaded_in_background_leaves_active_home_unchanged(self):
        self.populate()
        page = self.shell._current
        self.click(13, control=True)
        self.assertIs(page, self.shell._current)
        self.assertEqual(len(self.shell.tabs), 2)
        self.shell.cycle(1)
        self.root.update()
        self.assertEqual(len(self.page.results), 3)
        self.assertEqual(self.page.visit.query, "")
        self.click(-8)
        self.assertEqual(len(self.page.results), self.page.totals["demo"])
        self.assertNotIn("课堂记录.jsonl", self.texts())

    def test_explain_match_uses_searchable_fields_not_filename_or_cosmetic_label(self):
        self.populate()
        self.shell.search("排产 口径")
        self.root.update()
        self.assertIn("命中：标题、摘要", self.texts())
        self.assertIn("课堂记录.jsonl", self.texts())
        self.shell.search("课堂记录.jsonl")
        self.root.update()
        self.assertEqual(len(self.page.results), 0)
        self.shell.search("1，406，585，000")
        self.root.update()
        self.assertIn("命中：数值", self.texts())

    def test_row_compare_selects_exact_record_and_requires_explicit_replacement(self):
        self.shell.search("人口")
        self.root.update()
        visit = self.page.visit
        self.click(self.page.pin_key(1))
        self.assertIs(self.page.visit, visit)
        self.assertEqual(visit.index, 1)
        self.assertEqual(self.shell.bench.slots[0].row.date, "2024")
        self.assertIn("查看 A", self.texts())
        self.click(self.page.pin_key(0))
        self.assertEqual([s.row.date for s in self.shell.bench.slots], ["2024", "2025"])
        self.assertIn("-2,390,000", self.shell._help.head["text"])
        before = self.shell.bench.slots
        self.shell.dismiss_help()
        self.root.update()
        self.click(self.page.pin_key(2))
        self.assertEqual(self.shell.bench.slots, before)
        self.assertEqual(self.shell._help.current[1].date, "2023")
        self.shell._help.remove(0)
        self.shell.dismiss_help()
        self.root.update()
        self.assertIn("加入 A", self.texts())
        self.click(self.page.pin_key(2))
        self.assertEqual([s.row.date for s in self.shell.bench.slots], ["2023", "2025"])

    def test_no_result_recovers_to_full_text_and_preserves_search(self):
        self.shell.search("没有这条资料")
        self.root.update()
        self.assertFalse(self.page.results)
        self.click(2)
        self.assertEqual(self.calls, ["find"])
        self.assertEqual(self.page.visit.query, "没有这条资料")

    def test_reflow_all_actions_in_bounds_and_pair_targets_distinct(self):
        self.addCleanup(self.root.geometry, "960x640+6100+7200")
        self.populate()
        for geom in ("960x640", "1366x688", "1440x900", "1920x1080"):
            self.root.geometry(geom + "+6100+7200")
            self.root.update()
            for state in ("home", "search", "empty"):
                if state != "home":
                    self.shell.search("模具" if state == "search" else "未出现的样本")
                    self.root.update()
                p = self.page
                self.assertTrue(p.actions)
                for k, (x, y, r, b, _) in p.actions.items():
                    self.assertTrue(0 <= x < r <= p.winfo_width(), (geom, state, k))
                    self.assertTrue(0 <= y < b <= p.winfo_height()-32, (geom, state, k))
                if state == "search":
                    for k in range(min(len(p.results), p.batch)):
                        self.assertLessEqual(p.actions[k][2], p.actions[-50-k][0])
                        self.assertLessEqual(p.actions[-50-k][2], p.actions[p.pin_key(k)][0])
            self.shell.home()
            self.root.update()
