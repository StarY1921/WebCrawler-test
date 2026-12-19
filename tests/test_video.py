"""视频下载测试：全部离线，用假 fetcher 模拟 B 站接口、网页与分片。"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlparse

from crawler import cli
from crawler.video import (
    MIXIN_KEY_TAB,
    VideoDownloader,
    VideoError,
    download_with_ytdlp,
    extract_bvid,
    find_media_urls,
    is_bilibili_target,
    mixin_key,
    parse_playurl,
    parse_view,
    sign_params,
)

VIEW = "https://api.bilibili.com/x/web-interface/view"
NAV = "https://api.bilibili.com/x/web-interface/nav"
PLAYURL = "https://api.bilibili.com/x/player/wbi/playurl"
CDN = "https://cdn.example.test/video.mp4"


class FakeResponse:
    def __init__(self, text: str, status: int = 200, url: str = ""):
        self.text = text
        self.status = status
        self.url = url


class FakeFetcher:
    """按前缀返回 JSON / HTML，并记录下载调用。"""

    def __init__(self, routes=None, payloads=None, final_urls=None):
        self.routes = routes or {}
        self.payloads = payloads or {}
        self.final_urls = final_urls or {}
        self.gets = []
        self.downloads = []

    def get(self, url):
        self.gets.append(url)
        for prefix, value in self.routes.items():
            if url.startswith(prefix):
                text = value(url) if callable(value) else value
                return FakeResponse(text, url=self.final_urls.get(prefix, url))
        raise AssertionError(f"unexpected GET {url}")

    def download_to(
        self, url, target, *, max_size=0, resume=True, headers=None, progress=None
    ):
        self.downloads.append((url, target, headers))
        payload = self.payloads.get(url, b"x" * 16)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(payload)
        if progress is not None:
            progress(len(payload), len(payload))
        return {
            "size": len(payload),
            "content_type": "video/mp4",
            "disposition": "",
            "resumed": False,
        }


def _view_payload(**overrides):
    data = {
        "bvid": "BV1xx411c7mD",
        "aid": 123,
        "title": "测试视频",
        "duration": 60,
        "owner": {"name": "UP"},
        "rights": {"pay": 0, "ugc_pay": 0},
        "pages": [
            {"cid": 111, "page": 1, "part": "第一 P", "duration": 30},
            {"cid": 222, "page": 2, "part": "第二 P", "duration": 30},
        ],
    }
    data.update(overrides)
    return {"code": 0, "data": data}


def _nav_payload():
    return {
        "code": -101,
        "data": {
            "wbi_img": {
                "img_url": "https://i0.hdslb.com/bfs/wbi/"
                "7cd084941338484aae1ad9425b84077c.png",
                "sub_url": "https://i0.hdslb.com/bfs/wbi/"
                "4932caff0ff746eab6f01bf08b70ac45.png",
            }
        },
    }


def _playurl_payload(url=CDN, size=5, quality=64):
    return {
        "code": 0,
        "data": {
            "quality": quality,
            "durl": [
                {
                    "order": 1,
                    "size": size,
                    "url": url,
                    "backup_url": [],
                }
            ],
        },
    }


class ParseTest(unittest.TestCase):
    def test_extract_bvid(self):
        self.assertEqual(
            extract_bvid("https://www.bilibili.com/video/BV1xx411c7mD?p=2"),
            "BV1xx411c7mD",
        )
        self.assertEqual(extract_bvid("bv1xx411c7mD"), "BV1xx411c7mD")
        self.assertEqual(extract_bvid("没有 BV 号"), "")

    def test_is_bilibili_target(self):
        self.assertTrue(is_bilibili_target("BV1xx411c7mD"))
        self.assertTrue(is_bilibili_target("https://www.bilibili.com/video/av1"))
        self.assertTrue(is_bilibili_target("https://b23.tv/abc"))
        self.assertFalse(is_bilibili_target("https://example.com/video/123"))

    def test_mixin_key_known_vector(self):
        # 来自 B 站 WBI 文档的公开示例
        key = mixin_key(
            "7cd084941338484aae1ad9425b84077c"
            "4932caff0ff746eab6f01bf08b70ac45"
        )
        self.assertEqual(key, "ea1db124af3c7062474693fa704f4ff8")
        self.assertEqual(len(MIXIN_KEY_TAB), 64)

    def test_sign_params_known_vector(self):
        params = sign_params(
            {"foo": "114", "bar": "514", "zab": 1919810},
            "ea1db124af3c7062474693fa704f4ff8",
            wts=1702204169,
        )
        self.assertEqual(params["wts"], "1702204169")
        self.assertEqual(params["w_rid"], "8f6f2b5b3d485fe1886cec6a0be8c5d4")

    def test_parse_view(self):
        info = parse_view(_view_payload())
        self.assertEqual(info.bvid, "BV1xx411c7mD")
        self.assertEqual(info.author, "UP")
        self.assertEqual([page.cid for page in info.pages], [111, 222])
        self.assertEqual(info.first_cid, 111)

    def test_parse_view_rejects_paid(self):
        with self.assertRaises(VideoError) as ctx:
            parse_view(_view_payload(rights={"pay": 1}))
        self.assertIn("付费", str(ctx.exception))
        with self.assertRaises(VideoError):
            parse_view(_view_payload(is_upower_exclusive=True))

    def test_parse_view_missing(self):
        with self.assertRaises(VideoError) as ctx:
            parse_view({"code": -404, "message": "啥都木有"})
        self.assertIn("-404", str(ctx.exception))

    def test_parse_playurl(self):
        stream = parse_playurl(_playurl_payload())
        self.assertEqual(stream.url, CDN)
        self.assertEqual(stream.quality_name, "720P")
        self.assertEqual(stream.size, 5)

    def test_parse_playurl_dash_only(self):
        payload = {"code": 0, "data": {"quality": 80, "dash": {"video": []}}}
        with self.assertRaises(VideoError) as ctx:
            parse_playurl(payload)
        self.assertIn("DASH", str(ctx.exception))

    def test_find_media_urls(self):
        html = """
        <html><head>
        <title>示例 视频</title>
        <meta content="/media/og.mp4" property="og:video">
        <script type="application/ld+json">
        {"@type":"VideoObject","contentUrl":"https://site.test/json.mp4"}
        </script>
        </head><body>
        <video src="/media/a.mp4"><source src="b.webm"></video>
        <script>var u = "https://site.test/auto.mp4?x=1";</script>
        </body></html>
        """
        urls = find_media_urls(html, "https://site.test/watch")
        self.assertEqual(
            urls,
            [
                "https://site.test/media/a.mp4",
                "https://site.test/b.webm",
                "https://site.test/media/og.mp4",
                "https://site.test/json.mp4",
                "https://site.test/auto.mp4?x=1",
            ],
        )

    def test_find_media_urls_skips_non_http(self):
        html = '<video src="blob:https://site.test/abc"></video>'
        self.assertEqual(find_media_urls(html, "https://site.test/"), [])

    def test_find_media_urls_unescapes_json_slashes(self):
        html = r'{"contentUrl":"https:\/\/site.test\/a.mp4"}'
        self.assertEqual(
            find_media_urls(html, "https://site.test/"),
            ["https://site.test/a.mp4"],
        )


class DownloaderTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.out = Path(self._tmp.name) / "videos"

    def _bili_fetcher(self, view=None):
        return FakeFetcher(
            {
                VIEW: json.dumps(view or _view_payload(), ensure_ascii=False),
                NAV: json.dumps(_nav_payload()),
                PLAYURL: json.dumps(_playurl_payload()),
            },
            {CDN: b"VIDEO"},
        )

    def test_bilibili_download(self):
        fetcher = self._bili_fetcher()
        downloader = VideoDownloader(fetcher, self.out)
        path = downloader.download("https://www.bilibili.com/video/BV1xx411c7mD")

        self.assertTrue(path.is_file())
        self.assertIn("BV1xx411c7mD", path.name)
        self.assertIn("111", path.name)
        self.assertEqual(downloader.saved, 1)
        self.assertEqual(downloader.bytes, 5)
        self.assertEqual(fetcher.downloads[0][0], CDN)
        self.assertEqual(fetcher.downloads[0][2]["Referer"],
                         "https://www.bilibili.com/video/BV1xx411c7mD")

        signed = [url for url in fetcher.gets if url.startswith(PLAYURL)][0]
        query = parse_qs(urlparse(signed).query)
        self.assertIn("w_rid", query)
        self.assertIn("wts", query)
        self.assertEqual(query["cid"], ["111"])
        self.assertEqual(query["fnval"], ["1"])

    def test_second_page(self):
        fetcher = self._bili_fetcher()
        downloader = VideoDownloader(fetcher, self.out)
        path = downloader.download("BV1xx411c7mD?p=2")
        self.assertIn("222", path.name)
        signed = [url for url in fetcher.gets if url.startswith(PLAYURL)][0]
        self.assertEqual(parse_qs(urlparse(signed).query)["cid"], ["222"])

    def test_paid_video_rejected_without_download(self):
        fetcher = FakeFetcher(
            {VIEW: json.dumps(_view_payload(rights={"pay": 1}))},
        )
        downloader = VideoDownloader(fetcher, self.out)
        self.assertIsNone(downloader.handle("BV1xx411c7mD"))
        self.assertEqual(downloader.failed, 1)
        self.assertEqual(downloader.saved, 0)
        self.assertEqual(fetcher.downloads, [])
        self.assertIn("付费", downloader.errors[0])

    def test_existing_file_is_skipped(self):
        fetcher = self._bili_fetcher()
        downloader = VideoDownloader(fetcher, self.out)
        first = downloader.download("BV1xx411c7mD")
        second = downloader.download("BV1xx411c7mD")
        self.assertEqual(first, second)
        self.assertEqual(downloader.saved, 1)
        self.assertEqual(downloader.skipped, 1)
        self.assertEqual(len(fetcher.downloads), 1)

    def test_direct_media(self):
        fetcher = FakeFetcher(payloads={CDN: b"abc"})
        downloader = VideoDownloader(fetcher, self.out)
        path = downloader.download(CDN)
        self.assertEqual(path.read_bytes(), b"abc")
        self.assertEqual(path.suffix, ".mp4")

    def test_page_scan_and_title(self):
        page = "https://site.test/watch"
        html = (
            "<html><head><title>页面 标题</title></head>"
            '<body><video src="/media/a.mp4"></video></body></html>'
        )
        media = "https://site.test/media/a.mp4"
        fetcher = FakeFetcher({page: html}, {media: b"page-video"})
        downloader = VideoDownloader(fetcher, self.out)
        path = downloader.download(page)
        self.assertEqual(path.read_bytes(), b"page-video")
        self.assertIn("页面 标题", path.name)
        self.assertEqual(fetcher.downloads[0][2]["Referer"], page)

    def test_page_without_media_reports_readable_error(self):
        page = "https://site.test/empty"
        fetcher = FakeFetcher({page: "<html><body>没有视频</body></html>"})
        downloader = VideoDownloader(fetcher, self.out)
        self.assertIsNone(downloader.handle(page))
        self.assertIn("没有找到视频地址", downloader.errors[0])

    def test_hls_concatenates_segments(self):
        page = "https://site.test/watch"
        html = '<video src="/hls/master.m3u8"></video>'
        master = "#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=300000\nlow.m3u8\n" \
                 "#EXT-X-STREAM-INF:BANDWIDTH=900000\nhigh.m3u8\n"
        high = "#EXTM3U\n#EXTINF:1,\nseg1.ts\n#EXTINF:1,\nseg2.ts\n"
        base = "https://site.test/hls/"
        fetcher = FakeFetcher(
            {
                page: html,
                base + "master.m3u8": master,
                base + "high.m3u8": high,
            },
            {
                base + "seg1.ts": b"A",
                base + "seg2.ts": b"B",
            },
        )
        downloader = VideoDownloader(fetcher, self.out)
        path = downloader.download(page)
        self.assertEqual(path.suffix, ".ts")
        self.assertEqual(path.read_bytes(), b"AB")
        self.assertEqual(downloader.saved, 1)
        self.assertEqual(downloader.bytes, 2)
        downloaded = [url for url, _, _ in fetcher.downloads]
        self.assertEqual(
            downloaded, [base + "seg1.ts", base + "seg2.ts"]
        )

    def test_hls_encrypted_is_rejected(self):
        page = "https://site.test/watch"
        html = '<video src="/hls/index.m3u8"></video>'
        playlist = (
            "#EXTM3U\n#EXT-X-KEY:METHOD=AES-128,URI=\"key.bin\"\n"
            "#EXTINF:1,\nseg1.ts\n"
        )
        fetcher = FakeFetcher({
            page: html,
            "https://site.test/hls/index.m3u8": playlist,
        })
        downloader = VideoDownloader(fetcher, self.out)
        self.assertIsNone(downloader.handle(page))
        self.assertIn("加密", downloader.errors[0])

    def test_direct_hls_playlist(self):
        """直接给 .m3u8 时要下分片，而不是把清单本身存成视频。"""
        master_url = "https://site.test/hls/master.m3u8"
        high_url = "https://site.test/hls/high.m3u8"
        master = (
            "#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=300000\nlow.m3u8\n"
            "#EXT-X-STREAM-INF:BANDWIDTH=900000\nhigh.m3u8\n"
        )
        high = "#EXTM3U\n#EXTINF:1,\nseg1.ts\n#EXTINF:1,\nseg2.ts\n"
        fetcher = FakeFetcher(
            {master_url: master, high_url: high},
            {
                "https://site.test/hls/seg1.ts": b"A",
                "https://site.test/hls/seg2.ts": b"B",
            },
        )
        downloader = VideoDownloader(fetcher, self.out)
        path = downloader.download(master_url)
        self.assertEqual(path.suffix, ".ts")
        self.assertEqual(path.read_bytes(), b"AB")
        self.assertNotIn(b"#EXTM3U", path.read_bytes())

    def test_html_response_is_rejected(self):
        """直链返回登录页 / 错误页时不能存成假视频。"""
        url = "https://site.test/movie.mp4"
        fetcher = FakeFetcher(
            payloads={url: b"<!DOCTYPE html><html>login</html>"}
        )
        downloader = VideoDownloader(fetcher, self.out)
        self.assertIsNone(downloader.handle(url))
        self.assertIn("网页", downloader.errors[0])
        self.assertEqual(list(self.out.glob("*.mp4")), [])

    def test_short_link_redirects_to_bilibili(self):
        """b23.tv 短链跟随后识别 BV 号，交回 B 站解析。"""
        short = "https://b23.tv/abc"
        fetcher = FakeFetcher(
            {
                short: "<html>redirect</html>",
                VIEW: json.dumps(_view_payload(), ensure_ascii=False),
                NAV: json.dumps(_nav_payload()),
                PLAYURL: json.dumps(_playurl_payload()),
            },
            {CDN: b"VIDEO"},
            final_urls={
                short: "https://www.bilibili.com/video/BV1xx411c7mD",
            },
        )
        downloader = VideoDownloader(fetcher, self.out)
        path = downloader.download(short)
        self.assertIn("BV1xx411c7mD", path.name)
        self.assertEqual(downloader.saved, 1)
        self.assertEqual(fetcher.downloads[0][0], CDN)

    def test_ytdlp_engine_is_optional(self):
        fetcher = FakeFetcher()
        downloader = VideoDownloader(fetcher, self.out, engine="ytdlp")
        fake = Path(self._tmp.name) / "from-ytdlp.mp4"
        fake.write_bytes(b"ytdlp")
        with mock.patch(
            "crawler.video.download_with_ytdlp", return_value=fake
        ) as hook:
            path = downloader.download("https://site.test/watch")
        self.assertEqual(path, fake)
        self.assertEqual(downloader.saved, 1)
        self.assertEqual(downloader.bytes, 5)
        hook.assert_called_once()
        self.assertEqual(fetcher.gets, [])
        self.assertEqual(fetcher.downloads, [])


class YtdlpAdapterTest(unittest.TestCase):
    def test_module_missing(self):
        with mock.patch.dict(sys.modules, {"yt_dlp": None}), tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(VideoError) as ctx:
                download_with_ytdlp("https://site.test/watch", Path(tmp))
        self.assertIn("yt-dlp", str(ctx.exception))

    def test_executable_interface(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "video.mp4"
            output.write_bytes(b"x")
            completed = subprocess.CompletedProcess(
                args=[], returncode=0, stdout=f"{output}\n", stderr=""
            )
            with mock.patch("crawler.video.subprocess.run", return_value=completed) as run:
                path = download_with_ytdlp(
                    "https://site.test/watch",
                    Path(tmp),
                    executable="C:/tools/yt-dlp.exe",
                )
        self.assertEqual(path, output)
        command = run.call_args.args[0]
        self.assertIn("--no-playlist", command)
        self.assertIn("--print", command)
        self.assertIn("C:/tools/yt-dlp.exe", command)


class CliDownloadTest(unittest.TestCase):
    def test_dry_run_lists_targets_without_network(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "items.jsonl"
            source.write_text(
                "\n".join(
                    [
                        json.dumps({"title": "A", "url": "https://www.bilibili.com/video/BV1xx411c7mD"}),
                        json.dumps({"title": "B", "url": "https://site.test/a.mp4"}),
                        json.dumps({"title": "C", "url": "https://www.bilibili.com/video/BV1xx411c7mD"}),
                    ]
                ),
                encoding="utf-8",
            )
            args = cli.build_parser().parse_args(
                ["download", "--from", str(source), "--out", str(Path(tmp) / "videos"), "--dry-run"]
            )
            with mock.patch("builtins.print") as printed:
                code = cli._cmd_download(args)
        self.assertEqual(code, 0)
        text = "".join(str(call.args[0]) for call in printed.call_args_list if call.args)
        self.assertIn("BV1xx411c7mD", text)
        self.assertIn("去重后 2 条", text)


if __name__ == "__main__":
    unittest.main()
