"""启动入口测试：偏好写入 + 图形 / 命令行分流。"""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from crawler.appearance import DARK_THEME, DEFAULT_THEME, THEME_ENV

import launcher_gui


class LauncherPreferencesTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)

    def _write(self, data):
        (self.dir / "settings.json").write_text(
            json.dumps(data), encoding="utf-8"
        )

    def test_motion_off_sets_reduced_motion(self):
        self._write({"motion": "off", "theme": "steel"})
        with mock.patch.dict(os.environ, {}, clear=True):
            launcher_gui._apply_saved_preferences(self.dir)
            self.assertEqual(os.environ["CRAWLER_REDUCED_MOTION"], "1")
            self.assertEqual(os.environ[THEME_ENV], DEFAULT_THEME)

    def test_motion_on_sets_force_motion(self):
        self._write({"motion": "on"})
        with mock.patch.dict(os.environ, {}, clear=True):
            launcher_gui._apply_saved_preferences(self.dir)
            self.assertEqual(os.environ["CRAWLER_FORCE_MOTION"], "1")

    def test_auto_leaves_env_untouched(self):
        self._write({"motion": "auto", "theme": "orbital"})
        with mock.patch.dict(os.environ, {}, clear=True):
            launcher_gui._apply_saved_preferences(self.dir)
            self.assertNotIn("CRAWLER_REDUCED_MOTION", os.environ)
            self.assertNotIn("CRAWLER_FORCE_MOTION", os.environ)

    def test_bad_file_is_ignored(self):
        path = self.dir / "settings.json"
        path.write_text("{ nope", encoding="utf-8")
        with mock.patch.dict(os.environ, {THEME_ENV: DARK_THEME}, clear=True):
            launcher_gui._apply_saved_preferences(self.dir)
            self.assertNotIn(THEME_ENV, os.environ)
        self.assertEqual(path.read_text(encoding="utf-8"), "{ nope")

    def test_saved_choice_wins_over_stale_env_and_invalid_or_legacy_is_light(self):
        for saved, active in ((DARK_THEME, DARK_THEME), (DEFAULT_THEME, DEFAULT_THEME),
                              ("orbital", DEFAULT_THEME), ("steel", DEFAULT_THEME),
                              ("sunset", DEFAULT_THEME), ({}, DEFAULT_THEME), (None, DEFAULT_THEME)):
            with self.subTest(saved=saved):
                self._write({"theme": saved, "another_setting": "应保留"})
                path = self.dir / "settings.json"
                before = path.read_bytes()
                with mock.patch.dict(os.environ, {THEME_ENV: "previous"}, clear=True):
                    launcher_gui._apply_saved_preferences(self.dir)
                    self.assertEqual(os.environ[THEME_ENV], active)
                self.assertEqual(path.read_bytes(), before)

    def test_missing_settings_keeps_default_even_with_stale_environment(self):
        with mock.patch.dict(os.environ, {THEME_ENV: DARK_THEME}, clear=True):
            launcher_gui._apply_saved_preferences(self.dir)
            self.assertNotIn(THEME_ENV, os.environ)
        self.assertFalse((self.dir / "settings.json").exists())


