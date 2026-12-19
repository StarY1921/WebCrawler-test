"""架构护栏：核心模块不能反向依赖界面。

``crawler/ui/`` 和 ``crawler/gui.py`` 是表现层适配入口，允许依赖内核；
反过来不允许。这个规则在打包和分层上都重要，用一条测试钉住，
比写在文档里更可靠。
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

CRAWLER = Path(__file__).resolve().parents[1] / "crawler"
_UI_IMPORT = re.compile(
    r"^\s*(from\s+\.{1,2}ui(\.|\s|$)|from\s+crawler\.ui(\.|\s|$)|import\s+crawler\.ui(\.|\s|$))",
    re.MULTILINE,
)


class ArchitectureTest(unittest.TestCase):
    def test_core_does_not_import_ui(self):
        offenders = []
        for path in CRAWLER.rglob("*.py"):
            relative = path.relative_to(CRAWLER)
            if relative.parts[0] == "ui" or relative.name == "gui.py":
                continue
            text = path.read_text(encoding="utf-8")
            if _UI_IMPORT.search(text):
                offenders.append(str(relative))
        self.assertEqual(offenders, [], f"核心模块不应依赖界面：{offenders}")


if __name__ == "__main__":
    unittest.main()
