"""统一启动入口：默认开图形界面，带 `--cli` 时走命令行。

源码运行时：`python launcher_gui.py` / `python launcher_gui.py --cli list`
打包后：     `WebCrawler.exe`（双击，无控制台窗口）
             `STARRY.exe --cli list`（命令行，参数与 `python -m crawler` 一致）

打包使用 console 子系统 + `--hide-console hide-early`：双击时由 bootloader
隐藏自己新开的控制台，从命令行启动时则保留父窗口，输出与退出码都正常。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path


def _resolve_base_dir() -> Path:
    """成品目录 / 源码目录。"""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def _show_console() -> None:
    """`--cli` 从资源管理器启动时，控制台已被 bootloader 隐藏，这里重新显示。"""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.windll.kernel32
        user32 = ctypes.windll.user32
        kernel32.GetConsoleWindow.restype = wintypes.HWND
        user32.IsWindowVisible.argtypes = [wintypes.HWND]
        user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        hwnd = kernel32.GetConsoleWindow()
        if hwnd and not user32.IsWindowVisible(hwnd):
            user32.ShowWindow(hwnd, 5)  # SW_SHOW
    except Exception:  # noqa: BLE001 - 显示失败也不影响命令行本身
        pass


def _close_splash() -> None:
    """命令行模式不需要启动图，尽早关掉。

    没打包启动图时（例如 CI 上没有主题素材、构建时跳过了 --splash），
    ``pyi_splash`` 会在 import 阶段往 stderr 打一段报错；先看环境变量再导入，
    避免命令行输出被噪音污染。
    """
    if not os.environ.get("_PYI_SPLASH_IPC"):
        return
    try:
        import pyi_splash  # type: ignore

        pyi_splash.close()
    except Exception:  # noqa: BLE001 - 源码运行时没有这个模块
        pass


def _has_config_arg(argv: list[str]) -> bool:
    return any(
        item in ("-c", "--config") or item.startswith("--config=")
        for item in argv
    )


def _cli_main(base_dir: Path, argv: list[str]) -> int:
    _show_console()
    _close_splash()
    # 没写 -c 时：优先当前目录的 config（计划任务的 WorkingDirectory），
    # 其次 exe 旁边的配置；首次运行且配置缺失时从内置资源复制
    if not _has_config_arg(argv) and argv not in (["--version"], ["--help"], ["-h"]):
        from crawler.paths import bundled_root, resolve_config

        cwd_config = Path.cwd() / "config" / "sites.yaml"
        if cwd_config.is_file():
            config_path = cwd_config
        else:
            try:
                config_path = resolve_config(base_dir, bundled_root())
            except FileNotFoundError:
                config_path = base_dir / "config" / "sites.yaml"
        argv = ["--config", str(config_path), *argv]
    from crawler.cli import main as cli_main

    return cli_main(argv)


def _apply_saved_preferences(base_dir: Path) -> None:
    """在载入 Tk 界面前应用磁盘偏好；不改写本机设置文件。"""
    from crawler.appearance import THEME_ENV, active_theme

    # GUI 只跟随本安装目录的设置，调试进程留下的环境值不能代替用户选择。
    os.environ.pop(THEME_ENV, None)
    try:
        raw = json.loads((base_dir / "settings.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return
    if not isinstance(raw, dict):
        return

    motion = str(raw.get("motion", "") or "")
    if motion == "off":
        os.environ.setdefault("CRAWLER_REDUCED_MOTION", "1")
    elif motion == "on":
        os.environ.setdefault("CRAWLER_FORCE_MOTION", "1")

    os.environ[THEME_ENV] = active_theme(raw.get("theme"))

    weight = str(raw.get("font_weight", "") or "").lower()
    if weight == "bold":
        os.environ.setdefault("CRAWLER_FONT_WEIGHT", "bold")


def _single_instance() -> bool:
    """Windows 命名互斥量：再次双击 exe 时把已开窗口叫到前台，而不是开第二个。"""
    if sys.platform != "win32":
        return True
    try:
        import ctypes

        from crawler import window_titles

        kernel32 = ctypes.windll.kernel32
        # 句柄不显式关闭，随进程退出释放；ERROR_ALREADY_EXISTS = 183
        kernel32.CreateMutexW.restype = ctypes.c_void_p
        _handle = kernel32.CreateMutexW(None, False, window_titles.MUTEX)
        if kernel32.GetLastError() != 183:
            return True
        find_window = ctypes.windll.user32.FindWindowW
        find_window.restype = ctypes.c_void_p
        hwnd = find_window(None, window_titles.BROWSER) or find_window(None, window_titles.COLLECTOR)
        if hwnd:
            hwnd = ctypes.c_void_p(hwnd)
            ctypes.windll.user32.ShowWindow(hwnd, 9)  # SW_RESTORE
            ctypes.windll.user32.SetForegroundWindow(hwnd)
        return False
    except Exception:  # noqa: BLE001 - 单实例检测失败时照常启动
        return True


def main() -> int:
    started = time.perf_counter()
    raw_args = sys.argv[1:]
    base_dir = _resolve_base_dir()
    sys.path.insert(0, str(base_dir))

    # 命令行模式：去掉 --cli，剩余参数原样交给 crawler.cli
    if "--cli" in raw_args:
        return _cli_main(base_dir, [arg for arg in raw_args if arg != "--cli"])

    # 只改变打包版 GUI 自身的工作目录；从其它安装处或任意 cwd 启动时，
    # 配置、.env、缓存和相对输出路径均留在这份工作区。CLI 保留调用方 cwd。
    if getattr(sys, "frozen", False):
        os.chdir(base_dir)

    # 图形模式：argparse 只解析内部参数，windowed 构建下不打印帮助
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--smoke", action="store_true", help="自检后自动退出")
    args, _unknown = parser.parse_known_args()

    host = base_dir / "StarryUI" / "Station.exe"
    if not getattr(sys, "frozen", False) and "--starry" in raw_args:
        host = base_dir / ".tmp" / "starry-preview" / "StarryUI" / "Station.exe"
        if not host.is_file():
            raise SystemExit("请先运行 python tools/starry_host.py")
    if not args.smoke and "--classic" not in raw_args and host.is_file():
        from crawler.starry import run
        try:
            code = run(base_dir, host, "--proof" in raw_args)
            if code == 0 or "--proof" in raw_args:
                return code
        except OSError:
            if "--proof" in raw_args:
                raise
    if not args.smoke and "--station-input" not in raw_args and not _single_instance():
        return 0

    if not args.smoke:
        _apply_saved_preferences(base_dir)

    from crawler.gui import main as gui_main

    return gui_main(base_dir=base_dir, smoke=args.smoke, started=started)


if __name__ == "__main__":
    sys.exit(main())