class LauncherCliTest(unittest.TestCase):
    def test_config_argument_detection(self):
        self.assertTrue(launcher_gui._has_config_arg(["-c", "x.yaml"]))
        self.assertTrue(launcher_gui._has_config_arg(["--config", "x.yaml"]))
        self.assertTrue(launcher_gui._has_config_arg(["--config=x.yaml"]))
        self.assertFalse(launcher_gui._has_config_arg(["run", "quotes"]))

    def test_cli_injects_bundled_config(self):
        base = Path("C:/app")
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(
            launcher_gui.Path, "cwd", return_value=Path(tmp)
        ), mock.patch.object(launcher_gui, "_show_console"), \
                mock.patch.object(launcher_gui, "_close_splash"), \
                mock.patch("crawler.cli.main", return_value=0) as cli_main:
            launcher_gui._cli_main(base, ["list"])
        argv = cli_main.call_args[0][0]
        self.assertEqual(
            argv, ["--config", str(base / "config" / "sites.yaml"), "list"]
        )

    def test_cli_prefers_cwd_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            cwd = Path(tmp)
            config = cwd / "config" / "sites.yaml"
            config.parent.mkdir(parents=True)
            config.write_text("sites: []\n", encoding="utf-8")
            with mock.patch.object(
                launcher_gui.Path, "cwd", return_value=cwd
            ), mock.patch.object(launcher_gui, "_show_console"), \
                    mock.patch.object(launcher_gui, "_close_splash"), \
                    mock.patch("crawler.cli.main", return_value=0) as cli_main:
                launcher_gui._cli_main(Path("C:/app"), ["list"])
        self.assertEqual(
            cli_main.call_args[0][0], ["--config", str(config), "list"]
        )

    def test_cli_keeps_explicit_config(self):
        base = Path("C:/app")
        with mock.patch.object(launcher_gui, "_show_console"), \
                mock.patch.object(launcher_gui, "_close_splash"), \
                mock.patch("crawler.cli.main", return_value=0) as cli_main:
            launcher_gui._cli_main(base, ["--config", "mine.yaml", "list"])
        self.assertEqual(
            cli_main.call_args[0][0], ["--config", "mine.yaml", "list"]
        )

    def test_frozen_titles_and_mutex_follow_workspace_not_file_name(self):
        from crawler.window_titles import workspace_names

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            first = workspace_names(str(root / "正式" / "Glass.exe"))
            alias = workspace_names(str(root / "正式" / "One.exe"))
            second = workspace_names(str(root / "寻据试用" / "Glass.exe"))
            self.assertIn("试用", second[1])
            self.assertNotIn("试用", first[1])
            self.assertEqual(first, alias)
            for a, b in zip(first, second):
                self.assertNotEqual(a, b)
                self.assertNotIn(folder, a)
                self.assertNotIn(folder, b)
            self.assertNotEqual(first[1], first[2])

    def test_frozen_gui_uses_own_directory_but_cli_preserves_caller(self):
        from crawler.llm_client.config import _dotenv_path
        from crawler.ui.ai_tools import dotenv_path

        with tempfile.TemporaryDirectory() as folder:
            caller = Path(folder).resolve()
            own = caller / "试用"
            own.mkdir()
            (caller / ".env").write_text("DEMO=example", encoding="utf-8")
            exe = str(own / "Glass.exe")
            previous = Path.cwd()
            try:
                os.chdir(caller)
                with mock.patch.object(sys, "path", list(sys.path)), \
                        mock.patch.object(sys, "frozen", True, create=True), \
                        mock.patch.object(sys, "executable", exe), \
                        mock.patch.object(sys, "argv", [exe, "--cli", "list"]), \
                        mock.patch.object(launcher_gui, "_cli_main", return_value=0):
                    self.assertEqual(launcher_gui.main(), 0)
                    self.assertEqual(Path.cwd(), caller)
                    with mock.patch.object(sys, "argv", [exe, "--smoke"]), \
                            mock.patch("crawler.starry.run", return_value=0) as run:
                        self.assertEqual(launcher_gui.main(), 0)
                        run.assert_called_once_with(own, own / "StarryUI" / "Station.exe", False, True)
                        self.assertEqual(Path.cwd(), own)
                        self.assertIsNone(_dotenv_path(own, None))
                        self.assertIsNone(dotenv_path(own))
            finally:
                os.chdir(previous)

    def test_main_dispatches_cli_mode(self):
        base = Path("C:/app")
        argv = ["WebCrawler.exe", "--cli", "list"]
        with mock.patch.object(sys, "argv", argv), \
                mock.patch.object(launcher_gui, "_resolve_base_dir", return_value=base), \
                mock.patch.object(launcher_gui, "_cli_main", return_value=7) as cli:
            self.assertEqual(launcher_gui.main(), 7)
        cli.assert_called_once_with(base, ["list"])


if __name__ == "__main__":
    unittest.main()
