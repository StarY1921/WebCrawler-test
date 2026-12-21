"""星 STARRY首页。两条路径共用数据源、筛选和另存，旧采集台独立保留。"""
from __future__ import annotations

import queue
import threading
import tkinter as tk
from datetime import date
from decimal import Decimal, ROUND_FLOOR
from pathlib import Path
from tkinter import filedialog, font, ttk

from ..discovery import Edition, Record, export_csv, fetch_official, official_label, read_file, sample
from .sunset import (ACCENT, APRICOT, DARK, GOLD, LIGHT, PEACH, PLUM, SELECT, STAMP)
from .sunset import (INK, LINE, PAGE, PAPER, QUIET, SIGNAL as ACTION,
                     SIGNAL_HOVER as ACTION_HOVER, SIGNAL_TEXT as ACTION_TEXT)
from .theme import ERROR as DANGER, FAMILY
from .text_flow import insert_readable
from .widgets import scrollbar
from .workers import start_worker


def _format(n: Decimal) -> str:
    s = f"{n:,f}"
    return s.rstrip("0").rstrip(".") if "." in s else s


def _short(text: str, face: font.Font, width: int) -> str:
    if len(text) <= 512 and face.measure(text) <= width:
        return text
    lo, hi = 0, min(len(text), 200)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if face.measure(text[:mid] + "…") <= width:
            lo = mid
        else:
            hi = mid - 1
    return text[:lo] + "…"


class _Action(tk.Label):
    """书签、链接与按钮统一键盘焦点及禁用样式。"""
    def __init__(self, parent, text, command, face, *, fill=PAPER, ink=INK, hover=SELECT, line=None, px=14, py=9):
        self.normal, self.ink, self.hover, self.line = fill, ink, hover, line or fill
        self.action = command
        super().__init__(parent, text=text, font=face, fg=ink, bg=fill, padx=px, pady=py, bd=0,
                         cursor="hand2", takefocus=1, highlightthickness=1, highlightbackground=self.line,
                         highlightcolor=ACTION_TEXT if fill == ACTION else ACTION, disabledforeground=QUIET)
        self._hot = self._focused = False
        for sequence, name, value in (("<Enter>", "_hot", True), ("<Leave>", "_hot", False),
                                      ("<FocusIn>", "_focused", True), ("<FocusOut>", "_focused", False)):
            self.bind(sequence, lambda _, k=name, v=value: self._show(k, v))
        self.bind("<Button-1>", lambda e: self.focus_set())
        self.bind("<ButtonRelease-1>", self._click)
        self.bind("<Return>", self.invoke)
        self.bind("<space>", self.invoke)

    def _show(self, key=None, value=None):
        if key:
            setattr(self, key, value)
        if self["state"] == "disabled":
            color = PAGE
        elif self.normal == ACTION and self._focused:
            # 聚焦的主要入口仍保留白字，靠实心色阶与描边强调。
            color = ACTION_HOVER
        else:
            color = self.hover if self._hot else self.normal
        self.configure(bg=color)

    def _click(self, event):
        if 0 <= event.x < self.winfo_width() and 0 <= event.y < self.winfo_height():
            self.invoke()

    def invoke(self, _event=None):
        if self["state"] == "normal":
            self.action()
        return "break"

    def enable(self, enabled):
        self.configure(state="normal" if enabled else "disabled", cursor="hand2" if enabled else "",
                       highlightbackground=self.line if enabled else LINE,
                       highlightcolor=(ACTION_TEXT if self.normal == ACTION else ACTION) if enabled else LINE,
                       takefocus=int(enabled))
        self._show()


