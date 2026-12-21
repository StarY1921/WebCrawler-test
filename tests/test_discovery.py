"""选取文件、官方数据格式、时间线与已筛结果。所有联网分支用替身。"""
from __future__ import annotations

import csv
import json
import os
import threading
import time
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from crawler import discovery as desk


RSS = b"""<rss version="2.0"><channel><title>Team</title>
<item><title>old</title><link>https://example.invalid/a</link><pubDate>10 Aug 2026 00:00:00 GMT</pubDate></item>
<item><title>new</title><description><![CDATA[<p>Machine &amp; tools</p>]]></description>
<link>https://example.invalid/a#update</link><pubDate>11 Aug 2026 02:00:00 GMT</pubDate></item>
<item><title>Other</title><link>file:///demo</link></item></channel></rss>"""
ATOM = b"""<feed xmlns="http://www.w3.org/2005/Atom"><title>Lab</title>
<entry><title>Test</title><published>2026-01-02T23:45:00Z</published>
<link rel="self" href="https://example.invalid/self"/><link href="https://example.invalid/1"/>
<summary>Testing</summary></entry></feed>"""


class DiscoveryTest(unittest.TestCase):
    def test_snapshot_no_network(self):
        with patch("crawler.discovery.HTTPSConnection") as conn:
            ed = desk.sample("data")
            self.assertEqual(len(ed.rows), 16)
            self.assertEqual(ed.rows[0].date, "2010")
            self.assertEqual(ed.rows[-1].value - ed.rows[-2].value, -2390000)
            self.assertIn("CC BY", ed.rows[-1].credit)
            self.assertIn("演示", ed.label)
            news = desk.sample("news")
            self.assertGreater(len(news.rows), 3)
            self.assertIn("演示", news.label)
            self.assertIn("演示", news.rows[0].source)
            conn.assert_not_called()

    def test_numeric_normalization_grouping_and_filter(self):
        text = ("时间,指标,数值,单位,来源,链接\n"
                "2025-3,订单,0,件,华南,https://example.invalid/\n"
                "2025-1,订单,2.05,件,华南,\n2025-2,订单,-0.01,万件,华南,\n")
        ed = desk.parse_data(text.encode("utf-8-sig"), "订单.csv")
        self.assertEqual(len(ed.groups), 2)
        rows = ed.match(ed.groups[0])
        self.assertEqual([r.value for r in rows], [Decimal("2.05"), Decimal(0)])
        self.assertEqual(ed.match(ed.groups[0], "03")[0].link, "https://example.invalid/")

    def test_multiple_numeric_columns_and_array(self):
        text = '[{"date":"2025-06-05", "output":5,"rate":0.5,"source":"Lab"}]'
        ed = desk.parse_data(text.encode(), "test.json")
        self.assertEqual({x.title for x in ed.rows}, {"output", "rate"})
        self.assertEqual(len(ed.groups), 2)
        ed = desk.parse_data(b"year,title,value,unit,source,link\n2026,S,2,kg,X,https://example.org/\n", "a.csv")
        self.assertEqual(ed.rows[0].title, "S")
        self.assertEqual(ed.rows[0].unit, "kg")

    def test_bad_input(self):
        for raw in (b"", b"year,value\n2023,no", b"year,value\n2023,NaN", b"year,value\n2026-13,0",
                    b"date,value\n2025,1e900000", b"date,value\n2025,1\n2025,2", b"date,value,value\n2023,1,2"):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                desk.parse_data(raw, "bad.csv")
        with self.assertRaises(ValueError):
            desk.parse_data(b"not json", "a.json")
        with self.assertRaises(ValueError):
            desk.parse_news(b'<!DOCTYPE x [<!ENTITY x "x">]><rss><channel/></rss>', "x.xml")
        with self.assertRaises(ValueError):
            desk.parse_news(b"bad", "x.xml")
        with self.assertRaises(ValueError):
            desk.parse_news(b"<rss><channel/></rss>", "x.xml")

    def test_rss_dedupe_date_and_source(self):
        ed = desk.parse_news(RSS, "feed.rss")
        self.assertEqual([r.title for r in ed.rows], ["new", "Other"])
        self.assertEqual(ed.rows[0].date, "2026-08-11 10:00")
        self.assertEqual(ed.rows[0].source, "Team")
        self.assertEqual(ed.match("", "TOOLS")[0].summary, "Machine & tools")
        self.assertFalse(ed.rows[1].link)
        self.assertEqual(ed.removed, 1)

    def test_inline_summary_and_block_separation(self):
        ed = desk.parse_news(RSS.replace(b"Machine &amp; tools", b"Work<i>shop</i><br/>Testing"), "feed.rss")
        self.assertEqual(ed.match("", "workshop")[0].summary, "Workshop Testing")

    def test_atom_date_and_alternate(self):
        ed = desk.parse_news(ATOM, "feed.atom")
        self.assertEqual(ed.rows[0].date, "2026-01-03 07:45")
        self.assertEqual(ed.rows[0].link, "https://example.invalid/1")
        self.assertEqual(ed.rows[0].source, "Lab")

    @patch("crawler.discovery.HTTPSConnection")
    def test_official_data_one_request(self, conn):
        obj = [{"pages":1,"lastupdated":"2026-11-11"},
               [{"countryiso3code":"CHN","indicator":{"id":"SP.POP.TOTL"},"date":str(t),"value":v}
                for t,v in [(2021,None),(2020,4),(2018,0)]]]
        response = conn.return_value.getresponse.return_value
        response.status = 200
        response.read.return_value = json.dumps(obj).encode()
        ed = desk.fetch_official("data")
        self.assertEqual([r.value for r in ed.rows], [0,4])
        self.assertEqual(ed.rows[-1].unit, "人")
        self.assertIn("SP.POP.TOTL", ed.rows[-1].link)
        conn.return_value.request.assert_called_once()
        self.assertEqual(conn.call_args.args[0], "api.worldbank.org")
        conn.return_value.close.assert_called_once()

    @patch("crawler.discovery.HTTPSConnection")
    def test_official_news_no_redirects(self, conn):
        response = conn.return_value.getresponse.return_value
        with self.assertRaises(ValueError):
            desk.fetch_official("https://example.invalid/")
        conn.assert_not_called()
        response.status = 302
        with self.assertRaises(ValueError):
            desk.fetch_official("news")
        conn.return_value.request.assert_called_once()
        response.read.assert_not_called()
        response.status = 200
        response.read.return_value = RSS
        ed = desk.fetch_official("news")
        self.assertIn("香港", ed.rows[0].credit)
        self.assertIn("DATA.GOV.HK", ed.rows[0].credit)

    def test_export_filters_no_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp)/"report.csv"
            src = Path(tmp)/"original.csv"
            raw = b"date,indicator,value,source\n2025,=A1,-4.05,@label"
            src.write_bytes(raw)
            ed = desk.read_file("data", src)
            self.assertEqual(desk.export_csv(dest, ed.rows), 1)
            with dest.open(encoding="utf-8-sig") as stream:
                row = next(csv.DictReader(stream))
            self.assertEqual(row["数值"], "-4.05")
            self.assertEqual(row["指标"], "'=A1")
            self.assertEqual(row["来源"], "'@label")
            with self.assertRaises(FileExistsError):
                desk.export_csv(src, ed.rows)
            self.assertEqual(src.read_bytes(), raw)
            with self.assertRaises(ValueError):
                desk.read_file("news", src)
            with self.assertRaises(ValueError):
                desk.export_csv(dest, [])

    def test_input_limit(self):
        with patch("crawler.discovery.MAX_BYTES", 16), self.assertRaises(ValueError):
            desk.parse_news(RSS, "feed.xml")


