"""原生桌面资料浏览器。会话内页签，不执行网页脚本、不加载任意网址。"""
from __future__ import annotations

import re
import tkinter as tk
import webbrowser
from dataclasses import dataclass
from pathlib import Path
from tkinter import filedialog, font

from ..discovery import sample
from ..research import Shelf
from .discovery import DiscoveryDesk, _Action, _short
from .sunset import (ACCENT, ALLOY, BED, DARK, ENGRAVE, LIGHT, Chassis, InstrumentPlate, IndexTile,
                     PageTab, RailGlyph, brand, dress_caption)
from .sunset import (INK, LINE, PAGE, PAPER, QUIET, SIGNAL as ACTION,
                     SIGNAL_HOVER as ACTION_HOVER, SIGNAL_TEXT as ACTION_TEXT)
from .theme import FAMILY

DATA_URL = "https://data.worldbank.org/indicator/SP.POP.TOTL?locations=CN"
FEED_URL = "https://data.gov.hk/sc-data/dataset/hk-isd-gnmis-gnmis"


def official_address(text):
    """只允许固定官方资料页或香港新闻处公报原文路径，禁止任意网页抓取。"""
    if text in (DATA_URL, FEED_URL):
        return True
    return bool(re.fullmatch(
        r"https://www\.info\.gov\.hk/gia/general/[0-9]{6}/[0-9]{2}/[A-Za-z0-9_]+\.htm[l]?", text,
    ))


@dataclass(eq=False)
class _Page:
    frame: tk.Frame
    title: str = "新标签页"
    desk: DiscoveryDesk | None = None
    address: str = ""


