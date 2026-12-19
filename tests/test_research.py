"""研究夹和版本核对：纯本机材料，不接触用户数据库或任何接口。"""
from __future__ import annotations

import csv
import os
import sqlite3
import tempfile
import unittest
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from crawler.discovery import parse_data, sample
from crawler.research import (
    Shelf, compare, example_pair, export_diff, export_notes, rate, snapshot,
)


class ResearchTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.path = self.dir / "研究夹 #1" / "journal.sqlite3"
        self.shelf = Shelf(self.path)
        self.ed = sample("data")
        self.news = sample("news")

    def test_no_disk_writes_until_chosen(self):
        self.assertFalse(self.shelf.clips())
        self.assertFalse(self.shelf.snapshots())
        self.assertEqual(len(compare(*example_pair())), 7)
        self.assertFalse(self.path.parent.exists())

    def test_mixed_restart_no_duplicate_or_note_loss(self):
        key, inserted = self.shelf.add(self.ed, self.ed.rows[0])
        self.assertTrue(inserted)
        self.shelf.annotate(key, "背景数据")
        other, _ = self.shelf.add(self.news, self.news.rows[1])
        reopened = Shelf(self.path)
        self.assertEqual(reopened.add(self.ed, self.ed.rows[0]), (key, False))
        found = reopened.clips()
        self.assertEqual([c.id for c in found], [other, key])
        self.assertEqual(found[1].note, "背景数据")
        self.assertEqual(found[1].row, self.ed.rows[0])
        self.assertEqual(found[0].row, self.news.rows[1])
        self.assertIn("虚构", found[0].label)
        reopened.remove(other)
        self.assertEqual(len(self.shelf.clips()), 1)
        with self.assertRaises(ValueError):
            reopened.annotate(other, "不能复活")

    def test_structured_brief_and_provenance(self):
        for edition in (self.ed, self.news):
            key, _ = self.shelf.add(edition, edition.rows[0])
            self.shelf.annotate(key, "=A1")
        clips = self.shelf.clips()
        md, table = self.dir/"简报.md", self.dir/"简报.csv"
        self.assertEqual(export_notes(md, clips), 2)
        self.assertEqual(export_notes(table, clips), 2)
        body = md.read_text("utf-8")
        for content in ("[1]", "[2]", "CC BY 4.0", "虚构演示", "演示快照",
                        "工业设计室开放预约", "2026-05-08", "2010", "locations=CN"):
            self.assertIn(content, body)
        self.assertNotIn(str(self.dir), body)
        with table.open(encoding="utf-8-sig") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual([r["编号"] for r in rows], ["1", "2"])
        self.assertEqual([r["类型"] for r in rows], ["新闻", "数据"])
        self.assertEqual(rows[0]["备注"], "'=A1")
        self.assertEqual(rows[1]["数值"], "1337705000")
        for p in (md, table):
            old = p.read_bytes()
            with self.assertRaises(FileExistsError):
                export_notes(p, clips)
            self.assertEqual(p.read_bytes(), old)

    def test_credential_like_urls_and_markup(self):
        entry = replace(self.news.rows[0], link="https://example.invalid/doc?signature=private")
        src = replace(self.news, rows=(entry,))
        key, _ = self.shelf.add(src, entry)
        item = self.shelf.clips()[0]
        self.assertFalse(item.row.link)
        with self.assertRaises(ValueError):
            self.shelf.annotate(key, "Authorization: Bearer hidden")
        with self.assertRaises(ValueError):
            self.shelf.annotate(key, "x"*321)
        self.assertNotIn(b"private", self.path.read_bytes())
        quoted = chr(96)+"\n"+chr(96)+"![](https://example.invalid/asset)"
        self.shelf.annotate(key, quoted)
        out = self.dir/"brief.md"
        export_notes(out, self.shelf.clips())
        self.assertIn(chr(96)*2+" "+quoted.replace("\n", " ")+" "+chr(96)*2, out.read_text("utf-8"))

    def test_capacity_and_interrupted_writes(self):
        key, _ = self.shelf.add(self.ed, self.ed.rows[0])
        with patch("crawler.research.MAX_CLIPS", 1):
            self.assertEqual(self.shelf.add(self.ed, self.ed.rows[0]), (key, False))
            with self.assertRaises(ValueError):
                self.shelf.add(self.ed, self.ed.rows[1])
        self.assertEqual(len(self.shelf.clips()), 1)
        with sqlite3.connect(self.path) as db:
            db.execute("BEGIN IMMEDIATE")
            with self.assertRaises(ValueError):
                self.shelf.annotate(key, "不会写入")
        db.close()
        self.assertFalse(self.shelf.clips()[0].note)

    def test_foreign_or_corrupt_db_not_modified(self):
        self.path.parent.mkdir()
        self.path.write_bytes(b"not a database")
        with tempfile.TemporaryDirectory() as other:
            blank = Path(other)/"foreign.sqlite"
            db = sqlite3.connect(blank)
            db.execute("CREATE TABLE user_content(id INTEGER PRIMARY KEY)")
            db.close()
            for p in (blank, self.path):
                shelf = Shelf(p)
                original = p.read_bytes()
                with self.assertRaises(ValueError):
                    shelf.clips()
                with self.assertRaises(ValueError):
                    shelf.add(self.ed, self.ed.rows[0])
                self.assertEqual(original, p.read_bytes())

    def test_full_series_not_filtered_and_bounded(self):
        for bad in (self.ed.rows[-5:], self.ed.rows[:1], ()):
            with self.assertRaises(ValueError):
                snapshot(self.ed, bad)
        with patch("crawler.research.MAX_PERIODS", 10), self.assertRaises(ValueError):
            snapshot(self.ed, self.ed.rows)
        snap = snapshot(self.ed, self.ed.rows)
        key, _ = self.shelf.store(snap)
        self.assertEqual(self.shelf.store(snap), (key, False))
        self.assertEqual(Shelf(self.path).snapshots()[0].rows, self.ed.rows)
        self.shelf.discard(key)
        self.assertFalse(self.shelf.snapshots())

    def test_duplicate_mixed_period_missing_label_rejected(self):
        a, _ = example_pair()
        for series in (a.rows+a.rows[:1], a.rows+(replace(a.rows[0], date="2025"),)):
            with self.assertRaises(ValueError):
                self.shelf.store(replace(a, rows=series))
        for raw in ("date,value,unit,source\n2024,12,人,示例",
                    "date,region,value,unit,source\n2024,深圳,12,人,示例",
                    "date,title,value,source\n2024,产量,12,示例",
                    "date,title,value,unit\n2024,产量,12,套"):
            src = parse_data(raw.encode(), "data.csv")
            with self.assertRaises(ValueError):
                snapshot(src, src.rows)
        self.assertFalse(self.path.exists())

    def test_changes_exact_zero_negative_and_missing(self):
        a, b = example_pair()
        a = replace(a, rows=(replace(a.rows[0], value=Decimal("-2")), *a.rows[1:]))
        changes = compare(a, b)
        self.assertEqual([c.status for c in changes], ["变更", "变更", "变更", "缺期", "变更", "未变", "新增"])
        self.assertEqual(changes[0].delta, 142)
        self.assertEqual(changes[1].delta, 4)
        self.assertEqual(rate(changes[1]), "+2.53%")
        for i in (0, 2):
            self.assertEqual(rate(changes[i]), "不适用")
        self.assertIsNone(changes[3].after)
        self.assertIsNone(changes[-1].before)
        for i in (3, -1):
            self.assertIsNone(changes[i].delta)
        changed = replace(b, rows=(replace(b.rows[0], value=Decimal("140.000000015")), *b.rows[1:]))
        self.assertEqual(compare(b, changed)[0].delta, Decimal(".000000015"))

    def test_compare_rejects_unrelated_and_inconsistent_sources(self):
        a, b = example_pair()
        for fields in (dict(unit="万套"), dict(title="异地产量"), dict(source="其他厂")):
            other = replace(b, rows=tuple(replace(r, **fields) for r in b.rows))
            with self.assertRaises(ValueError):
                compare(a, other)
        with self.assertRaises(ValueError):
            compare(a, replace(b, label="本地文件"))
        with self.assertRaises(ValueError):
            compare(a, replace(b, rows=(replace(b.rows[0], date="2026"),)))

    def test_diff_export_no_overwrite_and_source_unchanged(self):
        a, b = example_pair()
        dest = self.dir/"对比.md"
        self.assertEqual(export_diff(dest, a, b), 7)
        original = dest.read_bytes()
        text = original.decode()
        for word in ("[1]", "[2]", "初报", "复核稿", "虚构演示", "2026-04", "新增", "缺期", "套", "+2.53%"):
            self.assertIn(word, text)
        with self.assertRaises(FileExistsError):
            export_diff(dest, b, a)
        with self.assertRaises(ValueError):
            export_diff(self.dir/"old.csv", a, b)
        self.assertEqual(dest.read_bytes(), original)
        self.assertEqual(a.rows[1].value, 158)


