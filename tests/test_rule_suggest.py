"""解析规则建议测试：骨架压缩、真实页面校验、YAML 片段，不联网。"""

from __future__ import annotations

import argparse
import contextlib
import io
import unittest
from pathlib import Path
from unittest import mock

from crawler import cli
from crawler.config import AppConfig
from crawler.llm_client import LlmConfig, LlmError, suggest_selectors
from crawler.rule_suggest import format_yaml, outline_html, validate_suggestion

SAMPLE = """
<html><body>
<div class="nav"><a href="/">首页</a></div>
<ul class="list">
  <li class="item"><a class="title" href="/a">第一条</a><span class="price">10</span></li>
  <li class="item"><a class="title" href="/b">第二条</a><span class="price">20</span></li>
  <li class="item"><a class="title" href="/c">第三条</a><span class="price">30</span></li>
</ul>
<a class="next" href="/page/2">下一页</a>
<script>var secret = 1;</script>
</body></html>
"""

SUGGESTION = {
    "container": "li.item",
    "fields": {
        "title": {"selector": "a.title", "attr": "text"},
        "link": {"selector": "a.title", "attr": "href"},
        "price": {"selector": "span.price", "attr": "text"},
    },
    "next": "a.next",
    "notes": "按 li.item 取列表",
}


class OutlineTest(unittest.TestCase):
    def test_keeps_structure_and_drops_scripts(self):
        outline = outline_html(SAMPLE)
        self.assertIn('class="item"', outline)
        self.assertIn('href="/a"', outline)
        self.assertIn("第一条", outline)
        self.assertNotIn("secret", outline)

    def test_repeated_siblings_are_compressed(self):
        html = "<html><body><ul>" + "<li class='row'>x</li>" * 6 + "</ul></body></html>"
        outline = outline_html(html)
        self.assertIn("同类节点 6 个", outline)
        self.assertEqual(outline.count("<li"), 1)

    def test_output_respects_char_limit(self):
        html = "<html><body>" + "<div class='row'>" + "内容" * 200 + "</div>" * 3 + "</body></html>"
        self.assertLessEqual(len(outline_html(html, max_chars=400)), 400)


class ValidateTest(unittest.TestCase):
    def test_valid_suggestion_reports_hits_and_next(self):
        report = validate_suggestion(SAMPLE, SUGGESTION, "https://example.com/list")
        self.assertTrue(report.ok)
        self.assertEqual(report.hits, 3)
        self.assertEqual(report.fill, {"title": 3, "link": 3, "price": 3})
        self.assertEqual(report.next_url, "https://example.com/page/2")
        self.assertEqual(report.samples[0]["title"], "第一条")

    def test_invalid_selector_is_reported(self):
        broken = {"container": "li.item", "fields": {"title": "a[["}}
        report = validate_suggestion(SAMPLE, broken, "https://example.com/list")
        self.assertFalse(report.ok)
        self.assertIn("选择器不合法", report.error)

    def test_missing_container_or_fields(self):
        self.assertIn("container", validate_suggestion(SAMPLE, {}, "").error)
        report = validate_suggestion(SAMPLE, {"container": "li.item"}, "")
        self.assertIn("字段", report.error)

    def test_bad_next_selector_is_rejected_but_fields_still_work(self):
        suggestion = dict(SUGGESTION, next="a[[")
        report = validate_suggestion(SAMPLE, suggestion, "https://example.com/list")
        self.assertEqual(report.hits, 3)
        self.assertIsNone(report.next_rule)
        self.assertTrue(report.rejected)

    def test_yaml_contains_fields_and_next(self):
        report = validate_suggestion(SAMPLE, SUGGESTION, "https://example.com/list")
        text = format_yaml("demo", "https://example.com/list", report, name="示例")
        self.assertIn("demo:", text)
        self.assertIn("container: li.item", text)
        self.assertIn("attr: href", text)
        self.assertIn("next:", text)


class FakeClient:
    def __init__(self, response=None):
        self.config = LlmConfig(enabled=True, cache="off")
        self.response = response

    def structured(self, messages, *, schema_name, schema, **kwargs):
        if isinstance(self.response, Exception):
            raise self.response
        return self.response


class SuggestFeatureTest(unittest.TestCase):
    def test_cleans_unknown_attr_and_empty_fields(self):
        client = FakeClient(
            {
                "container": " li.item ",
                "fields": {
                    "title": {"selector": "a.title", "attr": "text"},
                    "link": "a.title",
                    "empty": {"selector": ""},
                },
                "next": "a.next",
                "notes": "ok",
            }
        )
        result = suggest_selectors(client, "骨架")
        self.assertEqual(result["container"], "li.item")
        self.assertEqual(result["fields"]["link"], {"selector": "a.title", "attr": "text"})
        self.assertNotIn("empty", result["fields"])
        self.assertEqual(result["next"], "a.next")

    def test_missing_container_returns_none(self):
        client = FakeClient({"fields": {"title": "a"}})
        self.assertIsNone(suggest_selectors(client, "骨架"))

    def test_llm_error_returns_none(self):
        client = FakeClient(LlmError("down"))
        self.assertIsNone(suggest_selectors(client, "骨架"))


class FakeResponse:
    url = "https://example.com/list"
    text = SAMPLE
    status = 200


class FakeFetcher:
    def __init__(self, *args, **kwargs):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def get(self, url):
        return FakeResponse()


class FakeLlm:
    def __init__(self, *args, **kwargs):
        pass

    def close(self):
        pass

    def structured(self, messages, *, schema_name, schema, **kwargs):
        return dict(SUGGESTION)


class SuggestCommandTest(unittest.TestCase):
    def test_command_prints_yaml_snippet(self):
        args = argparse.Namespace(
            url="https://example.com/list", site=None, key="demo", name="示例",
            max_chars=12000, profile="local", json=False, output=None,
            no_robots=False, user_agent=None, verbose=False,
        )
        app = AppConfig(path=Path("sites.yaml"), defaults={}, sites={})
        buffer = io.StringIO()
        with mock.patch.object(cli, "Fetcher", FakeFetcher), mock.patch.object(
            cli, "LlmClient", FakeLlm
        ), mock.patch.object(
            cli.LlmConfig,
            "from_env",
            return_value=LlmConfig(enabled=True, profile="local", api_key="k", autostart=False),
        ), contextlib.redirect_stdout(buffer):
            code = cli._cmd_suggest(app, args)
        output = buffer.getvalue()
        self.assertEqual(code, 0)
        self.assertIn("命中 3 条", output)
        self.assertIn("container: li.item", output)

    def test_missing_url_returns_two(self):
        args = argparse.Namespace(
            url=None, site=None, key="demo", name=None, max_chars=12000,
            profile=None, json=False, output=None, no_robots=False,
            user_agent=None, verbose=False,
        )
        app = AppConfig(path=Path("sites.yaml"), defaults={}, sites={})
        with mock.patch("builtins.print"):
            self.assertEqual(cli._cmd_suggest(app, args), 2)

    def test_placeholder_url_returns_two(self):
        args = argparse.Namespace(
            url="https://example.com/search?q={keyword}", site=None, key="demo",
            name=None, max_chars=12000, profile=None, json=False, output=None,
            no_robots=False, user_agent=None, verbose=False,
        )
        app = AppConfig(path=Path("sites.yaml"), defaults={}, sites={})
        with mock.patch("builtins.print"):
            self.assertEqual(cli._cmd_suggest(app, args), 2)


if __name__ == "__main__":
    unittest.main()