@unittest.skipUnless(os.environ.get("WEBCRAWLER_TK_TESTS") == "1", "需要可用的 Tk 桌面")
class DiscoveryUiTest(unittest.TestCase):
    def setUp(self):
        import tkinter as tk
        from crawler.config import load_config
        from crawler.ui.app import CrawlerApp
        from crawler.ui.settings import Settings

        sandbox = tempfile.TemporaryDirectory()
        self.addCleanup(sandbox.cleanup)
        self.folder = Path(sandbox.name)
        config = self.folder / "sites.yaml"
        config.write_text(
            "defaults: {}\nsites:\n  demo:\n    start_urls: [https://example.invalid/]\n"
            "    list: {container: article, fields: {title: h1}}\n    output: data/demo\n",
            encoding="utf-8",
        )
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(str(exc))
        self.root.withdraw()
        self.addCleanup(self._close)
        self.app = CrawlerApp(self.root, self.folder, config, load_config(config),
                              settings=Settings(site="demo", geometry="1100x840", zoomed=False))
        self.app.show_discovery()
        self.root.update_idletasks()
        self.b = self.app.browser
        self.d = self.b.open("data")

    def _close(self):
        if hasattr(self, "app"):
            self.app.shutdown()
        self.root.update_idletasks()
        for job in self.root.tk.splitlist(self.root.tk.call("after", "info")):
            self.root.tk.call("after", "cancel", job)
        self.root.destroy()

    def settle(self):
        end = time.monotonic()+5
        while (self.d.busy or self.d._filter_job is not None) and time.monotonic() < end:
            self.root.update()
            time.sleep(.01)
        self.root.update()
        self.assertFalse(self.d.busy)
        self.assertIsNone(self.d._filter_job)

    def test_tab_closer_and_return_focus(self):
        browser = self.b
        first = browser.tabs[0]
        for _ in range(4):
            browser.new_tab()
        browser.new_tab()
        self.assertEqual(len(browser.tabs), 5)
        self.assertIn("最多", browser.message.get())
        captions = browser.tabbar.winfo_children()
        active = browser.tabs[-1]
        closer = captions[1].close
        closer.event_generate("<ButtonPress-1>", x=7, y=7)
        closer.event_generate("<ButtonRelease-1>", x=-8, y=-8)
        self.assertEqual(len(browser.tabs), 5)
        closer.invoke()
        self.assertNotIn(captions[1], browser.tabbar.winfo_children())
        self.assertIs(active, browser._current)
        browser.show(first)
        browser.tabbar.winfo_children()[0].close.invoke()
        self.assertEqual(len(browser.tabs), 3)
        self.assertNotIn(first, browser.tabs)
        self.assertFalse(self.root.overrideredirect())
        self.app._switch_view("collect")
        self.assertEqual(self.root.title(), "星 STARRY · 通用采集 | 晴册")
        self.app.show_discovery()
        self.assertEqual(self.root.title(), "星 STARRY · 资料浏览器 | 晴册")

    def test_panel_counter_follows_nonactive_tab_close(self):
        b = self.b
        first = b._current
        for count in range(2, 6):
            b.new_tab()
            self.root.update_idletasks()
            self.assertEqual(b.plate.counter, f"{count:02d} / 05")
            self.assertEqual(str(b.notice["textvariable"]), str(b.message))
        b.close_tab(first)
        self.assertEqual(b.plate.counter, "04 / 05")
        b.new_tab()
        b.new_tab()
        self.assertIn("最多", b.message.get())
        self.assertEqual(b.plate.counter, "05 / 05")
        self.assertEqual(float(self.root.attributes("-alpha")), 1.0)

    def test_terminal_home_only_has_one_input(self):
        import tkinter as tk
        from crawler.ui.sunset import SIGNAL
        from tests.test_qingce_theme import contrast

        b = self.b
        b.new_tab()
        def visible_controls(parent):
            for child in parent.winfo_children():
                if child.winfo_manager() and child is not b._nav:
                    yield child
                    yield from visible_controls(child)

        self.assertFalse(b._field.winfo_manager())
        self.assertEqual([c for c in visible_controls(b) if isinstance(c, tk.Entry)], [b.home_entry])
        entry = b.home_entry
        self.assertEqual(entry["selectbackground"], SIGNAL)
        self.assertNotEqual(entry["selectbackground"], entry["bg"])
        self.assertGreaterEqual(contrast(entry["selectforeground"], entry["selectbackground"]), 4.5)
        b.show(b.tabs[0])
        self.assertIsNone(b.plate)
        self.assertIs(b.entry, b.top_entry)
        self.assertTrue(b._field.winfo_manager())
        self.assertEqual(len(self.d.rows), 16)

    def test_single_entry_and_offline_previews(self):
        from crawler.ui.sunset import IndexTile

        browser = self.b
        with patch("crawler.ui.discovery.fetch_official") as remote:
            browser.new_tab()
            self.assertIs(browser.entry, browser.home_entry)
            self.assertFalse(browser._field.winfo_manager())
            self.assertEqual(len(browser.shortcuts), 2)
            data, news = browser.shortcuts
            self.assertIsInstance(data, IndexTile)
            self.assertEqual(data.readout, "14.07 亿人")
            self.assertEqual(data.points[-1], browser._samples["data"].rows[-1].value)
            self.assertEqual(len(data.points), 16)
            self.assertEqual(news.readout, browser._samples["news"].rows[0].title)
            self.assertIn("虚构演示", news.origin)
            self.assertIn("2026-05-08", news.caption)
            browser.address.set("工业设计")
            browser.focus_bar()
            self.assertTrue(browser.home_entry.selection_present())
            browser.go()
            self.assertEqual(browser.active.kind, "news")
            self.assertEqual(len(browser.active.rows), 2)
            self.assertIs(browser.entry, browser.top_entry)
            self.assertEqual(browser._field.winfo_manager(), "pack")
            self.assertFalse(browser.shortcuts)
            remote.assert_not_called()

    def test_home_switch_query_and_readout(self):
        browser = self.b
        first = browser.tabs[0]
        browser.new_tab()
        start = browser._current
        browser.address.set("人口")
        browser.show(first)
        self.assertIs(browser.entry, browser.top_entry)
        browser.show(start)
        self.assertEqual(browser.entry.get(), "人口")
        browser.clear()
        self.assertFalse(browser.address.get())
        browser.shortcuts[1].invoke()
        self.assertEqual(browser.active.kind, "news")
        browser.new_tab()
        browser.shortcuts[0].invoke()
        self.assertEqual(browser.active.kind, "data")
        self.assertEqual(len(browser.active._editions["data"].rows), 16)

    def test_palette_foreground_contrast(self):
        from crawler.ui import sunset as colors
        from tests.test_qingce_theme import contrast

        combinations = [(colors.INK, colors.PAGE), (colors.QUIET, colors.PAGE),
                        (colors.INK, colors.PAPER), (colors.QUIET, colors.PAPER),
                        (colors.LIGHT, colors.TAB), (colors.APRICOT, colors.DARK),
                        (colors.SIGNAL_TEXT, colors.SIGNAL), (colors.ENGRAVE, colors.ALLOY),
                        (colors.INK, colors.SELECT), (colors.ACCENT, colors.SELECT)]
        for control in (self.b.ai_btn, self.b.clear_btn, self.d.export_btn, self.d.fetch_btn):
            combinations.extend([(control.ink, control.normal), (control.ink, control.hover)])
        self.root.geometry("1100x840+6000+8000")
        self.root.attributes("-alpha", 0.)
        self.root.deiconify()
        self.b.new_tab()
        self.root.update()
        plate = self.b.plate
        combinations.append((plate.itemcget("masthead", "fill"), plate["bg"]))
        for tile in self.b.shortcuts:
            for hot, focused, held in ((False, False, False), (True, False, False),
                                       (True, False, True), (False, True, False)):
                tile._hot, tile._focus, tile._held = hot, focused, held
                tile._draw()
                for surface in ("tile-header", "tile-body"):
                    bg = tile.itemcget(surface, "fill")
                    labels = tile.find_withtag(surface+"-text")
                    self.assertTrue(labels, (surface, hot, focused, held))
                    for label in labels:
                        combinations.append((tile.itemcget(label, "fill"), bg))
                if focused:
                    self.assertTrue(tile.find_withtag("tile-focus"))
                    self.assertGreaterEqual(contrast(tile.itemcget("tile-focus", "fill"),
                                                     tile.itemcget("tile-body", "fill")), 3)
        for fg, bg in combinations:
            with self.subTest(foreground=fg, background=bg):
                self.assertGreaterEqual(contrast(fg, bg), 4.5)

    def test_action_and_feedback_keep_focus_readable(self):
        from crawler.ui.sunset import LIGHT, PAGE, SIGNAL, SIGNAL_HOVER
        from crawler.ui.theme import ERROR
        from tests.test_qingce_theme import contrast

        button = self.d.fetch_btn
        button._show("_focused", True)
        button._show("_hot", True)
        self.assertEqual(button["bg"], SIGNAL_HOVER)
        self.assertNotEqual(button["bg"], SIGNAL)
        self.assertGreaterEqual(contrast(button["fg"], button["bg"]), 4.5)
        self.assertGreaterEqual(contrast(button["highlightcolor"], button["bg"]), 3)
        button.enable(False)
        self.assertEqual(button["bg"], PAGE)
        self.assertEqual(str(button["takefocus"]), "0")
        self.assertGreaterEqual(contrast(button["disabledforeground"], button["bg"]), 4.5)
        button._show("_focused", False)
        button._show("_hot", False)
        button.enable(True)
        self.assertEqual(button["bg"], SIGNAL)
        self.d._tell("已读取 6 条。")
        self.assertEqual(self.d.info["fg"], LIGHT)
        self.d._tell("读取失败", error=True)
        self.assertEqual(self.d.info["fg"], ERROR)
        self.assertGreaterEqual(contrast(self.d.info["fg"], self.d.info["bg"]), 4.5)

    def test_station_preview_switch_and_detach(self):
        from crawler.ui.station import Station

        b = self.b
        b.close_tab()
        with patch("crawler.ui.discovery.fetch_official") as remote, patch("webbrowser.open") as browse:
            panel = Station(b)
            self.assertEqual(panel.desk.kind, "data")
            panel.select(5)
            self.root.update()
            self.assertEqual(panel.desk._selected.date, "2015")
            panel.choose("news")
            b.address.set("工业设计")
            panel.desk._render()
            self.assertEqual(len(panel.desk.rows), 2)
            panel.choose("data")
            self.assertEqual(panel.desk._selected.date, "2015")
            panel.choose("news")
            self.assertEqual(b.address.get(), "工业设计")
            panel.clear()
            self.assertEqual(len(panel.desk.rows), 6)
            panel.original()
            self.root.update()
            self.assertFalse(panel.winfo_exists())
            self.assertEqual(len(b.tabs), 2)
            b.address.set("工业设计")
            b.go()
            self.assertEqual(len(b.active.rows), 2)
            remote.assert_not_called()
            browse.assert_not_called()

    def test_packaged_workflow_check(self):
        from crawler.ui.app import _verify_workspace
        self.b.close_tab()
        with patch("crawler.ui.discovery.fetch_official") as fetch, \
                patch("crawler.ui.record_ai.run_request") as send, patch("webbrowser.open") as browser:
            self.assertTrue(_verify_workspace(self.app))
            fetch.assert_not_called()
            send.assert_not_called()
            browser.assert_not_called()

    def test_browse_filter_select_export_return(self):
        d = self.d
        self.assertEqual(len(d.rows), 16)
        d.range_btns[5].invoke()
        self.assertEqual(len(d.rows), 5)
        d.tree.selection_set("1")
        self.settle()
        self.assertEqual(d._selected.date, "2022")
        self.assertEqual(d._delta(d._selected), "-185,000")
        d.query.set("2025")
        self.settle()
        self.assertEqual(len(d.rows), 1)
        self.assertEqual(d._delta(d._selected), "-2,390,000")
        out = self.folder/"range.csv"
        with patch("tkinter.filedialog.asksaveasfilename", return_value=str(out)):
            d.export_btn.invoke()
            with out.open(encoding="utf-8-sig") as f:
                rows = list(csv.DictReader(f))
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["时间"], "2025")
            self.assertIn("CC BY", rows[0]["来源与许可"])
            d.export()
            self.assertIn("已存在", d.status.get())
        self.app._switch_view("collect")
        self.assertFalse(self.app._in_discovery)
        self.app.show_discovery()
        self.assertEqual(len(d.rows), 1)
        self.b.new_tab()
        d = self.b.open("news")
        self.assertGreater(len(d.rows), 3)

    def test_chart_small_window_current_and_single_point(self):
        d = self.d
        with patch.object(d.plot, "winfo_width", return_value=486), patch.object(d.plot, "winfo_height", return_value=279):
            d._plot()
            self.assertEqual(len(d._chart_points), 16)
            self.assertTrue(all(0 < x < 486 and 0 < y < 279 for x, y in d._chart_points))
            d.query.set("2019")
            self.settle()
            self.assertEqual(len(d._chart_points), 1)
            self.assertEqual(d._selected.date, "2019")

    def test_rss_zero_recover_and_copy(self):
        d = self.d = self.b.open("news")
        path = self.folder/"feed.xml"
        path.write_bytes(RSS)
        with patch("tkinter.filedialog.askopenfilename", return_value=str(path)):
            d.open_btn.invoke()
            self.settle()
        self.assertEqual(len(d.rows), 2)
        self.assertIn("Machine & tools", d.story.get("1.0", "end"))
        self.assertIn("10:00", d.tree.item("0", "values")[0])
        d.query.set("无关")
        self.settle()
        self.assertFalse(d.rows)
        self.assertEqual(d.export_btn["state"], "disabled")
        d.clear_btn.invoke()
        self.settle()
        with patch.object(d, "clipboard_clear"), patch.object(d, "clipboard_append") as write:
            d.copy_btn.invoke()
            self.assertIn("example.invalid/a", write.call_args.args[0])
        path.write_bytes(b"invalid")
        d.load_path(path)
        self.settle()
        self.assertIn("读取失败", d.status.get())
        self.assertEqual(len(d.rows), 2)
        self.assertEqual(path.read_bytes(), b"invalid")
        d.reset()
        self.assertIn("演示", d.edition.label)

    def test_tabs_session_and_search(self):
        b = self.b
        b.address.set("2021")
        b.go()
        self.assertEqual(len(b.active.rows), 1)
        first = b.tabs[0]
        b.new_tab()
        self.assertIsNone(b.active)
        b.address.set("工业设计")
        b.go()
        self.assertEqual(b.active.kind, "news")
        self.assertEqual(len(b.active.rows), 2)
        b.show(first)
        self.assertEqual(b.address.get(), "2021")
        self.assertEqual(b.active._selected.date, "2021")
        b.close_tab()
        self.assertEqual(b.active.kind, "news")
        b.close_tab()
        self.assertIsNone(b.active)
        self.assertEqual(len(b.tabs), 1)

    def test_session_recents_separate_files_named_the_same(self):
        first = desk.parse_data(b"year,value\n2024,47", "demo.csv")
        second = desk.parse_data(b"year,value\n2024,91", "demo.csv")
        self.b._remember(first)
        self.b._remember(second)
        self.b._remember(first)
        self.assertEqual([first, second], self.b.recents[:2])
        self.b.new_tab()
        self.b.address.set("91")
        self.b.go()
        self.assertEqual(self.b.active._selected.value, 91)

    def test_ai_entry_does_not_send_without_consent(self):
        from crawler.ui.record_ai import RecordAI
        with patch("tkinter.Toplevel.grab_set"):
            self.b.ai_btn.invoke()
        win = next(w for w in self.b.winfo_children() if isinstance(w, RecordAI))
        try:
            self.assertEqual(win.mode.get(), "off")
            self.assertIs(win.record, self.d._selected)
            win.mode.set("cloud")
            win._switch()
            win.endpoint.set("https://api.example.org/v1")
            win.model.set("offline-only")
            win.key.set("a-synthetic-key")
            with patch("tkinter.messagebox.askyesno", return_value=False) as ask, \
                    patch("crawler.ui.record_ai.run_request") as send:
                win.ask_btn.invoke()
                self.assertIn("1406585000", ask.call_args.args[1])
                self.assertNotIn(win.key.get(), ask.call_args.args[1])
                win.probe_btn.invoke()
                self.assertNotIn("1406585000", ask.call_args.args[1])
                self.assertEqual(ask.call_count, 2)
                send.assert_not_called()
            win.endpoint.set("https://other.example.org/v1")
            self.assertFalse(win.key.get())
        finally:
            win.close()
        self.assertEqual(len(self.d.rows), 16)

    def test_typed_links_only_open_official(self):
        from crawler.ui.browser import DATA_URL
        b = self.b
        with patch("webbrowser.open") as action:
            for url in ("file:///local", "https://example.invalid", DATA_URL + "&x"):
                b.address.set(url)
                b.go()
            action.assert_not_called()
            self.d._open_source()
            action.assert_called_once_with(DATA_URL, new=2)
            action.reset_mock()
            b.address.set(DATA_URL)
            b.go()
            action.assert_called_once_with(DATA_URL, new=2)

    def test_cancel_late_response_and_retry(self):
        d = self.d
        returned, release = threading.Event(), threading.Event()
        self.addCleanup(release.set)

        def delayed(kind):
            release.wait(2)
            returned.set()
            return desk.parse_data(b"year,value\n2020,999", "late.csv")

        with patch("crawler.ui.discovery.fetch_official", side_effect=delayed) as fetch:
            d.fetch_btn.invoke()
            self.assertTrue(d.busy)
            d.fetch_btn.invoke()
            release.set()
            self.assertTrue(returned.wait(2))
            self.assertFalse(d.busy)
            fetch.assert_called_once_with("data")
        self.assertIn("停止等待", d.status.get())
        with patch("crawler.ui.discovery.fetch_official", side_effect=ValueError("offline")):
            d.fetch_btn.invoke()
            self.settle()
            self.assertEqual(len(d.rows), 16)
            self.assertIn("offline", d.status.get())
