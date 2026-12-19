"""本地检索：离线示例、可选结果与单条详情。文件和索引操作交给内核。"""

from __future__ import annotations

import queue
import re
import threading
import tkinter as tk
from functools import partial
from pathlib import Path
from tkinter import filedialog, ttk
from tkinter.font import Font

from ..search import parse_query
from ..search_workspace import DEMO_QUERIES, FILE_TYPES, MAX_RESULTS, export_hits, field_text, search_local
from .sunset import dress_caption
from .theme import (
    ACCENT, ACCENT_SOFT_2, BG, BORDER, CARD, DIALOG_X, DIALOG_Y, ERROR,
    FONT, FONT_HEADING, FONT_SECTION, FONT_SMALL, INPUT_BG, MUTED,
    OK, PREVIEW_ODD, TEXT, style_window,
)
from .widgets import ghost_button, primary_button, scrollbar, secondary_button, section_label, soft_button
from .workers import start_worker


_FIELD_NAMES = {
    "city": "城市", "text": "正文", "tags": "标签", "author": "作者", "company": "公司",
    "date": "日期", "price": "价格", "desc": "简介", "description": "说明", "content": "内容",
}


def _worker(messages, operation) -> None:
    """只在队列里传普通数据，不在后台线程读写 Tk 对象。"""
    try:
        result = operation()
    except InterruptedError:
        messages.put(("stopped", None))
    except Exception as exc:
        messages.put(("error", str(exc)))
    else:
        messages.put(("ok", result))


def _progress(messages, count: int) -> None:
    messages.put(("progress", count))


