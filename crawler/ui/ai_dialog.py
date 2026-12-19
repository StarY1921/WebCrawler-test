"""AI 能力总览：把散落的 AI 入口和当前连接配置收在一处。

窗口只做三件事：显示当前生效的模型配置、测试连接、打开各个 AI 功能。
真正的抓取、检索、去重、规则建议仍由现有窗口与内核完成。
"""

from __future__ import annotations

import queue
import threading
import tkinter as tk
from pathlib import Path
from typing import Callable, Optional

from .ai_tools import ai_status, probe_llm
from .theme import (
    BG,
    CARD,
    CARD_2,
    CARD_X,
    CARD_Y,
    DIALOG_X,
    DIALOG_Y,
    ERROR,
    FAINT,
    FONT_BOLD,
    FONT_CODE,
    FONT_SMALL,
    MUTED,
    OK,
    TEXT,
    style_window,
)
from .widgets import card, ghost_button, hairline, link_button, section_label
from .workers import start_worker


class AiWindow(tk.Toplevel):
    """「AI 能力」窗口：状态卡 + 五个功能入口。"""

    WIDTH = 760
    HEIGHT = 640

    def __init__(
        self,
        master: tk.Misc,
        base_dir: str | Path,
        *,
        settings=None,
        on_settings: Optional[Callable[[], None]] = None,
        on_edit_site: Optional[Callable[[], None]] = None,
        on_expand: Optional[Callable[[], None]] = None,
        on_search: Optional[Callable[[], None]] = None,
        on_dedupe: Optional[Callable[[], None]] = None,
        on_suggest: Optional[Callable[[], None]] = None,
    ) -> None:
        super().__init__(master)
        self.base_dir = Path(base_dir)
        self.settings = settings
        self._on_settings = on_settings
        self._callbacks = {
            "edit": on_edit_site,
            "expand": on_expand,
            "search": on_search,
            "dedupe": on_dedupe,
            "suggest": on_suggest,
        }
        self._queue: "queue.Queue[tuple]" = queue.Queue()

        self.title("AI 能力")
        self.configure(bg=BG)
        self.resizable(True, True)
        self.minsize(660, 520)
        self._center()
        self.transient(master.winfo_toplevel())
        style_window(self)
        self.bind("<Escape>", lambda _event: self.destroy())

        outer = tk.Frame(self, bg=BG, padx=DIALOG_X, pady=DIALOG_Y)
        outer.pack(fill="both", expand=True)
        wrap = card(outer)
        wrap.pack(fill="both", expand=True)
        shell = tk.Frame(wrap, bg=CARD)
        shell.pack(fill="both", expand=True, padx=CARD_X, pady=CARD_Y)

        self._build_header(shell)
        self._build_status(shell)
        self._build_features(shell)
        self._build_footer(shell)

    # ------------------------------------------------------------------

    def _center(self) -> None:
        screen_w = self.winfo_screenwidth()
        screen_h = self.winfo_screenheight()
        width = min(self.WIDTH, max(660, screen_w - 80))
        height = min(self.HEIGHT, max(520, screen_h - 100))
        x = max(0, (screen_w - width) // 2)
        y = max(0, (screen_h - height) // 3)
        self.geometry(f"{width}x{height}+{x}+{y}")

    def _build_header(self, parent: tk.Frame) -> None:
        head = tk.Frame(parent, bg=CARD)
        head.pack(fill="x")
        section_label(head, "AI 能力", "OPTIONAL").pack(side="left")
        link_button(head, "打开设置", self._open_settings).pack(side="right")

        tk.Label(
            parent,
            text="AI 是可选的增强层：抓取、解析、落盘不依赖它。"
            "连接方式选「自动」时读 .env；选「本地模型」或「在线 API」时以设置面板为准。",
            font=FONT_SMALL,
            fg=MUTED,
            bg=CARD,
            anchor="w",
            justify="left",
            wraplength=620,
        ).pack(fill="x", pady=(8, 10))

    def _build_status(self, parent: tk.Frame) -> None:
        info = ai_status(self.settings, base_dir=self.base_dir)
        panel = tk.Frame(parent, bg=CARD_2, padx=14, pady=12)
        panel.pack(fill="x")

        state = "已启用" if info.get("enabled") else "未启用"
        if info.get("enabled") and info.get("allow_content"):
            state += " · 允许发送正文"
        profile = "本地模型" if info.get("profile") == "local" else "在线 API"
        rows = (
            ("状态", state),
            ("连接", f"{profile}（{info.get('profile')}）"),
            ("接口", str(info.get("base_url", ""))),
            ("模型", str(info.get("model", ""))),
            ("来源", str(info.get("source", ""))),
        )
        for index, (label, value) in enumerate(rows):
            row = tk.Frame(panel, bg=CARD_2)
            row.pack(fill="x", pady=(0, 3 if index < len(rows) - 1 else 0))
            tk.Label(
                row, text=label, font=FONT_CODE, fg=FAINT, bg=CARD_2, width=6,
                anchor="w",
            ).pack(side="left")
            tk.Label(
                row, text=value, font=FONT_SMALL, fg=TEXT, bg=CARD_2,
                anchor="w", justify="left", wraplength=560,
            ).pack(side="left", fill="x", expand=True)

        actions = tk.Frame(parent, bg=CARD)
        actions.pack(fill="x", pady=(8, 0))
        self._test_var = tk.StringVar(
            value="点「测试连接」只读一次 /models，不发送提示词、不消耗 token。"
        )
        self._test_label = tk.Label(
            actions,
            textvariable=self._test_var,
            font=FONT_SMALL,
            fg=FAINT,
            bg=CARD,
            anchor="w",
            justify="left",
            wraplength=520,
        )
        self._test_label.pack(side="left", fill="x", expand=True)
        ghost_button(actions, "测试连接", self._test).pack(side="right")

    def _build_features(self, parent: tk.Frame) -> None:
        hairline(parent).pack(fill="x", pady=(12, 10))
        tk.Label(
            parent, text="可以做什么", font=FONT_CODE, fg=FAINT, bg=CARD
        ).pack(anchor="w", pady=(0, 6))

        features = (
            (
                "edit",
                "抓取时增强",
                "站点 YAML 的 llm: 里声明 extract / classify / score，抓取时自动补列或过滤；"
                "详情页合并后还会补齐缺失字段。",
                "编辑站点",
            ),
            (
                "expand",
                "关键词扩展",
                "勾选关键词行的「AI 扩展」：原词优先，模型补充同义查询，逐个抓取并合并统计。",
                "勾选并回采集",
            ),
            (
                "search",
                "本地检索",
                "对已有 CSV / JSONL 建本地 FTS5 索引；命令行可用 --llm-rerank 让模型重排前 N 条。",
                "打开检索",
            ),
            (
                "dedupe",
                "语义去重",
                "规则先按 bigram 相似度筛候选块，模型只复核块内；模型不可用时只保留精确重复。",
                "打开去重",
            ),
            (
                "suggest",
                "解析规则建议",
                "抓样例页压成 HTML 骨架，模型给出选择器，再用真实页面校验后输出 YAML。",
                "打开建议",
            ),
        )
        for key, title, desc, button in features:
            row = tk.Frame(parent, bg=CARD)
            row.pack(fill="x", pady=(0, 8))
            text = tk.Frame(row, bg=CARD)
            text.pack(side="left", fill="x", expand=True)
            tk.Label(
                text, text=title, font=FONT_BOLD, fg=TEXT, bg=CARD, anchor="w"
            ).pack(fill="x")
            tk.Label(
                text, text=desc, font=FONT_SMALL, fg=MUTED, bg=CARD,
                anchor="w", justify="left", wraplength=520,
            ).pack(fill="x")
            ghost_button(row, button, lambda k=key: self._run(k)).pack(side="right")

    def _build_footer(self, parent: tk.Frame) -> None:
        tk.Label(
            parent,
            text="命令行同样可用：run --llm / --llm-expand、llm-query、dedupe、suggest、"
            "search --llm-rerank。Ctrl+Shift+A 随时回到本窗口。",
            font=FONT_SMALL,
            fg=FAINT,
            bg=CARD,
            anchor="w",
            justify="left",
            wraplength=620,
        ).pack(side="bottom", fill="x", pady=(10, 0))

    # ------------------------------------------------------------------

    def _open_settings(self) -> None:
        if self._on_settings is not None:
            self._on_settings()

    def _run(self, key: str) -> None:
        callback = self._callbacks.get(key)
        if callback is None:
            self._test_var.set("当前窗口没有接入这个入口，请在主界面打开。")
            self._test_label.configure(fg=FAINT)
            return
        callback()

    def _test(self) -> None:
        self._test_var.set("正在连接…（本地模型可能需要几十秒启动）")
        self._test_label.configure(fg=FAINT)
        start_worker(threading.Thread(target=self._probe, daemon=True))
        self.after(300, self._poll)

    def _probe(self) -> None:
        try:
            ok, message = probe_llm(self.settings, base_dir=self.base_dir)
        except Exception as exc:  # noqa: BLE001 - 窗口里展示可读错误
            ok, message = False, f"连接失败：{exc}"
        self._queue.put((ok, message))

    def _poll(self) -> None:
        if not self.winfo_exists():
            return
        try:
            ok, message = self._queue.get_nowait()
        except queue.Empty:
            self.after(300, self._poll)
            return
        self._test_var.set(message)
        try:
            self._test_label.configure(fg=OK if ok else ERROR)
        except tk.TclError:
            pass
