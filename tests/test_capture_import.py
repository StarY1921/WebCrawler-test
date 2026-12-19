"""采集输出的本地入口；对实际 Pipeline 产物做回读，不请求链接。"""
from __future__ import annotations

import csv
import json
import os
import tempfile
import time
import tkinter as tk
import unittest
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from crawler.discovery import export_csv, read_file
from crawler.pipeline import Pipeline
from crawler.reading import ReadingBench
from crawler.research import Shelf


class Files:
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root_dir = Path(t.name)

    def file(self, data, name="采集.jsonl"):
        path = self.root_dir / name
        path.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8-sig"))
        return path

    def load(self, data, name="采集.jsonl"):
        return read_file("auto", self.file(data, name))

    def collect(self, records):
        root = self.root_dir / "课堂采集"
        with Pipeline(root, ["both"], list(records[0])) as sink:
            for item in records:
                self.assertTrue(sink.add(item))
        return [read_file("auto", root.with_suffix(ext)) for ext in (".csv", ".jsonl")]


class ImportTests(Files, unittest.TestCase):
    def test_real_pipeline_demo_text_and_tags(self):
        records = [{"text": "模具实训", "author": "小梅", "tags": ["缸体", "温控"]},
                   {"text": "工业设计", "author": "小林", "tags": []}]
        with patch("crawler.discovery.HTTPSConnection") as web:
            a, b = self.collect(records)
        web.assert_not_called()
        self.assertEqual(a.rows, b.rows)
        for ed in (a, b):
            self.assertTrue(ed.is_digest)
            self.assertEqual((ed.kind, ed.label), ("news", "采集文摘"))
            self.assertEqual(len(ed.rows), 2)
            self.assertEqual(ed.rows[0].date, "")
            self.assertIsNone(ed.rows[0].value)
            self.assertEqual(ed.match("", "温控 小梅")[0].title, "模具实训")

    def test_real_pipeline_dated_articles_and_clean_link(self):
        rows = [
            dict(title="初报", date="2026-08-01T19:00:00Z", source="工坊",
                 summary="交付", link="https://example.org/a#hi"),
            dict(title="更新", date="2026-08-05", source="校讯", summary="复核",
                 link="https://example.org/a?sig=secret"),
        ]
        for ed in self.collect(rows):
            self.assertTrue(ed.is_digest)
            self.assertEqual([v.date for v in ed.rows], ["2026-08-05", "2026-08-02 03:00"])
            self.assertEqual([v.link for v in ed.rows], ["", "https://example.org/a"])
            self.assertEqual(ed.rows[1].source, "工坊")
            self.assertEqual(ed.rows[1].summary, "交付")

    def test_news_csv_roundtrip(self):
        src = self.load(b"<rss><channel><title>Kit</title><item><title>Alpha</title>"
                        b"<pubDate>2026-01-01T20:30:00Z</pubDate><description>A</description>"
                        b"</item></channel></rss>", "样本.xml")
        dest = self.root_dir / "新闻.csv"
        self.assertEqual(export_csv(dest, src.rows), 1)
        later = read_file("auto", dest)
        self.assertEqual(src.rows, later.rows)
        self.assertTrue(later.is_digest)

    def test_numeric_pipeline_precision_and_reading(self):
        records = [dict(title="模具产量", date=str(y), value=str(n), unit="件", source="实训")
                   for y, n in ((2024, 120), (2025, 152))]
        for ed in self.collect(records):
            self.assertEqual((ed.kind, ed.label), ("data", "本地文件"))
            b = ReadingBench()
            for row in ed.rows:
                b.put(ed, row)
            self.assertIn("+32 件", b.reading.note)
            self.assertIn("+26.67%", b.reading.note)
        high = self.load('{"date":"2025","value":2.00000000000000000001}')
        self.assertEqual(high.rows[0].value, Decimal("2.00000000000000000001"))

    def test_wide_indicator_and_local_provenance(self):
        ed = self.load("时间,投产,交付,单位\n2024,200,100,件\n2025,300,160,件", "统计.csv")
        self.assertEqual(len(ed.groups), 2)
        pair = ReadingBench()
        for row in ed.match(ed.groups[0]):
            pair.put(ed, row)
        self.assertIn("缺少可比口径", pair.reading.note)

    def test_ambiguous_id_and_views_not_trends(self):
        ed = self.load('{"title":"影响力","date":"2025-02-04","play":66,"id":"101","author":"课堂"}')
        self.assertTrue(ed.is_digest)
        self.assertIsNone(ed.rows[0].value)
        self.assertTrue(ed.match("", "66 课堂"))
        self.assertTrue(self.load("title,price,rating,link\n书籍,15,2,https://example.org", "书.csv").is_digest)

    def test_auxiliary_fields_are_not_measurements(self):
        ed = self.load('{"title":"一份文章","date":"2026-02-02","url":"https://example.org/id","id":100,"view":600}')
        self.assertTrue(ed.is_digest)
        self.assertIsNone(ed.rows[0].value)
        self.assertIn("600", ed.rows[0].summary)
        ed = self.load("年份,产量,id,_页码,user_id\n2020,20,33,44,55", "宽表.csv")
        self.assertEqual([r.title for r in ed.rows], ["产量"])
        self.assertTrue(self.load('{"title":"甲","date":"2026-02-02","url":"https://example.org/id","votes":30}').is_digest)
        ed = self.load("年份,价格\n2024,6.5","价格.csv")
        self.assertEqual(ed.rows[0].value, Decimal("6.5"))

    def test_duplicate_coalescing_is_counted(self):
        ed = self.load('{"title":"甲","id":"1"}\n{"title":"甲","id":"2"}')
        self.assertEqual((len(ed.rows), ed.removed), (1, 1))

    def test_numeric_marker_cannot_fall_back(self):
        for payload in ('{"title":"标题","summary":"摘要","value":"bad","time":"2025"}',
                        '{"title":"标题","value":3}', '{"title":"标题","unit":"个","date":"2025"}'):
            with self.subTest(payload=payload), self.assertRaisesRegex(ValueError, "第 1 行"):
                self.load(payload)

    def test_broken_jsonl_atomic_and_no_data_in_error(self):
        for bad in ('{"title":"不应泄漏资料"', "{}", "[]", "null", '{"title":"A","title":"B"}',
                    '{"Title":"X"," TITLE ":"Y"}', '{"text":NaN}', '{"text":"\\ud800"}',
                    '{"title":"x","tags":[["不应泄漏资料"]]}', '{"title":"\\u0000"}'):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "第 3 行") as err:
                self.load('{"title":"有效"}\n\n' + bad)
            self.assertNotIn("不应泄漏资料", str(err.exception))

    def test_strict_csv_line_number(self):
        for payload, row in (("title,TITLE\nx,y", 1), ("title,\nx,y", 1), ("title,text\nx", 2),
                             ('title,text\n"x\ny",a\nb,c,d', 4), ('date,value\n2024,4\n2024,6', 3)):
            with self.subTest(case=payload), self.assertRaisesRegex(ValueError, f"第 {row} 行"):
                self.load(payload, "记录.CSV")

    def test_json_array_supported(self):
        ed = self.load(json.dumps([{"标题": "生产计划", "摘要": "投产", "来源": "机械系"}]), "消息.JSON")
        self.assertEqual(ed.rows[0].title, "生产计划")
        self.assertFalse(ed.rows[0].date)
        self.assertEqual(ed.rows[0].source, "机械系")

    def test_conflicting_media_and_unknown(self):
        with self.assertRaisesRegex(ValueError, "第 2 行"):
            self.load('{"title":"A"}\n{"date":"2024","value":2}')
        with self.assertRaisesRegex(ValueError, "Ctrl.*Shift.*F"):
            self.load("unknown,id\nOne,8", "不支持.csv")
        with self.assertRaisesRegex(ValueError, "第 2 行"):
            self.load('{"title":"A"}\n{"title":"B","date":"2026-02-31"}')

    def test_enforced_limits(self):
        for payload in (b" " * 3, b"A" * 2_097_153, b"\xff\xfeabc", b"abc\x00def"):
            with self.assertRaises(ValueError):
                self.load(payload)
        line = '{"text":"正常"}\n'
        with self.assertRaisesRegex(ValueError, "5,000"):
            self.load(line * 5001)
        with self.assertRaises(ValueError):
            read_file("auto", Path(r"\\server\资料\文摘.jsonl"))
        with self.assertRaises(ValueError):
            read_file("auto", self.file(line, "a.log"))

    def test_ignore_sensitive_columns_and_signed_links(self):
        ed = self.load('{"title":"标题","cookie":"private","account":"private","url":"https://example.org/?token=private"}')
        self.assertNotIn("private", repr(ed))
        metric = self.load('{"date":"2024","value":23,"url":"https://example.org/?sig=private"}')
        self.assertEqual(metric.rows[0].link, "")

    def test_digest_appears_in_export_without_fake_news(self):
        ed = self.load('{"title":"=标题","summary":"@摘要"}\n{"text":"第二条"}')
        pair = ReadingBench()
        shelf = Shelf(self.root_dir / "研究.sqlite")
        for row in ed.rows:
            pair.put(ed, row)
            self.assertTrue(shelf.add(ed, row)[1])
        self.assertEqual(len(shelf.clips()), 2)
        self.assertNotIn("新闻", pair.reading.note)
        for ext in (".md", ".csv"):
            dest = self.root_dir / ("研究对读" + ext)
            self.assertEqual(pair.export(dest), 2)
            with self.assertRaises(FileExistsError):
                pair.export(dest)
            txt = dest.read_text("utf-8-sig")
            self.assertIn("文摘", txt)
            self.assertNotIn("两则新闻", txt)
            if ext == ".csv":
                first = next(csv.DictReader(txt.splitlines()))
                self.assertEqual(first["类型"], "文摘")
                self.assertEqual(first["标题或指标"], "'=标题")
                self.assertEqual(first["摘要"], "'@摘要")

    def test_digest_paragraphs_persist_in_research(self):
        text = "第一行\n\n  另一行\r\n最后一行"
        ed = self.load(json.dumps({"title": "排版", "text": text}, ensure_ascii=False))
        shelf = Shelf(self.root_dir / "文摘.sqlite")
        self.assertTrue(shelf.add(ed, ed.rows[0])[1])
        self.assertEqual(shelf.clips()[0].row.summary, text)

    def test_same_title_keeps_distinct_records(self):
        ed = self.load('{"title":"甲","text":"来源1"}\n{"title":"甲","text":"来源2"}')
        self.assertEqual(len(ed.rows), 2)
        self.assertEqual(ed.rows[1].summary, "来源2")


