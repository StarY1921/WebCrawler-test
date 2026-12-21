"""星 STARRY资料浏览器。复用 BrowserShell 资料、收藏、AI 和采集，不含网页引擎。"""
from __future__ import annotations

import queue
import threading
import time
import tkinter as tk
import webbrowser
import weakref
from dataclasses import dataclass, field, replace
from os.path import commonprefix
from pathlib import Path
from tkinter import filedialog, font, ttk

from .. import window_titles
from ..discovery import read_file
from ..navigation import Trail, Visit, destination
from ..reading import ReadingBench, is_demo
from .browser import BrowserShell, _Page
from .discovery import DiscoveryDesk, _short
from .phase import CORAL, DIM, SIGNAL, WAIT_MS, MotionChoice
from .reader_board import ReaderBoard
from .reading import ReadingSheet
from .start_page import SOFT, ShortcutSheet, StartPage
from .station import H, K, LIGHT, MUTE, WHITE
from .suggestions import AddressSuggestions
from .theme import ACTION_TEXT, BORDER_STRONG, CARD, FAMILY, HEADER, INPUT_BG
from .visual import draw_index
from .workers import start_worker


@dataclass
class PendingImport:
    """只在 Tk 主线程持有。线程得到的仅为文件路径和单向邮箱。"""
    replies: queue.SimpleQueue = field(default_factory=queue.SimpleQueue)
    started: float = field(default_factory=time.monotonic)
    timer: str | None = None
    delayed: bool = False
    token: int = 0
    edited: bool = False
    stopped: threading.Event = field(default_factory=threading.Event)


def _read_local(path, replies):
    try:
        replies.put((read_file("auto", path), ""))
    except ValueError as exc:
        replies.put((None, str(exc)[:160]))
    except Exception:
        replies.put((None, "请检查文件格式或访问权限。"))


def _read_batch(paths, replies, stopped):
    """短队列顺序解析，全部成功才交给主线程；停止后不再打开下一份。"""
    loaded = []
    for i, path in enumerate(paths, 1):
        if stopped.is_set():
            return
        item = queue.SimpleQueue()
        _read_local(path, item)
        edition, error = item.get_nowait()
        if edition is None:
            replies.put((None, f"第 {i} 份「{path.name[:48]}」：{error}；本批均未载入。"))
            return
        if edition not in loaded:
            loaded.append(edition)
    if not stopped.is_set():
        replies.put((tuple(loaded), ""))


@dataclass(eq=False)
class ReadingTab(_Page):
    trail: Trail = field(default_factory=Trail)
    panel: tk.Widget | None = None
    pending: PendingImport | None = None
    feedback: str = ""
    address_notice: str = ""
    editing: bool = False
    online_preview: bool = False
    caret: int = 0
    selection: tuple[int, int] | None = None


class ReaderDesk(DiscoveryDesk):
    """相位盘只用资料模型和选中信号；避免再造一份隐藏表格、新闻全文和图表。"""

    def _build_view(self,on_search,on_collect,embedded,clip,compare):
        self.group=ttk.Combobox(self,state="readonly")
        self.shortcut_controls=()
        self.selection_events=(self,"<<ReadingSelection>>")

    def _shutdown(self, event):
        super()._shutdown(event)
        if event.widget is self:
            # Frame 与子控件、selection_events 均有反向引用。不要让旧查询变量
            # 留到下一次在文件读取线程中触发循环回收时才调用 Tcl。
            self.selection_events = ()
            self.query = self.status = self.group = None
            self.on_load = None

    def _layout_kind(self,kind,numeric,ed):
        self.group.configure(values=self._series)
        self.group.current(0)

    def _filter_pending(self):
        self.status.set("筛选中…")

    def _busy(self,state):
        self.busy=state

    def _tell(self,value,*,error=False):
        self.status.set(value)

    def _show_rows(self,numeric):
        self._select_record()

    def _choose(self,i):
        if 0<=i<len(self.rows):
            self._selected=self.rows[i]
            self._select_record()

    def _select_record(self,_event=None):
        self.event_generate("<<ReadingSelection>>",when="tail")


