"""本机研究夹：本机摘录、版本核对，绝不读取或调用 AI。"""
from __future__ import annotations

import tkinter as tk
from collections import Counter
from dataclasses import replace
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from ..research import (
    MAX_NOTE, compare, example_pair, export_diff, export_notes, number, rate, snapshot,
)
from .discovery import _Action, _short
from .sunset import (
    ACCENT, APRICOT, DARK, INK, LIGHT, LINE, PAGE, PAPER, PEACH, QUIET,
    SELECT, SIGNAL, SIGNAL_HOVER, SIGNAL_TEXT, Meter, badge_font, dress_caption, heading_mark,
)
from .theme import ERROR, OK, WARN
from .text_flow import insert_readable
from .widgets import scrollbar


class ResearchWindow(tk.Toplevel):
    """摘录需要逐条点击；版本只存当前指标、全部观测期，不记录搜索历史。"""
    def __init__(self, browser, mode="notes"):
        super().__init__(browser)
        self.withdraw()
        self.title("星 STARRY · 研究夹")
        self.configure(bg=PAGE)
        self.transient(browser.winfo_toplevel())
        self.geometry("968x620")
        self.minsize(838, 532)
        self._font = browser._font
        self._body, self._small = self._font(14), self._font(13)
        self.shelf = browser.shelf
        self.desk = browser.active
        self.mode = ""
        self.note = tk.StringVar(self)
        self.status = tk.StringVar(self)
        self.current = None
        self.before = self.after_snapshot = None
        self.changes = ()
        self._example = False
        self._dirty = False
        self._items = {}
        self._bases = []
        self._header()
        self._notes()
        self._compare()
        self.view(mode)
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.bind("<Escape>", self.close)
        self.bind("<Control-s>", lambda _: self.save_note() if self.mode == "notes" else None)
        self.bind("<Map>", lambda e: dress_caption(self) if e.widget is self else None, add="+")
        self.deiconify()
        dress_caption(self)
        self.grab_set()

    def _header(self):
        top = tk.Frame(self, bg=PAPER, padx=19, pady=10)
        top.pack(fill="x")
        heading_mark(top).pack(side="left", padx=(0, 5))
        tk.Label(top, text="研究夹", font=self._font(19, True), fg=INK, bg=PAPER).pack(side="left", padx=(0, 22))
        self.buttons = {}
        for mode, text in (("notes", "01   我的摘录"), ("compare", "02   版本对比")):
            btn = _Action(top, text, lambda k=mode: self.view(k), self._font(14, True), px=14, py=7)
            btn.pack(side="left", padx=(0, 4))
            self.buttons[mode] = btn
        self.export_btn = _Action(top, "导出简报", self.export, self._font(14, True), fill=SIGNAL,
                                  hover=SIGNAL_HOVER, ink=SIGNAL_TEXT, px=17, py=8)
        self.export_btn.pack(side="right")
        self._label(top, "仅本机", QUIET).pack(side="right", padx=15)
        self.info = tk.Label(self, font=self._small, textvariable=self.status, fg=QUIET, bg=PAGE,
                             justify="left", anchor="w", width=1)
        self.info.pack(side="bottom", fill="x", padx=20, pady=(7, 12))
        self.info.bind("<Configure>", lambda e: self.info.configure(wraplength=max(480, e.width-10)))

    def _label(self, panel, text="", ink=INK, *, bold=False):
        return tk.Label(panel, text=text, fg=ink, bg=panel["bg"], anchor="w",
                        font=self._font(15, True) if bold else self._small)

    def _tell(self, msg="", color=QUIET):
        self.info.configure(fg=color)
        self.status.set(msg)

    def view(self, mode):
        if self.mode == mode or not self._leave_note():
            return
        self.mode = mode
        for name, btn in self.buttons.items():
            btn.normal = SELECT if name == mode else PAPER
            btn.configure(fg=ACCENT if name == mode else LIGHT, bg=btn.normal)
        self.notes_panel.pack_forget()
        self.diff_panel.pack_forget()
        panel = self.notes_panel if mode == "notes" else self.diff_panel
        panel.pack(fill="both", expand=True, padx=20, pady=(12, 0))
        self.export_btn.configure(text="导出简报" if mode == "notes" else "导出对比")
        if mode == "notes":
            self.refresh()
        else:
            self._example = False
            self._load_bases()

    def _table(self, parent, columns):
        style = ttk.Style(self)
        common = dict(background=PAPER, foreground=INK, fieldbackground=PAPER, borderwidth=0,
                      bordercolor=PAPER, lightcolor=PAPER, darkcolor=PAPER, font=self._body)
        style.configure("Study.Treeview", rowheight=max(36, self._body.metrics("linespace")+12), **common)
        style.map("Study.Treeview", background=[("selected", SELECT)], foreground=[("selected", INK)])
        style.configure("Study.Treeview.Heading", background=PAPER, foreground=LIGHT, relief="flat",
                        borderwidth=0, padding=(5, 6), font=self._small)
        style.map("Study.Treeview.Heading", background=[("active", PEACH)])
        style.configure("Study.TCombobox", arrowcolor=ACCENT, padding=6, **common)
        style.map("Study.TCombobox", fieldbackground=[("readonly", PAGE)], foreground=[("readonly", INK)])
        tree = ttk.Treeview(parent, columns=columns, show="headings", selectmode="browse",
                            style="Study.Treeview", height=2)
        tree.tag_configure("odd", background=PAPER)
        bar = scrollbar(parent, tree.yview)
        tree.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        tree.pack(side="left", fill="both", expand=True)
        return tree

    def _notes(self):
        pane = self.notes_panel = tk.Frame(self, bg=PAGE)
        pane.columnconfigure(0, weight=44, uniform="split")
        pane.columnconfigure(1, weight=56, uniform="split")
        pane.rowconfigure(0, weight=1)
        left = tk.Frame(pane, bg=PAPER, height=1, width=1)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        left.pack_propagate(False)
        self.count = self._label(left, bold=True)
        self.count.pack(fill="x", padx=14, pady=12)
        self.tree = self._table(left, ("date", "title"))
        self.tree.heading("date", text="观测 / 发布")
        self.tree.heading("title", text="所选记录", anchor="w")
        self.tree.column("date", anchor="center", width=self._small.measure("2026-10-28")+27,
                         minwidth=70, stretch=False)
        self.tree.column("title", width=104, minwidth=80, stretch=True)
        self.tree.bind("<<TreeviewSelect>>", self._select)
        right = tk.Frame(pane, bg=PAPER, width=1, height=1)
        right.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        right.pack_propagate(False)
        actions = tk.Frame(right, bg=PAPER)
        actions.pack(side="bottom", fill="x", padx=16, pady=(0, 10))
        self.remove_btn = _Action(actions, "移出", self.remove, self._small, ink=LIGHT, py=6, px=8)
        self.remove_btn.pack(side="left")
        self.save_btn = _Action(actions, "保存备注", self.save_note, self._body, ink=ACCENT,
                                fill=SELECT, hover=PEACH, py=7)
        self.save_btn.pack(side="right")
        self.entry = tk.Entry(right, bg=PAGE, fg=INK, font=self._body, width=6, borderwidth=6, relief="flat",
                              textvariable=self.note, highlightthickness=1, highlightcolor=ACCENT,
                              disabledbackground=PAGE, disabledforeground=QUIET,
                              highlightbackground=LINE, insertbackground=INK)
        self.entry.pack(side="bottom", fill="x", padx=16, pady=(2, 10))
        self.entry.bind("<Return>", lambda _: self.save_note())
        self.note.trace_add("write", self._edited)
        self._label(right, f"备注  /  最多 {MAX_NOTE} 字", QUIET).pack(side="bottom", fill="x", padx=14)
        tk.Frame(right, bg=LINE, height=1).pack(side="bottom", fill="x", pady=10)
        self.detail = tk.Text(right, bg=PAPER, fg=INK, font=self._body, padx=16, pady=11,
                              wrap="char", cursor="xterm", bd=0, width=1, height=1, spacing2=3, state="disabled",
                              highlightthickness=0, selectbackground=SELECT, selectforeground=INK)
        self.detail.tag_configure("source", foreground=ACCENT, font=self._small, spacing3=8)
        self.detail.tag_configure("heading", font=self._font(19, True), spacing3=10)
        self.detail.tag_configure("value", font=self._font(21, True), foreground=APRICOT)
        self.detail.tag_configure("quiet", font=self._small, foreground=QUIET, spacing1=8)
        bar = scrollbar(right, self.detail.yview)
        bar.pack(side="right", fill="y")
        self.detail.configure(yscrollcommand=bar.set)
        self.detail.pack(fill="both", expand=True)

    def refresh(self):
        self._items.clear()
        self.current = None
        self.tree.delete(*self.tree.get_children())
        self._tell("手动收录的内容保存在程序目录 ResearchData / journal.sqlite3。简报包含全部摘录及备注。")
        try:
            items = self.shelf.clips()
        except ValueError as exc:
            self._tell(str(exc), ERROR)
            items = []
        n = sum(c.row.value is not None for c in items)
        text_kind = "文本" if any(c.kind_title == "文摘" for c in items) else "新闻"
        self.count.configure(text=f"{len(items)} 条摘录    /    数据 {n}   {text_kind} {len(items)-n}")
        for idx, clip in enumerate(items):
            self._items[clip.id] = clip
            self.tree.insert("", "end", str(clip.id), values=(clip.row.date[:10] or "未注明", clip.row.title),
                             tags=("odd",) if idx % 2 else ())
        self.export_btn.enable(bool(items))
        if items:
            self.tree.selection_set(str(items[0].id))
            self.tree.focus(str(items[0].id))
        self._display(items[0] if items else None)

    def _select(self, _event=None):
        ids = self.tree.selection()
        if not ids or self.current and int(ids[0]) == self.current.id:
            return
        if not self._leave_note():
            self.tree.selection_set(str(self.current.id))
            return
        self._display(self._items[int(ids[0])])

    def _display(self, clip):
        self.current = clip
        self.note.set(clip.note if clip else "")
        self._dirty = False
        self.remove_btn.enable(bool(clip))
        self.save_btn.enable(False)
        self.entry.configure(state="normal" if clip else "disabled")
        box = self.detail
        box.configure(state="normal")
        box.delete("1.0", "end")
        if not clip:
            box.insert("end", "收录第一条资料\n", "heading")
            box.insert("end", "在数据或文本列表点选一条，按 Ctrl+D 收录。再按 Ctrl+J，"
                       "即可在这里填写备注，导出带来源编号的研究简报。")
            box.insert("end", "\n\n想核对数据修订？切到「版本对比」试用两份示例。", "source")
        else:
            r = clip.row
            kind = clip.kind_title
            box.insert("end", f"{kind}   /   {clip.label}   /   {r.date or '未注明日期'}\n", "source")
            insert_readable(box, r.title+"\n", "heading")
            if r.value is not None:
                box.insert("end", f"{number(r.value)} {r.unit}\n", "value")
            else:
                insert_readable(box, (r.summary or "未提供摘要。")+"\n")
            insert_readable(box, f"来源   {r.source}\n", "quiet")
            for text in dict.fromkeys((clip.name, r.link, r.credit)):
                if text and text != r.source:
                    insert_readable(box, text+"\n", "quiet")
        box.configure(state="disabled")
        box.yview_moveto(0)

    def _edited(self, *_):
        self._dirty = bool(self.current and self.current.note != self.note.get())
        self.save_btn.enable(self._dirty)

    def save_note(self):
        if self.current is None or not self._dirty:
            return True
        try:
            self.shelf.annotate(self.current.id, self.note.get())
        except ValueError as exc:
            self._tell(str(exc), ERROR)
            return False
        clip = replace(self.current, note=" ".join(self.note.get().split()))
        self._items[clip.id] = clip
        self._display(clip)
        self._tell("已保存备注。导出简报会保留这条备注及对应来源。", OK)
        return True

    def _leave_note(self):
        if not self._dirty:
            return True
        result = messagebox.askyesnocancel("有未保存的备注", "保存当前备注吗？选“否”将放弃这次编辑。", parent=self)
        if result:
            return self.save_note()
        if result is False:
            self.note.set(self.current.note)
            return True
        return False

    def remove(self):
        if self.current and self._leave_note() and messagebox.askyesno(
                "移出研究夹", "移除本条摘录及其备注？不会改动来源文件。", parent=self):
            try:
                self.shelf.remove(self.current.id)
            except ValueError as exc:
                self._tell(str(exc), ERROR)
                return
            self.refresh()

    def _compare(self):
        pane = self.diff_panel = tk.Frame(self, bg=PAGE)
        line = tk.Frame(pane, bg=PAGE)
        line.pack(fill="x", pady=(0, 8))
        self.try_btn = _Action(line, "试用示例", self.demo, self._small, fill=PAGE, line=LINE, px=10, py=6)
        self.try_btn.pack(side="right")
        self.save_base_btn = _Action(line, "保存当前为基线", self.save_base, self._small,
                                    fill=SELECT, ink=ACCENT, hover=PEACH, px=11, py=6)
        self.save_base_btn.pack(side="right", padx=8)
        self.subtitle = self._label(line, bold=True)
        self.subtitle.pack(side="left", fill="x", expand=True)
        self.subtitle.bind("<Configure>", lambda _: self._fit_subtitle())
        bar = tk.Frame(pane, bg=PAPER, padx=11, pady=9)
        bar.pack(fill="x")
        self._label(bar, "基线", QUIET).pack(side="left")
        self.discard_btn = _Action(bar, "移除基线", self.discard, self._small, ink=LIGHT, px=8, py=5)
        self.discard_btn.pack(side="right")
        self.base_combo = ttk.Combobox(bar, state="readonly", width=6, font=self._small, style="Study.TCombobox")
        self.base_combo.pack(side="left", padx=8, expand=True, fill="x")
        self.base_combo.bind("<<ComboboxSelected>>", lambda _: self.update_diff())
        strip = tk.Frame(pane, bg=PAGE)
        strip.pack(fill="x", pady=10)
        self._stamps, self.cards, self._meters = {}, {}, {}
        self._colors = {"新增": SIGNAL, "变更": APRICOT, "缺期": WARN, "未变": LIGHT}
        for i, (status, color) in enumerate(self._colors.items()):
            strip.columnconfigure(i, weight=1, uniform="stamp")
            card = tk.Frame(strip, bg=DARK, padx=12, pady=7)
            card.grid(row=0, column=i, sticky="ew", padx=(0, 8 if i != 3 else 0))
            self._label(card, status, LIGHT).pack(side="left", pady=(1, 6))
            self._meters[status] = Meter(card, color)
            self.cards[status] = card
            stamp = tk.Label(card, text="—", font=badge_font(round(25*self._font(15).metrics("linespace")/20)), foreground=color, bg=card["bg"])
            stamp.pack(side="right", pady=(0, 6))
            self._stamps[status] = stamp
            card.configure(takefocus=1, highlightthickness=1, highlightbackground=card["bg"], highlightcolor=ACCENT)
            for control in (card, *card.winfo_children()):
                control.bind("<Button-1>", lambda _, s=status: self.filter_changes(s))
            for key in ("<Return>", "<space>"):
                card.bind(key, lambda _, s=status: self.filter_changes(s))
        self.no_data = tk.Label(pane, text="", font=self._body, bg=PAPER, fg=LIGHT, justify="center",
                                wraplength=720, height=1)
        self.gridbox = tk.Frame(pane, bg=PAPER)
        self._xscroll = scrollbar(self.gridbox, lambda *a: self.diff_tree.xview(*a), orient="horizontal")
        self._xscroll.pack(side="bottom", fill="x")
        self.diff_tree = self._table(self.gridbox, ("date", "mode", "base", "val", "diff", "rate"))
        for key, text, w, align in (
                ("date", "观测期", 111, "center"), ("mode", "状态", 78, "center"),
                ("base", "基线", 132, "e"), ("val", "当前", 132, "e"),
                ("diff", "差值", 125, "e"), ("rate", "变幅", 122, "e")):
            self.diff_tree.heading(key, text=text, anchor=align)
            self.diff_tree.column(key, width=w, minwidth=50, anchor=align, stretch=True)
        for status, color in self._colors.items():
            self.diff_tree.tag_configure(status, foreground=color)
        self.diff_tree.bind("<<TreeviewSelect>>", self._diff_detail)
        self.diff_tree.configure(xscrollcommand=self._scroll)

    def _scroll(self, first, last):
        self._xscroll.set(first, last)
        if float(last)-float(first) >= .999:
            self._xscroll.pack_forget()
        elif not self._xscroll.winfo_manager():
            self._xscroll.pack(side="bottom", fill="x", before=self.diff_tree)


    def _load_bases(self, select_id=None):
        self._bases = []
        self._error = ""
        try:
            self._bases = self.shelf.snapshots()
        except ValueError as exc:
            self._error = str(exc)
        self.update_diff(reload=True, select_id=select_id)

    def _capture(self):
        if not self.desk or self.desk.kind != "data":
            raise ValueError("先从数据趋势页打开一份表格，再点「版本对比」。")
        if self.desk.busy or self.desk._filter_job is not None:
            raise ValueError("请等本页数据加载完成后，再重新打开研究夹。")
        return snapshot(self.desk.edition, self.desk._all)

    def _fit_subtitle(self):
        text = getattr(self, "_full_title", "")
        available = self.subtitle.winfo_width()-6
        self.subtitle.configure(text=_short(text, self._font(15, True), available))

    def update_diff(self, *, reload=False, select_id=None):
        self.before, self.after_snapshot, self.changes = None, None, ()
        self._status_filter = ""
        self._mark_filter()
        self.diff_tree.delete(*self.diff_tree.get_children())
        self.gridbox.pack_forget()
        self.no_data.pack_forget()
        self.export_btn.enable(False)
        self.save_base_btn.enable(False)
        self.try_btn.configure(text="回到我的数据" if self._example else "试用示例")
        self.discard_btn.enable(bool(self._bases) and not self._example)
        self._full_title = "对照两版数据，找出修订"
        for key, label in self._stamps.items():
            label.configure(text="—")
            self._meters[key].set(0, 0)
        try:
            if self._example:
                a, b = example_pair()
                self.base_combo.configure(values=(), state="disabled")
                self.base_combo.set(f"{a.name}  /  {a.rows[0].title}  ·  {len(a.rows)} 期  ·  仅演示，不写入")
            else:
                if reload:
                    values = [f"#{v.id}  {v.name[:20]}   /   {v.saved[:16]}   /   {v.rows[0].title[:16]}"
                              f" · {v.rows[0].unit[:8]} · {v.rows[0].source[:16]}" for v in self._bases]
                    self.base_combo.configure(values=values, state="readonly" if values else "disabled")
                    if values:
                        i = next((i for i, v in enumerate(self._bases) if v.id == select_id), 0)
                        self.base_combo.current(i)
                    else:
                        self.base_combo.set("尚未保存基线")
                if self._error:
                    raise ValueError(self._error)
                b = self._capture()
                self.save_base_btn.enable(True)
                self._full_title = f"当前：{b.name}  /  {b.rows[0].title}（{b.rows[0].unit}）"
                if reload and select_id is None:
                    for index, choice in enumerate(self._bases):
                        if (choice.label == b.label and choice.rows[0].group == b.rows[0].group
                                and len(choice.rows[0].date) == len(b.rows[0].date)):
                            self.base_combo.current(index)
                            break
                i = self.base_combo.current()
                if not self._bases or i < 0:
                    raise ValueError("先把当前指标存作基线，再导入新版并打开「版本对比」。\n\n"
                                     "基线包含所有观测期，不受关键词或近 5 期筛选影响。")
                a = self._bases[i]
            self._full_title = f"当前：{b.name}  /  {b.rows[0].title}（{b.rows[0].unit}）"
            self.changes = compare(a, b)
            self.before, self.after_snapshot = a, b
        except ValueError as exc:
            self._fit_subtitle()
            self.no_data.configure(text=str(exc))
            self.no_data.pack(fill="both", expand=True)
            self._tell("仅比较同一来源、指标、单位和时间粒度。新闻请逐条收录；也可用右上角示例试一遍。")
            return
        self._fit_subtitle()
        total = Counter(c.status for c in self.changes)
        for key, label in self._stamps.items():
            label.configure(text=str(total[key]))
            self._meters[key].set(total[key], len(self.changes))
        self._render_changes()
        self.gridbox.pack(fill="both", expand=True)
        self.export_btn.enable(True)
        if total["未变"] == len(self.changes):
            self._tell("两版数值完全一致。导入新版后再次打开，可查看新增、缺期和修订。")
        else:
            prefix = "虚构示例，未存入研究夹。  " if self._example else ""
            self._tell(prefix + "点分类筛选，缺期不按 0 计算。基线 ≤ 0 时不计算变幅。")

    def _mark_filter(self):
        for key, card in self.cards.items():
            selected = self._status_filter == key
            fill = SELECT if selected else DARK
            cursor = "hand2" if self.changes else ""
            card.configure(highlightbackground=SIGNAL if selected else fill, bg=fill, cursor=cursor)
            for part in card.winfo_children():
                part.configure(bg=LINE if isinstance(part, Meter) else fill, cursor=cursor)

    def _render_changes(self):
        self._mark_filter()
        tree = self.diff_tree
        tree.delete(*tree.get_children())
        widths = [105, 77, 118, 118, 108, 103]
        cache = {}
        for i, c in enumerate(self.changes):
            if self._status_filter and c.status != self._status_filter:
                continue
            values = (c.date, c.status, number(c.before), number(c.after), number(c.delta, signed=True), rate(c))
            tree.insert("", "end", str(i), values=values, tags=(c.status, "odd") if i % 2 else (c.status,))
            for pos, val in enumerate(values):
                if len(val) < 6:
                    continue
                # 同一位数只量一次；数字等宽，以 8 估算，超长值让用户横向滚动查看。
                mask = "".join("8" if ch.isdigit() else ch for ch in val)
                if mask not in cache:
                    cache[mask] = self._body.measure(mask)+20
                widths[pos] = max(widths[pos], cache[mask])
        for key, width in zip(tree["columns"], widths):
            tree.column(key, width=width, minwidth=width, stretch=True)
        tree.xview_moveto(0)
        tree.yview_moveto(0)

    def filter_changes(self, status):
        if not self.changes:
            return
        self._status_filter = "" if self._status_filter == status else status
        self._render_changes()
        total = len(self.diff_tree.get_children())
        active = self._status_filter or "全部"
        self._tell(f"显示「{active}」{total} 期。再次点选恢复全部；导出始终包含完整 {len(self.changes)} 期。")

    def _diff_detail(self, _event=None):
        ids = self.diff_tree.selection()
        if ids and self.after_snapshot:
            c = self.changes[int(ids[0])]
            unit = self.after_snapshot.rows[0].unit
            self._tell(f"{c.date}  ·  {c.status}   /   {number(c.before)} → {number(c.after)} {unit[:20]}"
                       f"   /   差值 {number(c.delta, signed=True)}    变幅 {rate(c)}")

    def save_base(self):
        if self._example:
            return
        try:
            value = self._capture()
            key, created = self.shelf.store(value)
        except ValueError as exc:
            self._tell(str(exc), ERROR)
            return
        self._load_bases(key)
        label = "已保存" if created else "已存在"
        self._tell(f"基线 #{key} {label}，共 {len(value.rows)} 期。请导入新版数据，再打开「版本对比」。", OK)

    def discard(self):
        i = self.base_combo.current()
        if not self._example and i >= 0 and messagebox.askyesno(
                "移除基线", "从本机移除所选基线？不改动原始数据和摘录。", parent=self):
            try:
                self.shelf.discard(self._bases[i].id)
            except ValueError as exc:
                self._tell(str(exc), ERROR)
                return
            self._load_bases()

    def demo(self):
        self._example = not self._example
        self._load_bases()

    def export(self):
        notes = self.mode == "notes"
        if notes:
            if not self._items or not self.save_note():
                return
        elif not self.changes:
            return
        choices = [("Markdown 简报", "*.md")]
        if notes:
            choices.append(("CSV 表格", "*.csv"))
        name = filedialog.asksaveasfilename(parent=self, title="保存为本机新文件", defaultextension=".md",
                                            initialfile="研究简报.md" if notes else "版本对比.md",
                                            filetypes=choices, confirmoverwrite=False)
        if not name:
            return
        path = Path(name)
        try:
            if notes:
                n = export_notes(path, tuple(self._items.values()))
            else:
                n = export_diff(path, self.before, self.after_snapshot)
        except FileExistsError:
            self._tell("文件已存在，未覆盖。请改用新文件名。", ERROR)
        except ValueError as exc:
            self._tell(str(exc), ERROR)
        except OSError:
            self._tell("无法写入。请检查目录权限或可用空间。", ERROR)
        else:
            self._tell(f"已导出 {n} 条至 {path.name[:70]}。", OK)

    def close(self, _event=None):
        if self._leave_note():
            self.destroy()
        return "break"