class DiscoveryDesk(tk.Frame):
    def __init__(self, parent, *, on_search, on_collect, embedded=False, clip=None, compare=None):
        super().__init__(parent, bg=PAGE)
        self.kind = "data"
        self.embedded = embedded
        self.on_load = self.on_source = self.source_allowed = None
        self.busy = False
        self._pending = queue.Queue()
        self._poll_job = None
        self._filter_job = None
        self._token = 0
        self._switching = False
        self._series = []
        self._editions = {k: sample(k) for k in ("data", "news")}
        self.query = tk.StringVar(self)
        self.status = tk.StringVar(self)
        self.rows = []
        self._chart_points = []
        self._selected = None
        self._range = 0
        self._build_view(on_search, on_collect, embedded, clip, compare)
        self.bind("<Destroy>", self._shutdown, add="+")
        self._query_trace = self.query.trace_add("write", self._queue_filter)
        self.select("data")

    def _build_view(self, on_search, on_collect, embedded, clip, compare):
        self._factor = min(1.42, max(.92, float(self.tk.call("tk", "scaling")) / (96 / 72)))
        self._fonts = {}
        self._body, self._bold, self._small = self._font(15), self._font(15, True), self._font(13)
        self._row_height = max(40, self._body.metrics("linespace") + 17)
        self.tabs = {}
        if not embedded:
            self._header(on_search, on_collect)
        self._controls(clip, compare)
        self._build_body()
        self.shortcut_controls = (self.story, self.group, self.entry)
        self.selection_events = self.tree, "<<TreeviewSelect>>"

    def _font(self, size, bold=False, *, digits=False):
        key = size, bold, digits
        if key not in self._fonts:
            self._fonts[key] = font.Font(self, family="Segoe UI" if digits else FAMILY,
                                         size=-round(size * self._factor), weight="bold" if bold else "normal")
        return self._fonts[key]

    def _header(self, on_search, on_collect):
        bar = tk.Frame(self, bg=PAPER)
        bar.pack(fill="x")
        logo = tk.Canvas(bar, width=34, height=34, bg=ACCENT, bd=0, highlightthickness=0)
        logo.pack(side="left", padx=(30, 10), pady=16)
        for x, h, color in ((7, 9, PAPER), (15, 15, PAPER), (23, 22, APRICOT)):
            logo.create_rectangle(x, 27-h, x+4, 27, fill=color, width=0)
        tk.Label(bar, text="星 STARRY", font=self._font(23, True), bg=PAPER, fg=INK).pack(side="left", padx=(0, 38))
        _Action(bar, "通用采集  →", on_collect, self._bold, line=LINE).pack(side="right", padx=(10, 30))
        _Action(bar, "本地检索", on_search, self._body, ink=QUIET).pack(side="right")
        self.tabs = {}
        for kind, title in (("data", "数据趋势"), ("news", "新闻简报")):
            tab = tk.Frame(bar, bg=PAPER)
            tab.pack(side="left", fill="y", padx=(0, 10))
            rule = tk.Frame(tab, bg=PAPER, height=3)
            rule.pack(side="bottom", fill="x")
            btn = _Action(tab, title, lambda k=kind: self.select(k), self._bold, px=15, hover=SELECT)
            btn.pack(expand=True)
            self.tabs[kind] = (btn, rule)
        tk.Frame(self, height=1, bg=LINE).pack(fill="x")

    def _controls(self, clip, compare):
        bar = tk.Frame(self, bg=PAGE)
        bar.pack(fill="x", padx=30, pady=(10, 10) if self.embedded else (22, 17))
        self.fetch_btn = _Action(bar, "", self.fetch, self._bold, fill=ACTION, ink=ACTION_TEXT, hover=ACTION_HOVER, px=18, py=11)
        self.fetch_btn.pack(side="right")
        self.open_btn = _Action(bar, "", self.browse, self._body, line=LINE, py=11)
        self.open_btn.pack(side="right", padx=10)
        self.reset_btn = _Action(bar, "看示例", self.reset, self._small, fill=PAGE, ink=QUIET, px=8)
        self.stamp = tk.Label(bar, bg=STAMP, fg=GOLD, font=self._font(13, True), padx=9, pady=5)
        self.stamp.pack(side="left", padx=(0, 12))
        self.title = tk.Label(bar, font=self._font(20, True), fg=INK, bg=PAGE, anchor="w", width=1)
        self.title.pack(side="left", fill="x", expand=True, padx=(0, 4))
        self.title.bind("<Configure>", self._fit_title)
        foot = tk.Frame(self, bg=PAGE)
        foot.pack(side="bottom", fill="x", padx=30, pady=(7, 9))
        self.clip_btn = self.compare_btn = None
        if clip and compare:
            self.clip_btn = _Action(foot, "收录本条", clip, self._small, fill=SELECT, ink=ACCENT,
                                    hover=PEACH, px=11, py=6)
            self.clip_btn.pack(side="right", padx=(8, 0))
            self.compare_btn = _Action(foot, "版本对比", compare, self._small, fill=PAGE, line=LINE, px=11, py=6)
        self.info = tk.Label(foot, textvariable=self.status, justify="left", fg=QUIET, font=self._small,
                             bg=PAGE, anchor="w")
        self.info.pack(side="left", fill="x", expand=True)
        self.info.bind("<Configure>", lambda e: self.info.configure(wraplength=max(400, e.width-12)))

    def _build_body(self):
        self.split = tk.Frame(self, bg=PAGE)
        self.split.pack(fill="both", expand=True, padx=30)
        self.split.rowconfigure(0, weight=1)
        self.visual = tk.Frame(self.split, bg=PAPER, width=1, height=1)
        self.visual.pack_propagate(False)
        self.plot = tk.Canvas(self.visual, bg=DARK, bd=0, highlightthickness=0,
                              width=1, height=1, cursor="hand2")
        self.plot.bind("<Configure>", lambda e: self._plot())
        self.plot.bind("<Button-1>", self._pick_point)
        self.story = tk.Text(self.visual, wrap="char", relief="flat", padx=24, pady=20, cursor="xterm",
                             font=self._body, fg=INK, bg=PAPER, bd=0, highlightthickness=0,
                             width=1, height=1, spacing2=6, selectbackground=SELECT, selectforeground=INK)
        self.story.tag_configure("title", font=self._font(22, True), spacing3=16, spacing2=4)
        self.story.tag_configure("stamp", foreground=ACCENT, font=self._bold, spacing3=12)
        self.story.tag_configure("note", foreground=QUIET, font=self._small, spacing1=16)
        self._story_scroll = scrollbar(self.visual, self.story.yview)
        self.story.configure(yscrollcommand=self._story_scroll.set)
        source = tk.Frame(self.visual, bg=PAPER, padx=19, pady=14)
        source.pack(side="bottom", fill="x")
        self.copy_btn = _Action(source, "复制来源", self.copy, self._small, line=LINE, px=10, py=7)
        self.copy_btn.pack(side="right", padx=(10, 0))
        self.byline = tk.Label(source, font=self._small, fg=QUIET, bg=PAPER, width=1, anchor="w", justify="left")
        self.byline.pack(side="left", fill="x", expand=True)
        self.byline.bind("<Configure>", lambda e: self._source())
        self.byline.bind("<ButtonRelease-1>", self._open_source)
        self.byline.bind("<Return>", self._open_source)
        tk.Frame(self.visual, bg=LINE, height=1).pack(side="bottom", fill="x")
        self.listbox = tk.Frame(self.split, bg=PAPER, width=1, height=1, highlightthickness=1, highlightbackground=LINE)
        self.listbox.pack_propagate(False)
        self._table()
        self.ranges = tk.Frame(self.visual, bg=DARK)
        self.range_btns = {}
        for n, text in ((0, "全部"), (5, "近 5 期"), (10, "近 10 期")):
            btn = _Action(self.ranges, text, lambda k=n: self._window(k), self._small,
                          fill=DARK, ink=LIGHT, hover=PLUM, px=10, py=5)
            btn.pack(side="left", padx=(0, 8))
            self.range_btns[n] = btn

    def _table(self):
        bar = tk.Frame(self.listbox, bg=PAPER)
        bar.pack(fill="x", padx=16, pady=(14, 12))
        self.export_btn = _Action(bar, "导出 CSV", self.export, self._font(14, True),
                                  ink=ACCENT, fill=SELECT, hover=PEACH, px=12, py=8)
        self.export_btn.pack(side="right")
        self.count = tk.Label(bar, text="", font=self._font(17, True), fg=INK, bg=PAPER, anchor="w")
        self.count.pack(side="left", fill="x")
        self.filter_bar = tk.Frame(self.listbox, bg=PAGE, highlightbackground=LINE, highlightthickness=1)
        if not self.embedded:
            self.filter_bar.pack(fill="x", padx=16, pady=(0, 14))
        tk.Label(self.filter_bar, text="筛选", fg=QUIET, bg=PAGE, font=self._small).pack(side="left", padx=10)
        self.clear_btn = _Action(self.filter_bar, "清空", self.clear, self._small, fill=PAGE, ink=ACCENT, px=9, py=7)
        self.clear_btn.pack(side="right")
        self.entry = tk.Entry(self.filter_bar, textvariable=self.query, bg=PAGE, fg=INK, font=self._body,
                              insertbackground=INK, highlightthickness=0, borderwidth=0, width=5)
        self.entry.pack(fill="x", expand=True, side="left", pady=4)
        self.entry.bind("<FocusIn>", lambda e: self.filter_bar.configure(highlightbackground=ACCENT))
        self.entry.bind("<FocusOut>", lambda e: self.filter_bar.configure(highlightbackground=LINE))
        self.entry.bind("<Return>", lambda e: self._render())
        self.entry.bind("<Down>", lambda e: self.tree.focus_set())
        self.entry.bind("<Escape>", lambda e: self.clear())
        self.group = ttk.Combobox(self.listbox, state="readonly", font=self._body, width=5, style="Desk.TCombobox")
        self.group.bind("<<ComboboxSelected>>", lambda e: self._render())
        style = ttk.Style(self)
        common = dict(background=PAPER, foreground=INK, fieldbackground=PAPER, borderwidth=0,
                      bordercolor=PAPER, lightcolor=PAPER, darkcolor=PAPER, font=self._body)
        style.configure("Desk.Treeview", rowheight=self._row_height, **common)
        style.map("Desk.Treeview", background=[("selected", SELECT)], foreground=[("selected", INK)])
        style.configure("Desk.Treeview.Heading", background=PAPER, foreground=LIGHT, relief="flat",
                        borderwidth=0, padding=(6, 7), font=self._small)
        style.map("Desk.Treeview.Heading", background=[("active", PEACH)])
        style.configure("Desk.TCombobox", arrowcolor=ACCENT, padding=6, **common)
        style.map("Desk.TCombobox", fieldbackground=[("readonly", PAGE)], foreground=[("readonly", INK)])
        self.tree = ttk.Treeview(self.listbox, columns=("date", "item", "delta"), show="headings", height=1,
                                 selectmode="browse", style="Desk.Treeview")
        self.tree.tag_configure("odd", background=PAPER)
        self.tree.tag_configure("even", background=PAPER)
        self.tree.bind("<<TreeviewSelect>>", self._select_record)
        self.tree.bind("<Configure>", self._fit_columns)
        self.tree.bind("<Button-1>", lambda e: "break" if self.tree.identify_region(e.x, e.y) == "separator" else None)
        scroll = scrollbar(self.listbox, self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.tree.pack(fill="both", expand=True)

    def _fit_columns(self, _event=None):
        w = max(250, self.tree.winfo_width()-5)
        numeric = self.kind == "data"
        self._show_delta = numeric and w >= self._body.measure("2025-122,200,500,000-120,920,000") + 92
        self.tree.configure(displaycolumns=("date", "item", "delta") if self._show_delta else ("date", "item"))
        date_width = min(self._body.measure("2026-08-16" if numeric else "08-16 15:40") + 26, int(w*.39))
        delta_width = int(w*.30) if self._show_delta else 0
        unit = self.rows[0].unit if self.rows else ""
        heading = "数值" + (f"（{unit}）" if unit and len(unit) <= 4 else "") if numeric else "标题"
        for key, title, width, anchor in (
            ("date", "时间" if numeric else "发布时间", date_width, "center"),
            ("item", heading, w - date_width - delta_width, "e" if numeric else "w"),
            ("delta", "与上期差值", delta_width, "e"),
        ):
            self.tree.heading(key, text=title, anchor=anchor)
            self.tree.column(key, width=max(20, width), minwidth=20, stretch=False, anchor=anchor)

    @property
    def edition(self) -> Edition:
        return self._editions[self.kind]

    def select(self, kind):
        if self.busy or kind not in self._editions:
            return
        if self._filter_job is not None:
            self.after_cancel(self._filter_job)
            self._filter_job = None
        self.kind = kind
        self._switching = True
        self.query.set("")
        self._switching = False
        numeric = kind == "data"
        self._range = 0
        ed = self.edition
        self._series = ed.groups
        self._layout_kind(kind, numeric, ed)
        self._render()
        if self.on_load:
            self.on_load(ed)

    def _layout_kind(self, kind, numeric, ed):
        for k, (tab, rule) in self.tabs.items():
            tab.configure(fg=ACCENT if k == kind else QUIET)
            rule.configure(bg=ACCENT if k == kind else PAPER)
        self.fetch_btn.configure(text="在线读世行" if numeric else "在线读公报")
        self.open_btn.configure(text="导入 CSV / JSON" if numeric else "导入 RSS / Atom")
        demo = "演示" in ed.label
        self.stamp.configure(text=ed.label, fg=GOLD if demo else ACCENT, bg=STAMP if demo else SELECT)
        if demo:
            self.reset_btn.pack_forget()
        else:
            self.reset_btn.pack(side="right", before=self.stamp)
        self._fit_title()
        self.split.columnconfigure(0, weight=55, uniform="pair")
        self.split.columnconfigure(1, weight=45, uniform="pair")
        self.visual.grid(row=0, column=0 if numeric else 1, sticky="nsew", padx=(0, 9) if numeric else (9, 0))
        self.listbox.grid(row=0, column=1 if numeric else 0, sticky="nsew", padx=(9, 0) if numeric else (0, 9))
        self.ranges.pack_forget()
        self.plot.pack_forget()
        self.story.pack_forget()
        self._story_scroll.pack_forget()
        if numeric:
            if len(ed.rows) > 5:
                self.ranges.pack(side="bottom", fill="x", ipady=8)
                self.range_btns[0].pack_configure(padx=(21, 8))
            self.plot.pack(fill="both", expand=True)
        else:
            self._story_scroll.pack(side="right", fill="y")
            self.story.pack(fill="both", expand=True)
        if numeric and len(self._series) > 1:
            self.group.configure(values=self._series)
            self.group.current(0)
            self.group.pack(fill="x", padx=16, pady=(0, 10), before=self.tree if self.embedded else self.filter_bar)
        else:
            self.group.pack_forget()

    def _fit_title(self, _event=None):
        self.title.configure(text=_short(self.edition.name, self._font(20, True), self.title.winfo_width()-8))

    def _enable_research(self):
        if self.clip_btn:
            ready = not self.busy and self._filter_job is None
            self.clip_btn.enable(ready and bool(self.rows))
            self.compare_btn.enable(ready)

    def _queue_filter(self, *_):
        if self._switching:
            return
        if self._filter_job is not None:
            self.after_cancel(self._filter_job)
        self._filter_job = self.after(90, self._render)
        self._filter_pending()

    def _filter_pending(self):
        # 输入尚未落到表格时，绝不允许导出上一组结果。
        self.export_btn.enable(False)
        self._enable_research()

    def _window(self, count):
        self._range = count
        self._render()

    def _render(self):
        if self._filter_job is not None:
            self.after_cancel(self._filter_job)
            self._filter_job = None
        ed = self.edition
        group = self.group.get() if len(self._series) > 1 else self._series[0]
        self._all = ed.match(group) if self.kind == "data" else []
        self._indices = {r.date: i for i, r in enumerate(self._all)}
        query = self.query.get()
        self.rows = self._all if self.kind == "data" and not query else ed.match(group, query)
        if self._range and self.kind == "data":
            cutoff = max(0, len(self._all) - self._range)
            self.rows = [r for r in self.rows if self._indices[r.date] >= cutoff]
        self._selected = self.rows[-1 if self.kind == "data" else 0] if self.rows else None
        numeric = self.kind == "data"
        self._show_rows(numeric)
        if not self.busy:
            if not self.rows:
                self._tell("没有匹配记录。清空筛选或换个关键词。", error=True)
            elif ed.fetch_receipt:
                self._tell(ed.fetch_receipt)
            elif numeric:
                self._tell("点曲线选期。导出仅含所见；版本对比按完整指标。")
            else:
                self._tell(f"北京时间，已合并 {ed.removed} 条重复新闻。仅读取订阅摘要。")

    def _show_rows(self, numeric):
        for n, btn in self.range_btns.items():
            btn.normal = PLUM if n == self._range else DARK
            btn.configure(fg=ACTION if n == self._range else LIGHT, bg=btn.normal)
        if self.compare_btn:
            if self.kind == "data":
                self.compare_btn.pack(side="right", padx=(9, 0), before=self.info)
            else:
                self.compare_btn.pack_forget()
            self._enable_research()
        self.tree.delete(*self.tree.get_children())
        self._fill_table(numeric)
        self.count.configure(text=("数据明细" if numeric else "新闻时间线") + f"   {len(self.rows)} 条")
        if self.rows:
            self._choose(len(self.rows)-1 if numeric else 0)
        self.export_btn.enable(bool(self.rows) and not self.busy)
        self.copy_btn.enable(bool(self.rows))
        self._draw()

    def _fill_table(self, numeric):
        self._fit_columns()
        indices = reversed(range(len(self.rows))) if numeric else range(len(self.rows))
        for pos, i in enumerate(indices):
            row = self.rows[i]
            value = _format(row.value) if numeric else row.title
            diff = self._delta(row) if numeric else ""
            when = row.date[5:] if not numeric and len(row.date) == 16 else row.date
            self.tree.insert("", "end", str(i), values=(when or "未注明", value, diff),
                             tags=("odd" if pos % 2 else "even",))

    def _delta(self, row: Record):
        index = self._indices[row.date]
        if index == 0:
            return "—"
        value = row.value - self._all[index-1].value
        return ("+" if value > 0 else "") + _format(value)

    def _choose(self, i):
        self.tree.selection_set(str(i))
        self.tree.focus(str(i))
        self.tree.see(str(i))

    def _select_record(self, _event=None):
        selected = self.tree.selection()
        if selected:
            self._selected = self.rows[int(selected[0])]
            self._draw()

    def _draw(self):
        self._source()
        if self.kind == "data":
            self._plot()
            return
        self.story.configure(state="normal")
        self.story.delete("1.0", "end")
        row = self._selected
        if row is None:
            self.story.insert("end", "没有匹配的新闻", "title")
        else:
            self.story.insert("end", (row.date or "未注明日期") + "\n", "stamp")
            insert_readable(self.story, row.title + "\n", "title")
            insert_readable(self.story, row.summary or "来源未提供摘要。")
            if row.link:
                insert_readable(self.story, "\n来源链接\n" + row.link, "note")
            if row.credit:
                insert_readable(self.story, "\n" + row.credit, "note")
        self.story.configure(state="disabled")
        self.story.yview_moveto(0)

    def _open_source(self, _event=None):
        row = self._selected
        if row and self.on_source and self.source_allowed and self.source_allowed(row.link):
            self.on_source(row.link)
        return "break"

    def _source(self):
        row = self._selected
        available = bool(row and self.source_allowed and self.source_allowed(row.link))
        self.byline.configure(cursor="hand2" if available else "", fg=ACCENT if available else QUIET,
                              takefocus=int(available))
        if not row:
            self.byline.configure(text="清空筛选即可返回")
            return
        space = self.byline.winfo_width()-6
        details = row.credit or row.link
        if row.value is None:
            label = row.source
            details = "虚构演示，不是实时新闻" if "演示" in self.edition.label else "只读订阅摘要"
        else:
            label = row.source + "  ·  " + (row.date or "未注明日期")
            if self.edition.world_bank_population(row):
                details = "SP.POP.TOTL    /    CC BY 4.0"
        if available:
            label = "打开来源 ↗   " + label
        lines = [_short(text, self._small, space) for text in (label, details) if text]
        self.byline.configure(text="\n".join(lines))

    def _plot(self):
        if self.kind != "data":
            return
        c = self.plot
        w, h = c.winfo_width(), c.winfo_height()
        self._chart_points = []
        c.delete("all")
        if w < 130 or h < 120:
            return
        row = self._selected
        if not row:
            c.create_text(w/2, h/2, text="没有匹配的数据", font=self._bold, fill=INK)
            return
        compact = h < 307
        pad = 18 if compact else 26
        heading_y = 7 if compact else 21
        head = self._font(14 if compact else 17, True)
        tag = row.date
        c.create_text(w-pad, heading_y, text=tag, font=self._bold, fill=APRICOT, anchor="ne")
        c.create_text(pad, heading_y, text=_short(row.title, head, w-2*pad-self._bold.measure(tag)-16),
                      font=head, fill=LIGHT, anchor="nw")
        value = _format(row.value)
        max_w = w-2*pad-10-min(self._body.measure(row.unit), int(w*.20))
        size = 42 if h >= 420 else 34 if h >= 335 else 22 if compact else 27
        while size > 17 and self._font(size, True, digits=True).measure(value) > max_w:
            size -= 1
        big = self._font(size, True, digits=True)
        y = head.metrics("linespace") + heading_y + (2 if compact else 7)
        c.create_text(pad, y, text=_short(value, big, max_w), font=big, fill=INK, anchor="nw")
        unit_x = pad + big.measure(value) + 10
        c.create_text(unit_x, y + big.metrics("linespace")-4, anchor="sw",
                      text=_short(row.unit, self._body, w-pad-unit_x), font=self._body, fill=LIGHT)
        y += big.metrics("linespace") + (4 if compact else 9)
        idx = self._indices[row.date]
        delta = self._delta(row)
        comparison = f"较 {self._all[idx-1].date}    {delta} {row.unit}" if idx else "序列起点"
        line = self._small.metrics("linespace")
        bottom = h - line - (25 if h >= 375 else 12 if compact else 17)
        top = y + (28 if h >= 375 else 14)
        if bottom-top-self._body.metrics("linespace") >= max(75, 4*line):
            c.create_text(pad, y, anchor="nw", text=_short(comparison, self._body, w-2*pad),
                          fill=APRICOT, font=self._body)
            top += self._body.metrics("linespace")
        if bottom-top < 30:
            return
        values = [r.value for r in self.rows]
        vmax, vmin = max(values), min(values)
        span = vmax-vmin or max(abs(vmax)/10, Decimal(1))
        target = 4 if bottom-top >= 136 else 2
        minimum = span / target
        magnitude = Decimal(10) ** minimum.adjusted()
        step = next(Decimal(k)*magnitude for k in ("1", "1.5", "2", "2.5", "3", "4", "5", "6", "8", "10")
                    if Decimal(k)*magnitude >= minimum)
        low = (vmin/step).to_integral_value(rounding=ROUND_FLOOR)*step
        if vmin - low < step * Decimal(".07"):
            low -= step
        ticks = max(2, int((vmax - low) / step) + 1)
        high = low + ticks*step
        if high-vmax < step*Decimal(".08"):
            high += step
            ticks += 1
        divisor, suffix = (1, "")
        if max(abs(vmax), abs(vmin)) >= 100000000:
            divisor, suffix = 100000000, "亿"
        elif max(abs(vmax), abs(vmin)) >= 10000:
            divisor, suffix = 10000, "万"
        precision = min(8, max(0, -(step/divisor).normalize().as_tuple().exponent))
        labels = [f"{(high-step*i)/divisor:.{precision}f}{suffix}" for i in range(ticks+1)]
        left = min(int(w*.32), pad + max(self._small.measure(t) for t in labels) + 16)
        right = w-pad-8
        # 横轴为真实公历时间。筛选掉若干年后，剩余点的间距仍与实际跨度一致。
        days = [date.fromisoformat((r.date + "-01-01")[:10]).toordinal() for r in self.rows]
        pts = [(left + (right-left)*(days[i]-days[0])/(days[-1]-days[0]) if days[-1] != days[0] else (left+right)/2,
                bottom - float((val-low)/(high-low))*(bottom-top)) for i, val in enumerate(values)]
        self._chart_points = pts
        last = len(pts)-1
        if last:
            # 在渐变上用折线轮廓裁去上方，不对原始数据做平滑或插值修改。
            for y in range(round(top), round(bottom), 3):
                t = (y - top)/(bottom-top)
                color = "#" + "".join(f"{round(a + (b-a)*t):02x}" for a, b in zip((68, 89, 99), (23, 30, 35)))
                c.create_rectangle(left, y, right, y+3, fill=color, width=0)
            c.create_polygon((left, top-2), (right, top-2), *reversed(pts), fill=DARK, width=0)
        for i, label in enumerate(labels):
            y = top+(bottom-top)*i/ticks
            if 0 < i < ticks and (bottom-top)/ticks < line + 2:
                continue
            c.create_text(left-14, y, text=label, fill=LIGHT, font=self._small, anchor="e")
            c.create_line(left, y, right, y, fill=LINE, dash=(3, 5))
        if last:
            for index, (x, _) in enumerate(pts):
                if last < 20 or index % max(1, last//8) == 0:
                    c.create_line(x, bottom, x, bottom+4, width=1, fill=LINE)
            c.create_line(*pts, width=3, fill=APRICOT, joinstyle="round")
        for i, (x, y) in enumerate(pts):
            if self.rows[i] == row:
                c.create_line(x, y, x, bottom, fill=APRICOT, dash=(4, 4))
                c.create_oval(x-7, y-7, x+7, y+7, fill=ACTION, outline=INK, width=2)
                c.create_oval(x-3, y-3, x+3, y+3, width=0, fill=DARK)
            elif last < 22:
                c.create_oval(x-3, y-3, x+3, y+3, fill=DARK, outline=APRICOT, width=2)
        label_width = self._small.measure(self.rows[0].date)+22
        bound = left-label_width if last else left
        for i, (x, _) in enumerate(pts):
            if i not in (0, last) and (x < bound or x > right-label_width*1.5):
                continue
            anchor = "n" if last == 0 else "nw" if i == 0 else "ne" if i == last else "n"
            c.create_text(x, bottom+(6 if compact else 12), text=self.rows[i].date, fill=LIGHT, font=self._small, anchor=anchor)
            bound = x + label_width * (1.5 if not i else 1)

    def _pick_point(self, event):
        if self._chart_points and not self.busy:
            i = min(range(len(self._chart_points)), key=lambda j: abs(self._chart_points[j][0]-event.x))
            self._choose(i)
            self.tree.focus_set()

    def copy(self):
        if self._selected:
            text = "\n".join(f"{key}：{value}" for key, value in self._selected.fields().items() if value != "")
            self.clipboard_clear()
            self.clipboard_append(text)
            self._tell("已复制当前记录与来源。")

    def _tell(self, value, *, error=False):
        success = value.startswith(("已导出", "已复制", "已读取", "已收录", "已在研究夹"))
        self.info.configure(fg=DANGER if error else LIGHT if success else QUIET)
        self.status.set(value)

    def clear(self):
        self.query.set("")
        self._render()
        if not self.embedded:
            self.entry.focus_set()
        return "break"

    def reset(self):
        self._editions[self.kind] = sample(self.kind)
        self.select(self.kind)

    def browse(self):
        if self.busy:
            return
        files = ("表格", "*.csv *.json") if self.kind == "data" else ("新闻订阅", "*.xml *.atom *.rss")
        name = filedialog.askopenfilename(parent=self, title="导入本地文件", filetypes=[files])
        if name:
            self.load_path(Path(name))

    def load_path(self, path):
        self._start(read_file, self.kind, path)

    def fetch(self):
        if self.busy:
            self.cancel()
        else:
            self._start(fetch_official, self.kind)

    def _start(self, operation, *args):
        if self.busy:
            return
        self._token += 1
        token = self._token
        self._busy(True)
        self._tell(f"正在联网读取{official_label(self.kind)}，仍显示上一份内容。"
                   if operation is fetch_official else "正在读取，当前画面仍为上一份结果。")
        mailbox = self._pending

        def work():
            try:
                mailbox.put((token, operation(*args), ""))
            except ValueError as e:
                mailbox.put((token, None, str(e)))
            except Exception:
                mailbox.put((token, None, "无法读取，请检查格式或访问权限。"))

        try:
            start_worker(threading.Thread(target=work, daemon=True))
        except RuntimeError:
            self._busy(False)
            self._tell("读取失败，暂时无法启动。已保留原结果，请稍后再试。", error=True)
            return
        self._poll_job = self.after(45, self._poll)

    def _busy(self, state):
        self.busy = state
        self._enable_research()
        self.fetch_btn.configure(text="停止等待" if state else "在线读世行" if self.kind == "data" else "在线读公报")
        for button in [self.open_btn, self.reset_btn, *(t[0] for t in self.tabs.values())]:
            button.enable(not state)
        self.export_btn.enable(not state and bool(self.rows) and self._filter_job is None)

    def _poll(self):
        self._poll_job = None
        while not self._pending.empty():
            token, result, error = self._pending.get_nowait()
            if token != self._token:
                continue
            self._busy(False)
            if error:
                self._tell("读取失败，保留原结果。" + error[:160], error=True)
            else:
                unchanged = bool(result.fetched_at and result == self.edition)
                self._editions[self.kind] = result
                if unchanged:
                    if self.on_load:
                        self.on_load(result)
                    self._tell("在线核对无变化。 " + result.fetch_receipt)
                else:
                    self.select(self.kind)
                    if not result.fetched_at:
                        self._tell(f"已读取 {len(result.rows)} 条。" + self.status.get())
            return
        if self.busy:
            self._poll_job = self.after(45, self._poll)

    def cancel(self):
        if self.busy:
            self._token += 1
            if self._poll_job is not None:
                self.after_cancel(self._poll_job)
                self._poll_job = None
            self._busy(False)
            self._tell("已停止等待，保留原结果。返回内容将被丢弃。")

    def _shutdown(self, event):
        if event.widget is self:
            # Tcl 自身持有 trace 回调；仅销毁 Frame 不会解除对整份资料和字体的引用。
            self.query.trace_remove("write", self._query_trace)
            for job in (self._poll_job, self._filter_job):
                if job is not None:
                    self.after_cancel(job)
            self._token += 1

    def export(self):
        if self.busy:
            return
        if self._filter_job is not None:
            self._render()
        if not self.rows:
            return
        name = filedialog.asksaveasfilename(parent=self, title="导出筛选结果 · 仅新文件", defaultextension=".csv",
                                            initialfile=("数据趋势.csv" if self.kind == "data" else
                                                         "采集文摘.csv" if self.edition.is_digest else "新闻简报.csv"),
                                            filetypes=[("CSV", "*.csv")], confirmoverwrite=False)
        if not name:
            return
        try:
            count = export_csv(Path(name), self.rows)
        except (ValueError, FileExistsError) as e:
            self._tell("导出失败：" + str(e), error=True)
        except OSError:
            self._tell("导出失败，请检查目录权限或改用新文件名。", error=True)
        else:
            self._tell(f"已导出 {count} 条至 {name}")
