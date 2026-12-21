import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from crawler import orbit
from crawler.starry import Station


class OrbitTests(unittest.TestCase):
    def test_only_user_supplied_urls(self):
        with patch('crawler.orbit.run_request',return_value='{"source":"github","query":"https://evil.example","url":"https://evil.example"}'):
            plan=orbit.plan("找开源项目",dict(profile="local",model="test",endpoint="http://localhost:11434/v1"))
        self.assertEqual(plan["source"],"github")
        self.assertNotIn("url",plan)
        with self.assertRaises(ValueError):
            orbit.plan("https://127.0.0.1/test",None)

    def test_search_collect_and_save(self):
        with tempfile.TemporaryDirectory() as tmp:
            s=Station(Path(tmp),Path(tmp))
            with patch("crawler.orbit.fetch_page",return_value=('{"items":[{"full_name":"demo","html_url":"https://github.com/abc/demo","description":"x","stargazers_count":3}]}',"")) as get:
                data=s.handle(dict(op="explore",demand="帮我找 GitHub 太空站",mode="auto"))
                self.assertEqual(data["count"],1)
                self.assertIn("api.github.com/search/repositories",get.call_args.args[0])
            s.handle(dict(op="save",topic="轨道"))
            self.assertEqual(s.handle(dict(op="search",topic="轨道"))["watchable"],1)

    def test_news_and_configured_model(self):
        with tempfile.TemporaryDirectory() as tmp:
            s=Station(Path(tmp),Path(tmp))
            s.handle(dict(op="configure",mode="local",endpoint="http://localhost:11434/v1",model="test"))
            xml="<rss><channel><item><title>ISS</title><link>https://example.org/iss</link></item></channel></rss>"
            with patch("crawler.orbit.run_request",return_value='{"source":"news","query":"ISS"}'), \
                    patch("crawler.orbit.fetch_page",return_value=(xml,"")) as fetch:
                data=s.handle(dict(op="explore",demand="空间站新闻",mode="local"))
                self.assertEqual(data["rows"][0]["title"], "ISS")
                self.assertIn("news/search?q=ISS",fetch.call_args.args[0])
                s.handle(dict(op="save",topic="观测"))
                self.assertEqual(s.handle(dict(op="refresh",topic="观测"))["updated"],1)

    def test_article_preview_and_refresh(self):
        with tempfile.TemporaryDirectory() as tmp:
            s=Station(Path(tmp),Path(tmp))
            url="https://example.org/news/1"
            with patch("crawler.orbit.fetch_page", return_value=("<title>文章</title><article>内容提取</article>",url)):
                data=s.handle(dict(op="explore",urls=[url],demand="提取正文",mode="auto"))
                self.assertEqual(data["rows"][0]["title"],"文章")
                s.handle(dict(op="save",topic="文摘"))
                self.assertEqual(s.handle(dict(op="refresh",topic="文摘"))["updated"],1)

    def test_cloud_confirmation(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch("crawler.orbit.run_request") as send,self.assertRaises(ValueError):
                Station(Path(tmp),Path(tmp)).handle(dict(op="explore",demand="找星星",mode="cloud"))
            send.assert_not_called()
