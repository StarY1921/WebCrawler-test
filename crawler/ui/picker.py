"""页面点选选择器：打开真实浏览器，点哪个元素就生成对应的 CSS 选择器。

为什么不用「抓 HTML 再在本地猜」：点选要求页面按真实样式渲染、点击能被拦截、
生成的选择器还要能在原页面上验证唯一性，浏览器 DevTools 协议一次把这些都解决了。
浏览器优先用系统已装的 Edge，不必再下载 Chromium。

线程模型：浏览器会话整个跑在后台线程，主线程只通过 queue 收结果——和抓取线程
的约定一致。
"""

from __future__ import annotations

import queue
import threading
import tkinter as tk
from tkinter import messagebox
from typing import Callable

from .theme import (
    BG,
    CARD,
    DIALOG_X,
    DIALOG_Y,
    FAINT,
    FONT_MONO,
    FONT_SMALL,
    GAP,
    MONO,
    MUTED,
    TEXT,
    style_window,
)
from .widgets import card, primary_button, secondary_button, section_label
from .motion import animate_window
from .workers import start_worker

from ..page_picker import PickResult, PickerError, run_picker, _decode_binding, DEFAULT_TIMEOUT


class PickerDialog(tk.Toplevel):
    """点选会话的浮窗：说明操作、实时显示选择器，关掉它即结束浏览器会话。"""

    def __init__(
        self,
        master: tk.Misc,
        *,
        url: str,
        container: str,
        on_pick: Callable[[PickResult], None],
        title: str = "点选选择器",
        note: str = "",
        mode: str = "unique",
    ) -> None:
        super().__init__(master)
        self.on_pick = on_pick
        self.url = url
        self.container = container
        self.note = note
        self.mode = mode
        self.queue: "queue.Queue[tuple]" = queue.Queue()
        self.cancel_event = threading.Event()
        self._closed = False

        self.title(title)
        self.configure(bg=BG)
        self.geometry("520x248")
        self.resizable(False, False)
        self.transient(master.winfo_toplevel())
        self.grab_set()
        style_window(self)

        outer = tk.Frame(self, bg=BG)
        outer.pack(fill="both", expand=True, padx=DIALOG_X, pady=DIALOG_Y)

        wrap = card(outer)
        wrap.pack(fill="both", expand=True)
        inner = tk.Frame(wrap, bg=CARD)
        inner.pack(fill="both", expand=True, padx=16, pady=14)

        section_label(inner, "在浏览器里点选", "PICKER").pack(anchor="w")
        tk.Label(
            inner,
            text="把鼠标移到要抓的元素上，点击就生成 CSS 选择器并填回表单。",
            font=FONT_SMALL,
            fg=TEXT,
            bg=CARD,
            anchor="w",
            wraplength=440,
            justify="left",
        ).pack(fill="x", pady=(8, 2))
        tk.Label(
            inner,
            text=(
                self.note
                or (
                    "容器请点列表里任意一条：会保留所有条目共有的写法。"
                    if mode == "pattern"
                    else (
                        "列表字段会生成相对容器的短选择器；也可以继续点别的元素换一个。"
                        if container
                        else "当前没有容器选择器，这次生成的是全页选择器。"
                    )
                )
            ),
            font=FONT_SMALL,
            fg=FAINT,
            bg=CARD,
            anchor="w",
            wraplength=440,
            justify="left",
        ).pack(fill="x")

        self.status_var = tk.StringVar(value="正在启动浏览器…")
        tk.Label(
            inner,
            textvariable=self.status_var,
            font=FONT_SMALL,
            fg=MUTED,
            bg=CARD,
            anchor="w",
            wraplength=440,
            justify="left",
        ).pack(fill="x", pady=(10, 0))

        self.result_var = tk.StringVar(value="")
        tk.Label(
            inner,
            textvariable=self.result_var,
            font=FONT_MONO,
            fg=TEXT,
            bg=CARD,
            anchor="w",
            wraplength=440,
            justify="left",
        ).pack(fill="x", pady=(6, 0))

        buttons = tk.Frame(outer, bg=BG)
        buttons.pack(fill="x", pady=(GAP, 0))
        primary_button(buttons, "完成", self._finish).pack(side="right")
        secondary_button(buttons, "取消", self._finish).pack(side="right", padx=(0, 8))

        self.protocol("WM_DELETE_WINDOW", self._finish)
        self.bind("<Escape>", lambda _e: self._finish())
        self.after(30, self._center)
        animate_window(self)
        self.after(120, self._poll)

        start_worker(threading.Thread(target=self._worker, daemon=True))

    # ----- 后台线程 -----

    def _worker(self) -> None:
        try:
            run_picker(
                self.url,
                self.container,
                self.queue,
                self.cancel_event,
                mode=self.mode,
            )
        except PickerError as exc:
            self.queue.put(("error", str(exc)))
        except Exception as exc:  # noqa: BLE001 - 未预期错误也要显示出来
            self.queue.put(("error", f"点选出错：{exc}"))

    # ----- 界面线程 -----

    def _poll(self) -> None:
        if self._closed:
            return
        try:
            kind, payload = self.queue.get_nowait()
        except queue.Empty:
            self.after(120, self._poll)
            return

        if kind == "ready":
            self.status_var.set("浏览器已打开，点击页面上的元素即可")
        elif kind == "pick":
            self._apply(payload)
        elif kind == "cancel_button":
            self._finish()
            return
        elif kind == "closed":
            self._finish()
            return
        elif kind == "timeout":
            self.status_var.set("点选超时，已关闭浏览器")
            self.after(900, self._finish)
            return
        elif kind == "error":
            messagebox.showerror("无法点选", str(payload), parent=self)
            self._finish()
            return

        self.after(120, self._poll)

    def _apply(self, payload: dict) -> None:
        if not isinstance(payload, dict):
            return
        if payload.get("in_iframe"):
            self.status_var.set("iframe 里的元素暂不支持，请在主页面点选")
            return
        if payload.get("warning") == "no_pattern":
            self.status_var.set("没找到重复结构：点列表里的整条数据，别点空白处")
            return
        selector = str(payload.get("selector") or "").strip()
        if not selector:
            self.status_var.set("没识别出选择器，换个元素再试")
            return
        result = PickResult(
            selector=selector,
            absolute=str(payload.get("absolute") or ""),
            relative=str(payload.get("relative") or ""),
            count=int(payload.get("count") or 0),
            tag=str(payload.get("tag") or ""),
            sample=str(payload.get("sample") or ""),
        )
        self.on_pick(result)
        self.result_var.set(result.selector)
        parts = [f"命中 {result.count} 处"]
        if result.sample:
            parts.append(f"样例：{result.sample}")
        if result.absolute and result.absolute != result.selector:
            parts.append(f"全页写法：{result.absolute}")
        self.status_var.set("已填回表单 · " + " · ".join(parts))

    def _finish(self) -> None:
        if self._closed:
            return
        self._closed = True
        self.cancel_event.set()
        try:
            self.grab_release()
        except tk.TclError:
            pass
        self.destroy()

    def _center(self) -> None:
        try:
            self.update_idletasks()
            w, h = self.winfo_width(), self.winfo_height()
            sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
            self.geometry(f"+{(sw - w) // 2}+{(sh - h) // 3}")
        except tk.TclError:
            pass
