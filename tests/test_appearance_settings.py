"""实走设置入口及写回下次启动。测试只使用无网络的临时工作区。"""
import json
import os
import tempfile
import tkinter as tk
import unittest
from pathlib import Path
from unittest.mock import patch

from crawler.appearance import DARK_THEME, DEFAULT_THEME, THEME_CHOICES, THEME_ENV
from crawler.config import load_config
from crawler.ui.app import CrawlerApp
from crawler.ui.settings import Settings, load_settings, save_settings
from crawler.ui.settings_dialog import SettingsDialog
from crawler.ui.theme import BG, THEME_VARIANT
from launcher_gui import _apply_saved_preferences


@unittest.skipUnless(os.environ.get("WEBCRAWLER_TK_TESTS") == "1", "需要隔离 Tk 桌面")
class AppearanceSettingsTest(unittest.TestCase):
    def setUp(self):
        stage = tempfile.TemporaryDirectory()
        self.addCleanup(stage.cleanup)
        self.folder = Path(stage.name)
        config = self.folder / "sites.yaml"
        config.write_text("defaults: {}\nsites:\n  trial:\n    start_urls: ['https://example.invalid/']\n"
                          "    list: {container: article, fields: {title: h1}}\n    output: data/notes\n",
                          encoding="utf-8")
        self.settings_path = self.folder / "settings.json"
        self.settings_path.write_text(json.dumps({"theme": THEME_VARIANT, "future": {"label": "保留"}}),
                                      encoding="utf-8")
        settings = Settings(theme=THEME_VARIANT, site="trial", api_enabled=False, effects="off",
                            geometry="960x640+6000+8000", zoomed=False)
        self.assertTrue(save_settings(self.settings_path, settings))
        try:
            root = self.root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(str(exc))
        root.withdraw()
        root.attributes("-alpha", 0.)
        root.tk.call("tk", "scaling", 2. * 96 / 72)
        original = tk.Toplevel.__init__

        def offscreen(win, *args, **kwargs):
            original(win, *args, **kwargs)
            win.attributes("-alpha", 0.)
            win.geometry("+6000+8000")

        cleanup = patch.object(tk.Toplevel, "__init__", offscreen)
        cleanup.start()
        self.addCleanup(cleanup.stop)
        self.addCleanup(self.close)
        self.app = CrawlerApp(root, self.folder, config, load_config(config),
                              bundled_dir=Path(__file__).resolve().parents[1], settings=settings,
                              defer_zoom=True)
        self.app.install_navigator(still=True)
        self.app.show_discovery()
        root.deiconify()
        root.update()

    def close(self):
        if hasattr(self, "app"):
            self.app.shutdown()
        self.root.update_idletasks()
        for job in self.root.tk.splitlist(self.root.tk.call("after", "info")):
            self.root.tk.call("after", "cancel", job)
        self.root.destroy()

    def open(self):
        browser = self.app.browser
        self.assertTrue(browser.settings_btn.winfo_ismapped())
        self.assertTrue(browser.settings_btn.bind("<Return>"))
        browser.settings_btn.invoke()
        self.root.update()
        return next(w for w in self.root.winfo_children() if isinstance(w, SettingsDialog))

    def test_toolbar_selection_cancel_and_roundtrip_with_tabs_unchanged(self):
        browser = self.app.browser
        browser.search("工业设计")
        for _ in range(4):
            browser.new_tab()
        self.root.update()
        before_tabs = tuple(browser.tabs)
        before_title = self.root.title()
        self.assertTrue(browser.entry.winfo_ismapped())
        self.assertTrue(all(close.winfo_ismapped() for _label, close in browser.tab_controls))
        before_file = self.settings_path.read_bytes()
        dialog = self.open()
        options = dict((value, label) for label, value in THEME_CHOICES)
        desired = DEFAULT_THEME if THEME_VARIANT == DARK_THEME else DARK_THEME
        self.assertEqual(dialog._theme_var.get(), options[THEME_VARIANT])
        dialog._theme_var.set(options[desired])
        dialog.destroy()
        self.assertEqual(self.settings_path.read_bytes(), before_file)
        dialog = self.open()
        dialog._theme_var.set(options[desired])
        dialog._save()
        self.root.update()
        saved = load_settings(self.settings_path)
        self.assertEqual(saved.theme, desired)
        self.assertEqual(json.loads(self.settings_path.read_text(encoding="utf-8-sig"))
                         ["future"], {"label": "保留"})
        self.assertEqual(tuple(browser.tabs), before_tabs)
        self.assertEqual(self.root.title(), before_title)
        self.assertEqual(self.root["bg"], BG)
        with patch.dict(os.environ, {THEME_ENV: THEME_VARIANT}, clear=False):
            _apply_saved_preferences(self.folder)
            self.assertEqual(os.environ[THEME_ENV], desired)
