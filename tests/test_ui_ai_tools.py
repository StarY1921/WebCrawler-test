"""界面 AI 工具测试：关键词扩展、去重窗口、规则建议窗口。"""

from __future__ import annotations

import json
import os
import tempfile
import time
import tkinter as tk
import unittest
from pathlib import Path
from unittest import mock

from crawler.config import ListRule, SiteConfig
from crawler.ui import suggest_dialog as suggest_module
from crawler.ui.ai_tools import ai_status, config_from_settings, expand_queries
from crawler.ui.dedupe_dialog import DedupeDialog
from crawler.ui.settings import Settings


def _tk_available() -> bool:
    try:
        root = tk.Tk()
    except tk.TclError:
        return False
    root.withdraw()
    root.destroy()
    return True


TK_OK = _tk_available()
RUN_TK = os.environ.get("WEBCRAWLER_TK_TESTS") == "1"


class AiConfigTest(unittest.TestCase):
    """界面设置与 .env 的合并规则；不打开窗口、不联网。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)
        self.env = self.dir / ".env"
        self.env.write_text(
            "LLM_ENABLED=1\n"
            "LLM_PROFILE=cloud\n"
            "LLM_BASE_URL=https://cloud.example/v1\n"
            "LLM_MODEL=cloud-model\n"
            "LLM_API_KEY=cloud-key\n",
            encoding="utf-8",
        )

    def test_explicit_local_profile_overrides_dotenv(self):
        settings = Settings(
            llm_enabled=True,
            llm_profile="local",
            llm_local_base_url="http://127.0.0.1:8080/v1",
            llm_local_model="qwen4-35b-a3b",
            llm_allow_content=True,
        )
        config = config_from_settings(
            settings, base_dir=self.dir, dotenv_path=self.env
        )
        self.assertTrue(config.enabled)
        self.assertTrue(config.allow_content)
        self.assertEqual(config.profile, "local")
        self.assertEqual(config.base_url, "http://127.0.0.1:8080/v1")
        self.assertEqual(config.model, "qwen4-35b-a3b")

    def test_auto_profile_follows_dotenv(self):
        settings = Settings(llm_enabled=False, llm_profile="")
        config = config_from_settings(
            settings, base_dir=self.dir, dotenv_path=self.env
        )
        self.assertTrue(config.enabled)
        self.assertEqual(config.profile, "cloud")
        self.assertEqual(config.base_url, "https://cloud.example/v1")
        self.assertEqual(config.model, "cloud-model")

    def test_status_reports_settings_as_source(self):
        settings = Settings(
            llm_enabled=True,
            llm_profile="local",
            llm_local_base_url="http://127.0.0.1:8080/v1",
            llm_local_model="qwen4-35b-a3b",
        )
        info = ai_status(settings, base_dir=self.dir)
        self.assertTrue(info["enabled"])
        self.assertEqual(info["profile"], "local")
        self.assertEqual(info["model"], "qwen4-35b-a3b")
        self.assertEqual(info["source"], "设置面板")

    def test_status_source_reports_dotenv_for_auto_profile(self):
        settings = Settings(llm_enabled=True, llm_profile="")
        info = ai_status(settings, base_dir=self.dir)
        self.assertEqual(info["source"], str(self.env))


class FakeExpandClient:
    def __init__(self, queries):
        self.queries = queries

    def structured(self, messages, *, schema_name, schema, **kwargs):
        return {"queries": self.queries, "reason": ""}


class ExpandQueriesTest(unittest.TestCase):
    def setUp(self):
        self.site = SiteConfig(
            key="demo",
            name="Demo",
            start_urls=["https://example.com/?q={keyword}"],
            list_rule=ListRule(container="div", fields={}),
            output="data/demo",
        )

    def test_original_first_and_deduplicated(self):
        client = FakeExpandClient(["猫", "猫粮", " 猫粮 ", "pet food"])
        self.assertEqual(
            expand_queries(client, self.site, "猫", 3),
            ["猫", "猫粮", "pet food"],
        )

    def test_respects_limit(self):
        client = FakeExpandClient(["a", "b", "c"])
        self.assertEqual(expand_queries(client, self.site, "猫", 2), ["猫", "a"])


HTML = """<html><body><ul class="list">
<li class="item"><a class="title" href="/a">第一条</a><span class="price">10</span></li>
<li class="item"><a class="title" href="/b">第二条</a><span class="price">20</span></li>
</ul><a class="next" href="/page/2">下一页</a></body></html>"""


class FakeResponse:
    url = "https://example.com/list"
    text = HTML


class FakeFetcher:
    def __init__(self, *args, **kwargs):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def get(self, url):
        return FakeResponse()


class FakeSuggestClient:
    def structured(self, messages, **kwargs):
        return {
            "container": "li.item",
            "fields": {
                "title": "a.title",
                "link": {"selector": "a.title", "attr": "href"},
            },
            "next": "a.next",
            "notes": "ok",
        }

    def close(self):
        pass


@unittest.skipUnless(TK_OK and RUN_TK, "GUI 测试需单独运行：设置 WEBCRAWLER_TK_TESTS=1")
class DialogsTest(unittest.TestCase):
    def test_dedupe_dialog_exact_groups(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "items.jsonl"
            source.write_text(
                "\n".join(
                    json.dumps(row, ensure_ascii=False)
                    for row in (
                        {"url": "https://x/1", "title": "同一个标题"},
                        {"url": "https://x/2", "title": "同一个 标题"},
                    )
                )
                + "\n",
                encoding="utf-8",
            )
            root = tk.Tk()
            self.addCleanup(root.destroy)
            root.withdraw()
            dialog = DedupeDialog(root, Path(tmp), site=None, settings=None)
            self.addCleanup(dialog.destroy)
            dialog._path_var.set(str(source))
            dialog._fields_var.set("title")
            dialog._no_llm_var.set(True)
            dialog._start()

            deadline = time.time() + 10
            while dialog._busy and time.time() < deadline:
                root.update()
                time.sleep(0.05)

            self.assertIn("重复组 1 个", dialog._status_var.get())
            if dialog._thread is not None:
                dialog._thread.join(timeout=2)
            self.assertIn("https://x/1", dialog._text.get("1.0", "end"))

    def test_suggest_dialog_renders_yaml(self):
        root = tk.Tk()
        self.addCleanup(root.destroy)
        root.withdraw()
        with mock.patch.object(suggest_module, "Fetcher", FakeFetcher), mock.patch.object(
            suggest_module, "create_client", lambda *a, **k: FakeSuggestClient()
        ):
            dialog = suggest_module.SuggestDialog(root, Path("."), site=None, settings=None)
            self.addCleanup(dialog.destroy)
            dialog._url_var.set("https://example.com/list")
            dialog._start()

            deadline = time.time() + 10
            while dialog._busy and time.time() < deadline:
                root.update()
                time.sleep(0.05)

        self.assertIn("容器命中 2 条", dialog._status_var.get())
        if dialog._thread is not None:
            dialog._thread.join(timeout=2)
        text = dialog._text.get("1.0", "end")
        self.assertIn("container: li.item", text)
        self.assertIn("attr: href", text)

    def test_ai_window_shows_status_card(self):
        from crawler.ui.ai_dialog import AiWindow

        calls = []
        root = tk.Tk()
        self.addCleanup(root.destroy)
        root.withdraw()
        dialog = AiWindow(
            root,
            Path("."),
            settings=Settings(),
            on_search=lambda: calls.append("search"),
        )
        self.addCleanup(dialog.destroy)
        root.update()
        self.assertIn("测试连接", dialog._test_var.get())
        self.assertIn("AI", dialog.title())

        dialog._run("search")
        self.assertEqual(calls, ["search"])
        # 没接入的回调给出提示，而不是抛异常
        dialog._run("dedupe")
        self.assertIn("没有接入", dialog._test_var.get())

    def test_settings_dialog_ai_section_shows_effective_model(self):
        from crawler.ui.settings_dialog import SettingsDialog

        root = tk.Tk()
        self.addCleanup(root.destroy)
        root.withdraw()
        dialog = SettingsDialog(
            root,
            Settings(
                llm_enabled=True,
                llm_profile="local",
                llm_local_base_url="http://127.0.0.1:8080/v1",
                llm_local_model="qwen4-35b-a3b",
            ),
            lambda _settings: None,
            base_dir=Path("."),
        )
        self.addCleanup(dialog.destroy)
        root.update()
        self.assertIn("本地模型", dialog._llm_profile_var.get())
        self.assertIn("当前生效", dialog._llm_status_var.get())
        self.assertIn("qwen4-35b-a3b", dialog._llm_status_var.get())


if __name__ == "__main__":
    unittest.main()
