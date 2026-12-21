import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from crawler.starry import Station


class StudioTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.app = Station(self.root, Path(__file__).resolve().parents[1])
        self.addCleanup(self.app.close)

    def call(self, action, **args):
        return self.app.handle(dict(op="studio", action=action, **args))

    def test_edit_validate_and_preserve(self):
        info = self.call("catalog")
        self.assertIn("quotes", info["sites"])
        old = self.call("load", site="quotes")
        original = (self.root / "config/sites.yaml").read_bytes()
        data = dict(site="quotes", revision=old["revision"], source="quotes", yaml=old["yaml"])
        with self.assertRaises(ValueError):
            self.call("save", **dict(data, yaml="unknown: true"), approved=True)
        with self.assertRaises(ValueError):
            self.call("save", **data)
        self.assertEqual(original, (self.root / "config/sites.yaml").read_bytes())
        data["yaml"] += "\n# revised\n"
        self.call("save", **dict(data, site="test_copy", source=""), approved=True)
        self.assertIn("test_copy", self.call("catalog")["sites"])
        self.assertEqual(self.call("load", site="quotes")["rule"], old["rule"])
        with self.assertRaises(ValueError):
            self.call("delete", **data, approved=True)
        self.assertIn("quotes", self.call("catalog")["sites"])

    def test_reject_command_and_path_injection(self):
        for tool, fields in (("shell", {}), ("run", {"site": "--help"}),
                             ("run", {"site": "quotes", "no-robots": True}),
                             ("search", {"file": "C:/file.csv", "query": "test"})):
            with self.assertRaises(ValueError):
                self.call("start", tool=tool, fields=fields, approved=True)
        with self.assertRaises(ValueError):
            self.call("start", tool="run", fields={"site": "quotes"})

    def test_offline_check_and_template(self):
        info = self.call("catalog")
        self.assertTrue(info["templates"])
        self.assertIn("list", self.call("template", site=next(iter(info["templates"])))["rule"])
        self.call("start", tool="health", fields={}, approved=True)
        for _ in range(120):
            state = self.call("poll")
            if not state["running"]:
                break
            time.sleep(.05)
        self.assertFalse(state["running"])
        self.assertTrue(state["log"])
        self.assertTrue(state["ok"], state["log"])

    def test_schedule_uses_checked_site(self):
        with patch("crawler.scheduler.create_task", return_value=(True, "ok")) as create, \
                patch("crawler.scheduler.task_exists", return_value=False):
            self.call("start", tool="schedule", fields=dict(site="quotes", name="test", time="08:30",
                      frequency="daily", kind="crawl"), approved=True)
            for _ in range(100):
                if not self.call("poll")["running"]:
                    break
                time.sleep(.02)
            create.assert_called_once()
