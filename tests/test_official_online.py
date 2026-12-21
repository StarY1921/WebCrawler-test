"""Fixed public feeds: offline failure simulations, no requests to test URLs."""
from __future__ import annotations

import json
import socket
import ssl
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from http.client import IncompleteRead
from unittest.mock import patch

from crawler import discovery as desk

_BANK = json.dumps([
    {"pages": 1, "lastupdated": "2026-12-14"},
    [{"indicator": {"id": "SP.POP.TOTL"}, "date": "2025", "countryiso3code": "CHN", "value": 123}],
]).encode()
_RSS = (
    b"<?xml version='1.0'?><rss><channel><title>Example</title><item><title>A</title>"
    b"<pubDate>2026-12-15T00:00:00+08:00</pubDate><description>B</description></item></channel></rss>"
)


class OfficialOnlineTests(unittest.TestCase):
    def setUp(self):
        fake = patch("crawler.discovery.HTTPSConnection")
        self.con = fake.start()
        self.addCleanup(fake.stop)
        self.response = self.con.return_value.getresponse.return_value
        self.response.status = 200

    def test_fixed_endpoints_and_receipts_only_after_https_success(self):
        for kind, raw, domain, route in (
            ("data", _BANK, "api.worldbank.org", "/v2/country/CHN/indicator/SP.POP.TOTL?format=json&per_page=100"),
            ("news", _RSS, "www.info.gov.hk", "/gia/rss/general_zh.xml"),
        ):
            with self.subTest(kind=kind):
                self.con.reset_mock()
                self.response.read.return_value = raw
                ed = desk.fetch_official(kind)
                self.con.assert_called_once_with(domain, timeout=8)
                self.con.return_value.request.assert_called_once_with(
                    "GET", route, headers={"User-Agent": "STARRY-Desktop/1.0", "Accept-Encoding": "identity"},
                )
                self.response.read.assert_called_once_with(desk.MAX_BYTES + 1)
                self.con.return_value.close.assert_called_once()
                self.assertEqual(ed.label, "在线采集")
                self.assertEqual(ed.payload_bytes, len(raw))
                self.assertEqual(len(ed.rows), 1)
                self.assertEqual(datetime.strptime(ed.fetched_at, "%Y-%m-%d %H:%M").date(),
                                 datetime.now(desk._ZONE).date())
                self.assertIn("北京时间", ed.fetch_receipt)
                self.assertIn("未写入磁盘", ed.fetch_receipt)
                self.assertFalse(desk.sample(kind).fetch_receipt)
        self.con.reset_mock()
        with self.assertRaisesRegex(ValueError, "预设公开来源"):
            desk.fetch_official("https://example.invalid")
        self.con.assert_not_called()

    def test_failure_statuses_do_not_follow_redirect_or_retry(self):
        for code, hint in ((302, "未跟随"), (401, "拒绝访问"), (403, "拒绝访问"), (404, "未返回资料"),
                           (429, "请求过多"), (503, "暂时不可用")):
            with self.subTest(status=code):
                self.con.reset_mock()
                self.response.status = code
                with self.assertRaisesRegex(ValueError, f"{hint}.*HTTP {code}|HTTP {code}.*{hint}"):
                    desk.fetch_official("news")
                self.con.return_value.request.assert_called_once()
                self.response.read.assert_not_called()
                self.con.return_value.close.assert_called_once()

    def test_network_errors_are_actionable_and_do_not_reveal_low_level_detail(self):
        for error, hint in (
            (socket.gaierror("private detail"), "域名解析失败"),
            (ssl.SSLCertVerificationError("private detail"), "证书校验失败"),
            (ssl.SSLError("private detail"), "HTTPS 协商失败"),
            (TimeoutError("private detail"), "连接超时"),
            (IncompleteRead(b"private detail"), "响应不完整"),
            (ConnectionRefusedError("private detail"), "无法直接连接"),
        ):
            with self.subTest(error=type(error).__name__):
                self.con.reset_mock()
                self.con.return_value.getresponse.side_effect = error
                with self.assertRaisesRegex(ValueError, hint) as caught:
                    desk.fetch_official("data")
                self.assertNotIn("private detail", str(caught.exception))
                self.con.return_value.request.assert_called_once()
                self.con.return_value.close.assert_called_once()

    def test_invalid_and_oversize_responses_never_borrow_demo_or_partial_data(self):
        for raw, hint in ((b"<html>private detail</html>", "格式"), (b" ", "空内容"),
                          (b"x"*(desk.MAX_BYTES+1), "2 MiB")):
            with self.subTest(hint=hint):
                self.response.read.return_value = raw
                with self.assertRaisesRegex(ValueError, hint) as caught:
                    desk.fetch_official("data")
                self.assertNotIn("private detail", str(caught.exception))

    def test_only_one_open_request_for_same_feed_and_lock_is_released(self):
        entered = threading.Event()
        release = threading.Event()

        def pending(*_args, **_kwargs):
            entered.set()
            if not release.wait(3):
                raise TimeoutError()

        self.con.return_value.request.side_effect = pending
        self.response.read.return_value = _BANK
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(desk.fetch_official, "data")
            try:
                self.assertTrue(entered.wait(2))
                with self.assertRaisesRegex(ValueError, "上次请求尚未结束"):
                    desk.fetch_official("data")
                self.con.return_value.request.assert_called_once()
            finally:
                release.set()
            self.assertEqual(future.result(timeout=3).payload_bytes, len(_BANK))
        self.con.return_value.request.side_effect = None
        self.assertTrue(desk.fetch_official("data").fetch_receipt)
