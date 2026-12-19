r"""寻据资料浏览器的独立预览入口，不替换 WebCrawler 正式版本。

从项目根运行 .\.venv\Scripts\python.exe -B tools\preview_station.py
默认仅在真实准备耗时较长时显示状态。--still 关闭动效，--plain 回到黑白工位。
显式 --replay 仅供开发者独立演示刻度扫动，不代表正在加载。
运行 --smoke 仅在独立临时目录走离线验收，不启动网络请求、不保存资料。
"""
from __future__ import annotations

import os
import sys
import tempfile
import time
import tkinter as tk
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

from crawler.ui.preparation import Preparation  # noqa: E402

FIXTURE = """defaults: {}
sites:
  demo:
    name: 工位预览（离线示例）
    start_urls: ["https://example.invalid/"]
    list: {container: article, fields: {title: h1}}
    output: data/notes
"""


def preview(workspace: Path, smoke=False, *, still=False, plain=False, replay=False) -> int:
    started = time.perf_counter()
    from crawler.config import load_config
    from crawler.ui.app import CrawlerApp, _enable_dpi_awareness
    from crawler.ui.settings import Settings
    from crawler.ui import effects
    from crawler.ui.phase import MotionChoice, PhaseStation, system_allows_motion
    from crawler.ui.station import Station
    from crawler.ui.theme import style_window

    previous = Path.cwd()
    _enable_dpi_awareness()
    root = tk.Tk()
    root.withdraw()
    app = None
    reduced = still or not (system_allows_motion() and effects.enabled() and MotionChoice(workspace).enabled)
    ready = Preparation(root, started, not (smoke or plain), still=reduced)
    try:
        ready.step("正在读取本地配置", 0)
        workspace.mkdir(parents=True, exist_ok=True)
        path = workspace / "sites.yaml"
        if not path.exists():
            with path.open("x", encoding="utf-8") as f:
                f.write(FIXTURE)
        config = load_config(path)
        os.chdir(workspace)
        ready.step("正在初始化采集工具", 1)
        style_window(root)
        width = max(960, min(1220, root.winfo_screenwidth()-100))
        height = max(640, min(830, root.winfo_screenheight()-116))
        settings = Settings(api_enabled=False, update_url="", site="demo",
                            geometry=f"{width}x{height}", zoomed=False)
        app = CrawlerApp(root, workspace, path, config, bundled_dir=PROJECT, settings=settings)
        ready.step("正在准备资料浏览器", 2)
        if not (plain or replay):
            app.install_navigator(still=still or smoke)
        app.show_discovery()
        ready.step("正在排版本地资料", 3)
        if plain:
            Station(app.browser)
        elif replay:
            PhaseStation(app.browser, workspace=workspace, still=still, replay=True)
        if smoke:
            from crawler.ui.app import _verify_navigator
            return 0 if _verify_navigator(app) else 3
        ready.close()
        root.deiconify()
        root.mainloop()
        return 0
    finally:
        ready.close()
        if app is not None:
            app.shutdown()
        try:
            root.destroy()
        except tk.TclError:
            pass
        os.chdir(previous)


def main():
    if sys.argv[1:] == ["--smoke"]:
        with tempfile.TemporaryDirectory(prefix="xunju-preview-") as temp:
            return preview(Path(temp), smoke=True)
    if set(sys.argv[1:]) - {"--still", "--plain", "--replay"}:
        raise SystemExit("只接受 --smoke 或 --still / --plain / --replay 参数。")
    return preview(PROJECT / ".tmp" / "terminal-20261214" / "preview-data",
                   still="--still" in sys.argv, plain="--plain" in sys.argv, replay="--replay" in sys.argv)


if __name__ == "__main__":
    raise SystemExit(main())
