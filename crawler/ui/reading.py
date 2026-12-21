"""星 STARRY · 双栏对读。浮层只读当前会话内的记录，离开时返回原控件。"""
from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import filedialog

from ..research import number
from .discovery import _short
from .phase import CORAL, DIM, SIGNAL, trend_geometry
from .station import H, LIGHT, MUTE, WHITE
from .theme import ACTION_HOVER, ACTION_TEXT, CARD, CARD_2, ERROR, GRAPH
from .visual import BED
from .text_flow import insert_readable
from .widgets import scrollbar


_SURFACE, _BAR = CARD, CARD_2


class SeriesContext(tk.Canvas):
    """对读空间充足时补上各自指标的上下文。不叠两个不同量纲的坐标系。"""

    def __init__(self, parent, shell, item):
        super().__init__(parent, highlightthickness=0, bg=_SURFACE, bd=0, takefocus=0)
        self.shell = shell
        self.series = tuple(r for r in item.edition.rows if r.group == item.row.group)
        self.selected = self.series.index(item.row)
        self.bind("<Configure>", self.draw)
        parent.bind("<Configure>", self.fit, add="+")

    def fit(self, event):
        show = event.height >= 394 and len(self.series) > 1
        height = min(213, int((event.height-235)*.57))
        if show:
            self.configure(height=height)
            self.grid(row=2, column=0, sticky="ew")
        else:
            self.grid_remove()

    def draw(self, event):
        w, h = event.width, event.height
        self.delete("all")
        if h < 74 or w < 220:
            return
        start = max(0, min(self.selected-10, len(self.series)-21))
        rows = self.series[start:start+21]
        pts, view, _ = trend_geometry(rows, 8, 32, w-8, h-28)
        font = self.shell._font(12)
        self.create_text(5, 13, text=f"本栏趋势   ·   {len(rows)} / {len(self.series)} 期", fill=MUTE,
                         anchor="w", font=font)
        self.create_text(w-6, 13, text="独立刻度", fill=MUTE, anchor="e", font=font)
        self.create_line(7, h-27, w-7, h-27, fill=DIM)
        self.create_line(*[c for p in view for c in p], fill=GRAPH, width=2)
        x, y = pts[self.selected-start]
        self.create_line(x, y, x, h-27, fill=CORAL, dash=(3, 3))
        self.create_oval(x-4, y-4, x+4, y+4, fill=SIGNAL, outline=WHITE)
        self.create_text(6, h-12, text=rows[0].date, fill=MUTE, font=font, anchor="w")
        self.create_text(w-6, h-12, text=rows[-1].date, fill=MUTE, font=font, anchor="e")


