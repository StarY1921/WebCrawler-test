import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from crawler.starry import Station


class StationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.station = Station(self.home, Path(__file__).resolve().parents[1])

    def test_tab_research_round_trip(self):
        call = self.station.handle
        pages = [dict(title="航天", url=f"https://example.org/{i}", text=f"轨道数据{i}。<script>") for i in range(2)]
        snap = call(dict(op="digest", pages=pages + pages))
        self.assertEqual(len(snap["rows"]), 2)
        self.assertFalse(call(dict(op="topics"))["topics"])
        key = snap["token"]
        call(dict(op="fileDigest", snapshot=key, topic="轨道"))
        self.assertEqual(call(dict(op="search", topic="轨道"))["count"], 2)
        with patch("crawler.starry.run_request", return_value="对比 [1][2]") as send:
            prep = call(dict(op="prepare", snapshot=key, question="比较", profile="local",
                             endpoint="http://127.0.0.1:11434/v1", model="test", key=""))
            send.assert_not_called()
            self.assertIn("轨道数据1", prep["preview"])
            call(dict(op="answer", token=prep["token"], approved=True))
        for token in (key, prep["token"]):
            html = (self.home / call(dict(op="report", token=token))["file"]).read_text("utf8")
            self.assertIn("example.org/1", html)
            self.assertNotIn("<script>", html)
        self.assertIn("对比", html)

    def test_tab_snapshot_guardrails(self):
        call = self.station.handle
        page = dict(title="测试", url="https://example.org/", text="资料")
        for pages in ([], [page]*9, [dict(page, text=" ")], [dict(page, url="file:///secret")],
                      [dict(page, url="https://example.org/?token=secret")]):
            with self.assertRaises(ValueError):
                call(dict(op="digest", pages=pages))
        old = call(dict(op="digest", pages=[page]))
        call(dict(op="digest", pages=[dict(page, text="新资料")]))
        with self.assertRaises(ValueError):
            call(dict(op="fileDigest", snapshot=old["token"], topic="测试"))

    def test_local_evidence_and_web_share_one_report(self):
        call = self.station.handle
        file = dict(local=True, title="访谈.mp4", text="00:12 发射时间为明天。")
        site = dict(url="https://example.org/news", title="公告", text="公告内容")
        data = call(dict(op="digest", pages=[file, site]))
        self.assertEqual(data["rows"][0]["link"], "")
        call(dict(op="fileDigest", snapshot=data["token"], topic="火箭"))
        self.assertEqual(call(dict(op="search", topic="火箭"))["count"], 2)
        html = call(dict(op="report", token=data["token"]))
        self.assertIn("访谈.mp4", (self.home/html["file"]).read_text("utf8"))
        with self.assertRaises(ValueError):
            call(dict(op="digest", pages=[dict(file, title="../private")]))

    def test_local_chapters(self):
        call = self.station.handle
        call(dict(op="configure", mode="local", endpoint="http://localhost:11434/v1", model="test"))
        with patch("crawler.starry.run_request", return_value='["准备","发射"]') as send:
            self.assertEqual(call(dict(op="chapters", parts=["空间站", "点火"]))["titles"], ["准备", "发射"])
            self.assertTrue(send.call_args.args[0].chapters)
            with self.assertRaises(ValueError):
                call(dict(op="chapters", parts=["空间站"]))

    def test_local_sheet(self):
        import base64
        import io
        import zipfile
        file = io.BytesIO()
        with zipfile.ZipFile(file, "w") as book:
            book.writestr("xl/worksheets/sheet1.xml", "<worksheet><sheetData><row><c r='B1'><v>42</v></c></row></sheetData></worksheet>")
        result = self.station.handle(dict(op="sheet", name="表.xlsx",
                                          content=base64.b64encode(file.getvalue()).decode()))
        self.assertEqual(result["rows"], [["", "42"]])
        with self.assertRaises(ValueError):
            self.station.handle(dict(op="sheet", name="表.xlsx", content="AAAA"))

    def test_demo_is_offline_and_never_persisted(self):
        stages = []
        with patch("crawler.url_plan.fetch_page", side_effect=AssertionError):
            result = self.station.handle({"op": "demo"}, stages.append)
        self.assertEqual(stages, ["request", "extract", "dedup", "preview"])
        self.assertEqual(result["count"], 5)
        with self.assertRaises(ValueError):
            self.station.handle({"op": "save", "topic": "demo"})
        self.assertFalse(list(self.home.iterdir()))

    def test_trial_and_explicit_save(self):
        url = "https://example.org/feed"
        page = "<html><body><main>" + "".join(
            f'<article><h2><a href="/{i}">条目{i}</a></h2></article>' for i in (1, 2, 3, 3, 4, 5)
        ) + "</main></body></html>"
        with patch("crawler.url_plan.fetch_page", return_value=(page, url)) as fetch:
            result = self.station.handle({"op": "trial", "url": url, "demand": "标题 链接"})
            fetch.assert_called_once()
        self.assertEqual(result["duplicates"], 1)
        self.assertFalse(list(self.home.iterdir()))
        self.station.handle({"op": "save", "topic": "样本"})
        self.assertEqual(self.station.handle({"op": "topics"})["topics"], ["样本"])
        hits = self.station.handle({"op": "search", "topic": "样本", "query": "条目1"})
        self.assertEqual(len(hits["rows"]), 1)
        self.assertIn("首次", hits["history"][0]["title"])
        with self.assertRaises(ValueError):
            self.station.handle({"op": "save", "topic": "样本"})

    def test_review_before_one_time_send(self):
        from crawler.discovery import Edition, Record
        self.station.lib.save("观测", Edition("news", "来源", "台站", (Record("", "天线", "台站"),)))
        msg = dict(op="prepare", topic="观测", profile="cloud", endpoint="https://example.org/v1",
                   model="test", key="demo-secret", question="有什么？")
        with patch("crawler.starry.run_request", return_value="天线 [1]") as send:
            preview = self.station.handle(msg)
            self.assertIn("天线", preview["preview"])
            self.assertNotIn("demo-secret", str(preview))
            answer = dict(op="answer", token=preview["token"])
            with self.assertRaises(ValueError):
                self.station.handle(answer)
            self.station.handle(dict(op="discard", token=preview["token"]))
            with self.assertRaises(ValueError):
                self.station.handle(dict(answer, approved=True))
            send.assert_not_called()
            answer.update(token=self.station.handle(msg)["token"], approved=True)
            self.assertEqual(self.station.handle(answer)["text"], "天线 [1]")
            with self.assertRaises(ValueError):
                self.station.handle(answer)
            send.assert_called_once()
            send.return_value = "天线 [2]"
            answer.update(token=self.station.handle(msg)["token"])
            with self.assertRaises(ValueError):
                self.station.handle(answer)

    def test_one_window_import_report_and_no_legacy_dispatch(self):
        import base64
        call = self.station.handle
        with self.assertRaises(ValueError):
            call(dict(op="open", panel="reader"))
        raw = base64.b64encode("title,source\n观测记录,台站\n".encode()).decode()
        call(dict(op="import", name="log.csv", content=raw))
        self.assertEqual(call(dict(op="topics"))["topics"], [])
        call(dict(op="save", topic="观测"))
        found = call(dict(op="search", topic="观测"))
        self.assertEqual(found["watchable"], 0)
        with self.assertRaises(ValueError):
            call(dict(op="refresh", topic="观测"))
        saved = call(dict(op="report", token=found["token"]))
        self.assertIn("观测记录", (self.home / saved["file"]).read_text("utf8"))
        with self.assertRaises(ValueError):
            call(dict(op="import", name="../log.csv", content=raw))

    def test_multiple_pages_and_monitor(self):
        url = "https://example.org/feed"
        def page(start):
            items = "".join(f'<article><h2><a href="/{i}">条目{i}</a></h2></article>'
                            for i in range(start, start+5))
            return f'<html><body><main>{items}</main><a rel="next" href="/next">下一页</a></body></html>'
        call = self.station.handle
        with patch("crawler.url_plan.fetch_page", return_value=(page(0), url)), \
                patch("crawler.missions.fetch_page", return_value=(page(5), "https://example.org/next")):
            data = call(dict(op="trial", url=url, demand="标题 链接", pages=2))
        self.assertEqual(data["count"], 10)
        call(dict(op="save", topic="观测"))
        with patch("crawler.missions.fetch_page", side_effect=[
                (page(0), url), (page(6), "https://example.org/next")]):
            self.assertEqual(call(dict(op="refresh", topic="观测"))["updated"], 1)
        self.assertIn("变化", call(dict(op="search", topic="观测"))["history"][0]["title"])

    def test_reject_arbitrary_actions_and_private_addresses(self):
        for cmd in ({"op": "run"}, {"op": "trial", "url": "http://localhost/"}):
            with self.assertRaises(ValueError):
                self.station.handle(cmd)
