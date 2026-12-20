import tempfile
import unittest
from pathlib import Path
from decimal import Decimal
from unittest.mock import patch

from crawler import missions as m
from crawler.discovery import Edition, Record, sample


def news(name, price="19"):
    return Edition("news", "采集文摘", name, (Record("2025", "显卡 A", name,
                    "https://example.org/a", summary="价格：" + price),))


class MissionsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "lab.db"
        self.store = m.Library(self.path)

    def test_snapshot_reopen_and_history(self):
        ed = Edition("data", "本地文件", "表", (Record("2025", "产量", "甲", value=Decimal("1.20")),))
        self.assertFalse(self.store.list())
        self.assertFalse(self.path.exists())
        key = self.store.save("专题", ed, position={"index": 0})
        self.assertEqual(m.Library(self.path).get(key).edition, ed)
        self.assertEqual(self.store.save("专题", ed), key)
        self.assertEqual(len(self.store.list()), 1)
        self.assertEqual(self.store.get(key).position["index"], 0)
        self.store.remove(key)
        self.assertFalse(self.store.list())

    def test_compare_price_removed_new_and_duplicates(self):
        old, new = news("店"), news("店", "16")
        self.assertIn("价格", m.changes(old, new)[0])
        self.assertIn("19", m.changes(old, new)[0])
        self.assertIn("16", m.changes(old, new)[0])
        self.assertEqual(m.changes(old, old), [])
        self.assertEqual(len(m.changes(old, Edition("news","采集文摘","店",old.rows*2))), 1)
        other = Edition("news","采集文摘","店",(Record("", "其他货品", "店"),))
        self.assertEqual(len(m.changes(old, other)), 2)
        key = self.store.save("显卡", old)
        self.store.update(key, new)
        self.assertEqual(self.store.get(key).previous, old)
        self.store.update(key, new)
        self.assertEqual(self.store.get(key).previous, old)

    def test_omit_credentials_and_demo(self):
        with self.assertRaises(ValueError):
            self.store.save("试", sample("news"))
        ed = Edition("news","本地文件","A",(Record("", "事项","来源","https://a.com/?token=123"),))
        self.assertFalse(self.store.get(self.store.save("组", ed)).edition.rows[0].link)
        with self.assertRaises(ValueError):
            m.trial("https://example.org/?token=abc", "价格")

    def test_local_address_rejected_and_batch_atomic(self):
        with self.assertRaises(ValueError):
            m.checked_url("http://127.0.0.1/private")
        with self.assertRaises(ValueError):
            self.store.batch("测试", [(news("甲"), {}, {}), (news("甲","23"), {}, {})])
        self.assertEqual(self.store.list(), [])

    def test_explicit_trial_and_repeat(self):
        page = '<html><head><title>样本</title></head><body><main>' + ''.join(
            f'<article class="item"><h2><a href="/{i}">显卡{i}</a></h2><p class="price">￥{i}</p></article>'
            for i in range(6)) + '</main></body></html>'
        url = "https://example.org/list"
        with patch("crawler.url_plan.fetch_page", return_value=(page, url)) as fetch:
            ed, recipe, note = m.trial(url, "标题 链接 价格")
            self.assertEqual(fetch.call_count, 1)
        self.assertEqual(len(ed.rows), 6)
        self.assertIn("价格", ed.rows[0].summary)
        key = self.store.save("显卡", ed, recipe=recipe)
        with patch("crawler.missions.fetch_page", return_value=(page, url)):
            self.assertEqual(m.refresh(self.store.get(key)).rows, ed.rows)
        with patch("crawler.missions.fetch_page", return_value=("<html></html>", url)):
            with self.assertRaises(ValueError):
                m.refresh(self.store.get(key))
        self.assertEqual(self.store.get(key).edition, ed)

    def test_retrieval_reports_and_citation_guard(self):
        for name in ("甲", "乙"):
            self.store.save("显卡", news(name))
        hits = m.retrieve(self.store.documents("显卡"), "显卡")
        self.assertEqual(len(hits), 2)
        self.assertFalse(m.retrieve(self.store.documents("显卡"), "不存在"))
        req = m.research_request("local", "http://127.0.0.1:8080/v1", "test", "", "价格", hits)
        self.assertIn("[2]", req.text)
        self.assertNotIn("example.org", req.text)
        self.assertTrue(m.valid_answer("观点 [1] [2]", 2))
        self.assertFalse(m.valid_answer("观点 [3]", 2))
        self.assertFalse(m.valid_answer("无依据", 2))
        path = self.path.with_suffix(".html")
        m.report(path, "<script>", hits, "")
        html = path.read_text(encoding="utf8")
        self.assertNotIn("<script>", html)
        self.assertIn("example.org/a", html)
        with self.assertRaises(FileExistsError):
            m.report(path, "题", hits, "")