class BrowserShell(tk.Frame):
    desk_type = DiscoveryDesk

    def __init__(self, parent, *, on_search, on_collect, research_dir=None):
        super().__init__(parent, bg=PAGE)
        self.plate = None
        self.on_search, self.on_collect = on_search, on_collect
        self.shelf = Shelf((research_dir or Path("ResearchData")) / "journal.sqlite3")
        dress_caption(self.winfo_toplevel())
        self._factor = min(1.35, max(.94, float(self.tk.call("tk", "scaling")) / (96/72)))
        self._fonts = {}
        self.tabs = []
        self._limit = 5
        self._current = None
        self.recents = []
        self._samples = {x: sample(x) for x in ("data", "news")}
        self._ai_prefs = {}
        self.address = tk.StringVar(self)
        self.message = tk.StringVar(self)
        self._syncing = False
        self._bar()
        self.content = tk.Frame(self, bg=PAGE)
        self.content.pack(fill="both", expand=True)
        self._address_trace = self.address.trace_add("write", self._text_changed)
        self.bind("<Destroy>", self._cleanup, add="+")
        self.new_tab()

    def _font(self, n, bold=False):
        key = (n, bold)
        if key not in self._fonts:
            self._fonts[key] = font.Font(self, family=FAMILY, size=-round(n*self._factor),
                                         weight="bold" if bold else "normal")
        return self._fonts[key]

    @property
    def active(self):
        return self._current.desk if self._current is not None else None

    def _bar(self):
        rail = self._rail = tk.Frame(self, bg=DARK)
        rail.pack(fill="x")
        self._brand = brand(rail, self._font(16, True))
        self._brand.pack(side="left", padx=(16, 15))
        self.tabbar = tk.Frame(rail, bg=DARK)
        self.tabbar.pack(side="left", pady=(6, 0))
        self.add_tab = RailGlyph(rail, self.new_tab, DARK, LIGHT, 32, add=True)
        self.add_tab.pack(side="left", padx=5)
        nav = self._nav = tk.Frame(self, bg=PAPER)
        self._rule = tk.Frame(self, height=1, bg=LINE)
        self._rule.pack(fill="x")
        self._home_btn = _Action(nav, "主页", self.home, self._font(14), px=11, py=6)
        field = self._field = tk.Frame(nav, bg=PAGE, highlightthickness=1, highlightbackground=LINE)
        self.scope = tk.Label(field, text="本页", fg=ACCENT, bg=PAGE, font=self._font(13, True))
        self.scope.pack(side="left", padx=(11, 6))
        tk.Frame(field, bg=LINE, width=1, height=18).pack(side="left", padx=(0, 10))
        self.entry = self.top_entry = tk.Entry(
            field, bg=PAGE, fg=INK, font=self._font(15), textvariable=self.address, bd=0,
            highlightthickness=0, insertbackground=INK, width=6,
        )
        _Action(field, "前往", self.go, self._font(13, True), fill=PAGE, ink=ACCENT, px=11, py=6).pack(side="right")
        self.clear_btn = _Action(field, "×", self.clear, self._font(15), fill=PAGE, ink=LIGHT, px=5, py=2)
        self.clear_btn.pack(side="right")
        self.entry.pack(side="left", fill="x", expand=True, pady=3)
        self.hint = tk.Label(field, text="筛选本页，或输入官方地址", bg=PAGE, fg=QUIET,
                             font=self._font(13), cursor="xterm", anchor="w", padx=2)
        self._wire_bar(self.entry, self.hint, field)
        self.entry.bind("<Down>", lambda e: self.active.tree.focus_set() if self.active else None)

        # 同一组工具跟随可用宽度停靠；不重复创建控件，也不把页面改成无框窗口。
        self._tools = tools = tk.Frame(self, bg=DARK)
        self.study_btn = _Action(tools, "研究夹", self.research, self._font(14, True),
                                 ink=INK, fill=DARK, px=12, py=6)
        self.study_btn.pack(side="left")
        tk.Frame(tools, width=1, height=15, bg=LINE).pack(side="left")
        _Action(tools, "本地检索", self.on_search, self._font(14), fill=DARK,
                ink=LIGHT, px=11, py=6).pack(side="left")
        self.ai_btn = _Action(tools, "AI 助手", self.ai, self._font(14), fill=DARK,
                              ink=LIGHT, px=11, py=6)
        self.ai_btn.pack(side="left")
        _Action(tools, "通用采集", self.on_collect, self._font(14), fill=DARK,
                ink=LIGHT, px=11, py=6).pack(side="left")
        self._layout = None
        self._tabs_width = 0
        self.shortcuts = ()
        rail.bind("<Configure>", self._dock, add="+")
        self.tabbar.bind("<Configure>", self._dock, add="+")

    def _dock(self, _event=None):
        # 首页只显示中部搜索框。多标签/高缩放不够宽时，工具组移到下一行。
        required = (self._brand.winfo_reqwidth() + 31 + self._tabs_width
                    + self.add_tab.winfo_reqwidth() + 10 + self._tools.winfo_reqwidth() + 42)
        same_line = not self.active and required <= max(960, self.winfo_width())
        state = bool(self.active), same_line
        if self._layout == state:
            return
        self._layout = state
        self._tools.pack_forget()
        self._home_btn.pack_forget()
        self._field.pack_forget()
        if same_line:
            self._nav.pack_forget()
        else:
            self._nav.pack(fill="x", before=self._rule)
        self._tools.pack(in_=self._rail if same_line else self._nav, side="right", padx=(0, 16),
                         pady=2 if same_line else 5)
        if self.active:
            self._home_btn.pack(side="left", padx=(12, 6))
            self._field.pack(side="left", fill="x", expand=True, pady=9, padx=(0, 9))

    def _wire_bar(self, entry, hint, border):
        entry.configure(selectbackground=ACTION, selectforeground=ACTION_TEXT, selectborderwidth=0)
        border.configure(highlightcolor=ACCENT)
        hint.bind("<Button-1>", lambda _: self.focus_bar())
        entry.bind("<FocusIn>", lambda _: border.configure(highlightbackground=ACCENT))
        entry.bind("<FocusOut>", lambda _: border.configure(highlightbackground=LINE))
        entry.bind("<Return>", lambda _: self.go())
        entry.bind("<Escape>", lambda _: self.clear())
        self._entry_shortcuts(entry)

    def _entry_shortcuts(self, widget):
        # Tk Entry 默认 Ctrl+D 会先删除光标处字符；在控件层截获，不改全局类绑定。
        widget.bind("<Control-d>", lambda _: (self.clip(), "break")[1])
        widget.bind("<Control-j>", lambda _: (self.research(), "break")[1])

    def _bar_tabs(self):
        for child in self.tabbar.winfo_children():
            child.destroy()
        self._tabs_width = 0
        for page in self.tabs:
            tab = PageTab(self.tabbar, page.title, self._font(14, True), page is self._current,
                          lambda p=page: self.show(p), lambda p=page: self.close_tab(p))
            tab.pack(side="left", padx=(0, 4))
            self._tabs_width += tab.winfo_reqwidth() + 4
        if self.plate is not None and self.plate.winfo_exists():
            self.plate.set_count(len(self.tabs))
        self._dock()

    def _home_content(self, frame):
        for child in frame.winfo_children():
            child.destroy()
        Chassis(frame)
        body = tk.Frame(frame, bg=BED)
        body.place(relx=.5, rely=.47, anchor="center", relwidth=.87)
        housing = tk.Frame(body, bg=ALLOY, highlightbackground="#E2E7E8", highlightthickness=1)
        housing.pack(fill="x")
        self.plate = InstrumentPlate(housing, self._font, self._limit)
        self.plate.pack(fill="x")
        self.plate.set_count(len(self.tabs))
        search = tk.Frame(housing, bg=PAGE, highlightbackground=LINE, highlightthickness=2)
        search.pack(fill="x", padx=21)
        # 先建输入，再建按钮，焦点遍历与从左到右的阅读顺序相同。
        self.home_entry = tk.Entry(search, textvariable=self.address, font=self._font(17), bg=PAGE, fg=INK,
                                   insertbackground=INK, width=8, bd=0, highlightthickness=0)
        self.home_hint = tk.Label(search, text="搜索本次资料或示例，试试「工业设计」", anchor="w",
                                  font=self._font(15), bg=PAGE, fg=QUIET, cursor="xterm")
        self._wire_bar(self.home_entry, self.home_hint, search)
        open_btn = _Action(search, "打开文件", self.browse, self._font(14), ink=LIGHT, line=LINE, px=13, py=9)
        go_btn = _Action(search, "搜索", self.go, self._font(15, True), fill=ACTION, hover=ACTION_HOVER,
                         ink=ACTION_TEXT, px=27, py=10)
        go_btn.pack(side="right", padx=9, pady=9)
        open_btn.pack(side="right")
        self.home_entry.pack(side="left", fill="both", expand=True, padx=(8, 8), pady=7, ipady=2)
        self.notice = tk.Label(housing, textvariable=self.message, anchor="w", width=1, bd=0,
                               fg=ENGRAVE, bg=ALLOY, font=self._font(13), padx=1, pady=0)
        self.notice.pack(fill="x", padx=22, pady=(9, 12))
        tk.Frame(housing, bg="#879191", height=3).pack(fill="x")
        actions = tk.Frame(body, bg=BED)
        actions.pack(fill="x", pady=(15, 0))
        actions.columnconfigure((0, 1), weight=1, uniform="sides")
        tiles = []
        for index, kind in enumerate(("data", "news")):
            panel = IndexTile(actions, self._font, self._samples[kind], lambda k=kind: self.open(k))
            panel.grid(row=0, column=index, sticky="ew", padx=(0, 7) if index == 0 else (7, 0))
            tiles.append(panel)
        self.shortcuts = tuple(tiles)
        if self.recents:
            self._recent_row(body)

    def _recent_row(self, body):
        recent = tk.Frame(body, bg=BED)
        recent.pack(fill="x", pady=(13, 0))
        title = tk.Label(recent, font=self._font(14, True), text="最近打开", fg=INK, bg=BED)
        title.pack(side="left", padx=(0, 14))
        entries = []
        face = self._font(14)
        for index, ed in enumerate(self.recents[:3], 1):
            prefix = f"{index} · " if sum(e.name == ed.name for e in self.recents) > 1 else ""
            name = prefix + ed.name
            button = _Action(recent, name, lambda v=ed: self.open(v.kind, edition=v),
                             face, fill=DARK, ink=LIGHT, line=LINE, px=10, py=6)
            button.pack(side="left", padx=(0, 8))
            entries.append((button, name))

        def fit(event):
            width = max(64, (event.width-title.winfo_reqwidth()-16)//len(entries)-32)
            for button, name in entries:
                label = _short(name, face, width)
                if label != button["text"]:
                    button.configure(text=label)

        recent.bind("<Configure>", fit, add="+")

    def _place_hint(self):
        hint = self.hint if self.active else self.home_hint
        if self.address.get():
            hint.place_forget()
        else:
            hint.place(in_=self.entry, x=8, y=0, relheight=1, relwidth=1, width=-14)

    def _text_changed(self, *_):
        if self._syncing or self._current is None:
            return
        self._current.address = self.address.get()
        self._place_hint()
        # 普通输入实时缩小本页结果；网址只在回车或“前往”时处理。
        text = self.address.get().strip()
        if (self.active and not self.active.busy and not re.match(r"^[a-z][a-z0-9+.-]*:", text, re.I)
                and not text.startswith(("www.", "//", "\\"))):
            self.active.query.set(text)

    def _update_address(self, text):
        self._syncing = True
        self.address.set(text)
        self._current.address = text
        self._syncing = False
        self._place_hint()

    def new_tab(self, _event=None):
        if len(self.tabs) >= self._limit:
            self._tell(f"最多同时打开 {self._limit} 个标签，请先关闭一个。")
            return "break"
        page = _Page(tk.Frame(self.content, bg=PAGE))
        self.tabs.append(page)
        self.show(page)
        self.focus_bar()
        return "break"

    def show(self, page):
        if self._current:
            self._current.frame.pack_forget()
            if self._current is not page and not self._current.desk:
                # 首页下次进来时会按会话状态重画；隐藏页不持有旧尺寸底图和消息绑定。
                for child in self._current.frame.winfo_children():
                    child.destroy()
        self._current = page
        self._bar_tabs()
        if not page.desk:
            self.message.set("本地搜索，不上传关键词。可打开 CSV、JSON、RSS 或 Atom 文件。")
            self._home_content(page.frame)
        if page.desk:
            self.shortcuts = ()
            self.plate = None
        self.entry = self.top_entry if page.desk else self.home_entry
        self._update_address(page.address)
        page.frame.pack(fill="both", expand=True)
        self.entry.focus_set()

    def close_tab(self, page=None):
        if page is None:
            page = self._current
        index = self.tabs.index(page)
        self.tabs.remove(page)
        page.frame.destroy()
        if page is not self._current:
            self._bar_tabs()
        else:
            self._current = None
            if self.tabs:
                self.show(self.tabs[min(index, len(self.tabs)-1)])
            else:
                self.new_tab()
        return "break"

    def home(self):
        for p in self.tabs:
            if not p.desk:
                self.show(p)
                return
        self.new_tab()

    def focus_bar(self, _event=None):
        self.entry.focus_set()
        self.entry.selection_range(0, "end")
        self.entry.icursor("end")
        return "break"

    def _remember(self, ed):
        self.recents = [ed] + [e for e in self.recents if e != ed][:4]

    def open(self, kind, *, edition=None, query="", group=None):
        if self.active:
            self.new_tab()
            if self.active:
                return
        page = self._current
        for child in page.frame.winfo_children():
            child.destroy()
        page.title = "数据趋势" if kind == "data" else "新闻简报"
        d = page.desk = self.desk_type(page.frame, on_search=self.on_search, on_collect=self.on_collect,
                                      embedded=True, clip=self.clip, compare=lambda: self.research("compare"))
        d.source_allowed, d.on_source = official_address, self._open_official
        for control in d.shortcut_controls:
            self._entry_shortcuts(control)
        if edition is not None:
            d._editions[kind] = edition
        d.select(kind)
        selected_series = group in d._series and len(d._series) > 1
        if selected_series:
            d.group.set(group)
        if query:
            d.query.set(query)
        # 用代码设定指标不像鼠标选择那样触发 <<ComboboxSelected>>。
        if selected_series or query:
            d._render()
        self._remember(d.edition)

        def refreshed(ed):
            self._remember(ed)
            page.address = ""
            if self._current is page:
                self._update_address("")

        d.on_load = refreshed
        self._present_document(d, query)
        return d

    def _present_document(self, d, query):
        d.pack(fill="both", expand=True)
        self._bar_tabs()
        self.shortcuts = ()
        self.plate = None
        self.entry = self.top_entry
        self._update_address(query)
        self.entry.focus_set()

    def _tell(self, message):
        if self.active:
            self.active._tell(message, error=True)
        else:
            self.message.set(message)

    def _open_official(self, text):
        if not official_address(text):
            return
        try:
            if not webbrowser.open(text, new=2):
                self._tell("浏览器没有响应，请复制官方地址后自行打开。")
        except (OSError, webbrowser.Error):
            self._tell("无法打开系统浏览器。")

    def go(self):
        text = self.address.get().strip()
        if official_address(text):
            self._open_official(text)
            self._update_address(self.active.query.get() if self.active else "")
            return "break"
        if re.match(r"^[a-z][a-z0-9+.-]*:", text, re.I) or text.startswith(("www.", "//", "\\")):
            self._tell("仅支持世界银行数据页和香港政府公报官方链接，不会抓取任意网址。")
            return "break"
        if self.active:
            self.active.query.set(text)
            self.active._render()
        elif text:
            terms = text.casefold().split()
            for ed in (*self.recents, *self._samples.values()):
                match = next((row for row in ed.rows if row.matches(terms)), None)
                if match is not None:
                    self.open(ed.kind, edition=ed, query=text, group=match.group)
                    return "break"
            self._tell("本次资料与示例中无匹配。请换关键词或先打开一个本地文件。")
        else:
            self._tell("输入关键词，或选择下方的数据与新闻入口。")
        return "break"

    def clear(self):
        self._update_address("")
        if self.active:
            self.active.clear()
        else:
            self.message.set("本地搜索，不上传关键词。可打开 CSV、JSON、RSS 或 Atom 文件。")
        return self.focus_bar()

    def browse(self):
        if self.active:
            self.active.browse()
            return
        path = filedialog.askopenfilename(parent=self, title="打开数据或新闻",
                                          filetypes=[("数据和新闻", "*.csv *.json *.rss *.atom *.xml")])
        if path:
            kind = "data" if Path(path).suffix.lower() in (".csv", ".json") else "news"
            self.open(kind).load_path(Path(path))

    def clip(self):
        d = self.active
        if not d or not d._selected:
            self._tell("请先点选一条数据或新闻，再收录到研究夹。")
            return
        if d.busy or d._filter_job is not None:
            self._tell("请等待筛选或加载完成，再收录选中记录。")
            return
        try:
            key, added = self.shelf.add(d.edition, d._selected)
        except ValueError as exc:
            self._tell(str(exc))
            return
        prefix = "已收录" if added else "已在研究夹"
        d._tell(f"{prefix}  #{key}   ·   Ctrl+J 查看、写备注或导出带来源简报。")

    def research(self, mode="notes"):
        from .research import ResearchWindow

        return ResearchWindow(self, mode)

    def ai(self):
        from .record_ai import RecordAI

        d = self.active
        if d and (d.busy or d._filter_job is not None):
            self._tell("请等待当前资料加载完成，再分析所选记录。")
            return
        RecordAI(self, d._selected if d else None, self._ai_prefs)

    def cancel(self):
        if self.active:
            self.active.cancel()

    def _cleanup(self, event):
        if event.widget is self:
            self.address.trace_remove("write", self._address_trace)
            self.recents.clear()
            self._ai_prefs.clear()
