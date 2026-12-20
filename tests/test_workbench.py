"""资料工作台实窗交互回归；只打开临时目录内明确选择的课堂数据。"""
from __future__ import annotations

import csv
import gc
import os
import tempfile
import threading
import time
import tkinter as tk
import unittest
import weakref
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

from crawler.discovery import parse_data, parse_news, read_file, sample
from crawler.ui.navigator import Navigator
from crawler.ui.reading import ReadingSheet


def toy(prefix, origin, base=35):
    payload = "时间,指标,数值,单位,来源\n"
    payload += "".join(f"{i},{prefix},{base+i-2014},件,{origin}\n" for i in range(2014, 2026))
    return payload


def paper(count=1):
    body = "".join(f"<item><title>汽车模具交付快讯 {n}</title>"
                   "<description>本机新闻摘要。</description>"
                   "<pubDate>2026-12-12T08:00:00+08:00</pubDate></item>" for n in range(count))
    return "<rss><channel><title>课堂简报</title>" + body + "</channel></rss>"


@unittest.skipUnless(os.environ.get("WEBCRAWLER_TK_TESTS") == "1", "需要隔离 Tk 桌面")
class WorkbenchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            cls.root = tk.Tk()
        except tk.TclError as exc:
            raise unittest.SkipTest(str(exc)) from exc
        cls.root.withdraw()
        cls.addClassCleanup(cls.root.destroy)
        cls.root.geometry("960x640+6500+7500")
        cls.root.attributes("-alpha", 0.)
        cls.root.tk.call("tk", "scaling", 1.6*96/72)
        cls.root.deiconify()
        cls.root.update()
        cls.root.withdraw()

    def setUp(self):
        ws = tempfile.TemporaryDirectory()
        self.addCleanup(ws.cleanup)
        self.home = Path(ws.name)
        self.errors, self.collect = [], []
        self.root.report_callback_exception = lambda kind, exc, tb: self.errors.append((kind, str(exc)))
        self.b = Navigator(self.root, workspace=self.home, still=True, research_dir=self.home/"shelf",
                           on_search=lambda: None, on_collect=lambda: self.collect.append("called"))
        self.b.pack(fill="both", expand=True)
        self.root.deiconify()
        self.root.update()
        self.b.focus_bar()
        self.until(lambda: self.root.focus_get() is self.b.entry)
        self.addCleanup(self.release)

    def release(self):
        self.root.update_idletasks()
        self.b.destroy()
        self.root.update()
        self.assertEqual(self.errors, [])

    def until(self, check, limit=3.5):
        end = time.monotonic() + limit
        while time.monotonic() < end:
            self.root.update()
            if check():
                self.root.update()
                return
            time.sleep(.008)
        self.fail(("窗口超时", self.errors))

    def key(self, sequence):
        control = self.root.focus_get()
        self.assertIsNotNone(control)
        control.event_generate(sequence)
        self.root.update()

    def click(self, key):
        p = self.b._current.panel
        x, y, u, v, _ = p.actions[key]
        p.event_generate("<Button-1>", x=int((x+u)/2), y=int((y+v)/2))
        self.root.update()
        p.event_generate("<ButtonRelease-1>", x=int((x+u)/2), y=int((y+v)/2))
        self.root.update()

    def find(self, text):
        self.b.address.set(text)
        self.b.go_btn.invoke()
        self.root.update()
        return self.b._current.panel

    def fixture(self, title="汽车模具交付量", source="课堂一组", name="产量.csv", base=35):
        path = self.home/name
        path.write_text(toy(title, source, base), encoding="utf-8-sig")
        return path

    def group(self):
        feed = self.home/"摘要.xml"
        feed.write_text(paper(), encoding="utf8")
        return (self.fixture(), feed)

    def batch(self, files, wait=True):
        with patch("crawler.ui.navigator.filedialog.askopenfilenames",
                   return_value=tuple(str(path) for path in files)):
            self.b.browse_batch()
        if wait:
            self.until(lambda: self.b._current.pending is None)

    def test_mission_palette_opens_hub(self):
        from crawler.ui.palette import CommandPalette
        self.b.entry.event_generate("<Control-k>")
        self.root.update()
        palette = next(c for c in self.b.winfo_children() if isinstance(c, CommandPalette))
        palette._execute(0)
        self.until(lambda: self.b.hub is not None)
        self.assertFalse((self.home / "shelf").exists())

    def test_mission_library_resume_graph_and_watch(self):
        from crawler.discovery import Edition, Record
        rows = (Record("2025", "样本甲", "示例"), Record("2026", "样本乙", "示例"))
        ed = Edition("news", "采集文摘", "采集一", rows)
        self.b.open("news", edition=ed, row=rows[1])
        self.root.update()
        self.b.missions()
        hub = self.b.hub
        hub.save()
        self.assertEqual(hub.docs[0].position["index"], 1)
        hub.query.set("样本甲")
        hub.search()
        self.assertEqual(len(hub.hits), 1)
        hub.graph()
        self.root.update()
        self.assertTrue(hub.canvas.find_all())
        hub.restore()
        self.root.update()
        self.assertEqual(self.b.active._selected.title, "样本乙")
        self.b.missions()
        key = hub.lib.save(hub.topic.get(), ed, {"url":"https://example.org/"})
        hub.reload(key)
        hub.toggle()
        self.assertIn(key, hub.watches)
        hub.toggle()
        self.assertNotIn(key, hub.watches)

    def test_mission_check_updates_and_pause_discards_pending_result(self):
        from crawler.discovery import Edition, Record
        self.b.missions()
        h = self.b.hub
        def version(t):
            return Edition("news", "采集文摘", "首屏", (Record("2026", t, "示例"),))
        key = h.lib.save(h.topic.get(), version("旧"), {"url":"https://example.org/"})
        h.reload(key)
        with patch("crawler.missions.refresh", return_value=version("新")):
            h.check()
            self.until(lambda: not h.jobs)
        self.assertEqual(h.lib.get(key).previous, version("旧"))
        self.assertEqual(h.mode, 1)
        with patch("crawler.missions.refresh", return_value=version("过期")):
            h.toggle()
            h.check()
            h.toggle()
            self.root.after(160)
            self.root.update()
        self.assertEqual(h.lib.get(key).edition, version("新"))

    def test_mission_import_to_cited_brief(self):
        from crawler.ui.record_ai import RecordAI
        raw = self.home / "采集.jsonl"
        raw.write_text('{"title":"展览","price":"30","link":"https://example.org/expo"}\n', encoding="utf8")
        self.b.import_paths([raw])
        self.until(lambda: self.b._current.pending is None)
        self.b.missions("save")
        h = self.b.hub
        self.assertEqual(h.hits[0].row.title, "展览")
        h.ask()
        dlg = next(c for c in h.winfo_children() if isinstance(c, RecordAI))
        dlg.mode.set("local")
        dlg._switch()
        with patch("crawler.ui.record_ai.run_request", return_value="价格为 30 [1]\n\n本次依据\n[1] 展览"):
            dlg.send(False)
            self.until(lambda: bool(h.answer))
        dlg.close()
        target = self.home / "简报.html"
        with patch("crawler.ui.missions.filedialog.asksaveasfilename", return_value=str(target)):
            h.export()
        html = target.read_text("utf8")
        self.assertIn('href="#ref1"', html)
        self.assertIn("https://example.org/expo", html)
        self.assertIn("价格为 30", html)

    def test_mission_ai_external_decline(self):
        from crawler.ui.record_ai import RecordAI
        from crawler.discovery import Edition, Record
        self.b.missions()
        hub = self.b.hub
        hub.lib.save(hub.topic.get(), Edition("news", "采集文摘", "一", (Record("2026","测试","示例"),)))
        hub.reload()
        dlg = RecordAI(hub, hub.hits[0].row, {"mode":"cloud"}, hits=hub.hits)
        dlg.endpoint.set("https://example.org/v1")
        dlg.model.set("mock")
        dlg.key.set("secret")
        with patch("crawler.ui.record_ai.messagebox.askyesno", return_value=False) as confirm:
            dlg.send(False)
            confirm.assert_called_once()
            self.assertIsNone(dlg.job)
        dlg.close()

    def test_address_suggestions_never_leave_the_loaded_corpus(self):
        text = self.b.entry
        with patch("crawler.ui.navigator.webbrowser.open") as outside:
            text.insert(0, "工业设计")
            self.until(lambda: self.b.suggest.visible)
            self.assertEqual(len(self.b.suggest.items), 2)
            self.assertEqual(self.b.address.get(), "工业设计")
            self.key("<Down>")
            self.key("<Down>")
            self.assertEqual(self.b.suggest.index, 1)
            self.key("<Return>")
            self.assertEqual(self.b.active._selected.date[-5:], "08:00")
            self.assertFalse(self.b.suggest.visible)
            self.key("<Alt-Left>")
            self.assertEqual(self.b._current.trail.current.kind, "home")
            self.b.focus_bar()
            self.b.address.set("https://example.org/")
            self.root.update()
            self.assertIsNone(self.b.suggest.job)
            self.assertFalse(self.b.suggest.visible)
            outside.assert_not_called()

    def test_suggestions_unchosen_enter_means_search_not_auto_open(self):
        self.b.entry.insert(0, "人口")
        self.until(lambda: self.b.suggest.visible)
        self.assertEqual(len(self.b.suggest.items), 1)
        self.key("<Return>")
        self.assertEqual(len(self.b._current.panel.results), 16)
        self.assertFalse(self.b.suggest.visible)
        self.key("<Control-l>")
        self.b.address.set("工业设计")
        self.until(lambda: self.b.suggest.visible)
        self.key("<Escape>")
        self.assertEqual(self.b.address.get(), "工业设计")
        self.assertFalse(self.b.suggest.visible)
        self.key("<Escape>")
        self.assertEqual(self.b.address.get(), "人口")

    def test_newer_typing_and_switch_cancel_stale_suggestions(self):
        self.b.entry.insert(0, "人口")
        self.b.address.set("工业设计")
        self.until(lambda: self.b.suggest.visible)
        self.assertEqual([ed.kind for ed, _ in self.b.suggest.items], ["news", "news"])
        self.key("<Control-t>")
        self.assertFalse(self.b.suggest.visible)
        self.assertFalse(self.b.suggest.items)
        self.key("<Control-Key-1>")
        self.assertEqual(self.b.address.get(), "工业设计")
        self.assertFalse(self.b.suggest.visible)

    def test_suggestions_mouse_can_preview_in_background(self):
        self.b.entry.insert(0, "人口")
        self.until(lambda: self.b.suggest.visible)
        hints = self.b.suggest
        page = self.b._current
        for event in ("<ButtonPress-1>", "<ButtonRelease-1>"):
            hints.event_generate(event, x=96, y=46, state=4)
            self.root.update()
        self.assertEqual(len(self.b.tabs), 2)
        self.assertIs(self.b._current, page)
        self.assertEqual(self.b.address.get(), "人口")
        self.assertFalse(hints.visible)
        self.key("<Control-Tab>")
        self.assertEqual(self.b.active._selected.title, "中国总人口")

    def test_first_action_and_native_dialog_cancellation(self):
        self.b._current.panel.focus_set()
        self.root.update()
        self.key("<Home>")
        self.assertEqual(self.b._current.trail.current.index, 5)
        with patch("crawler.ui.navigator.filedialog.askopenfilename", return_value="") as ask:
            self.key("<Return>")
        ask.assert_called_once()
        self.assertFalse(self.b.recents)
        self.assertEqual(self.b._current.trail.cursor, 0)
        self.assertEqual(len(self.b.sources()), 2)

    def test_keyboard_batch_and_12_to_1_type_filter(self):
        with patch("crawler.ui.navigator.filedialog.askopenfilenames",
                   return_value=tuple(str(p) for p in self.group())):
            self.key("<Control-Shift-O>")
        self.until(lambda: not self.b._current.pending)
        self.assertEqual(len(self.b.recents), 2)
        panel = self.find("汽车模具")
        self.assertEqual(panel.counts, {"all": 13, "data": 12, "news": 1})
        self.click(-5)
        self.assertEqual(panel.results[0][1].summary, "本机新闻摘要。")
        self.key("<Return>")
        self.assertEqual(self.b.active.kind, "news")
        self.key("<Alt-Left>")
        self.assertEqual(self.b._current.trail.current.category, "news")

    def test_corrupt_batch_is_atomic_early_return_no_history_changes(self):
        self.b.open("news")
        self.root.update()
        visit = self.b._current.trail.current
        ok, bad = self.group()
        bad.write_text("<bad/>", encoding="utf8")
        self.batch([ok, bad])
        self.assertEqual(self.b.recents, [])
        self.assertIs(self.b._current.trail.current, visit)
        self.assertIn("本批均未载入", self.b.active.status.get())

    def test_six_files_are_refused_before_any_open(self):
        with patch("crawler.ui.navigator.read_file") as read:
            self.batch([self.home/f"禁止读取{n}.csv" for n in range(6)])
            read.assert_not_called()
        self.assertFalse(self.b._current.pending)
        self.assertIn("5 份", self.b.message.get())

    def test_duplicates_within_batch_do_not_duplicate_results(self):
        f = self.fixture()
        self.batch([f, f])
        self.assertEqual(len(self.b.recents), 1)
        self.assertEqual(len(self.find("汽车模具").results), 12)

    def test_loading_draft_preserved_and_new_tab_independent(self):
        paths = self.group()
        latch = threading.Event()

        def slow(kind, file):
            latch.wait(timeout=1)
            return read_file(kind, file)

        with patch("crawler.ui.navigator.read_file", side_effect=slow):
            self.batch(paths, wait=False)
            current = self.b._current
            self.b.address.set("输入草稿")
            self.b.new_tab()
            self.b.address.set("新标签草稿")
            latch.set()
            self.until(lambda: current.pending is None)
        self.assertEqual(self.b.address.get(), "新标签草稿")
        self.b.show(current)
        self.root.update()
        self.assertEqual(self.b.address.get(), "输入草稿")
        self.assertEqual(len(self.b.recents), 2)

    def test_cancel_suppresses_late_read_and_does_not_touch_next_file(self):
        first = threading.Event()
        latch = threading.Event()
        finished = threading.Event()
        opened = []

        def slow(kind, file):
            opened.append(file)
            first.set()
            latch.wait(timeout=1)
            item = read_file(kind, file)
            finished.set()
            return item

        paths = self.group()
        with patch("crawler.ui.navigator.read_file", side_effect=slow):
            self.batch(paths, wait=False)
            self.until(first.is_set)
            self.until(lambda: "按 Esc" in self.b.message.get())
            self.key("<Escape>")
            self.assertIsNone(self.b._current.pending)
            latch.set()
            self.until(finished.is_set)
            time.sleep(.04)
            self.root.update()
        self.assertEqual(opened, [paths[0]])
        self.assertFalse(self.b.recents)
        self.assertEqual(self.b._current.trail.cursor, 0)

    def test_no_results_and_scope_switch_restored_without_requery(self):
        panel = self.find("202")
        self.assertEqual(panel.totals, {"all": 12, "loaded": 0, "demo": 12})
        self.key("<Control-Shift-K>")
        self.assertEqual(panel.results, ())
        self.key("<Right>")
        self.click(0)
        self.assertEqual(len(panel.results), 12)
        self.click(-8)
        self.key("<Right>")
        self.key("<Down>")
        self.key("<Return>")
        self.key("<Alt-Left>")
        visit = self.b._current.trail.current
        self.assertEqual((visit.audience, visit.category, visit.index), ("demo", "data", 1))
        empty = self.find("没有这种资料")
        self.assertFalse(empty.results)
        self.key("<Return>")
        self.assertIs(self.b.entry, self.root.focus_get())

    def test_loaded_scope_open_and_back(self):
        self.batch(self.group())
        panel = self.find("202")
        self.click(-7)
        self.assertEqual(panel.totals, {"all": 19, "loaded": 7, "demo": 12})
        self.assertEqual(len(panel.results), 7)
        self.click(-5)
        self.click(0)
        self.assertEqual(self.b.active.edition.label, "本地文件")
        self.b.back()
        self.root.update()
        self.assertEqual(self.b._current.trail.current.audience, "loaded")
        self.assertEqual(len(self.b._current.panel.results), 1)

    def test_omit_keeps_old_tab_file_and_bench_until_explicit_reimport(self):
        path = self.fixture()
        original = path.read_bytes()
        edition = read_file("data", path)
        self.b.open("data", edition=edition)
        self.root.update()
        previous = self.b._current
        self.b.pin()
        self.b.new_tab()
        self.root.update()
        self.click(60)
        self.assertEqual(path.read_bytes(), original)
        self.assertEqual(len(self.b.bench), 1)
        self.assertIs(previous.desk.edition, edition)
        self.assertFalse(self.find("汽车模具").results)
        self.b.show(previous)
        self.root.update()
        self.assertTrue(self.b.active.rows)
        self.assertNotIn(edition, self.b.sources())
        self.batch([path])
        self.assertEqual(len(self.find("汽车模具").results), 12)

    def test_previews_do_not_navigate_and_stale_queries_keep_their_snapshot(self):
        panel = self.find("人口")
        self.click(-51)
        self.assertEqual(panel.visit.index, 1)
        self.assertEqual(self.b.current_evidence()[1].date, "2024")
        self.assertEqual(self.b._current.trail.cursor, 1)
        ed = parse_data(toy("户籍人口", "试验区").encode(), "人口.csv")
        self.b._remember(ed)
        self.assertEqual(len(panel.results), 16)
        self.key("<F5>")
        self.assertEqual(len(self.b._current.panel.results), 28)
        self.click(-12)
        self.assertEqual(self.b.active._selected.title, "户籍人口")

    def test_pair_worksheet_swaps_returns_and_export(self):
        panel = self.find("人口")
        self.key("<Control-e>")
        self.key("<Down>")
        self.key("<Control-e>")
        sheet = self.b._help
        self.assertIsInstance(sheet, ReadingSheet)
        self.assertTrue(sheet.winfo_ismapped())
        self.assertIn("+2,390,000", sheet.head["text"])
        sheet.swap()
        self.root.update()
        self.assertIn("-2,390,000", sheet.head["text"])
        path = self.home/"两期.csv"
        with patch("crawler.ui.reading.filedialog.asksaveasfilename", return_value=str(path)):
            sheet.export_button.invoke()
            self.root.update()
            self.assertTrue(path.is_file())
            original = path.read_bytes()
            sheet.export_button.invoke()
            self.root.update()
            self.assertIn("未覆盖", sheet.feedback["text"])
        self.assertEqual(original, path.read_bytes())
        with path.open(encoding="utf-8-sig", newline="") as stream:
            records = list(csv.DictReader(stream))
        self.assertEqual([item["时间"] for item in records], ["2024", "2025"])
        sheet.open_original(0)
        self.root.update()
        self.assertEqual(self.b.active._selected.date, "2024")
        self.key("<Alt-Left>")
        self.assertEqual(self.b._current.trail.current.index, panel.visit.index)
        self.assertFalse((self.home/"shelf").exists())

    def test_original_from_closed_tab_and_explicit_replacement(self):
        self.batch(self.group())
        self.find("汽车模具")
        self.key("<Control-e>")
        self.click(-5)
        self.key("<Control-e>")
        self.assertIn("数据与新闻", self.b._help.head["text"])
        self.key("<Escape>")
        self.b.new_tab()
        self.root.update()
        self.b.close_tab(self.b.tabs[0])
        self.root.update()
        self.find("2015")
        self.assertEqual(self.b.current_evidence()[0].label, "本地文件")
        self.click(-8)
        self.assertEqual(self.b.current_evidence()[0].label, "演示快照")
        old = self.b.bench.slots
        self.key("<Control-e>")
        self.assertEqual(self.b.bench.slots, old)
        self.b._help.place_current(1)
        self.root.update()
        self.assertEqual(self.b.bench.slots[0], old[0])
        self.assertIn("演示", self.b._help.head["text"])
        self.b._help.open_original(0)
        self.root.update()
        self.assertEqual(self.b.active._selected.title, "汽车模具交付量")

    def test_sheet_has_restorable_focus_and_no_fake_completion(self):
        self.b.address.set("尚未提交的草稿")
        self.key("<Control-Shift-E>")
        sheet = self.b._help
        self.assertEqual(sheet.export_button["state"], "disabled")
        self.key("<Control-Shift-E>")
        self.assertFalse(self.b._help)
        self.assertEqual(self.b.address.get(), "尚未提交的草稿")
        self.assertIs(self.root.focus_get(), self.b.entry)
        self.key("<Control-Shift-G>")
        self.assertEqual(self.collect, ["called"])

    def test_selected_value_chart_extrema_and_plot_guide(self):
        self.b.open("data", edition=sample("data"))
        self.root.update()
        p = self.b._current.panel
        p.call(p.targets["peak"][-1])
        self.root.update()
        self.assertEqual(self.b.active._selected.date, "2021")
        p.call(p.targets["trough"][-1])
        self.root.update()
        self.assertEqual(self.b.active._selected.date, "2010")
        x, y = p.points[10]
        p.event_generate("<Motion>", x=int(x), y=int(y))
        self.root.update()
        self.assertTrue(p.find_withtag("guide"))
        self.assertEqual(self.b.active._selected.date, "2010")
        p.event_generate("<Button-1>", x=int(x), y=int(y))
        p.event_generate("<ButtonRelease-1>", x=int(x), y=int(y))
        self.root.update()
        self.assertEqual(self.b.active._selected.date, "2020")

    def test_large_series_restores_last_and_first_without_rendering_5000_widgets(self):
        raw = "日期,产值,单位,来源\n" + "".join(
            f"{date(2010,1,1)+timedelta(days=n)},{n},万元,教学样本\n" for n in range(5000))
        edition = parse_data(raw.encode(), "日表.csv")
        self.b._remember(edition)
        page = self.find("产值")
        self.assertEqual(len(page.results), 5000)
        self.assertLess(len(page.find_all()), 220)
        self.key("<End>")
        self.key("<Return>")
        board = self.b._current.panel
        self.assertEqual(len(board.points), 5000)
        self.assertEqual(self.b.active._selected.value, 0)
        self.assertLess(len(board.find_all()), 400)
        self.key("<Alt-Left>")
        self.assertEqual(self.b._current.trail.current.index, 4999)
        self.key("<Home>")
        self.assertEqual(self.b.current_evidence()[1].value, 4999)

    def test_multiple_files_do_not_evict_recent_file_when_samples_are_opened(self):
        self.batch([self.fixture(str(i), f"来源{i}", f"数据{i}.csv") for i in range(5)])
        previous = tuple(self.b.recents)
        for kind in ("data", "news"):
            self.b.open(kind, edition=sample(kind))
            self.root.update()
        self.assertEqual(tuple(self.b.recents), previous)

    def test_equal_clock_on_two_days_does_not_merge_news(self):
        source = paper(2).replace("2026-12-12T08:00", "2026-12-11T08:00", 1)
        self.b.open("news", edition=parse_news(source.encode(), "跨日快讯.xml"))
        self.root.update()
        panel = self.b._current.panel
        self.assertFalse(panel._clock)
        self.assertEqual(len(self.b.active.rows), 2)
        seen = set()
        for key in ("row0", "row1"):
            panel.call(panel.targets[key][-1])
            self.root.update()
            seen.add(self.b.active._selected.date)
        self.assertEqual(seen, {"2026-12-11 08:00", "2026-12-12 08:00"})

    def test_filtered_local_selection_restored_after_evidence_roundtrip(self):
        edition = parse_data(toy("课堂交付数", "课堂一组").encode(), "作业.csv")
        self.b.open("data", edition=edition)
        self.root.update()
        self.b.active.query.set("202")
        self.until(lambda: self.b.active._filter_job is None)
        self.b.active._choose(1)
        self.root.update()
        row = self.b.active._selected
        self.assertEqual(row.date, "2021")
        self.b.pin()
        self.b.show_bench()
        self.root.update()
        self.b._help.open_original(0)
        self.root.update()
        self.assertEqual(len(self.b.active.rows), 12)
        self.assertEqual(self.b.active._selected, row)
        self.key("<Alt-Left>")
        self.assertEqual(self.b.active.query.get(), "202")
        self.assertEqual(len(self.b.active.rows), 6)
        self.assertEqual(self.b.active._selected, row)

    def test_long_news_scroll_without_hiding_actions(self):
        text = paper(1).replace("本机新闻摘要。", "长摘要内容，" * 220)
        self.b.open("news", edition=parse_news(text.encode(), "长摘要.xml"))
        self.root.update()
        self.b.pin()
        self.b.show_bench()
        self.root.update()
        sheet = self.b._help
        self.assertTrue(sheet.texts[0].yview()[1] < 1)
        sheet.texts[0].yview_moveto(1.)
        self.root.update()
        self.assertGreater(sheet.texts[0].yview()[0], 0.)
        self.assertTrue(sheet.close.winfo_ismapped())
        self.assertTrue(sheet.export_button.winfo_ismapped())

    def test_transactions_release_tcl_resources_before_cyclic_gc(self):
        was_enabled = gc.isenabled()
        gc.disable()
        try:
            for kind, nav in (("data", self.b.home), ("news", self.b.close_tab)):
                self.b.open(kind)
                self.root.update()
                panel, desk = self.b._current.panel, self.b.active
                objects = (desk.query, desk.status, panel.icon, *panel.faces.values())
                tracked = [weakref.ref(v) for v in objects]
                del objects
                nav()
                self.root.update()
                self.assertTrue(all(ref() is None for ref in tracked))
        finally:
            if was_enabled:
                gc.enable()

    def test_batch_after_comparison_uses_guarded_start_even_when_start_fails(self):
        self.b.open("data")
        self.root.update()
        self.b.pin()
        self.b.new_tab()
        self.b.open("news")
        self.root.update()
        self.b.pin()
        self.root.update()
        self.b._help.remove(0)
        self.b.dismiss_help()
        self.b.toggle_help()
        self.root.update()
        self.b.dismiss_help()
        files = [self.fixture(str(i), f"来源{i}", f"数据{i}.csv") for i in range(5)]
        selected = self.b.active._selected
        seen = []

        def unavailable(_):
            seen.append(gc.isenabled())
            raise RuntimeError("thread unavailable")

        prior = gc.isenabled()
        with patch.object(threading.Thread, "start", unavailable):
            self.batch(files)
        self.assertEqual(seen, [False])
        self.assertEqual(gc.isenabled(), prior)
        self.assertIs(self.b.active._selected, selected)
        self.assertFalse(self.b.active.busy)
        self.assertIn("启动读取", self.b.active.status.get())
        self.batch(files)
        self.assertEqual(len(self.b.recents), 5)

    def test_hover_from_control_survives_repaint(self):
        self.b.open("data")
        self.root.update()
        board = self.b._current.panel
        x, y, u, v, _ = board.targets["peak"]
        board.event_generate("<Motion>", x=int((x+u)/2), y=int((y+v)/2))
        self.root.update()
        x, y = board.points[3]
        board.event_generate("<Motion>", x=int(x), y=int(y))
        self.root.update()
        self.assertTrue(board.find_withtag("guide"))
        board.event_generate("<Leave>", x=int(x), y=int(y))
        self.root.update()
        self.assertFalse(board.find_withtag("guide"))

    def test_repeated_timestamp_headlines(self):
        self.b.open("news", edition=parse_news(paper(7).encode(), "快讯.xml"))
        self.root.update()
        panel = self.b._current.panel
        self.assertFalse(panel._clock)
        self.assertIn("row6", panel.targets)
        panel.call(panel.targets["row6"][-1])
        self.root.update()
        self.assertEqual(self.b.active._selected.title, "汽车模具交付快讯 6")
