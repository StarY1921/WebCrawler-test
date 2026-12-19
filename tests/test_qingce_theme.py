"""晴册与夜航的对比度；切换进程环境即可分别验收两套真实颜色。"""
import os
import re
import tempfile
import tkinter as tk
import unittest
from pathlib import Path
from tkinter import ttk

from crawler import window_titles
from crawler.appearance import DARK_THEME, DEFAULT_THEME, LEGACY_THEMES, THEME_ENV, active_theme
from crawler.ui import theme as t
from crawler.ui.settings import Settings


def contrast(a, b):
    def luminance(hex_color):
        rgb = [int(hex_color[i:i+2], 16)/255 for i in (1, 3, 5)]
        return sum(k*(v/12.92 if v <= .04045 else ((v+.055)/1.055)**2.4)
                   for k, v in zip((.2126, .7152, .0722), rgb))
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi+.05)/(lo+.05)


class QingceThemeTests(unittest.TestCase):
    def test_primary_colors_remain_readable_in_context(self):
        pairs = (
            (t.TEXT, t.BG), (t.TEXT, t.CARD), (t.MUTED, t.CARD), (t.FAINT, t.CARD_2),
            (t.ACTION_TEXT, t.ACTION), (t.ACTION_TEXT, t.ACTION_HOVER),
            (t.ACCENT, t.ACCENT_SOFT_2), (t.BLUE_NOTE, t.BLUE_TINT),
            (t.CITRUS_INK, t.CITRUS_LIGHT), (t.WARN, t.WARN_BG), (t.ERROR, t.ERROR_BG),
            (t.ACTION_DISABLED_TEXT, t.ACTION_DISABLED),
            (t.LOG_FG, t.LOG_BG), (t.LIGHT_MUTED, t.LIGHT_BG), (t.TEXT, t.PREVIEW_ODD),
            (t.TEXT, t.PREVIEW_SELECT),
        )
        for fore, back in pairs:
            with self.subTest(fore=fore, back=back):
                self.assertGreaterEqual(contrast(fore, back), 4.5)

    def test_black_theme_owns_black_surfaces_and_neutral_states_only(self):
        from crawler.ui import phase, visual

        surfaces = (t.BG, t.CARD, t.INPUT_BG, t.HEADER)
        if t.DARK_UI:
            self.assertEqual(surfaces, ("#000000",)*4)
            self.assertEqual(t._colorref(t.HEADER), 0)
            for label, color in (*vars(t).items(), *((f"logo{i}", c) for i,(c,_shape) in enumerate(visual._MARK)),
                                 *((f"trail{i}", c) for i,c in enumerate(phase.TAIL))):
                if not isinstance(color, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
                    continue
                with self.subTest(role=label):
                    self.assertEqual(color[1:3].casefold(), color[3:5].casefold())
                    self.assertEqual(color[3:5].casefold(), color[5:7].casefold())
            self.assertGreaterEqual(contrast(t.BORDER_STRONG, t.INPUT_BG), 3)
            self.assertGreaterEqual(contrast(t.ACCENT, t.PREVIEW_SELECT), 4.5)
            self.assertNotEqual(t.ACTION, t.ACTION_DISABLED)
            self.assertNotEqual(t.PREVIEW_SELECT, t.CARD)
        else:
            self.assertEqual(surfaces, ("#F5F7EF", "#FFFEFA", "#FFFFFF", "#EAF2E8"))
            self.assertEqual(t.ACTION, "#087669")
            self.assertIn("#127368", (c for c, _shape in visual._MARK))

    def test_titles_disambiguate_and_legacy_preferences_remain_readable(self):
        for name in (*LEGACY_THEMES, DEFAULT_THEME, DARK_THEME):
            with self.subTest(name=name):
                self.assertEqual(Settings.from_dict({"theme":name}).theme, name)
                self.assertEqual(active_theme(name), DARK_THEME if name == DARK_THEME else DEFAULT_THEME)
        self.assertEqual(t.THEME_VARIANT, active_theme(os.environ.get(THEME_ENV)))
        self.assertEqual(t.DARK_UI, t.THEME_VARIANT == DARK_THEME)
        self.assertEqual(contrast(t.BG, "#000000") < contrast(t.BG, "#FFFFFF"), t.DARK_UI)
        self.assertIn("晴册", window_titles.BROWSER)
        self.assertIn("晴册", window_titles.COLLECTOR)
        self.assertNotEqual(window_titles.BROWSER, window_titles.COLLECTOR)


@unittest.skipUnless(os.environ.get("WEBCRAWLER_TK_TESTS") == "1", "需要 Tk，测试窗口始终隐藏")
class ThemeSelectionWidgetsTest(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(str(exc))
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        t.apply_theme(self.root)

    def test_combobox_normal_black_and_selected_gray_in_dark_mode(self):
        combo = ttk.Combobox(self.root, values=("晴册", "夜航"), state="readonly")
        # 仅创建实际下拉控件，不 post、不映射也不发送输入。
        drop = str(self.root.tk.call("ttk::combobox::PopdownWindow", str(combo)))
        listbox = drop + ".f.l"
        self.assertEqual(self.root.tk.call("winfo", "class", listbox), "Listbox")
        self.assertFalse(int(self.root.tk.call("winfo", "ismapped", listbox)))
        menu = tk.Menu(self.root, tearoff=False)
        menu.add_command(label="本机选项")
        expected = "#000000" if t.DARK_UI else t.CARD_2
        self.assertEqual(self.root.tk.call(listbox, "cget", "-background"), expected)
        self.assertEqual(str(menu["background"]), expected)
        self.assertEqual(self.root.tk.call(listbox, "cget", "-selectbackground"), t.PREVIEW_SELECT)
        self.assertNotEqual(t.PREVIEW_SELECT, expected)
        self.assertGreaterEqual(contrast(str(menu["foreground"]), expected), 4.5)
        self.assertEqual(self.root.state(), "withdrawn")

    def test_reader_selection_keeps_dark_text_contrast_without_changing_light(self):
        from crawler.ui.navigator import Navigator
        from crawler.ui.phase import CORAL, SELECT
        from crawler.ui.reader_board import ReaderBoard

        with tempfile.TemporaryDirectory() as folder:
            place = Path(folder)
            navigator = Navigator(self.root, workspace=place, still=True, research_dir=place / "research",
                                  on_search=lambda: None, on_collect=lambda: None)
            try:
                navigator.open("news")
                board = navigator._current.panel
                self.assertIsInstance(board, ReaderBoard)
                for widget in (board.filter_entry, board.story):
                    back, ink = widget["selectbackground"], widget["selectforeground"]
                    self.assertEqual(back, SELECT if t.DARK_UI else CORAL)
                    if t.DARK_UI:
                        self.assertGreaterEqual(contrast(ink, back), 4.5)
                    self.assertFalse(widget.winfo_ismapped())
            finally:
                navigator.destroy()
        self.assertEqual(self.root.state(), "withdrawn")


if __name__ == "__main__":
    unittest.main()
