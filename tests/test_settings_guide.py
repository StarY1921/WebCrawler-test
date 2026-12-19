# -*- coding: utf-8 -*-
import json
import tempfile
import unittest
from pathlib import Path

from crawler.ui.settings import Settings, load_settings, save_settings


class SeenGuideTest(unittest.TestCase):
    def test_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            self.assertTrue(
                save_settings(path, Settings(seen_guide=True, site="quotes"))
            )
            loaded = load_settings(path)
            self.assertIsNotNone(loaded)
            self.assertTrue(loaded.seen_guide)
            self.assertEqual(loaded.site, "quotes")


class LlmSettingsTest(unittest.TestCase):
    def test_profile_and_local_fields_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            self.assertTrue(
                save_settings(
                    path,
                    Settings(
                        llm_enabled=True,
                        llm_profile="local",
                        llm_local_base_url="http://127.0.0.1:8080/v1",
                        llm_local_model="qwen4-35b-a3b",
                        llm_allow_content=True,
                    ),
                )
            )
            loaded = load_settings(path)
            self.assertTrue(loaded.llm_enabled)
            self.assertTrue(loaded.llm_allow_content)
            self.assertEqual(loaded.llm_profile, "local")
            self.assertEqual(loaded.llm_local_base_url, "http://127.0.0.1:8080/v1")
            self.assertEqual(loaded.llm_local_model, "qwen4-35b-a3b")

    def test_unknown_profile_falls_back_to_auto(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            path.write_text(
                json.dumps({"llm_profile": "deepseek"}), encoding="utf-8"
            )
            loaded = load_settings(path)
            self.assertEqual(loaded.llm_profile, "")


if __name__ == "__main__":
    unittest.main()
