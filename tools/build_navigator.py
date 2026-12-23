"""独立构建资料浏览器。仅写入新的 .tmp 子目录，不安装、不替换、不发布。

运行: .venv\\Scripts\\python.exe -B tools\\build_navigator.py
需已安装项目打包依赖，以及含公开样例的 Git 检出。配置只来自已审核的 Git 对象；
即使工作树有私人站点、密钥、历史或导出，也不复制这些目录。
"""
from __future__ import annotations

import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PUBLIC = (
    "LICENSE", "config/sites.yaml", "examples/sites.demo.yaml",
    "assets/app.png", "assets/app-48.png", "assets/app.ico", "assets/demo/quotes.html",
    "assets/fonts/ChakraPetch-SemiBold.ttf", "assets/fonts/Michroma-Regular.ttf",
    "assets/fonts/NOTICE.md", "assets/fonts/OFL-ChakraPetch.txt", "assets/fonts/OFL-Michroma.txt",
    "assets/mascot-48.png", "assets/mascot.png", "assets/theme/NOTICE.md",
    "assets/templates/bilibili_popular.yaml", "assets/templates/bilibili_search.yaml",
    "assets/templates/books.yaml", "assets/templates/github_search.yaml", "assets/templates/hn_algolia.yaml",
    "assets/templates/quotes.yaml", "assets/templates/quotes_xpath.yaml", "assets/templates/stackoverflow_search.yaml",
)
CONFIG_DIGEST = {
    "config/sites.yaml": "8d76021d70bd1b97cc773fb58528bf3b60d0ad923d527b59236ada809fa9d7a8",
    "examples/sites.demo.yaml": "6219a8986202f1b66aab410f7689647507447bfdcd7438021f411336a5442782",
}
EXCLUDE = (
    "setuptools", "pkg_resources", "distutils", "_distutils_hack", "doctest", "unittest", "pydoc",
    "test", "pytest", "pip", "wheel", "tkinter", "crawler.gui", "crawler.ui", "lxml.objectify", "lxml.isoschematron",
    "lxml.cssselect", "lxml.html.diff", "lxml.html._difflib", "lxml.html.clean",
)
NAME = "STARRY"


def public_source(target: Path) -> None:
    """素材逐个按清单从 Git 读取；不用 git archive 的工作区换行转换。"""
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    for name in PUBLIC:
        data = subprocess.check_output(["git", "show", f"{head}:{name}"], cwd=ROOT)
        if name in CONFIG_DIGEST and hashlib.sha256(data).hexdigest() != CONFIG_DIGEST[name]:
            raise RuntimeError(f"公开样例发生变化，请人工确认后再更新摘要：{name}")
        dest = target / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
    for source in sorted((ROOT / "crawler").rglob("*.py")):
        if not source.resolve().is_relative_to((ROOT / "crawler").resolve()) or source.is_symlink():
            raise RuntimeError("不打包指向其它位置的源文件")
        dest = target / source.relative_to(ROOT)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, dest)
    shutil.copyfile(ROOT / "launcher_gui.py", target / "launcher_gui.py")
    shutil.copyfile(ROOT / "starry" / "starry.ico", target / "index.ico")
    version = (ROOT / "version_gui.txt").read_text(encoding="utf-8-sig")
    # 只改该产物的说明，沿用维护者配置的产品版本。
    for prop, value in (
        ("FileDescription", "星 STARRY · 资料浏览器与采集工具"),
        ("InternalName", NAME), ("OriginalFilename", NAME + ".exe"), ("ProductName", "星 STARRY"),
    ):
        version = re.sub(
            rf"StringStruct\('{prop}',\s*'[^']*'\)",
            f"StringStruct('{prop}', '{value}')", version, count=1,
        )
    (target / "version_gui.txt").write_text(version, encoding="utf-8")


def build(label: str = "") -> Path:
    if sys.platform != "win32":
        raise SystemExit("需在 Windows 上构建 Windows 版本。")
    work = ROOT / ".tmp"
    if work.resolve().parent != ROOT or work.is_symlink():
        raise ValueError("临时根目录不在项目内。")
    work.mkdir(exist_ok=True)
    if label:
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", label):
            raise ValueError("请使用新的字母数字目录名。")
        target = work / label
        target.mkdir(exist_ok=False)
    else:
        target = Path(tempfile.mkdtemp(prefix="xunju-build-", dir=work))
    print("独立构建目录：", target, flush=True)
    public_source(target)
    command = [
        sys.executable, "-B", "-m", "PyInstaller", "--onedir", "--windowed",
        "--noupx", "--optimize", "1", "--name", NAME, "--icon", "index.ico", "--version-file", "version_gui.txt",
        "--add-data", "config;config", "--add-data", "examples;examples", "--add-data", "assets;assets",
    ]
    for item in EXCLUDE:
        command.extend(("--exclude-module", item))
    command.append("launcher_gui.py")
    env = os.environ.copy()
    env.pop("PYTHONPATH", None)
    env["PYINSTALLER_CONFIG_DIR"] = str(target / "cache")
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    with (target / "build.log").open("wb") as log:
        subprocess.run(command, cwd=target, env=env, stdout=log, stderr=subprocess.STDOUT, check=True)
    folder = target / "dist" / NAME
    shutil.copyfile(target / "LICENSE", folder / "LICENSE")
    if __package__:
        from .starry_host import build as build_host
    else:
        from starry_host import build as build_host
    build_host(folder / "StarryUI")
    exe = folder / f"{NAME}.exe"
    # A Low-integrity launcher cannot create Windows speech recognition contexts.
    # Only normalize the generated launcher, leaving WebView and user profiles alone.
    if os.name == "nt":
        label_result = subprocess.run(
            [str(Path(os.environ["SystemRoot"]) / "System32/icacls.exe"), str(exe), "/setintegritylevel", "Medium"],
            stdout=subprocess.DEVNULL)
        if label_result.returncode:
            print("警告：无法为构建副本设置普通完整性级别。部署时保留原入口权限，并核验系统语音识别。")
    print("待验收：", exe)
    print("EXE SHA-256", hashlib.sha256(exe.read_bytes()).hexdigest())
    print("目录字节数", sum(f.stat().st_size for f in folder.rglob("*") if f.is_file()))
    return exe


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--label", default="", help="可选的临时构建目录名；已有目录会拒绝覆盖。")
    build(parser.parse_args().label)