class ReadingSheet(tk.Frame):
    def __init__(self, shell):
        super().__init__(shell.content, bg=BED, bd=0)
        self.shell = shell
        self.bench = shell.bench
        self.current = shell.current_evidence()
        self.place(x=0, y=0, relwidth=1., relheight=1.)
        self._stage = tk.Frame(self, bg=BED)
        self._stage.pack(expand=True, fill="both", padx=32, pady=(20, 18))
        self._stage.columnconfigure(0, weight=1, uniform="a")
        self._stage.columnconfigure(1, weight=1, uniform="a")
        self._stage.rowconfigure(2, weight=1)
        self._build()

    def _label(self, owner, title, size=14, ink=WHITE, *, bold=False):
        return tk.Label(owner, text=title, bg=owner["bg"], fg=ink, font=self.shell._font(size, bold),
                        padx=0, pady=0, bd=0, anchor="w")

    def _build(self, notice=""):
        for item in self._stage.winfo_children():
            item.destroy()
        s = self.shell
        bar = tk.Frame(self._stage, bg=BED)
        bar.grid(row=0, column=0, columnspan=2, sticky="ew")
        self._label(bar, "资料对读", 21, bold=True).pack(side="left")
        self._label(bar, "本次会话   /   不自动保存", 13, MUTE).pack(side="left", padx=18)
        self.close = s._button(bar, "返回  Esc", s.dismiss_help, bg=_BAR)
        self.close.pack(side="right", ipady=6)
        if len(self.bench) == 2:
            s._button(bar, "交换两栏", self.swap).pack(side="right", padx=10, ipady=6)
        band = tk.Frame(self._stage, bg=_BAR, height=78)
        band.grid(row=1, column=0, columnspan=2, sticky="ew", pady=15)
        reading = self.bench.reading
        tk.Frame(band, bg=SIGNAL, width=3).place(x=0, y=0, relheight=1)
        self.head = self._label(band, reading.headline, 17, WHITE, bold=True)
        self.head.place(x=18, y=11, relwidth=1, width=-34, height=27)
        self.reason = self._label(band, reading.reason, 13, LIGHT)
        self.reason.place(x=18, y=40, relwidth=1, width=-34, height=26)

        self.position = self.bench.position(*self.current) if self.current else None
        self.texts = []
        for i, item in enumerate(self.bench.slots):
            self._card(i, item)
        foot = tk.Frame(self._stage, bg=BED)
        foot.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(15, 0))
        self.export_button = s._button(foot, "导出两条…", self.export, bg=SIGNAL, fg=ACTION_TEXT)
        if len(self.bench) != 2:
            self.export_button.configure(bg=_BAR, highlightbackground=_BAR, disabledforeground=MUTE,
                                         state="disabled", cursor="arrow")
        else:
            self.export_button.configure(activeforeground=ACTION_TEXT, activebackground=ACTION_HOVER)
            self.export_button.bind("<Enter>", lambda _: self.export_button.configure(bg=ACTION_HOVER))
        self.export_button.pack(side="right", ipady=7, ipadx=7)
        self.feedback = self._label(foot, "", 13, MUTE)
        self.feedback.pack(side="left", expand=True, fill="x", padx=(0, 16))
        self._notice(notice or self._context())
        s._tag_children(self)
        self.close.focus_set()

    def _context(self):
        if self.position is not None and len(self.bench) == 2:
            return "可交换次序，或移除一条后另选。导出仅含这两条记录、来源和对读说明。"
        if self.position is not None:
            return "当前选中的是 " + "AB"[self.position] + "。返回后选择另一条，再按 Ctrl + E。"
        if self.current:
            row = self.current[1]
            return "当前选中：" + " · ".join(v for v in (row.title, row.date, row.source) if v)
        return "从检索结果或阅读页选择记录，也可以从不同标签各选一条。"

    def _notice(self, message, *, error=False):
        face = self.shell._font(13)
        shown = _short(" ".join(message.split()), face, max(220, self.shell.winfo_width() - 250))
        self.feedback.configure(text=shown, fg=ERROR if error else LIGHT, width=1)

    def _card(self, i, item):
        s, stage = self.shell, self._stage
        card = tk.Frame(stage, bg=_SURFACE, padx=18, pady=14)
        card.grid(row=2, column=i, sticky="nsew", padx=(0, 7) if i == 0 else (7, 0))
        card.grid_propagate(False)
        card.columnconfigure(0, weight=1)
        card.rowconfigure(1, weight=1)
        header = tk.Frame(card, bg=_SURFACE)
        header.grid(row=0, column=0, sticky="ew")
        self._label(header, "AB"[i], 19, CORAL, bold=True).pack(side="left")
        kind = "空栏"
        if item:
            medium = "文摘" if item.edition.is_digest else "新闻"
            kind = ("数据" if item.row.value is not None else medium) + "   /   " + item.edition.label
            s._button(header, "移除", lambda: self.remove(i), fg=MUTE).pack(side="right")
        self._label(header, kind, 13, LIGHT).pack(side="left", padx=14)

        actions = tk.Frame(card, bg=_SURFACE)
        actions.grid(row=3, column=0, sticky="ew", pady=(8, 0))
        if item:
            s._button(actions, "查看原记录", lambda: self.open_original(i), bg=_BAR).pack(
                side="left", ipady=5, ipadx=3)
        if self.current and self.position is None:
            title = "用当前记录替换" if item else "加入当前记录"
            s._button(actions, title, lambda: self.place_current(i), fg=CORAL).pack(
                side="right" if item else "left", ipady=5)

        if not item:
            self._label(card, "尚未选入记录", 16, MUTE).grid(row=1, column=0)
            return
        panel = tk.Frame(card, bg=_SURFACE)
        panel.grid(row=1, column=0, sticky="nsew", pady=(8, 1))
        text = tk.Text(panel, width=1, height=1, wrap="char", fg=LIGHT, bg=_SURFACE,
                       bd=0, padx=4, pady=2, font=s._font(14), spacing2=4, spacing3=3,
                       highlightcolor=CORAL, highlightthickness=1, highlightbackground=_SURFACE,
                       selectbackground=H, selectforeground=WHITE, takefocus=1, cursor="xterm")
        scroll = scrollbar(panel, text.yview)
        text.configure(yscrollcommand=lambda a, b: self._scroll(scroll, a, b))
        text.pack(side="left", expand=True, fill="both")
        for tag, size, color, bold in (("title", 17, WHITE, True), ("metric", 19, WHITE, True),
                                       ("date", 13, MUTE, False), ("meta", 12, MUTE, False)):
            text.tag_configure(tag, font=s._font(size, bold), foreground=color)
        row = item.row
        insert_readable(text, row.title + "\n", "title")
        stamp = row.date or "时间未标明"
        if row.value is None and len(row.date) == 16:
            stamp += "   /   北京时间"
        text.insert("end", stamp + "\n", "date")
        if row.value is not None:
            text.insert("end", number(row.value) + " " + row.unit + "\n", "metric")
        else:
            insert_readable(text, (row.summary or "此条没有摘要。") + "\n")
        insert_readable(text, "来源   " + (row.source or "未注明") + "\n", "meta")
        text.insert("end", "资料   " + item.edition.name, "meta")
        if row.credit:
            credit = row.credit
            if item.edition.world_bank_population(row):
                credit = credit.replace(" · 仅排序与格式化", "\n说明   仅排序与格式化")
            insert_readable(text, "\n署名   " + credit, "meta")
        if row.value is not None:
            SeriesContext(card, s, item)
        text.configure(state="disabled")
        for key, previous in (("<Tab>", False), ("<Shift-Tab>", True)):
            text.bind(key, lambda e, back=previous: self._focus_step(e.widget, back))
        self.texts.append(text)

    @staticmethod
    def _focus_step(widget, previous):
        (widget.tk_focusPrev() if previous else widget.tk_focusNext()).focus_set()
        return "break"

    @staticmethod
    def _scroll(scroll, start, end):
        if float(start) > 0 or float(end) < 1:
            if not scroll.winfo_manager():
                scroll.pack(side="right", fill="y")
            scroll.set(start, end)
        else:
            scroll.pack_forget()

    def swap(self):
        self.bench.swap()
        self._build("已交换 A、B；对读说明已按新顺序更新。")

    def remove(self, i):
        self.bench.discard(i)
        self.shell.sync_bench()
        self._build("已移除 " + "AB"[i] + "，原资料不受影响。")

    def place_current(self, i):
        if self.current and self.position is None:
            self.bench.put(*self.current, slot=i)
            self.shell.sync_bench()
            self._build("已更新 " + "AB"[i] + "。")

    def open_original(self, i):
        item = self.bench.slots[i]
        if item:
            shell = self.shell
            shell.dismiss_help(restore=False)
            # 新历史节点；不重读文件、不重跑采集，更不自动打开网站。
            shell.open(item.edition.kind, edition=item.edition, row=item.row)

    def export(self):
        if len(self.bench) != 2:
            return
        path = filedialog.asksaveasfilename(parent=self, title="导出资料对读（仅新文件）",
                                            defaultextension=".md", initialfile="资料对读",
                                            filetypes=[("Markdown 简报", "*.md"), ("CSV 表格", "*.csv")])
        if not path or not self.winfo_exists():
            return
        try:
            self.bench.export(Path(path))
        except FileExistsError:
            self._notice("文件已存在，未覆盖。请改用新文件名。", error=True)
        except ValueError as exc:
            self._notice(str(exc), error=True)
        except OSError:
            self._notice("未能写入。请检查本机保存位置及权限后重试。", error=True)
        else:
            self._notice("已导出两条记录与对读说明至 " + Path(path).name)
