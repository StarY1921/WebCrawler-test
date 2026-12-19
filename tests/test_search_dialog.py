"""界面本地检索窗口的回归测试：能在后台建索引并渲染命中。"""

from __future__ import annotations

import json
import os
import tempfile
import time
import tkinter as tk
import unittest
from pathlib import Path

from crawler.ui.search_dialog import SearchDialog


def _tk_available() -> bool:
    try:
        root = tk.Tk()
    except tk.TclError:
        return False
    root.withdraw()
    root.update_idletasks()
    root.destroy()
    return True


TK_OK = _tk_available()
RUN_TK = os.environ.get("WEBCRAWLER_TK_TESTS") == "1"


@unittest.skipUnless(TK_OK and RUN_TK, "GUI 测试需单独运行：设置 WEBCRAWLER_TK_TESTS=1")
class SearchDialogTest(unittest.TestCase):
    def test_search_renders_hits(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "items.jsonl"
            source.write_text(
                "\n".join(
                    json.dumps(row, ensure_ascii=False)
                    for row in (
                        {"url": "https://x/1", "title": "高级 Python 工程师",
                         "company": "ACME", "city": "北京"},
                        {"url": "https://x/2", "title": "Java 后端",
                         "company": "Beta", "city": "上海"},
                    )
                )
                + "\n",
                encoding="utf-8",
            )
            root = tk.Tk()
            self.addCleanup(root.destroy)
            root.withdraw()
            dialog = SearchDialog(root, Path(tmp), site=None)
            self.addCleanup(dialog.destroy)
            dialog._path_var.set(str(source))
            dialog._query_var.set("python")
            dialog._start()

            deadline = time.time() + 10
            while dialog._busy and time.time() < deadline:
                root.update()
                time.sleep(0.05)

            self.assertFalse(dialog._busy)
            if dialog._thread is not None:
                dialog._thread.join(timeout=2)
            self.assertIn("命中", dialog._status_var.get())
            text = dialog._text.get("1.0", "end")
            self.assertIn("高级 Python 工程师", text)
            self.assertIn("https://x/1", text)


if __name__ == "__main__":
    unittest.main()