class Navigator(BrowserShell):
    """导航只在提交时生效。草稿、结果游标、阅读位置、前后历史都属于当前标签。"""

    desk_type=ReaderDesk

    def __init__(self, parent, *, workspace, still=False, on_settings=None, **kwargs):
        self.hub = None
        self.workspace, self.still = workspace, still
        self.on_settings = on_settings
        self.motion_choice = MotionChoice(workspace)
        self._closed = []
        self.bench = ReadingBench()
        self._reads=[]
        self._omitted=[]
        self._help=self._previous_focus=None
        self._tag = "reading-" + str(id(self))
        families = set(font.families(parent))
        self._family = next((f for f in ("Microsoft YaHei UI", "Microsoft YaHei", "微软雅黑")
                             if f in families), FAMILY)
        # 等线粗体在小字号的视觉重量小于雅黑粗体；不强依赖某一版 Windows 字库。
        self._title_family = next((f for f in ("DengXian", "等线") if f in families), self._family)
        super().__init__(parent, **kwargs)
        self.content.configure(bg=K)
        self.suggest = AddressSuggestions(self)
        self.winfo_toplevel().title(window_titles.BROWSER)
        self._bindings = {}
        self._bind_paths()
        self._tag_children(self)
        # 空白区或系统恢复窗口后，焦点可能回到根窗口而非输入框。
        # 只给根窗口本身增加标签，不向下传播给隐藏的采集工作区或弹窗。
        parent.bindtags((self._tag, *parent.bindtags()))
        self._first_map = self.bind("<Map>", self._mapped, add="+")

    def _mapped(self, event):
        if event.widget is not self:
            return
        self.unbind("<Map>",self._first_map)
        def initial_focus():
            # 主窗第一次映射后才具备真实焦点；用户已操作就不打断。
            if (self.winfo_ismapped() and self.focus_get() in (None,self.winfo_toplevel(),self)
                    and self._current.trail.current.kind=="home" and not self.address.get()):
                self.entry.focus_set()
        self.after_idle(initial_focus)

    def _cleanup(self,event):
        if event.widget is self:
            parent = self.master
            parent.bindtags(tuple(tag for tag in parent.bindtags() if tag != self._tag))
            for key,command in self._bindings.items():
                self.unbind_class(self._tag,key)
                self.winfo_toplevel().deletecommand(command)
            self._bindings.clear()
            self._closed.clear()
            self._reads.clear()
            self._omitted.clear()
            self._help=self._previous_focus=None
            self._tab_widgets.clear()
            self._tab_looks.clear()
            self.bench = ReadingBench()
        super()._cleanup(event)

    def _font(self, n, bold=False):
        key = n,bold
        if key not in self._fonts:
            face = self._title_family if bold else self._family
            self._fonts[key] = font.Font(self, family=face, size=-round(n*min(1.12,self._factor)),
                                         weight="bold" if bold else "normal")
        return self._fonts[key]

    def _button(self, owner, text, action, *, width=0, bg=None, fg=LIGHT, icon=False):
        bg = bg or owner["bg"]
        button = tk.Button(owner, text=text, font=("Segoe UI Symbol",-19) if icon else self._font(13),
                           bg=bg, fg=fg, activebackground=H, activeforeground=WHITE,
                           disabledforeground=MUTE, takefocus=1, bd=0, relief="flat",
                           highlightthickness=1, highlightbackground=bg, highlightcolor=CORAL,
                           padx=0 if width else 10, pady=0, width=width, cursor="hand2", command=action)
        button.bind("<Return>",lambda e:(button.invoke(),"break")[1])
        button.bind("<Enter>",lambda e:button.configure(bg=H) if button["state"]=="normal" else None)
        button.bind("<Leave>",lambda e:button.configure(bg=button["highlightbackground"]))
        return button

    def _bar(self):
        self.configure(bg=K)
        rail = self._rail = tk.Frame(self,bg=HEADER,height=40)
        rail.pack(fill="x")
        rail.pack_propagate(False)
        logo=tk.Canvas(rail,width=33,height=34,highlightthickness=0,bg=rail["bg"])
        logo.pack(side="left",padx=(11,2))
        draw_index(logo, 2, 2, 30)
        tk.Label(rail,text="星 STARRY",font=self._font(14,True),bg=rail["bg"],fg=WHITE).pack(
            side="left",padx=(0,17))
        self.tabbar = tk.Frame(rail,bg=rail["bg"])
        self.tabbar.pack(side="left",fill="y",pady=(4,0))
        self.add_tab = self._button(rail,"+",self.new_tab,width=3,icon=True)
        self.add_tab.pack(side="left",padx=3,fill="y",pady=3)
        self.help_btn=self._button(rail,"?",self.toggle_help,width=2,icon=True)
        self.help_btn.pack(side="right",padx=(0,9),fill="y",pady=4)
        if self.on_settings is not None:
            self.settings_btn = self._button(rail, "设置", self.on_settings)
            self.settings_btn.pack(side="right", fill="y", pady=4)
        self.ai_btn = self._button(rail,"AI 助手",self.ai)
        self.ai_btn.pack(side="right",padx=(0,1),fill="y",pady=4)
        self.study_btn = self._button(rail,"研究夹",self.research)
        self.study_btn.pack(side="right",fill="y",pady=4)
        nav = self._nav = tk.Frame(self,bg=CARD,height=52)
        nav.pack(fill="x")
        nav.pack_propagate(False)
        self.nav = {}
        for key, title, action in (("back","←",self.back),("forward","→",self.forward),
                                   ("reload","↻",self.reload),("home","⌂",self.home)):
            b=self.nav[key]=self._button(nav,title,action,width=3,icon=True)
            b.pack(side="left",padx=(9 if key=="back" else 0,0),fill="y",pady=6)
        # 进入采集不必先回首页，保留正在阅读的结果和标签。
        self.collect_btn = self._button(nav, "通用采集", self.on_collect, bg=CARD)
        self.collect_btn.pack(side="right", fill="y", padx=(0, 12), pady=7)
        self.bench_btn = self._button(nav, "对读  0/2", self.show_bench, bg=CARD)
        self.bench_btn.pack(side="right", fill="y", pady=7)
        self.mission_btn = self._button(nav, "研究专题", self.missions, bg=CARD, fg=CORAL)
        self.mission_btn.pack(side="right", fill="y", pady=7)
        field = self._field = tk.Frame(nav,bg=INPUT_BG,highlightthickness=1,
                                       highlightbackground=BORDER_STRONG,highlightcolor=SIGNAL)
        field.pack(side="left",padx=(8, 4),pady=7,expand=True,fill="both")
        self.scope = tk.Label(field,text="本机资料",fg=CORAL,bg=INPUT_BG,font=self._font(12,True))
        self.scope.pack(side="left",padx=(11,9))
        tk.Frame(field,bg=DIM,width=1,height=18).pack(side="left",padx=(0,10))
        self.go_btn=self._button(field,"前往",self.go,bg=SOFT,fg=CORAL)
        self.go_btn.pack(side="right",fill="y",padx=3,pady=3)
        self.clear_btn=self._button(field,"×",self.clear,width=2,icon=True)
        self.clear_btn.pack(side="right",fill="y")
        self.entry = self.top_entry = e = tk.Entry(
            field,bg=INPUT_BG,fg=WHITE,font=self._font(14),textvariable=self.address,bd=0,width=6,
            insertbackground=WHITE,selectbackground=SIGNAL,selectforeground=ACTION_TEXT,
            selectborderwidth=0,highlightthickness=0)
        e.pack(side="left",fill="both",expand=True,pady=2)
        self.hint = tk.Label(field,text="搜索本次资料，或输入完整网址",fg=MUTE,bg=INPUT_BG,
                             font=self._font(13),anchor="w",cursor="xterm",padx=0)
        self.hint.bind("<Button-1>",self.focus_bar)
        e.bind("<FocusIn>",lambda _:field.configure(highlightbackground=SIGNAL))
        e.bind("<FocusOut>",lambda _:field.configure(highlightbackground=BORDER_STRONG))
        e.bind("<Return>", lambda event: self.suggest.submit(event))
        e.bind("<KP_Enter>", lambda event: self.suggest.submit(event))
        e.bind("<Escape>",self.discard)
        e.bind("<Down>", lambda _: self.suggest.step(1))
        e.bind("<Up>", lambda _: self.suggest.step(-1))
        self._entry_shortcuts(e)
        self.shortcuts=()
        tk.Frame(self,bg=DIM,height=1).pack(fill="x")
        self._tab_width=0
        self._tab_widgets={}
        self._tab_looks={}
        rail.bind("<Configure>",self._fit_tabs)

    def _width(self):
        reserved = 402 if self.on_settings is not None else 350
        free=max(960,self._rail.winfo_width())-reserved
        return min(198, free//max(1,len(self.tabs)))

    def _fit_tabs(self,*_):
        if self._current and self._width()!=self._tab_width:
            self._bar_tabs()

    def _caption(self,p,width):
        v=p.trail.current
        face = self._font(13,p is self._current)
        budget=width-41
        if v.kind=="data" and v.selected:
            date=v.selected.date
            label=' '.join(v.selected.title.split())
            groups = v.editions[0].groups
            if len(date)>4 and width<159:
                # 单指标或同月同日跨年保留年份；多指标同年优先为指标名留位置。
                same_year = len(groups)>1 and all(r.date[:4]==date[:4] for r in v.editions[0].rows)
                date = date[-5:] if len(date)==10 and same_year else date[2:]
            def numbered(index):
                tag = f"#{index+1} {date}"
                if face.measure(tag)>budget:
                    compact = date.replace("-", "")
                    tag = f"#{index+1} {compact}"
                    if face.measure(tag)>budget:
                        tag = f"{index+1}·{compact}"
                return _short(tag,face,budget)
            if len(groups)>1:
                names = [g.partition(" · ")[0] for g in groups]
                if names.count(v.selected.title.replace("·","··"))>1:
                    # 同名异来源或异单位的短指标，即使放得下全名也须区分。
                    ident = groups.index(v.selected.group)+1
                    alias = f"{label}#{ident} {date}"
                    return alias if face.measure(alias)<=budget else numbered(ident-1)
            if face.measure(f"{label} {date}")<=budget:
                return f"{label} {date}"
            room=budget-face.measure(f" {date}")
            if len(groups)>1:
                # 狭窄多指标签先保留能区分指标的末段，而不是反复显示同一个地区前缀。
                index = groups.index(v.selected.group)
                if room >= face.measure("量…"):
                    tails = [(g.partition(" · ")[0].replace("·"," ").split() or [""])[-1]
                             for g in groups]
                    prefix = commonprefix(tails)
                    stem = tails[index].removeprefix(prefix)
                    candidate = _short(stem,face,room)
                    visible = candidate.removesuffix("…")
                    if visible and sum(t.removeprefix(prefix).startswith(visible) for t in tails) == 1:
                        return f"{candidate} {date}"
                # 同名异单位、全为分隔符或仍无区分度时，退回与“切换指标”一致的序号。
                return numbered(index)
            return date
        name=v.query if v.kind=="search" and width<159 else p.title
        return _short(name,face,budget)

    def _bar_tabs(self):
        # 切换记录不销毁整条标签栏；保留焦点、悬停与原有的指针目标。
        for p in tuple(self._tab_widgets):
            if p not in self.tabs:
                self._tab_widgets.pop(p)[0].destroy()
                self._tab_looks.pop(p,None)
        width=self._tab_width=self._width()
        self.tab_controls=[]
        for p in self.tabs:
            active=p is self._current
            bg=CARD if active else self.tabbar["bg"]
            if p not in self._tab_widgets:
                item=tk.Frame(self.tabbar,bg=bg,width=width)
                item.pack(side="left",padx=(0,2),fill="y")
                item.pack_propagate(False)
                mark=tk.Frame(item,height=2,bg=SIGNAL if active else bg)
                mark.pack(side="bottom",fill="x")
                close=self._button(item,"×",lambda page=p:self.close_tab(page),width=2)
                close.pack(side="right",fill="y",padx=(0,3))
                label=self._button(item,"",lambda page=p:self.show(page))
                label.configure(anchor="w",padx=6)
                label.pack(side="left",fill="both",expand=True)
                label.bind("<Button-2>",lambda event,page=p:self.close_tab(page))
                self._tab_widgets[p]=(item,mark,label,close)
                self._tag_children(item)
            item,mark,label,close=self._tab_widgets[p]
            selected = p.trail.current.selected
            style=(active,width,p.title,selected.group if selected else None)
            old=self._tab_looks.get(p)
            if old!=style:
                if not old or old[:2]!=style[:2]:
                    item.configure(bg=bg,width=width)
                    mark.configure(bg=SIGNAL if active else bg)
                    close.configure(bg=bg,highlightbackground=bg)
                    label.configure(bg=bg,highlightbackground=bg,fg=WHITE if active else MUTE,
                                    font=self._font(13,active))
                label.configure(text=self._caption(p,width))
                self._tab_looks[p]=style
            self.tab_controls.append((label,close))
        self._nav_state()

    def _nav_state(self):
        trail=self._current.trail
        for key,delta in (("back",-1),("forward",1)):
            self.nav[key].configure(state="normal" if trail.can(delta) else "disabled",
                                    cursor="hand2" if trail.can(delta) else "arrow")

    def _tag_children(self,w):
        if self._tag not in w.bindtags():
            w.bindtags((self._tag,*w.bindtags()))
        for child in w.winfo_children():
            self._tag_children(child)

    def missions(self, action=None):
        from .missions import MissionHub
        if self.hub is None or not self.hub.winfo_exists():
            self.hub = MissionHub(self)
        self.hub.deiconify()
        self.hub.lift()
        self.mission_btn.configure(text="研究专题")
        if action:
            self.hub.invoke(action)

    def commands(self):
        from .palette import Command, CommandPalette
        CommandPalette(self, [
            Command("研究专题", "资料库、跨来源问答与简报", self.missions),
            Command("网址试跑", "描述需求，预览首屏规则", lambda: self.missions("trial")),
            Command("存当前资料", "保存到专题并记住阅读位置", lambda: self.missions("save")),
            Command("恢复标签组", "打开专题资料", lambda: self.missions("restore_all")),
            Command("通用采集", "完整规则与批量采集", self.on_collect),
            Command("对读", "并排核对两条记录", self.show_bench),
            Command("地址栏", "搜索已载资料", self.focus_bar, "Ctrl+L")])

    def current_evidence(self):
        p = self._current
        if p.desk and p.desk._selected and p.desk._filter_job is None:
            return p.desk.edition, p.desk._selected
        if isinstance(p.panel, StartPage) and p.panel.results:
            return p.panel.results[p.trail.current.index]
        return None

    def sync_bench(self):
        count = len(self.bench)
        self.bench_btn.configure(text=f"对读  {count}/2", fg=CORAL if count else LIGHT)
        if self._current.panel:
            self._current.panel.request()

    def pin(self):
        if self._current.pending or (self.active and (self.active.busy or self.active._filter_job)):
            return self._tell("正在读取或筛选，请等记录更新后再加入对读。")
        pair = self.current_evidence()
        if pair is None:
            return self._tell("请从搜索结果或阅读页选中一条记录，再按 Ctrl + E。")
        if self.bench.position(*pair) is not None or len(self.bench) == 2:
            return self.show_bench()
        index = self.bench.put(*pair)
        self.sync_bench()
        if len(self.bench) == 2:
            return self.show_bench()
        return self._tell("已加入 " + "AB"[index] + "。选择另一条记录，按 Ctrl + E 并排查看。")

    def show_bench(self):
        if isinstance(self._help, ReadingSheet):
            return self.dismiss_help()
        self.dismiss_help()
        if self._current.pending or (self.active and self.active.busy):
            return self._tell("正在读取资料，请稍后再对读，或按 Esc 停止等待。")
        self._previous_focus = self.focus_get()
        self._help = ReadingSheet(self)
        return "break"

    def cycle_audience(self):
        panel = self._current.panel
        if isinstance(panel, StartPage) and panel.visit.kind == "search":
            panel.cycle_audience()
        else:
            self._tell("在检索结果中按 Ctrl + Shift + K 切换已载资料与演示。")

    def toggle_help(self,event=None):
        if event and isinstance(event.widget,tk.Entry):
            # 地址中的 ? 是普通文本，不能被快捷键吃掉。
            return
        if isinstance(self._help, ShortcutSheet):
            return self.dismiss_help()
        self.dismiss_help()
        self._previous_focus=self.focus_get()
        self._help=ShortcutSheet(self)
        self._tag_children(self._help)
        return "break"

    def dismiss_help(self,restore=True):
        if self._help:
            back=self._previous_focus
            self._help.destroy()
            self._help=self._previous_focus=None
            if restore:
                (back if back and back.winfo_exists() else self.entry).focus_set()
        return "break"

    def _outside_help(self,event):
        if event.widget not in (self.suggest, self.entry):
            self.suggest.close()
        trigger = self.bench_btn if isinstance(self._help, ReadingSheet) else self.help_btn
        if self._help and event.widget is not trigger:
            w=event.widget
            while w is not None and w is not self._help:
                w=w.master
            if w is None:
                self.dismiss_help(restore=False)

    def _escape(self,event):
        if self.suggest.visible and not self._current.pending:
            self.suggest.close()
            return "break"
        return self.dismiss_help() if self._help else self._escape_import(event)

    def _bind_paths(self):
        def guard(action):
            def invoke(e):
                if self.winfo_ismapped():
                    self.suggest.close()
                    if not (action == self.show_bench and isinstance(self._help, ReadingSheet)):
                        self.dismiss_help(restore=False)
                    action()
                    return "break"
            return invoke
        keys = {"<Alt-Left>":self.back,"<Alt-Right>":self.forward,"<Alt-Home>":self.home,
                "<Control-l>":self.focus_bar,"<Control-k>":self.commands,
                "<Control-t>":self.new_tab,"<Control-w>":self.close_tab,"<Control-Shift-T>":self.restore,
                "<Control-r>":self.reload,"<F5>":self.reload,"<Control-f>":self.find,
                "<Control-Tab>":lambda:self.cycle(1),"<Control-Shift-Tab>":lambda:self.cycle(-1),
                "<Control-Prior>":lambda:self.cycle(-1),"<Control-Next>":lambda:self.cycle(1),
                "<Control-Shift-G>": self.on_collect,
                "<Control-Shift-O>": self.browse_batch, "<Control-e>": self.pin,
                "<Control-Shift-E>": self.show_bench, "<Control-Shift-K>": self.cycle_audience,
                "<Control-o>":self.browse,"<Control-j>":self.research,"<Control-d>":self.clip}
        for key,fn in (("<question>",self.toggle_help),("<Escape>",self._escape),
                       ("<ButtonPress-1>",self._outside_help)):
            self._bindings[key]=self.bind_class(self._tag,key,fn)
        for i in range(self._limit):
            keys[f"<Control-Key-{i+1}>"]=lambda n=i:self.show(self.tabs[n]) if n<len(self.tabs) else None
        for key,action in keys.items():
            self._bindings[key] = self.bind_class(self._tag,key,guard(action))

    def cycle(self,step):
        self.show(self.tabs[(self.tabs.index(self._current)+step)%len(self.tabs)])

    def below(self,*_):
        panel=self._current.panel
        if isinstance(panel,StartPage):
            return panel.move(0)
        panel.focus_set()
        return "break"

    def find(self):
        return self._current.panel.focus_filter() if self.active else self.focus_bar()

    def discard(self,*_):
        self._dismiss_address(self._current)
        if self.active and self.active.busy:
            self.cancel()
        self._edited(False)
        self._update_address(self._current.trail.current.address)
        self.message.set("")
        return self.below()

    def _update_address(self, text):
        if hasattr(self, "suggest"):
            self.suggest.close()
        super()._update_address(text)

    def _place_hint(self):
        text=self.address.get()
        if text:
            self.hint.place_forget()
            if not self.clear_btn.winfo_manager():
                self.clear_btn.pack(side="right",fill="y",before=self.entry)
        else:
            self.clear_btn.pack_forget()
            self.hint.place(in_=self.entry,x=3,y=0,relheight=1,relwidth=1,width=-6)
        mode=destination(text)
        self.scope.configure(text={"blocked":"检查网址","external":"系统浏览器"}.get(mode,"本机资料"))
        self.go_btn.configure(text={"external":"外部打开", "search":"检索"}.get(mode, "前往"))

    def _edited(self, editing=True):
        p = self._current
        p.editing = editing
        if p.pending:
            p.pending.edited = editing

    def _restore_edit(self, p):
        self.entry.focus_set()
        self.entry.icursor(p.caret)
        if p.selection:
            self.entry.selection_range(*p.selection)
        else:
            self.entry.selection_clear()
        if self.entry.index("@0") > p.caret or self.entry.index(
                f"@{self.entry.winfo_width()}") < p.caret:
            self.entry.xview(max(0, p.caret-12))

    def _text_changed(self,*_):
        if self._syncing or not self._current:
            return
        self._edited()
        self._current.address=self.address.get()
        self.suggest.schedule()
        self._dismiss_address(self._current)
        self._place_hint()
        self.message.set("")
        if not self.active and self._current.panel:
            self._current.panel.request()

    def _address_reply(self,message):
        self._current.address_notice=message
        return self._tell(message)

    def _dismiss_address(self,p):
        # 地址栏反馈不应覆盖后来的文件错误或用户操作提示。
        if p.address_notice:
            if p.desk and p.panel and p.panel._notice==p.address_notice:
                p.panel._notice=""
                p.panel.request()
            elif p is self._current and self.message.get()==p.address_notice:
                self.message.set(p.feedback)
                if p.panel:
                    p.panel.request()
            p.address_notice=""

    def clear(self):
        self._dismiss_address(self._current)
        self._edited()
        self._update_address("")
        return self.focus_bar()

    def _tell(self,message):
        if self.active:
            self._current.panel._notice=message
            self._current.panel.request()
        else:
            self.message.set(message)
            self._current.panel.request()
        return "break"

    def new_tab(self,_event=None,*,trail=None,background=False):
        if len(self.tabs)>=self._limit:
            return self._tell(f"最多同时打开 {self._limit} 个标签，请先关闭一个。")
        page=ReadingTab(tk.Frame(self.content,bg=K),trail=trail or Trail())
        page.address=page.trail.current.address
        page.frame.bind("<Destroy>",lambda e:self._retire(page) if e.widget is page.frame else None)
        self.tabs.append(page)
        self._title(page)
        if background and self._current:
            self._bar_tabs()
        else:
            self.show(page)
        return "break"

    def _title(self,page):
        v=page.trail.current
        title = {"home": "新标签页", "search": "搜索 · " + v.query if v.query else "浏览资料",
                 "data": "数据趋势", "news": "文摘" if v.editions and v.editions[0].is_digest else "新闻简报"}[v.kind]
        if v.selected:
            title=f"{v.selected.title} · {v.selected.date}" if v.kind=="data" else v.selected.title
        page.title = title.replace("\r"," ").replace("\n"," ")[:256]

    def _snapshot(self,p):
        if p is self._current and p.editing:
            p.caret = self.entry.index("insert")
            p.selection = ((self.entry.index("sel.first"), self.entry.index("sel.last"))
                           if self.entry.selection_present() else None)
        d, v = p.desk,p.trail.current
        if d and p.panel:
            v.editions=(d.edition,)
            v.scope=d.group.get() if len(d._series)>1 else d._series[0]
            v.selected=d._selected
            v.filter_text=d.query.get()
            v.first=p.panel._first[d.kind]
            v.span=d._range
            if d.kind=="news" and p.panel.story.winfo_ismapped():
                story=p.panel.story
                v.scroll=story.yview()[0]
                v.anchor=story.index("@0,0")
                line=story.dlineinfo(v.anchor)
                v.offset=max(0,-line[1]) if line else 0

    def _track_reading(self,p):
        v=p.trail.current
        if p is self._current and v.selected:
            # 不因首页的快捷方式额外保留整份导入文件。关闭记录或历史过期后会自动失效。
            self._reads=[weakref.ref(v)]+[r for r in self._reads if r() is not None and r() is not v][:11]

    def recent_readings(self):
        current={id(v) for t in [*(p.trail for p in self.tabs),*self._closed] for v in t.nodes}
        result=[]
        for ref in self._reads:
            v=ref()
            if not v or id(v) not in current or not v.selected or self.omitted(v.editions[0]):
                continue
            if not any(v.editions[0] is old.editions[0] and v.selected==old.selected for old in result):
                result.append(v)
            if len(result)==3:
                break
        return result

    def resume(self,v,*,background=False):
        if not background:
            for page in self.tabs:
                existing=page.trail.current
                # 同一篇文章在两个标签可能有不同的阅读位置，必须按历史节点判断。
                if existing is v:
                    return self.show(page)
            trail=self._current.trail
            for i,entry in enumerate(trail.nodes):
                if entry is v:
                    return self.history(i-trail.cursor)
        # 已关闭或不在当前历史上：沿用阅读锚点，不能把两个标签的可变游标连在一起。
        return self._visit(replace(v),background)

    def show(self,page):
        old=self._current
        if old and old is not page:
            self._dismiss_address(old)
            self._snapshot(old)
            old.frame.pack_forget()
        self._current=page
        self.message.set(page.feedback)
        if page.panel is None:
            self._draw_page()
        else:
            self._bar_tabs()
            self._update_address(page.address)
            page.panel.request()
        page.frame.pack(fill="both",expand=True)
        self._track_reading(page)
        if page.editing:
            self._restore_edit(page)
        elif page.address != page.trail.current.address or page.trail.current.kind=="home":
            self.entry.focus_set()
        else:
            page.panel.focus_set()
        return "break"

    def close_tab(self,page=None):
        page=page or self._current
        self._retire(page)
        self._snapshot(page)
        if len(page.trail.nodes)>1 or page.trail.current.kind!="home":
            self._closed=(self._closed+[page.trail])[-3:]
        return super().close_tab(page)

    def restore(self):
        if not self._closed:
            return self._tell("本次会话还没有关闭的资料标签。")
        if len(self.tabs)>=self._limit:
            return self._tell("标签已满，请先关闭一个标签。")
        return self.new_tab(trail=self._closed.pop())

    def _replace_content(self,p=None,*,keep_draft=False):
        p=p or self._current
        self._retire(p)
        if p.desk and p.desk.busy:
            p.desk.cancel()
        if p.panel:
            p.panel.destroy()
        if p.desk:
            p.desk.destroy()
        p.panel=p.desk=None
        p.editing = keep_draft
        p.online_preview = False
        if not keep_draft:
            p.address=p.trail.current.address
        p.feedback=p.address_notice=""
        if p is not self._current:
            # 后台完成不能窃取前台焦点；需要时才创建该页控件。
            self._title(p)
            self._bar_tabs()
            return
        self.message.set("")
        self._draw_page()
        self._track_reading(p)
        if p.editing:
            self._restore_edit(p)
        elif p.trail.current.kind=="home":
            self.focus_bar()
        else:
            p.panel.focus_set()

    def _present_document(self, d, query):
        # 只映射下方相位盘；不要先把旧页面装入窗口、抢焦点再马上收起。
        pass

    def _draw_page(self):
        p=self._current
        v=p.trail.current
        draft = p.address if p.editing else None
        self._title(p)
        if v.kind in ("home","search"):
            p.panel=StartPage(self,p)
            p.panel.pack(fill="both",expand=True)
        else:
            # 原程序的同一份资料模型、解析、安全来源、导出、研究夹与 AI。
            d=super().open(v.kind,edition=v.editions[0],query=v.filter_text,group=v.scope or None)
            d.on_load=lambda ed:self._loaded(p,ed)
            if v.span:
                d._window(v.span)
            if v.selected and v.selected in d.rows:
                d._choose(d.rows.index(v.selected))
            v.selected=d._selected
            panel=p.panel=ReaderBoard(self,workspace=self.workspace,still=self.still,page=p)
            panel._first[v.kind]=v.first
            if v.kind=="news" and v.scroll:
                panel.restore_reading(v.selected,v.anchor,v.offset,v.scroll)
            events,change=d.selection_events
            events.bind(change,lambda _:self._selected(p),add="+")
            self._title(p)
            p.address = draft if draft is not None else v.address
        self.winfo_toplevel().title(window_titles.BROWSER)
        self._tag_children(p.panel)
        self._bar_tabs()
        self._update_address(p.address)

    def _selected(self,p):
        if p not in self.tabs or not p.desk or not p.panel:
            return
        v=p.trail.current
        old=v.address
        if v.selected==p.desk._selected:
            return
        v.selected=p.desk._selected
        v.anchor,v.offset,v.scroll="",0,0.
        if not p.editing and p.address==old:
            p.address=v.address
            if p is self._current:
                self._update_address(p.address)
        self._title(p)
        self._bar_tabs()

    def _loaded(self,p,ed):
        if p not in self.tabs or not p.desk:
            return
        self._remember(ed)
        v = p.trail.current
        if ed.fetched_at and v.editions == (ed,):
            # 同内容只刷新本次联机回执，不再增长历史、丢筛选或回到文章起始。
            v.editions = (ed,)

        else:
            v = Visit.document(ed, p.desk._selected)
            if p.online_preview and ed.fetched_at:
                p.trail.nodes[p.trail.cursor] = v
            else:
                p.trail.push(v)
        p.online_preview = False
        if not p.editing:
            p.address=v.address
        self._title(p)
        self._track_reading(p)
        if p is self._current and not p.editing:
            self._update_address(v.address)
        self._bar_tabs()

    def _visit(self,v,background=False):
        if background:
            return self.new_tab(trail=Trail([v]),background=True)
        self._snapshot(self._current)
        self._current.trail.push(v)
        self._replace_content()
        return "break"

    def history(self,delta):
        p=self._current
        if p.trail.can(delta):
            self._snapshot(p)
            p.trail.step(delta)
            self._replace_content()
        return "break"

    def back(self):
        return self.history(-1)

    def forward(self):
        return self.history(1)

    def home(self):
        if self._current.trail.current.kind=="home":
            return self.clear()
        return self._visit(Visit())

    def reload(self):
        # 刷新只重读已在内存的资料。采集、读取文件、外部网址都不自动重放。
        if self._current.pending or (self.active and self.active.busy):
            return self._tell("请先停止等待，或在新标签浏览其他资料。")
        p=self._current
        self._snapshot(p)
        v=p.trail.current
        if v.kind=="search":
            v.editions=self.sources()
            v.index=v.first=0
        self._replace_content()
        return "break"

    def omitted(self, edition):
        return any(ref() is edition for ref in self._omitted)

    def omit(self, ed):
        """仅移出之后的工作台和检索，不改动旧历史节点、原件、对读和显式收藏。"""
        if is_demo(ed):
            return
        self.recents[:] = [item for item in self.recents if item != ed]
        refs = [ref for ref in self._omitted if ref() is not None]
        others = [p.desk.edition for p in self.tabs if p.desk and p.desk.edition == ed]
        for edition in [ed, *others]:
            if not any(ref() is edition for ref in refs):
                refs.append(weakref.ref(edition))
        self._omitted = refs
        self._tell("已移出本次检索，原文件、旧标签和对读不变。可重新导入；旧结果按 F5 更新。")

    def _remember(self, ed):
        # 打开内置说明不挤走用户刚载入的文件。最近五份与正在阅读的资料共同参与搜索。
        if not is_demo(ed) and not self.omitted(ed):
            super()._remember(ed)

    def sources(self):
        result=[]
        active = (p.desk.edition for p in self.tabs if p.desk and not is_demo(p.desk.edition))
        for ed in (*self.recents, *active, *self._samples.values()):
            if ed not in result and not self.omitted(ed):
                result.append(ed)
        return tuple(result)

    def latest(self,kind):
        return next((e for e in self.recents if e.kind==kind),self._samples[kind])

    def open(self,kind,*,edition=None,row=None,background=False):
        self._visit(Visit.document(edition or self.latest(kind),row),background)
        return None if background else self.active

    def read_online(self, kind):
        """仅由首页的明确点击发起；站点名称和 URL 从不取自输入数据。"""
        if kind not in ("data", "news"):
            return "break"
        if self._current.pending or (self.active and self.active.busy):
            return self._tell("正在读取，按 Esc 可停止等待。")
        previous = next((e for e in self.sources() if e.kind == kind and e.fetched_at), self._samples[kind])
        desk = self.open(kind, edition=previous)
        if desk is not None:
            self._current.online_preview = True
            desk.fetch()
        return "break"

    @staticmethod
    def _retire(p):
        job,p.pending=p.pending,None
        if job:
            job.stopped.set()
        if job and job.timer:
            p.frame.after_cancel(job.timer)
            job.timer=None

    def cancel(self):
        self.suggest.close()
        self.dismiss_help(restore=False)
        # 主程序切回通用采集也会调用此方法，隐藏窗口不应收到迟到文件或抢走标题、焦点。
        self._escape_import(None)
        super().cancel()

    def _escape_import(self,_event):
        p=self._current
        if p and p.pending:
            self._retire(p)
            if p.desk:
                p.desk.cancel()
            else:
                p.feedback="已停止等待，保留原页面。"
                self._tell(p.feedback)
            return "break"

    def browse_batch(self):
        return self.browse(multiple=True)

    def browse(self, *, multiple=False):
        # 文件是待验证的输入，不是已经访问过的页面。成功前保留当前内容及历史分支。
        p=self._current
        if p.pending or (p.desk and p.desk.busy):
            return self._tell("正在读取资料，按 Esc 可停止等待。")
        options = {"parent": self, "filetypes": [
            ("数据、采集文摘和订阅", "*.csv *.jsonl *.json *.rss *.atom *.xml"),
            ("采集结果与表格", "*.csv *.jsonl *.json"), ("新闻订阅", "*.rss *.atom *.xml"),
        ]}
        if multiple:
            paths = filedialog.askopenfilenames(title="批量打开资料（最多 5 份）", **options)
        else:
            path = filedialog.askopenfilename(title="打开本地资料或采集结果", **options)
            paths = (path,) if path else ()
        if paths and p is self._current and p in self.tabs:
            self.import_paths(paths, multiple=multiple)
        return "break"

    def import_paths(self, paths, *, multiple=False):
        """仅提交显式选择的路径。返回是否已派发；成功读取后才更新当前页与历史。"""
        p = self._current
        if not paths or p is None or p not in self.tabs:
            return False
        if p.pending or (p.desk and p.desk.busy):
            self._tell("正在读取资料，按 Esc 可停止等待。")
            return False
        if len(paths) > 5:
            self._tell("一次最多打开 5 份资料。本次未读取文件，请重新选择。")
            return False
        if not multiple and len(paths) != 1:
            self._tell("一次打开多份资料请使用批量打开。")
            return False
        self._dismiss_address(p)
        job=p.pending=PendingImport()
        p.feedback=""
        if p.desk:
            p.desk._token+=1
            job.token=p.desk._token
            p.desk._busy(True)
            p.desk._tell("正在读取，当前画面仍为上一份结果。")
        try:
            if multiple:
                target, args = _read_batch, (tuple(map(Path, paths)), job.replies, job.stopped)
            else:
                target, args = _read_local, (Path(paths[0]), job.replies)
            start_worker(threading.Thread(target=target, args=args, daemon=True))
        except RuntimeError:
            job.replies.put((None,"暂时无法启动读取，请稍后再试。"))
            self._poll_import(p, job)
            return False
        self._poll_import(p, job)
        return True

    def _poll_import(self,p,job):
        job.timer=None
        if job is not p.pending:
            return
        if p.desk and (not p.desk.busy or p.desk._token!=job.token):
            # 页内“停止等待”和 Esc 均使旧结果失效。
            self._retire(p)
            return
        try:
            ed,error=job.replies.get_nowait()
        except queue.Empty:
            if not p.desk and not job.delayed and 1000*(time.monotonic()-job.started)>=WAIT_MS:
                job.delayed=True
                p.feedback="正在读取本地资料，按 Esc 可停止等待。"
                if p is self._current:
                    self._tell(p.feedback)
            job.timer=p.frame.after(32,self._poll_import,p,job)
            return
        self._retire(p)
        if p.desk:
            p.desk._busy(False)
        if ed is None:
            p.feedback="读取失败，保留当前页面。"+error
            if p.desk:
                p.desk._tell(p.feedback,error=True)
            elif p is self._current:
                self._tell(p.feedback)
            return
        self._snapshot(p)
        if isinstance(ed, tuple):
            for item in reversed(ed):
                self._remember(item)
            if p.trail.current.kind != "home":
                p.trail.push(Visit())
            p.trail.current.shelf_start = 0
            self._replace_content(p, keep_draft=job.edited)
            p.feedback = f"已载入 {len(ed)} 份不重复资料。按 Ctrl + L 搜索，或点开任意一份。"
            if p is self._current:
                self._tell(p.feedback)
        else:
            self._remember(ed)
            p.trail.push(Visit.document(ed))
            self._replace_content(p,keep_draft=job.edited)

    def search(self,text,*,background=False):
        if not background and self._current.trail.current.kind=="search" and text==self._current.trail.current.query:
            return self.reload()
        return self._visit(Visit("search",text,self.sources()),background)

    def go(self):
        self.suggest.close()
        text=self.address.get().strip()
        mode=destination(text)
        if mode=="home":
            return self.home()
        if mode=="blocked":
            return self._address_reply("请输入完整的公网 HTTP(S) 网址，不能包含账号、密码或本地地址。")
        if mode=="external":
            # 站内来源仍只允许原有官方白名单，外部网址仅由地址栏主动提交。
            try:
                opened=webbrowser.open(text,new=2)
            except (OSError,webbrowser.Error,ValueError):
                opened=False
            if opened:
                self._edited(False)
                self._update_address(self._current.trail.current.address)
                return self._address_reply("已交给系统浏览器打开，未抓取网页。")
            return self._address_reply("系统浏览器未响应，请复制网址后自行打开。")
        if len(text)>512:
            return self._address_reply("本地检索限 512 个字符，请缩短关键词。")
        return self.search(text)
