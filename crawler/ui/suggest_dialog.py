"""解析规则建议窗口：抓样例页 → 模型建议 → 真实页面校验 → 显示 YAML。"""

from __future__ import annotations

import queue
import threading
import tkinter as tk
from pathlib import Path

from ..config import ListRule, SiteConfig
from ..fetcher import Fetcher
from ..llm_client import suggest_selectors
from ..rule_suggest import format_yaml, outline_html, validate_suggestion
from .ai_tools import create_client
from .theme import (
    BG,
    BORDER,
    CARD,
    CARD_X,
    CARD_Y,
    DIALOG_X,
    DIALOG_Y,
    FAINT,
    FONT_SMALL,
    INPUT_BG,
    MUTED,
    TEXT,
    style_window,
)
from .widgets import card, ghost_button, link_button, scrollbar, section_label
from .workers import start_worker


class SuggestDialog(tk.Toplevel):
    """只给建议、不自动改配置；校验不通过时不会生成片段。"""

    def __init__(self, master: tk.Misc, base_dir: str | Path, *, site=None, settings=None) -> None:
        super().__init__(master)
        self.base_dir = Path(base_dir)
        self.site = site
        self.settings = settings
        self._busy = False
        self._thread = None
        self._after_id = None
        self._queue: "queue.Queue[tuple]" = queue.Queue()
        self._snippet = ""

        self.title("解析规则建议")
        self.configure(bg=BG)
        self.geometry("900x620")
        self.minsize(760, 480)
        self.transient(master.winfo_toplevel())
        self.grab_set()
        style_window(self)
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.bind("<Destroy>", self._on_destroy)

        outer = tk.Frame(self, bg=BG, padx=DIALOG_X, pady=DIALOG_Y)
        outer.pack(fill="both", expand=True)
        wrap = card(outer)
        wrap.pack(fill="both", expand=True)
        shell = tk.Frame(wrap, bg=CARD)
        shell.pack(fill="both", expand=True, padx=CARD_X, pady=CARD_Y)

        head = tk.Frame(shell, bg=CARD)
        head.pack(fill="x")
        section_label(head, "解析规则建议", "SUGGEST").pack(side="left")
        link_button(head, "说明", self._show_help).pack(side="right")

        default_url = ""
        if self.site is not None and "{" not in self.site.entry_url:
            default_url = self.site.entry_url
        self._url_var = tk.StringVar(value=default_url)
        self._key_var = tk.StringVar(
            value=(self.site.key if self.site is not None else "new_site")
        )
        self._name_var = tk.StringVar(
            value=(self.site.name if self.site is not None else "")
        )
        self._max_var = tk.StringVar(value="12000")
        self._status_var = tk.StringVar(value="给一个样例页地址；只建议，不改配置。")

        url_row = tk.Frame(shell, bg=CARD)
        url_row.pack(fill="x", pady=(8, 0))
        tk.Label(url_row, text="样例页", bg=CARD, fg=MUTED, font=FONT_SMALL).pack(side="left")
        self._url_entry = self._entry(url_row, self._url_var)
        self._url_entry.pack(side="left", fill="x", expand=True, padx=(8, 8))

        option_row = tk.Frame(shell, bg=CARD)
        option_row.pack(fill="x", pady=(8, 0))
        tk.Label(option_row, text="站点 key", bg=CARD, fg=MUTED, font=FONT_SMALL).pack(side="left")
        self._key_entry = self._entry(option_row, self._key_var, width=16)
        self._key_entry.pack(side="left", padx=(8, 16))
        tk.Label(option_row, text="名称", bg=CARD, fg=MUTED, font=FONT_SMALL).pack(side="left")
        self._name_entry = self._entry(option_row, self._name_var, width=18)
        self._name_entry.pack(side="left", padx=(8, 16))
        tk.Label(option_row, text="骨架上限", bg=CARD, fg=MUTED, font=FONT_SMALL).pack(side="left")
        self._max_entry = self._entry(option_row, self._max_var, width=7)
        self._max_entry.pack(side="left", padx=(8, 8))
        self._run_btn = ghost_button(option_row, "生成建议", self._start)
        self._run_btn.pack(side="right")

        tk.Label(
            shell,
            textvariable=self._status_var,
            bg=CARD,
            fg=FAINT,
            font=FONT_SMALL,
            anchor="w",
        ).pack(fill="x", pady=(8, 4))

        body = tk.Frame(shell, bg=CARD)
        body.pack(fill="both", expand=True)
        self._text = tk.Text(
            body,
            bg=INPUT_BG,
            fg=TEXT,
            insertbackground=TEXT,
            selectbackground=BORDER,
            relief="flat",
            wrap="none",
            font=FONT_SMALL,
            padx=10,
            pady=8,
        )
        self._text.pack(side="left", fill="both", expand=True)
        bar = scrollbar(body, self._text.yview)
        bar.pack(side="right", fill="y")
        self._text.configure(yscrollcommand=bar.set)
        self._text.configure(state="disabled")

        actions = tk.Frame(shell, bg=CARD)
        actions.pack(fill="x", pady=(6, 0))
        link_button(actions, "复制 YAML", self._copy).pack(side="right")

        self._url_entry.bind("<Return>", lambda _event: self._start())
        self._url_entry.focus_set()
        self._poll()

    def _entry(self, parent: tk.Misc, variable: tk.StringVar, width: int = 0) -> tk.Entry:
        entry = tk.Entry(
            parent,
            textvariable=variable,
            bg=INPUT_BG,
            fg=TEXT,
            insertbackground=TEXT,
            relief="flat",
            font=FONT_SMALL,
        )
        if width:
            entry.configure(width=width)
        return entry

    def _show_help(self) -> None:
        self._status_var.set(
            "只发送页面的标签 / id / class 骨架，不发整页正文；"
            "模型给的选择器会在当前页面重新跑一遍，命中 0 条时不生成片段。"
        )

    def _start(self) -> None:
        if self._busy:
            return
        url = self._url_var.get().strip()
        if not url.startswith(("http://", "https://")):
            self._status_var.set("需要一个 http(s) 样例页地址。")
            return
        if "{" in url:
            self._status_var.set("样例地址里还有占位符，请给一个具体页面。")
            return
        try:
            max_chars = max(2000, int(self._max_var.get().strip() or "12000"))
        except ValueError:
            max_chars = 12000
            self._max_var.set("12000")
        self._busy = True
        self._run_btn.configure(state="disabled")
        self._status_var.set("正在抓取页面并请求模型…")
        self._clear()
        self._thread = threading.Thread(
            target=self._worker,
            args=(url, self._key_var.get().strip() or "new_site",
                  self._name_var.get().strip(), max_chars),
            daemon=True,
        )
        start_worker(self._thread)
        self._schedule(50)

    def _schedule(self, delay: int) -> None:
        self._after_id = self.after(delay, self._poll)

    def _on_destroy(self, event) -> None:
        if event.widget is not self:
            return
        if self._after_id is not None:
            try:
                self.after_cancel(self._after_id)
            except tk.TclError:
                pass
            self._after_id = None

    def _on_close(self) -> None:
        if self._busy:
            self._status_var.set("正在生成建议，完成后再关闭窗口。")
            return
        self.destroy()

    def _worker(self, url: str, key: str, name: str, max_chars: int) -> None:
        client = None
        fetch_site = self.site
        if fetch_site is None:
            fetch_site = SiteConfig(
                key="suggest",
                name="suggest",
                start_urls=[url],
                list_rule=ListRule.parse(
                    {"container": "body", "fields": {"title": "title"}}, "suggest"
                ),
                output="data/suggest",
            )
        try:
            with Fetcher(fetch_site) as fetcher:
                response = fetcher.get(url)
            outline = outline_html(response.text, max_chars=max_chars)
            context = ""
            if self.site is not None:
                context = f"站点 {self.site.name}（{self.site.key}）"
                if self.site.list_rule.fields:
                    context += (
                        f"；现有容器 {self.site.list_rule.container}"
                        f"；现有字段 {', '.join(self.site.list_rule.fields)}"
                    )
            client = create_client(self.settings, base_dir=self.base_dir)
            suggestion = suggest_selectors(client, outline, context=context)
            if suggestion is None:
                raise RuntimeError("模型没有返回可用的建议")
            final_url = response.url or url
            report = validate_suggestion(
                response.text, suggestion, final_url, url=url, show=3
            )
            snippet = format_yaml(key, final_url, report, name=name)
            self._queue.put(("ok", snippet, report, final_url, len(outline)))
        except Exception as exc:  # noqa: BLE001 - 错误显示在窗口里
            self._queue.put(("error", str(exc)))
        finally:
            if client is not None:
                client.close()

    def _poll(self) -> None:
        self._after_id = None
        try:
            if not self.winfo_exists():
                return
        except tk.TclError:
            return
        try:
            message = self._queue.get_nowait()
        except queue.Empty:
            if self._busy:
                self._schedule(100)
            return
        self._busy = False
        self._run_btn.configure(state="normal")
        if message[0] == "error":
            self._status_var.set(f"生成失败：{message[1]}")
            return
        _, snippet, report, final_url, outline_chars = message
        self._snippet = snippet
        if report.error:
            self._status_var.set(f"页面：{final_url} · 校验未通过：{report.error}")
        else:
            self._status_var.set(
                f"页面：{final_url} · 骨架 {outline_chars} 字符 · "
                f"容器命中 {report.hits} 条"
            )
        self._render(snippet, report)

    def _render(self, snippet: str, report) -> None:
        self._text.configure(state="normal")
        self._text.delete("1.0", "end")
        if not report.error:
            self._text.insert("end", f"命中 {report.hits} 条；字段填充：\n")
            for name, filled in report.fill.items():
                self._text.insert("end", f"  {name}: {filled}/{report.hits}\n")
            if report.next_rule:
                self._text.insert(
                    "end",
                    f"下一页：{report.next_rule['selector']} → "
                    f"{report.next_url or '未解析到链接'}\n",
                )
            for item in report.rejected:
                self._text.insert("end", f"已忽略：{item}\n")
            self._text.insert("end", "\n" + snippet)
        else:
            self._text.insert("end", f"校验未通过：{report.error}\n")
        self._text.configure(state="disabled")

    def _clear(self) -> None:
        self._text.configure(state="normal")
        self._text.delete("1.0", "end")
        self._text.configure(state="disabled")

    def _copy(self) -> None:
        if not self._snippet:
            self._status_var.set("还没有可复制的 YAML。")
            return
        self.clipboard_clear()
        self.clipboard_append(self._snippet)
        self._status_var.set("YAML 已复制到剪贴板。")