@unittest.skipUnless(os.environ.get("WEBCRAWLER_TK_TESTS") == "1", "需要可用的 Tk 桌面")
class ResearchUiTests(unittest.TestCase):
    def setUp(self):
        import tkinter as tk
        from crawler.ui.browser import BrowserShell

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(str(exc))
        self.root.withdraw()
        self.addCleanup(self._close)
        self.browser = BrowserShell(self.root, on_search=lambda: None, on_collect=lambda: None,
                                    research_dir=self.folder)
        self.browser.pack()
        self.desk = self.browser.open("data")
        self.root.update_idletasks()

    def _close(self):
        self.root.update_idletasks()
        self.root.destroy()

    def test_preview_before_saving_and_persist_notes(self):
        b = self.browser
        with patch("tkinter.Toplevel.grab_set"), patch("tkinter.Toplevel.deiconify"), \
                patch("crawler.ui.record_ai.run_request") as send:
            win = b.research()
            self.assertFalse(win._items)
            win.view("compare")
            win.demo()
            self.assertEqual(len(win.changes), 7)
            self.assertFalse(b.shelf.path.exists())
            win.filter_changes("变更")
            self.assertEqual(len(win.diff_tree.get_children()), 3)
            win.filter_changes("变更")
            self.assertEqual(len(win.diff_tree.get_children()), 7)
            win.close()
            b.clip()
            b.open("news")
            b.clip()
            win = b.research()
            self.assertEqual(len(win._items), 2)
            win.note.set("对照清单")
            with patch("tkinter.messagebox.askyesnocancel", return_value=None):
                win.close()
            self.assertTrue(win.winfo_exists())
            win.save_btn.invoke()
            win.close()
            self.assertEqual(Shelf(b.shelf.path).clips()[0].note, "对照清单")
            send.assert_not_called()

    def test_filter_guard_and_full_series_compare(self):
        b, d = self.browser, self.desk
        b.address.set("2024")
        b.clip()
        self.assertFalse(b.shelf.path.exists())
        b.go()
        d._window(5)
        self.assertEqual(len(d.rows), 1)
        self.assertEqual(d._selected.date, "2024")
        d.clip_btn.invoke()
        self.assertEqual(b.shelf.clips()[0].row.date, "2024")
        with patch("tkinter.Toplevel.grab_set"), patch("tkinter.Toplevel.deiconify"):
            win = b.research("compare")
            win.save_base_btn.invoke()
            self.assertEqual(len(win.before.rows), 16)
            self.assertEqual(len(win.changes), 16)
            win.close()
        self.assertEqual(len(d.rows), 1)
        self.assertEqual(d._selected.date, "2024")
