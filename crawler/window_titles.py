"""Window titles shared by the desktop shell and its Windows single-instance check."""

from __future__ import annotations

import hashlib
import os
import sys
from pathlib import Path


def workspace_names(executable: str | None = None) -> tuple[str, str, str]:
    """不同目录互不抢窗。标题只显示不含路径名的本机工作区短标识。"""
    suffix, mutex = "", r"Local\Xunju_Glass_Source"
    if executable:
        home = os.path.normcase(str(Path(executable).resolve().parent))
        key = hashlib.sha256(os.fsencode(home)).hexdigest().upper()
        mutex = rf"Local\Xunju_Glass_{key}"
        prefix = " · 试用 " if Path(home).name == "寻据试用" else " · "
        suffix = prefix + key[:10]
    return mutex, "星 STARRY · 资料浏览器 | 晴册" + suffix, "星 STARRY · 通用采集 | 晴册" + suffix


MUTEX, BROWSER, COLLECTOR = workspace_names(sys.executable if getattr(sys, "frozen", False) else None)
