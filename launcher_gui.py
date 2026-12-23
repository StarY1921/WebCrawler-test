"""统一启动入口：默认开图形界面，带 `--cli` 时走命令行。

源码运行时：`python launcher_gui.py` / `python launcher_gui.py --cli list`
打包后：     `STARRY.exe`（双击，无控制台窗口）
             `STARRY.exe --cli list`（命令行，参数与 `python -m crawler` 一致）

桌面包使用 Windows 图形子系统。仅命令行入口连接父终端或重定向的管道。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path


def _resolve_base_dir() -> Path:
    """成品目录 / 源码目录。"""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def _gui_streams(home: Path) -> None:
    """Windowed PyInstaller sets the three standard streams to None."""
    if sys.stdin is None:
        sys.stdin = open(os.devnull, encoding="utf8")
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf8")
    if sys.stderr is None:
        try:
            log = home / "data" / "desktop.log"
            log.parent.mkdir(exist_ok=True)
            mode = "w" if log.exists() and log.stat().st_size > 1024**2 else "a"
            sys.stderr = log.open(mode, encoding="utf8", buffering=1)
        except OSError:
            sys.stderr = open(os.devnull, "w", encoding="utf8")


def _show_console() -> None:
    """Restore only CLI streams. Preserve pipes from the studio and scheduled jobs."""
    if sys.platform != "win32" or all(s is not None for s in (sys.stdin, sys.stdout, sys.stderr)):
        return
    import ctypes
    import msvcrt

    kernel = ctypes.windll.kernel32
    kernel.GetStdHandle.restype = ctypes.c_void_p
    kernel.GetFileType.argtypes = [ctypes.c_void_p]
    for name, number in (("stdin", -10), ("stdout", -11), ("stderr", -12)):
        handle = kernel.GetStdHandle(number)
        if handle and kernel.GetFileType(handle) in (1, 3):  # disk / pipe
            reading = name == "stdin"
            flags = os.O_RDONLY if reading else os.O_WRONLY
            fd = msvcrt.open_osfhandle(handle, flags | os.O_BINARY)
            setattr(sys, name, os.fdopen(fd, "r" if reading else "w", encoding="utf8", buffering=1))
    if sys.stdout is None or sys.stderr is None or sys.stdin is None:
        kernel.AttachConsole(-1)
        for name in ("stdin", "stdout", "stderr"):
            if getattr(sys, name) is not None:
                continue
            reading = name == "stdin"
            try:
                stream = open("CONIN$" if reading else "CONOUT$", "r" if reading else "w",
                              encoding="utf8", buffering=1)
            except OSError:
                stream = open(os.devnull, "r" if reading else "w", encoding="utf8")
            setattr(sys, name, stream)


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

    _gui_streams(base_dir)
    from crawler.starry import run
    host = base_dir / "StarryUI" / "Station.exe"
    if not getattr(sys, "frozen", False):
        host = base_dir / ".tmp" / "starry-preview" / "StarryUI" / "Station.exe"
    try:
        code = run(base_dir, host, "--proof" in raw_args, args.smoke)
    except OSError as exc:
        print(f"Desktop startup failed ({exc.errno})", file=sys.stderr)
        code = 4
    if code and not args.smoke and "--proof" not in raw_args and sys.platform == "win32":
        import ctypes
        ctypes.windll.user32.MessageBoxW(
            None, "请检查 StarryUI 文件夹和 WebView2 运行时。源码运行请先执行 python tools/starry_host.py。",
            "星 STARRY · 启动失败", 16)
    return code


if __name__ == "__main__":
    sys.exit(main())
