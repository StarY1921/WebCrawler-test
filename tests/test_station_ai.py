import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from crawler.desk_ai import make_request
from crawler.llm_client.config import LlmConfig
from crawler.station_ai import LocalAI
from crawler.starry import Station


class StationAITests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        home = Path(directory.name)
        self.station = Station(home, home)
        self.addCleanup(self.station.close)
        self.ai = LocalAI(LlmConfig(base_url="http://127.0.0.1:8080/v1", model="local-test"))
        self.station.ai = self.ai
        self.ai.manager = Mock()
        self.ai.manager.is_healthy.return_value = False

    def test_detect_without_launch_and_release_after_use(self):
        call = self.station.handle
        cfg = call(dict(op="model", mode="local"))
        self.assertEqual(cfg["model"], "local-test")
        self.ai.manager.ensure_started.assert_not_called()
        with patch("crawler.starry.run_request", return_value="OK"), patch("crawler.station_ai.Timer") as timer:
            stages = []
            call(dict(op="testModel", mode="local"), stages.append)
            self.ai.manager.ensure_started.assert_called_once()
            self.assertEqual(stages, ["ai-start", "ai-generate"])
            timer.call_args.args[1]()
            self.ai.manager.stop.assert_called_once()

    def test_scaling_releases_only_managed_model_on_explicit_launch(self):
        with patch("crawler.media.magpie", return_value={"available": True}):
            self.station.handle(dict(op="magpie"))
            self.ai.manager.stop.assert_not_called()
            self.station.handle(dict(op="magpie", start=True))
            self.ai.manager.stop.assert_called_once()

    def test_custom_endpoint_takes_priority(self):
        call = self.station.handle
        call(dict(op="configure", mode="local", model="other", endpoint="http://localhost:11434/v1"))
        with patch("crawler.starry.run_request", return_value="OK") as send:
            call(dict(op="testModel", mode="local"))
            self.assertEqual(send.call_args.args[0].model, "other")
        self.ai.manager.ensure_started.assert_not_called()

    def test_preview_does_not_allocate_model(self):
        call = self.station.handle
        page = dict(url="https://example.org/news", title="测试", text="轨道数据")
        snapshot = call(dict(op="digest", pages=[page]))["token"]
        data = call(dict(op="prepare", snapshot=snapshot, useSaved=True, profile="local", question="概括"))
        self.assertIn("local-test", data["preview"])
        self.ai.manager.ensure_started.assert_not_called()

    def test_no_start_for_cloud(self):
        req = make_request("cloud", "https://example.org/v1", "other", "key", test=True)
        with self.ai.use(req, Mock()):
            pass
        self.ai.manager.ensure_started.assert_not_called()

    def test_plan_and_reset_idle_timer(self):
        with patch("crawler.station_ai.Timer") as timer, patch("crawler.orbit.run_request", return_value='{"source":"github","query":"ISS"}'), patch("crawler.orbit.results", side_effect=ValueError("end")):
            for _ in range(2):
                with self.assertRaisesRegex(ValueError, "end"):
                    self.station.handle(dict(op="explore", mode="local", demand="找空间站"))
            self.assertEqual(timer.call_count, 2)
            timer.call_args_list[0].args[1]()
            self.ai.manager.stop.assert_not_called()
