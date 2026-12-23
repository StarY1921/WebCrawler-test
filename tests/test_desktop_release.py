"""成品入口回归：仅访问临时目录，点击和按键验收另在 Windows 候选包执行。"""
from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from crawler.ui.settings import Settings, load_settings, save_settings


class SettingsRoundTripTest(unittest.TestCase):
    def test_unreadable_settings_are_not_silently_replaced(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "settings.json"
            for raw in ("{", "[]", '""'):
                path.write_text(raw, encoding="utf-8")
                self.assertFalse(save_settings(path, Settings()))
                self.assertEqual(path.read_text(encoding="utf-8"), raw)

    def test_unknown_keys_and_unavailable_encrypted_value_are_preserved(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "settings.json"
            future = {"future": {"version": 4}, "llm_api_key": "dpapi:unavailable"}
            path.write_text(json.dumps(future), encoding="utf-8-sig")
            with patch("crawler.ui.settings.unprotect", return_value=""):
                loaded = load_settings(path)
                self.assertIsNotNone(loaded)
                self.assertTrue(save_settings(path, loaded))
                data = json.loads(path.read_text(encoding="utf-8"))
                for key in future:
                    self.assertEqual(data[key], future[key])
                self.assertFalse(list(path.glob("*.tmp")))

    def test_gui_log_preserves_existing_streams(self):
        import launcher_gui
        import sys
        with tempfile.TemporaryDirectory() as folder, patch.object(sys, "stderr", None):
            out = sys.stdout
            launcher_gui._gui_streams(Path(folder))
            try:
                print("startup", file=sys.stderr)
                self.assertIs(sys.stdout, out)
                self.assertIn("startup", (Path(folder) / "data" / "desktop.log").read_text("utf8"))
            finally:
                sys.stderr.close()

    def test_version_does_not_need_to_seed_a_user_config(self):
        import launcher_gui

        with tempfile.TemporaryDirectory() as folder, patch("crawler.paths.resolve_config") as resolve, \
                patch("launcher_gui._show_console"), patch("crawler.cli.main", return_value=0) as main:
            self.assertEqual(launcher_gui._cli_main(Path(folder), ["--version"]), 0)
            resolve.assert_not_called()
            main.assert_called_once_with(["--version"])


@unittest.skipUnless(os.environ.get("WEBCRAWLER_TK_TESTS") == "1", "需要 Tk 桌面")
class DesktopEntryTest(unittest.TestCase):
    def setUp(self):
        import tkinter as tk

        from crawler.config import load_config
        from crawler.ui.app import CrawlerApp

        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        source = self.folder / "config" / "sites.yaml"
        source.parent.mkdir()
        source.write_text(
            "defaults: {}\nsites:\n  demo:\n    start_urls: ['https://example.invalid/']\n"
            "    list: {container: article, fields: {title: h1}}\n    output: data/notes\n",
            encoding="utf-8",
        )
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(str(exc))
        self.root.withdraw()
        self.addCleanup(self.close)
        self.root.tk.call("tk", "scaling", 1.6 * 96 / 72)
        self.settings = Settings(
            site="demo", geometry="960x640+6000+8000", zoomed=False, api_enabled=False,
            llm_profile="local", llm_local_model="offline-demo",
            llm_local_base_url="http://127.0.0.1:11555/v1", api_port=8808,
            video_max_size_mb=25, video_dir="private-media", video_scan_pages=False,
        )
        self.app = CrawlerApp(
            self.root, self.folder, source, load_config(source),
            bundled_dir=Path(__file__).resolve().parents[1], settings=self.settings, defer_zoom=True,
        )
        self.app.install_navigator(still=True)
        self.app.show_discovery()
        self.root.update_idletasks()

    def close(self):
        if hasattr(self, "app"):
            self.app.shutdown()
        self.root.update_idletasks()
        for job in self.root.tk.splitlist(self.root.tk.call("after", "info")):
            self.root.tk.call("after", "cancel", job)
        self.root.destroy()

    def test_common_formal_smoke_and_non_destructive_return(self):
        from crawler.ui.app import _verify_navigator

        shell = self.app.browser
        with patch("requests.Session.send") as send, patch("webbrowser.open") as external:
            self.assertTrue(_verify_navigator(self.app))
            self.assertIs(shell, self.app.browser)
            self.assertEqual(shell._ai_prefs, {})
            self.assertFalse((self.folder / "ResearchData" / "journal.sqlite3").exists())
            self.assertFalse((self.folder / "settings.json").exists())
            send.assert_not_called()
            external.assert_not_called()

    def test_collect_settings_keeps_fields_that_are_not_on_the_toolbar(self):
        self.assertTrue(self.app._save_settings())
        restored = load_settings(self.folder / "settings.json")
        for key in (
            "llm_profile", "llm_local_base_url", "llm_local_model", "api_port",
            "video_max_size_mb", "video_dir", "video_scan_pages",
        ):
            self.assertEqual(getattr(restored, key), getattr(self.settings, key), key)
        self.assertFalse(restored.api_enabled)

    def test_narrow_collector_and_shortcuts_stay_accessible(self):
        from crawler import window_titles
        from crawler.ui.app import _show_workspace

        nav = self.app.browser
        self.root.attributes("-alpha", 0)
        with patch("crawler.ui.app.StartupScreen") as replay:
            _show_workspace(self.root, self.folder, None, browser=nav)
            replay.assert_not_called()
        self.root.update()
        self.assertEqual(self.root.title(), window_titles.BROWSER)
        self.assertEqual(nav.entry.bindtags()[0], nav._tag)
        self.assertEqual(self.root.bindtags()[0], nav._tag)
        nav.collect_btn.invoke()
        self.root.update()
        self.assertEqual(self.root.title(), window_titles.COLLECTOR)
        self.assertLessEqual(self.root.minsize()[1], 640)
        self.assertTrue(self.app.rail._holders["settings"].winfo_ismapped())
        self.app._switch_view("site")
        self.root.update()
        self.assertGreaterEqual(self.app.site_table.winfo_height(), 66)
        self.assertGreaterEqual(self.app.history_table.winfo_height(), 66)
        self.app.show_discovery()
        self.root.update()
        self.assertEqual(self.root.title(), window_titles.BROWSER)
        self.assertIs(nav, self.app.browser)