@unittest.skipUnless(os.environ.get("WEBCRAWLER_TK_TESTS") == "1", "需要 Tk")
class DialogTests(Files, unittest.TestCase):
    def setUp(self):
        from crawler.ui.navigator import Navigator
        super().setUp()
        self.root = tk.Tk()
        self.addCleanup(self.root.destroy)
        self.root.geometry("980x660+8500+8000")
        self.root.attributes("-alpha", 0.)
        self.errors = []
        self.root.report_callback_exception = lambda kind, exc, tb: self.errors.append(str(exc))
        self.b = Navigator(self.root, workspace=self.root_dir, still=True, on_collect=lambda: None,
                           research_dir=self.root_dir/"shelf", on_search=lambda: None)
        self.b.pack(fill="both", expand=True)
        self.root.update()
        self.addCleanup(self.finish)

    def finish(self):
        self.b.destroy()
        self.root.update()
        self.assertEqual(self.errors, [])

    def settle(self):
        end = time.monotonic() + 4
        while self.b._current.pending and time.monotonic() < end:
            self.root.update()
            time.sleep(.01)
        self.root.update()
        self.assertIsNone(self.b._current.pending)

    def test_real_import_dialog_search_pin_and_back(self):
        path = self.file('{"text":"海风调研","tags":["叶轮","装配"]}\n{"title":"假期通知"}')
        with patch("crawler.ui.navigator.filedialog.askopenfilename", return_value=str(path)) as pick:
            self.b.browse()
        self.assertIn("*.jsonl", str(pick.call_args))
        self.settle()
        self.assertTrue(self.b.active.edition.is_digest)
        self.assertEqual(self.b.active._selected.title, "海风调研")
        self.b.pin()
        self.b.search("叶轮")
        self.root.update()
        self.assertEqual(len(self.b._current.panel.results), 1)
        self.b.back()
        self.assertTrue(self.b.active.edition.is_digest)
        self.assertEqual(len(self.b.bench), 1)

    def test_batch_bad_file_leaves_state_and_paths_unchanged(self):
        items = [self.file('{"title":"两班"}'), self.file('{"text":"一班"}\n\n{', "坏行.jsonl")]
        self.b.open("data")
        before = list(self.b._current.trail.nodes), list(self.b.recents)
        self.assertTrue(self.b.import_paths(items, multiple=True))
        self.settle()
        self.assertEqual((self.b._current.trail.nodes, self.b.recents), before)
        self.assertIn("第 3 行", self.b.active.status.get())
        self.assertIn("坏行", self.b.active.status.get())
        self.assertFalse(self.b.import_paths([]))
        self.assertFalse(self.b.import_paths(items))

    def test_long_article_remains_intact_through_history_comparison_and_export(self):
        from crawler.ui.text_flow import selection

        body = ("精密制造中的试验与观察。" * 3000) + "\n尾端关键词"
        f = self.file(json.dumps({"title": "长文", "text": body}, ensure_ascii=False))
        self.assertTrue(self.b.import_paths([f]))
        self.settle()
        story = self.b._current.panel.story
        self.assertLess(max(map(len, story.get("1.0", "end").splitlines())), 1025)
        self.assertEqual(selection(story, "1.0", "end-1c"), "长文\n" + body)
        self.b.pin()
        self.b.search("尾端关键词")
        self.root.update()
        self.assertEqual(len(self.b._current.panel.results), 1)
        self.b.back()
        self.root.update()
        self.assertEqual(self.b.active._selected.summary, body)
        self.assertTrue(self.b.import_paths([self.file('{"title":"乙"}', "乙.jsonl")]))
        self.settle()
        self.b.pin()
        self.root.update()
        self.assertIn(body, selection(self.b._help.texts[0], "1.0", "end-1c"))
        self.b.dismiss_help()
        target = self.root_dir / "对读.csv"
        self.b.bench.export(target)
        with target.open("r", encoding="utf-8-sig", newline="") as stream:
            self.assertEqual(next(csv.DictReader(stream))["摘要"], body)

    def test_chosen_outputs_can_be_loaded_together(self):
        files = [self.file('{"title":"同步交付"}'), self.file("时间,数值\n2025,87", "数据.csv")]
        self.assertTrue(self.b.import_paths(files, multiple=True))
        self.settle()
        self.assertEqual({ed.kind for ed in self.b.recents}, {"data", "news"})
        self.assertEqual([ed.name for ed in self.b.recents], ["采集.jsonl", "数据.csv"])