class SearchDialog(tk.Toplevel):
    def __init__(self, master: tk.Misc, base_dir: str | Path, *, site=None) -> None:
        super().__init__(master)
        self.base_dir = Path(base_dir)
        self.site = site
        self._busy = self._demo_mode = self._closing = False
        self._thread = self._after_id = None
        self._queue = queue.Queue()
        self._cancel = threading.Event()
        self._hits = []
        self._path_var = tk.StringVar(self, value=self._default_path())
        self._query_var = tk.StringVar(self)
        self._limit_var = tk.StringVar(self, value="10")
        self._status_var = tk.StringVar(self)
        self.title("寻据 · 本地检索 | 工程终端")
        self.configure(bg=BG)
        self.geometry(f"{min(1080, self.winfo_screenwidth()-56)}x{min(720, self.winfo_screenheight()-100)}")
        self.minsize(760, 480)
        self.transient(master.winfo_toplevel())
        self.grab_set()
        dress_caption(self)
        style_window(self)
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.bind("<Destroy>", self._on_destroy)
        self.bind("<Escape>", lambda _e: self._on_close())
        self.bind("<Control-f>", lambda _e: self._query_entry.focus_set())
        outer = tk.Frame(self, bg=BG, padx=DIALOG_X, pady=DIALOG_Y)
        outer.pack(fill="both", expand=True)
        self._build_inputs(outer)
        self._build_results(outer)
        self._compact = None
        self.bind("<Configure>", self._fit_layout, add="+")
        for var in (self._query_var, self._limit_var):
            var.trace_add("write", self._invalidate)
        self._path_var.trace_add("write", self._source_changed)
        self._invalidate()
        self._query_entry.focus_set()

    def _build_inputs(self, outer):
        self._head = tk.Frame(outer, bg=BG)
        self._head.pack(fill="x", pady=(0, 12))
        section_label(self._head, "本地检索").pack(side="left")
        tk.Label(self._head, text="仅在本机处理，不上传文件", bg=BG, fg=MUTED, font=FONT_SMALL).pack(side="right")

        bar = self._bar = tk.Frame(outer, bg=CARD, padx=16, pady=12, highlightbackground=BORDER, highlightthickness=1)
        bar.pack(fill="x")
        bar.columnconfigure(1, weight=1)
        self._source_label = tk.Label(bar, text="文件", fg=MUTED, bg=CARD, font=FONT_HEADING)
        self._source_label.grid(row=0, column=0, sticky="w", padx=(0, 12))
        tk.Label(bar, text="关键词", fg=MUTED, bg=CARD, font=FONT_HEADING).grid(
            row=1, column=0, sticky="w", padx=(0, 12), pady=(10, 0)
        )
        self._path_entry = ttk.Entry(bar, textvariable=self._path_var, width=6, font=FONT_SMALL)
        self._path_entry.grid(row=0, column=1, sticky="ew")
        self._browse_btn = secondary_button(bar, "选择文件", self._browse)
        self._browse_btn.grid(row=0, column=2, padx=(12, 0), sticky="e")
        self._demo_btn = soft_button(bar, "试用示例", self._toggle_demo)
        self._demo_btn.grid(row=0, column=3, sticky="e", padx=(12, 0))
        self._query_entry = ttk.Entry(bar, textvariable=self._query_var, width=6, font=FONT)
        self._query_entry.grid(row=1, column=1, sticky="ew", pady=(10, 0))
        limit = tk.Frame(bar, bg=CARD)
        limit.grid(row=1, column=2, padx=(12, 0), pady=(10, 0), sticky="e")
        tk.Label(limit, text="最多", font=FONT_SMALL, fg=MUTED, bg=CARD).pack(side="left")
        self._limit_entry = ttk.Entry(limit, textvariable=self._limit_var, font=FONT_SMALL, width=4, justify="center")
        self._limit_entry.pack(side="left", padx=(6, 4))
        tk.Label(limit, text="条", font=FONT_SMALL, fg=MUTED, bg=CARD).pack(side="left")
        self._search_btn = primary_button(bar, "检索", self._submit)
        self._search_btn.grid(row=1, column=3, sticky="e", padx=(12, 0), pady=(10, 0))

        # 示例和文件共用来源行，切换时不让输入框、结果、停止按钮上下跳动。
        self._examples = tk.Frame(bar, bg=CARD)
        for query in DEMO_QUERIES:
            soft_button(self._examples, query, partial(self._demo, query)).pack(side="left", padx=(0, 6))
        self._query_entry.bind("<Down>", self._focus_results)
        self._path_entry.bind("<Return>", lambda _e: self._query_entry.focus_set())
        for widget in (self._query_entry, self._limit_entry):
            widget.bind("<Return>", lambda _e: self._start())

    def _build_results(self, outer):
        strip = self._strip = tk.Frame(outer, bg=BG)
        strip.pack(fill="x", pady=(10, 8))
        self._export_btn = soft_button(strip, "导出 CSV", self._export)
        self._copy_btn = ghost_button(strip, "复制当前", self._copy)
        self._status = tk.Label(strip, textvariable=self._status_var, bg=BG, anchor="w", font=FONT_SMALL,
                                width=1, pady=4)
        self._status.pack(fill="x", expand=True, side="left")

        body = self._body = tk.Frame(outer, bg=BG)
        body.pack(fill="both", expand=True)
        body.columnconfigure(0, weight=5, uniform="split")
        body.columnconfigure(1, weight=6, uniform="split")
        body.rowconfigure(0, weight=1)
        left = tk.Frame(body, bg=CARD, highlightthickness=1, highlightbackground=BORDER)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        self._font = Font(root=self, font=FONT_SMALL)
        self._style = ttk.Style(self)
        self._table_style = "Search.Preview.Treeview"
        self._style.configure(self._table_style, font=FONT_SMALL)
        self._style.configure(self._table_style + ".Heading", padding=(6, 6))
        self._tree = ttk.Treeview(left, columns=("rank", "title", "meta"), show="headings",
                                  height=3, selectmode="browse", style=self._table_style)
        for name, label, width, align in (
            ("rank", "#", 42, "center"), ("title", "标题", 120, "w"), ("meta", "来源", 104, "w")
        ):
            self._tree.column(name, width=width, minwidth=24, stretch=name == "title", anchor=align)
            self._tree.heading(name, text=label, anchor=align)
        # 子列伸缩会反向改变自身请求宽度；只监听独立的外层，不让 1 像素取整反复回流。
        self._list_layout = None
        body.bind("<Configure>", self._fit_list)
        self._tree.tag_configure("odd", background=PREVIEW_ODD)
        ybar = scrollbar(left, self._tree.yview)
        ybar.pack(side="right", fill="y")
        self._tree.configure(yscrollcommand=ybar.set)
        self._tree.pack(fill="both", expand=True)
        self._tree.bind("<<TreeviewSelect>>", self._show_selected)
        self._tree.bind("<Control-c>", lambda _e: self._copy())

        right = tk.Frame(body, bg=CARD, highlightthickness=1, highlightbackground=BORDER)
        right.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
        self._text = tk.Text(right, bg=CARD, fg=TEXT, insertbackground=TEXT, selectbackground=ACCENT_SOFT_2,
                             width=10, height=2, relief="flat", wrap="char", font=FONT, padx=18, pady=14,
                             spacing2=3, spacing3=3, state="disabled")
        ybar = scrollbar(right, self._text.yview)
        ybar.pack(side="right", fill="y")
        self._text.configure(yscrollcommand=ybar.set)
        self._text.pack(fill="both", expand=True)
        self._text.tag_configure("title", font=FONT_SECTION, spacing3=8)
        self._text.tag_configure("label", font=FONT_HEADING, foreground=MUTED)
        self._text.tag_configure("body", spacing1=12, spacing2=4, spacing3=12)
        self._text.tag_configure("source", font=FONT_SMALL, foreground=MUTED)
        self._text.tag_configure("hit", foreground=ACCENT, background=ACCENT_SOFT_2)

        self._empty = tk.Frame(body, bg=INPUT_BG, highlightthickness=1, highlightbackground=BORDER)
        center = self._empty_center = tk.Frame(self._empty, bg=INPUT_BG)
        center.place(relx=.5, rely=.5, anchor="center")
        icon = self._empty_icon = tk.Canvas(center, width=66, height=60, bg=INPUT_BG, highlightthickness=0)
        icon.pack(pady=(0, 12))
        icon.create_rectangle(7, 5, 44, 50, fill=CARD, outline=MUTED, width=2)
        for y in (16, 24, 32):
            icon.create_line(15, y, 35 if y < 32 else 24, y, fill=MUTED, width=2)
        icon.create_oval(30, 25, 54, 49, fill=INPUT_BG, outline=ACCENT, width=3)
        icon.create_line(51, 46, 61, 56, fill=ACCENT, width=3)
        self._empty_title = tk.Label(center, bg=INPUT_BG, fg=TEXT, font=FONT_SECTION)
        self._empty_title.pack()
        self._empty_note = tk.Label(center, bg=INPUT_BG, fg=MUTED, font=FONT_SMALL, wraplength=630)
        self._empty_note.pack(pady=(6, 0))

    def _fit_layout(self, event):
        if event.widget is not self:
            return
        compact = event.height < 560
        if compact == self._compact:
            return
        self._compact = compact
        if compact:
            self._head.pack_forget()
            self._empty_icon.pack_forget()
        else:
            self._head.pack(fill="x", pady=(0, 12), before=self._bar)
            self._empty_icon.pack(pady=(0, 12), before=self._empty_title)
        self._bar.configure(padx=10 if compact else 16, pady=8 if compact else 12)
        self._text.configure(padx=12 if compact else 18, pady=7 if compact else 16,
                             spacing3=1 if compact else 3)
        self._text.tag_configure("body", spacing1=5 if compact else 12, spacing3=5 if compact else 12)
        self._text.tag_configure("title", spacing3=3 if compact else 8)

    def _fit_list(self, event):
        # 使用实际字体高度而不是缩小字号。高度不足时把完整标题让给数据行。
        leading = self._font.metrics("linespace")
        headings = event.height >= 6 * leading + 72
        space = event.height - (leading + 18 if headings else 6)
        row = max(leading + 4, min(max(44, leading + 12), space // 5))
        show_meta = event.width * 5 // 11 - 6 >= self._font.measure("模" * 12) + 190
        layout = (row, headings, show_meta)
        if self._list_layout == layout:
            return
        self._list_layout = layout
        self._style.configure(self._table_style, rowheight=row)
        self._tree.configure(show="headings" if headings else "",
                             displaycolumns=("rank", "title", "meta") if show_meta else ("rank", "title"))

    def _focus_results(self, _event):
        if self._hits and not self._busy:
            self._tree.focus_set()
            return "break"

    def _default_path(self) -> str:
        base = str(getattr(self.site, "output", "") or "").strip()
        if base and not base.startswith(("\\\\", "//")):
            newest = -1
            path = ""
            for suffix in FILE_TYPES:
                candidate = self.base_dir / f"{base}{suffix}"
                try:
                    modified = candidate.stat().st_mtime_ns
                except OSError:
                    continue
                if modified > newest and candidate.is_file():
                    path = str(candidate)
                    newest = modified
            return path
        # 不替用户猜测整个 data 目录里哪一份私有资料是本次要看的。
        return ""

    def _browse(self):
        if self._busy:
            return
        filename = filedialog.askopenfilename(
            parent=self, title="选择已抓取的数据", filetypes=[("数据文件", "*.jsonl *.csv *.tsv *.json")]
        )
        if filename:
            self._path_var.set(filename)
            self._query_entry.focus_set()

    def _demo(self, query=DEMO_QUERIES[0]):
        if self._busy:
            return
        self._switch_source(True)
        self._query_var.set(query)
        self._limit_var.set("10")
        self._start()

    def _toggle_demo(self):
        if not self._demo_mode:
            self._demo()
        elif not self._busy:
            self._switch_source(False)
            self._query_var.set("")
            self._query_entry.focus_set()

    def _switch_source(self, demo):
        if self._demo_mode == demo:
            return
        self._demo_mode = demo
        if demo:
            self._demo_btn.configure(text="返回文件")
            self._path_entry.grid_remove()
            self._source_label.configure(text="示例")
            self._browse_btn.grid_remove()
            self._examples.grid(row=0, column=1, columnspan=2, sticky="w")
        else:
            self._demo_btn.configure(text="试用示例")
            self._source_label.configure(text="文件")
            self._examples.grid_remove()
            self._path_entry.grid()
            self._browse_btn.grid()

    def _source_changed(self, *_):
        self._switch_source(False)
        self._invalidate()

    def _invalidate(self, *_):
        if self._busy:
            self._stop()
            return
        if not self._demo_mode and not self._path_var.get().strip():
            self._empty_state("选择文件，或先试用示例", "支持 CSV、TSV、JSONL 和 JSON 数组。文件只在本机读取。")
            self._set_status("")
        else:
            self._empty_state("按回车检索", '用双引号查短语，减号排除词，字段名:值 缩小范围。')
            self._set_status("示例数据 · 不写入磁盘" if self._demo_mode else "仅在本机检索")

    def _submit(self):
        if self._busy:
            self._stop()
        else:
            self._start()

    def _start(self):
        if self._busy:
            return
        try:
            raw = self._path_var.get().strip()
            if not self._demo_mode and not raw:
                raise ValueError("请选择数据文件，或点击「试用示例」。")
            source = None if self._demo_mode else Path(raw).expanduser()
            query = self._query_var.get().strip()
            if not query:
                self._query_entry.focus_set()
                raise ValueError("请输入关键词。")
            limit = self._limit_var.get().strip()
            if not limit.isdecimal() or len(limit) > 4 or not 1 <= int(limit) <= MAX_RESULTS:
                raise ValueError(f"显示条数须为 1 到 {MAX_RESULTS} 的整数。")
        except (ValueError, RuntimeError) as exc:
            self._error(str(exc))
            return
        self._cancel = threading.Event()
        note = "正在读取虚构的课堂笔记。" if self._demo_mode else "首次检索会在原文件旁建立索引，原文件保持不变。"
        self._empty_state("正在检索", note)
        self._set_status("正在检索…", ACCENT)
        self._launch("search", partial(search_local, source, query, int(limit),
                                       cancel=self._cancel, progress=partial(_progress, self._queue)))

    def _launch(self, job, operation):
        self._job = job
        self._set_busy(True)
        self._thread = threading.Thread(target=_worker, args=(self._queue, operation), daemon=True)
        start_worker(self._thread)
        self._after_id = self.after(35, self._poll)

    def _set_busy(self, busy):
        self._busy = busy
        state = "disabled" if busy else "normal"
        for widget in (self._path_entry, self._query_entry, self._limit_entry, self._demo_btn, self._browse_btn,
                       *self._examples.winfo_children()):
            widget.configure(state=state)
        stopping = busy and self._job == "search"
        self._search_btn.configure(text="停止" if stopping else "检索", state="normal" if stopping else state)
        self._actions()

    def _actions(self):
        if self._hits:
            self._export_btn.pack(side="right")
            self._copy_btn.pack(side="right", padx=12)
        else:
            self._export_btn.pack_forget()
            self._copy_btn.pack_forget()
        enabled = bool(self._hits) and not self._busy
        self._copy_btn.configure(state="normal" if enabled and self._tree.selection() else "disabled")
        self._export_btn.configure(state="normal" if enabled else "disabled",
                                   text=f"导出 {len(self._hits)} 条 CSV" if self._hits else "导出 CSV")

    def _stop(self):
        if self._busy and self._job == "search":
            self._cancel.set()
            self._search_btn.configure(state="disabled")
            self._set_status("正在停止…")

    def _poll(self):
        self._after_id = None
        try:
            while True:
                kind, value = self._queue.get_nowait()
                if kind != "progress":
                    break
                if not self._cancel.is_set():
                    self._set_status(f"已索引 {value:,} 条…", ACCENT)
        except queue.Empty:
            self._after_id = self.after(70, self._poll)
            return
        if self._closing:
            self.destroy()
            return
        self._set_busy(False)
        if self._job == "export":
            if kind == "ok":
                self._set_status(f"已导出 {value} 条 · {self._export_name}", OK)
            else:
                self._set_status(f"导出失败：{value}", ERROR)
        elif kind == "stopped" or self._cancel.is_set():
            self._empty_state("检索已停止", "可以调整查询或选择其他文件，再次检索。")
            self._set_status("已停止检索")
        elif kind == "error":
            self._error(value)
        else:
            found, state = value
            relaxed = " · 已放宽为 OR" if found.relaxed else ""
            limited = f" · 显示前 {len(found.hits)} 条" if found.total > len(found.hits) else ""
            self._set_status(f"命中 {found.total:,} 条{limited} · {state}{relaxed}", TEXT)
            self._render(found.hits)

    def _set_status(self, text, color=MUTED):
        if text:
            self._strip.pack(fill="x", pady=(8, 8), before=self._body)
        else:
            self._strip.pack_forget()
        self._status_var.set(text)
        self._status.configure(fg=color)

    def _error(self, text):
        self._empty_state("暂时无法检索", "请检查上方提示，修改后按回车重试。")
        self._set_status(text, ERROR)

    def _empty_state(self, title, note):
        self._hits = []
        children = self._tree.get_children()
        if children:
            self._tree.delete(*children)
        self._text.configure(state="normal")
        self._text.delete("1.0", "end")
        self._text.insert("end", f"{title}\n{note}")
        self._text.configure(state="disabled")
        self._actions()
        self._empty_title.configure(text=title)
        self._empty_note.configure(text=note)
        self._empty.place(x=0, y=0, relwidth=1, relheight=1)
        self._empty.lift()

    def _render(self, hits):
        if not hits:
            self._empty_state("没有命中", "试着减少关键词、去掉排除词或改用两个以上的汉字。")
            return
        self._empty.place_forget()
        self._hits = hits
        terms = sorted(set(parse_query(self._query_var.get()).terms), key=len, reverse=True)
        self._matches = re.compile("(" + "|".join(map(re.escape, terms)) + ")", re.IGNORECASE)
        # 相关度决定排序，不再把相对分数误呈现成“准确率”。选能区分行的短字段。
        meta_key = next((key for key in ("city", "author", "date", "company", "tags")
                         if any(hit.record.get(key) for hit in hits)), None)
        self._tree.heading("meta", text=_FIELD_NAMES.get(meta_key, "来源"))
        for i, hit in enumerate(hits):
            title = " ".join((hit.title or hit.key).split())
            source = field_text(hit.record.get(meta_key)) if meta_key else hit.key
            meta = " ".join(source.split()) or "—"
            if self._font.measure(meta[:20]) > 96 or len(meta) > 20:
                meta = meta[:20]
                while meta and self._font.measure(meta + "…") > 96:
                    meta = meta[:-1]
                meta += "…"
            self._tree.insert("", "end", iid=str(i), values=(i + 1, title, meta),
                              tags=("odd",) if i % 2 else ())
        self._tree.selection_set("0")
        self._tree.focus("0")
        self._tree.yview_moveto(0)
        self._show_selected()

    def _current(self):
        selected = self._tree.selection()
        return self._hits[int(selected[0])] if selected and self._hits else None

    def _show_selected(self, _event=None):
        self._actions()
        hit = self._current()
        if hit is None:
            return
        box = self._text
        box.configure(state="normal")
        box.delete("1.0", "end")

        def marked(text, tag=""):
            for i, part in enumerate(self._matches.split(text)):
                if part:
                    tags = (tag,) if tag else ()
                    box.insert("end", part, tags + ("hit",) if i % 2 else tags)

        marked((hit.title or "记录详情") + "\n", "title")
        box.insert("end", f"来源：{hit.key}\n", "source")
        for key, value in hit.record.items():
            if (key == "title" and str(value) == hit.title) or (
                    key in ("url", "link", "_url", "id", "key") and str(value) == hit.key):
                continue
            text = field_text(value)
            if key in ("text", "content"):
                if text == hit.title:
                    continue  # 标题由这段短正文回退生成时，不重复显示。
                marked(text[:4000], "body")
            else:
                label = _FIELD_NAMES.get(key, str(key))
                box.insert("end", label + "    ", "label")
                marked(text[:4000])
            box.insert("end", ("…（复制当前可取全文）" if len(text) > 4000 else "") + "\n")
        box.configure(state="disabled")
        box.yview_moveto(0)

    def _copy(self):
        hit = self._current()
        if self._busy or hit is None:
            return
        content = "\n".join(f"{k}: {field_text(v)}" for k, v in hit.record.items())
        try:
            self.clipboard_clear()
            self.clipboard_append(f"来源：{hit.key}\n{content}")
        except tk.TclError:
            self._set_status("剪贴板不可用，请稍后重试。", ERROR)
            return
        self._set_status("已复制当前记录和来源", OK)

    def _export(self):
        if self._busy or not self._hits:
            return
        name = filedialog.asksaveasfilename(
            parent=self, title="导出当前显示的结果（请用新文件名）", defaultextension=".csv",
            filetypes=[("CSV 文件", "*.csv")], initialfile="检索结果.csv", confirmoverwrite=False,
        )
        if name:
            self._export_name = Path(name).name
            self._set_status("正在导出…", ACCENT)
            self._launch("export", partial(export_hits, Path(name), tuple(self._hits)))

    def _on_close(self):
        if not self._busy:
            self.destroy()
            return
        self._closing = True
        self._stop()

    def _on_destroy(self, event):
        if event.widget is not self:
            return
        self._cancel.set()
        if self._after_id is not None:
            self.after_cancel(self._after_id)
            self._after_id = None
