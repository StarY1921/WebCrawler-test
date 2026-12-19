"""会话对读：跨来源、粒度、精度和最小导出集。无 Tk、无网络、无密钥。"""
from __future__ import annotations

import csv
import tempfile
import unittest
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

from crawler.discovery import Edition, Record, sample
from crawler.reading import Evidence, ReadingBench, contrast, is_demo


def observed(amount, *, name="表一.csv", label="本地文件", **changes):
    row = Record("2020", "实训交付量", "教学样本", value=Decimal(amount), unit="套")
    row = replace(row, **changes)
    return Evidence(Edition("data", label, name, (row,)), row)


def insert(bench, item, slot=None):
    return bench.put(item.edition, item.row, slot=slot)


class ReadingTests(unittest.TestCase):
    def setUp(self):
        self.a = observed(80)
        self.b = observed(100, date="2021", name="表二.csv")
        self.board = ReadingBench()
        data, news = sample("data"), sample("news")
        self.demo = Evidence(data, data.rows[-1])
        self.news = Evidence(news, news.rows[0])

    def test_sample_names_do_not_define_origin(self):
        self.assertTrue(is_demo(self.news.edition))
        self.assertTrue(is_demo(self.demo.edition))
        self.assertFalse(is_demo(observed(88, name=self.demo.edition.name).edition))

    def test_mismatched_snapshot_rejected(self):
        with self.assertRaises(ValueError):
            Evidence(self.b.edition, self.a.row)
        with self.assertRaises(ValueError):
            self.board.put(self.b.edition, self.a.row)
        self.assertEqual(len(self.board), 0)

    def test_fill_idempotent_and_no_silent_eviction(self):
        self.assertEqual(insert(self.board, self.a), 0)
        self.assertEqual(insert(self.board, self.a), 0)
        self.assertEqual(len(self.board), 1)
        self.assertEqual(insert(self.board, self.b), 1)
        with self.assertRaises(ValueError):
            insert(self.board, self.news)
        self.assertEqual(self.board.slots, (self.a, self.b))
        insert(self.board, self.news, 1)
        self.assertEqual(self.board.slots, (self.a, self.news))

    def test_remove_does_not_move_the_other_slot(self):
        for item in (self.a, self.b):
            insert(self.board, item)
        self.board.discard(0)
        self.assertEqual(self.board.slots, (None, self.b))
        self.assertEqual(insert(self.board, self.news), 0)
        self.assertEqual(self.board.slots, (self.news, self.b))
        with self.assertRaises(ValueError):
            self.board.discard(2)

    def test_swap_updates_relative_base(self):
        for item in (self.a, self.b):
            insert(self.board, item)
        self.assertIn("+20 套", self.board.reading.headline)
        self.assertIn("+25.00%", self.board.reading.reason)
        self.board.swap()
        self.assertIn("-20 套", self.board.reading.headline)
        self.assertIn("-20.00%", self.board.reading.reason)

    def test_same_period_is_not_reported_as_growth(self):
        change = contrast(self.a, observed(95, name="修订表.csv"))
        self.assertIn("同一期", change.reason)
        self.assertNotIn("增长", change.note)

    def test_source_title_unit_period_must_agree(self):
        for changed in ({"unit": "台"}, {"title": "销售量"}, {"source": "另一来源"}, {"date": "2020-01"}):
            with self.subTest(**changed):
                report = contrast(self.a, observed(90, **changed))
                self.assertNotIn("B − A", report.note)
                self.assertNotIn("%", report.note)

    def test_placeholder_names_are_not_metrics(self):
        for changed in ({"source": ""}, {"unit": ""}, {"title": "数值"}, {"source": "表一.csv"}):
            report = contrast(observed(1, **changed), observed(2, **changed))
            self.assertIn("缺少", report.headline)
            self.assertNotIn("100%", report.note)

    def test_mixing_real_and_demo_never_creates_a_rate(self):
        cloned = replace(self.demo.edition, label="在线采集")
        report = contrast(self.demo, Evidence(cloned, cloned.rows[-2]))
        self.assertIn("演示", report.headline)
        self.assertNotIn("%", report.note)

    def test_mixed_media_and_news_have_no_spurious_delta(self):
        self.assertIn("不推断因果", contrast(self.demo, self.news).note)
        second = Evidence(self.news.edition, self.news.edition.rows[1])
        self.assertIn("北京时间", contrast(self.news, second).note)

    def test_nonpositive_denominator(self):
        for item in (observed(0), observed(-3)):
            report = contrast(item, self.b)
            self.assertNotIn("%", report.note)
            self.assertIn("不计算百分比", report.reason)

    def test_difference_is_exact_beyond_default_context(self):
        a = observed("9000000000000000000.00000000001")
        b = observed("9000000000000000000.00000000002")
        self.assertIn("+0.00000000001", contrast(a, b).headline)
        self.assertIn("<0.01%", contrast(a, b).note)
        tiny = observed("0.000000000000000001")
        self.assertIn("8,999,999,999,999,999,999.999999999999999999",
                      contrast(tiny, observed("9000000000000000000")).headline)

    def test_new_only_and_exactly_two_rows(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            insert(self.board, self.a)
            with self.assertRaises(ValueError):
                self.board.export(folder / "不完整.md")
            insert(self.board, self.b)
            self.assertFalse(list(folder.iterdir()))
            md = folder / "比较.md"
            self.assertEqual(self.board.export(md), 2)
            initial = md.read_bytes()
            with self.assertRaises(FileExistsError):
                self.board.export(md)
            self.assertEqual(md.read_bytes(), initial)
            self.assertIn("+25.00%", initial.decode())
            listing = folder / "两条.csv"
            self.assertEqual(self.board.export(listing), 2)
            with listing.open(encoding="utf-8-sig", newline="") as file:
                rows = list(csv.DictReader(file))
            self.assertEqual([r["材料"] for r in rows], ["表一.csv", "表二.csv"])
            self.assertIn("B − A", rows[1]["备注"])
            self.assertEqual(rows[1]["来源"], "教学样本")
            self.assertEqual(rows[1]["数值"], "100")

    def test_unrelated_rows_not_saved_and_link_is_sanitized(self):
        private = replace(self.a.row, title="未选中记录")
        first = replace(self.a.row, link="https://example.org/doc?session=placeholder")
        insert(self.board, Evidence(replace(self.a.edition, rows=(first, private)), first))
        insert(self.board, self.news)
        with tempfile.TemporaryDirectory() as work:
            out = Path(work) / "证据.md"
            self.board.export(out)
            txt = out.read_text("utf8")
            self.assertNotIn("placeholder", txt)
            self.assertNotIn("未选中记录", txt)
            self.assertIn("含演示资料", txt)
            self.assertIn(self.news.row.summary, txt)

    def test_sensitive_text_stops_export_before_write(self):
        insert(self.board, observed(1, title="授课 token=示例字段"))
        insert(self.board, self.b)
        with tempfile.TemporaryDirectory() as work:
            with self.assertRaises(ValueError):
                self.board.export(Path(work)/"test.md")
            with self.assertRaises(ValueError):
                self.board.export(Path(work)/"test.txt")
            self.assertFalse(list(Path(work).iterdir()))
