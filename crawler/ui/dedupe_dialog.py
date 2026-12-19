"""语义去重窗口：规则预筛 + 可选模型复核，只出报告或另存 JSONL。"""

from __future__ import annotations

import json
import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog

from ..llm_client import (
    DedupeItem,
    DedupeResult,
    exact_groups,
    find_duplicate_groups,
)
from ..records import read_records, record_identity, record_text, record_title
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
    FONT,
    FONT_SMALL,
    INPUT_BG,
    MUTED,
    TEXT,
    style_window,
)
from .widgets import card, ghost_button, link_button, scrollbar, section_label
from .workers import start_worker


class DedupeDialog(tk.Toplevel):
    """选文件 → 规则分组 / 模型复核 → 看重复组 → 可选写出去重 JSONL。"""

    def __init__(self, master: tk.Misc, base_dir: str | Path, *, site=None, settings=None) -> None:
        super().__init__(master)
        self.base_dir = Path(base_dir)
        self.site = site
        self.settings = settings
        self._busy = False
        self._thread = None
        self._after_id = None
        self._queue: "queue.Queue[tuple]" = queue.Queue()
        self._records: dict[str, dict] = {}
        self._items: list[DedupeItem] = []

        self.title("语义去重")
        self.configure(bg=BG)
        self.geometry("900x600")
        self.minsize(760, 460)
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
        section_label(head, "语义去重", "DEDUPE").pack(side="left")
        link_button(head, "规则说明", self._show_help).pack(side="right")

        self._path_var = tk.StringVar(value=self._default_path())
        self._fields_var = tk.StringVar()
        self._threshold_var = tk.StringVar(value="0.45")
        self._no_llm_var = tk.BooleanVar(
            value=not bool(getattr(settings, "llm_enabled", False))
        )
        self._keep_var = tk.BooleanVar(value=False)
        self._status_var = tk.StringVar(value="选择文件；默认只出报告，不改原文件。")

        path_row = tk.Frame(shell, bg=CARD)
        path_row.pack(fill="x", pady=(8, 0))
        tk.Label(path_row, text="数据文件", bg=CARD, fg=MUTED, font=FONT_SMALL).pack(side="left")
        self._path_entry = self._entry(path_row, self._path_var)
        self._path_entry.pack(side="left", fill="x", expand=True, padx=(8, 8))
        link_button(path_row, "浏览", self._browse).pack(side="right")

        option_row = tk.Frame(shell, bg=CARD)
        option_row.pack(fill="x", pady=(8, 0))
        tk.Label(option_row, text="比较字段", bg=CARD, fg=MUTED, font=FONT_SMALL).pack(side="left")
        self._fields_entry = self._entry(option_row, self._fields_var, width=28)
        self._fields_entry.pack(side="left", padx=(8, 16))
        tk.Label(option_row, text="阈值", bg=CARD, fg=MUTED, font=FONT_SMALL).pack(side="left")
        self._threshold_entry = self._entry(option_row, self._threshold_var, width=6)
        self._threshold_entry.pack(side="left", padx=(8, 16))
        tk.Checkbutton(
            option_row,
            text="只做精确去重（不调用模型）",
            variable=self._no_llm_var,
            bg=CARD,
            fg=TEXT,
            activebackground=CARD,
            activeforeground=TEXT,
            selectcolor=INPUT_BG,
            font=FONT_SMALL,
        ).pack(side="left")
        self._run_btn = ghost_button(option_row, "开始去重", self._start)
        self._run_btn.pack(side="right")

        keep_row = tk.Frame(shell, bg=CARD)
        keep_row.pack(fill="x", pady=(8, 0))
        tk.Checkbutton(
            keep_row,
            text="同时写出删除重复后的 JSONL",
            variable=self._keep_var,
            bg=CARD,
            fg=TEXT,
            activebackground=CARD,
            activeforeground=TEXT,
            selectcolor=INPUT_BG,
            font=FONT_SMALL,
        ).pack(side="left")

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
            wrap="word",
            font=FONT_SMALL,
            padx=10,
            pady=8,
        )
        self._text.pack(side="left", fill="both", expand=True)
        bar = scrollbar(body, self._text.yview)
        bar.pack(side="right", fill="y")
        self._text.configure(yscrollcommand=bar.set)
        self._text.configure(state="disabled")
        self._text.tag_configure("title", font=FONT, foreground=TEXT)
        self._text.tag_configure("meta", foreground=MUTED)

        self._path_entry.bind("<Return>", lambda _event: self._run_btn.focus_set())
        self._poll()

    # ------------------------------------------------------------------
    # 布局 / 默认值
    # ------------------------------------------------------------------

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

    def _default_path(self) -> str:
        base = str(getattr(self.site, "output", "") or "").strip() if self.site else ""
        if base:
            for suffix in (".jsonl", ".csv"):
                candidate = self.base_dir / f"{base}{suffix}"
                if candidate.exists():
                    return str(candidate)
        return ""

    def _browse(self) -> None:
        filename = filedialog.askopenfilename(
            parent=self,
            title="选择已抓取的数据",
            filetypes=[("数据文件", "*.jsonl *.csv *.tsv"), ("所有文件", "*.*")],
        )
        if filename:
            self._path_var.set(filename)

    def _show_help(self) -> None:
        self._status_var.set(
            "先按文本归一化 + bigram 相似度筛候选块，再让模型复核；"
            "模型失败时只保留“归一化后完全相同”的重复，不误删。"
        )

    # ------------------------------------------------------------------
    # 执行
    # ------------------------------------------------------------------

    def _start(self) -> None:
        if self._busy:
            return
        path = Path(self._path_var.get().strip()).expanduser()
        if not self._path_var.get().strip() or path.is_dir():
            self._status_var.set("先选择一个 CSV / JSONL 数据文件。")
            return
        if not path.exists():
            self._status_var.set(f"文件不存在：{path}")
            return
        try:
            threshold = float(self._threshold_var.get().strip() or "0.45")
        except ValueError:
            threshold = 0.45
            self._threshold_var.set("0.45")
        fields = [
            item.strip()
            for item in self._fields_var.get().split(",")
            if item.strip()
        ]
        no_llm = bool(self._no_llm_var.get())
        keep = bool(self._keep_var.get())
        self._busy = True
        self._run_btn.configure(state="disabled")
        self._status_var.set("正在比较…")
        self._clear()
        self._thread = threading.Thread(
            target=self._worker,
            args=(path, fields, threshold, no_llm, keep),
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
            self._status_var.set("正在比较，完成后再关闭窗口。")
            return
        self.destroy()

    def _worker(
        self,
        path: Path,
        fields: list[str],
        threshold: float,
        no_llm: bool,
        keep: bool,
    ) -> None:
        client = None
        try:
            records = read_records(path)
            if not records:
                self._queue.put(("error", "文件里没有可比较的记录"))
                return
            items: list[DedupeItem] = []
            by_key: dict[str, dict] = {}
            for index, record in enumerate(records):
                key = record_identity(record, index)
                if key in by_key:
                    suffix = 2
                    while f"{key}-{suffix}" in by_key:
                        suffix += 1
                    key = f"{key}-{suffix}"
                by_key[key] = record
                items.append(
                    DedupeItem(
                        key=key,
                        text=record_text(record, fields, limit=1200),
                        title=record_title(record)[:200],
                    )
                )
            if no_llm:
                groups, _ = exact_groups(items)
                result = DedupeResult(groups=groups, exact=len(groups), checked=len(items))
            else:
                client = create_client(self.settings, base_dir=self.base_dir)
                result = find_duplicate_groups(client, items, threshold=threshold)
            keep_path = None
            if keep:
                keep_path = path.with_name(path.stem + ".dedup.jsonl")
                dropped = set()
                for group in result.groups:
                    dropped.update(group.keys[1:])
                with keep_path.open("w", encoding="utf-8") as handle:
                    for item in items:
                        if item.key in dropped:
                            continue
                        handle.write(
                            json.dumps(by_key.get(item.key, {}), ensure_ascii=False) + "\n"
                        )
            self._queue.put(("ok", result, path, keep_path))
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
            self._status_var.set(f"去重失败：{message[1]}")
            return
        _, result, path, keep_path = message
        self._status_var.set(
            f"重复组 {len(result.groups)} 个，可删 {result.duplicates} 条"
            + (f"；已写出 {keep_path.name}" if keep_path else "")
        )
        self._render(result, path)

    def _render(self, result, path: Path) -> None:
        self._clear()
        self._text.configure(state="normal")
        self._text.insert("end", f"文件：{path}\n\n", "meta")
        if not result.groups:
            self._text.insert(
                "end",
                "没有发现重复；可调低阈值或确认“比较字段”选对了。\n",
                "meta",
            )
        for number, group in enumerate(result.groups, start=1):
            self._text.insert("end", f"{number}. [{group.method}] ", "meta")
            self._text.insert("end", " | ".join(group.keys) + "\n", "title")
            if group.reason:
                self._text.insert("end", f"   {group.reason}\n", "meta")
            self._text.insert("end", "\n")
        self._text.configure(state="disabled")

    def _clear(self) -> None:
        self._text.configure(state="normal")
        self._text.delete("1.0", "end")
        self._text.configure(state="disabled")
