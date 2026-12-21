"""星 STARRY · 黑白分析工位。为相位浏览提供基础绘制；独立黑白工位仍供开发回放。"""
from __future__ import annotations

import math
import tkinter as tk
from datetime import date
from decimal import Decimal, ROUND_FLOOR
from tkinter import font, ttk

from .. import window_titles
from .discovery import _format, _short
from .theme import (
    ACCENT, ACCENT_SOFT_2, BG, BORDER, BORDER_STRONG, CARD, CARD_2, CARD_HOVER,
    FAMILY, FAINT, INPUT_BG, MUTED, TEXT, apply_dark_titlebar,
)
from .text_flow import insert_readable
from .widgets import scrollbar

# 保留基础绘制器标识供子类使用，颜色来自同一套晴册语义。
K, P, S, H = BG, CARD, CARD_2, CARD_HOVER
R, EDGE = BORDER, BORDER_STRONG
MUTE, LIGHT, WHITE = FAINT, MUTED, TEXT


class Station(tk.Canvas):
    """同一浏览器会话的另一个阅读视图。原有采集与授权入口继续保留。"""

    # 允许相位盘定制已选状态；纯黑白工位的字色和填充不变。
    text_family = FAMILY
    compact_story_size = 16
    accent = WHITE
    nav_active = (WHITE, K, H, K)

    def __init__(self, host, *, page=None):
        self.bound_page = page
        super().__init__(page.frame if page else host, highlightthickness=0, bd=0, bg=K, takefocus=1)
        self.host, self.root = host, host.winfo_toplevel()
        self.scale = min(1.14 if page else 1.24, max(1, float(self.tk.call("tk", "scaling")) / (96/72)))
        self.heading_family = getattr(host, "_title_family", self.text_family)
        self.faces, self.targets, self.observers = {}, {}, []
        self._job = self.held = self.hot = self.focused = None
        self._first = {"data": 0, "news": 0}
        self.pages, self.points, self.graph = {}, [], None
        self._subscriptions = []
        self._notice = ""
        self.root.caption_palette = (K, R, WHITE)
        if not self.bound_page:
            self.root.title("星 STARRY   /   数据分析工位")
        apply_dark_titlebar(self.root)
        icon = tk.PhotoImage(master=self.root, width=24, height=24)
        icon.put(K, to=(0, 0, 24, 24))
        for x, height in ((4, 8), (10, 16), (16, 12)):
            icon.put(WHITE, to=(x, 20-height, x+4, 20))
        self.icon = icon
        if not self.bound_page:
            self.root.iconphoto(False, icon)
        self.filter_text = page.desk.query if page else host.address
        self.filter_entry = tk.Entry(self, font=self.face(15), textvariable=self.filter_text, insertbackground=WHITE,
                             fg=WHITE, bg=INPUT_BG, bd=0, highlightthickness=0, width=4,
                             selectforeground=WHITE, selectbackground=ACCENT_SOFT_2, selectborderwidth=0)
        self.hint = tk.Label(self, text="筛选年份、指标或新闻标题", bg=K, fg=MUTE, font=self.face(14),
                             cursor="xterm", padx=2, anchor="w")
        self.hint.bind("<Button-1>", self.focus_filter)
        self.story = tk.Text(self, wrap="char", font=self.face(17), fg=LIGHT, bg=P, bd=0,
                             spacing2=7, spacing3=12, highlightthickness=0, selectbackground=ACCENT_SOFT_2,
                             selectforeground=WHITE, state="disabled", padx=2, pady=0)
        self.story.tag_configure("head", font=self.face(23, bold=True), spacing3=20, foreground=WHITE)
        self.story.tag_configure("meta", font=self.face(13), spacing1=18, foreground=MUTE)
        self._story_at = None
        self._reading_anchor = self._reading_job = self._metrics_job = None
        self.story_bar = scrollbar(self,self.story.yview)
        self.story_bar.configure(takefocus=False)
        if self.bound_page:
            # 仅覆盖预览正文滚动条，不能改变采集页和宿主主题。
            style = ttk.Style(self)
            name = "Reader.Dark.Vertical.TScrollbar"
            if not style.configure(name):
                style.configure(name, background=BORDER_STRONG)
                style.map(name, background=[("pressed", ACCENT), ("active", MUTED)])
            self.story_bar.configure(style=name)
        self.story.configure(yscrollcommand=self._scroll_feedback)
        self.story.bind("<Map>",self._story_mapped,add="+")
        # 嵌入浏览器时仅绑定本页资料，不占用第二个标签；盘内检索与地址栏互不覆盖。
        for which in ((page.desk.kind,) if page else ("data", "news")):
            if page:
                desk = page.desk
            else:
                if host.active:
                    host.new_tab()
                desk = host.open(which)
            self.pages[which] = page or host._current
            self.watch(desk.status)
            events,change=desk.selection_events
            binding=events.bind(change,lambda _,d=desk:self._changed(d),add="+")
            self._subscriptions.append((events,change,binding))
        self.watch(self.filter_text)
        self.bind("<Configure>", self.request)
        self.bind("<Motion>", self.hover)
        self.bind("<Leave>", self.hover)
        self.bind("<ButtonPress-1>", self.press)
        self.bind("<ButtonRelease-1>", self.release)
        self.bind("<MouseWheel>", self.wheel)
        self.bind("<Map>", self._mapped)
        self.bind("<Destroy>", self._cleanup)
        for widget in (self, self.filter_entry, self.story):
            widget.bind("<FocusIn>", self.request)
            widget.bind("<FocusOut>", self.request)
            for sequence, action in (
                ("<Control-l>", self.focus_filter), ("<Control-f>", self.focus_filter),
                ("<Control-d>", self.host.clip), ("<Control-j>", self.host.research),
                ("<Control-t>", self.tab_hint), ("<Control-w>", self.tab_hint),
                ("<Control-o>", self.host.browse), ("<F1>", lambda: self.choose("data")),
                ("<F2>", lambda: self.choose("news")), ("<Escape>", self.clear),
                ("<Tab>", lambda: self.step(1)), ("<Shift-Tab>", lambda: self.step(-1)),
            ):
                widget.bind(sequence, lambda _, f=action: self.call(f))
        self.filter_entry.bind("<Return>", lambda _: self.call(self.desk._render))
        self.filter_entry.bind("<Down>", lambda _: self.call(self.focus_set))
        self.bind("<Down>", lambda _: self.move_row(1))
        self.bind("<Up>", lambda _: self.move_row(-1))
        self.bind("<Left>", lambda _: self.move_row(-1 if self.desk.kind == "news" else 1))
        self.bind("<Right>", lambda _: self.move_row(1 if self.desk.kind == "news" else -1))
        self.bind("<Return>", self.run_key)
        self.bind("<space>", self.run_key)
        self.place(x=0, y=0, relwidth=1, relheight=1)
        if page is None:
            self.choose("data")

    @property
    def desk(self):
        return self.bound_page.desk if self.bound_page else self.host.active

    def _mapped(self, *_):
        self.root.title("星 STARRY   /   数据分析工位")
        self.focus_set()
        self.request()

    def watch(self, var):
        self.observers.append((var, var.trace_add("write", self.request)))

    def _cleanup(self, event):
        if event.widget is self:
            if self._job:
                self.after_cancel(self._job)
            if self._reading_job:
                self.after_cancel(self._reading_job)
            if self._metrics_job:
                self.after_cancel(self._metrics_job)
            for var, key in self.observers:
                var.trace_remove("write", key)
            for events,change,binding in self._subscriptions:
                if events.winfo_exists():
                    events.unbind(change,binding)

    def tab_hint(self):
        self._notice = "工位预览用 F1 / F2 切换数据和新闻。原浏览器支持多标签。"
        self.request()

    def _changed(self, desk):
        # 首次布局前容量未知；不能把被选记录误放在只有一行的末页。
        if desk is self.desk and desk._selected in desk.rows and (not self.bound_page or hasattr(self,"capacity")):
            self._keep_visible(desk.rows.index(desk._selected))
        self.request()

    def original(self):
        self.destroy()
        self.root.title(window_titles.BROWSER)
        self.host.focus_bar()

    def request(self, *_):
        if self._job is None and self.winfo_exists():
            self._job = self.after_idle(self.paint)

    def call(self, fn):
        self._notice = ""
        if self.bound_page and fn in (self.desk.reset, self.desk.fetch):
            self.host._snapshot(self.bound_page)
        fn()
        if self.winfo_exists():
            self.request()
        return "break"

    def choose(self, kind):
        if self.bound_page:
            if kind != self.desk.kind:
                self.host.open(kind)
            return
        self.host.show(self.pages[kind])
        self.focused = self.held = self.hot = None
        self.focus_set()
        self.request()

    def clear(self):
        if self.bound_page:
            self.desk.clear()
        else:
            self.host.clear()
        self.filter_entry.focus_set()

    def focus_filter(self, *_):
        self.focused = None
        self.filter_entry.focus_set()
        self.filter_entry.selection_range(0, "end")
        self.filter_entry.icursor("end")
        self.request()
        return "break"

    def step(self, direction):
        order = ["find", *(key for key in self.targets if key!="findlabel")]
        key = "find" if self.focus_get() == self.filter_entry else self.focused
        index = order.index(key) + direction if key in order else (0 if direction == 1 else -1)
        key = order[index % len(order)]
        if key == "find":
            self.focus_filter()
        else:
            self.focused = key
            self.focus_set()

    def run_key(self, *_):
        if self.focused in self.targets:
            return self.call(self.targets[self.focused][-1])
        return "break"

    def hit(self, event):
        for key, (x, y, u, v, _) in self.targets.items():
            if x <= event.x < u and y <= event.y < v:
                return key

    def on_graph(self, event):
        if self.graph and self.points:
            x, y, u, v = self.graph
            return x <= event.x <= u and y <= event.y <= v

    def hover(self, event):
        hot = self.hit(event)
        cursor = "hand2" if hot else "crosshair" if self.on_graph(event) else ""
        if self["cursor"] != cursor:
            self.configure(cursor=cursor)
        if hot != self.hot:
            self.hot = hot
            self.request()

    def press(self, event):
        self.focus_set()
        self.held = self.hit(event) or ("plot" if self.on_graph(event) else None)
        self.focused = None
        self.request()

    def release(self, event):
        key, self.held = self.held, None
        if key == "plot" and self.on_graph(event):
            idx = min(range(len(self.points)), key=lambda n: abs(self.points[n][0]-event.x))
            self.select(idx)
        elif key and key == self.hit(event):
            self.call(self.targets[key][-1])
        elif self.winfo_exists():
            self.request()

    def select(self, index):
        d = self.desk
        if 0 <= index < len(d.rows) and not d.busy and d._filter_job is None:
            d._choose(index)
            self._keep_visible(index)

    def _keep_visible(self, index):
        kind = self.desk.kind
        n = len(self.desk.rows)
        index = index if kind == "news" else n-index-1
        start = self._first[kind]
        self._first[kind] = min(index, max(start, index-getattr(self, "capacity", 1)+1))
        self.request()

    def move_row(self, step):
        d = self.desk
        if d.rows and d._selected:
            pos = d.rows.index(d._selected)
            self.select(max(0, min(len(d.rows)-1, pos + (step if d.kind == "news" else -step))))
        return "break"

    def wheel(self, event):
        self.move_row(-1 if event.delta > 0 else 1)

    def face(self, size=14, bold=False, mono=False):
        key = size, bold, mono
        if key not in self.faces:
            family = "Consolas" if mono else self.heading_family if bold else self.text_family
            self.faces[key] = font.Font(self, family=family,
                                        size=-round(size*self.scale), weight="bold" if bold else "normal")
        return self.faces[key]

    def label(self, x, y, text, size=14, ink=WHITE, anchor="w", bold=False, mono=False, limit=None):
        font_ = self.face(size, bold, mono)
        text = _short(str(text), font_, max(1, limit)) if limit is not None else str(text)
        return self.create_text(round(x), round(y), text=text, font=font_, fill=ink, anchor=anchor, tags="ink")

    def box(self, x, y, u, v, fill="", edge="", weight=1):
        self.create_rectangle(x, y, u, v, fill=fill, outline=edge, width=weight, tags="ink")

    def rule(self, *coords, ink=R, width=1, **options):
        self.create_line(*coords, fill=ink, width=width, tags="ink", **options)

    def dot(self, x, y, r, fill, edge="", width=1):
        self.create_oval(x-r, y-r, x+r, y+r, fill=fill, outline=edge, width=width, tags="ink")

    def target(self, key, rect, action):
        self.targets[key] = (*rect, action)

    def button(self, key, rect, text, action, *, primary=False, size=14, enabled=True):
        x, y, u, v = rect
        if enabled:
            self.target(key, rect, action)
        flip = (key == self.hot or key == self.held) and enabled
        fill = (WHITE if not flip else MUTE) if primary and enabled else (H if flip else P)
        ink = (K if primary else WHITE) if enabled else MUTE
        self.box(x, y, u, v, fill, LIGHT if flip else EDGE if enabled else R)
        self.label((x+u)/2, (y+v)/2, text, size, ink, "center", primary, limit=u-x-8)

    def margins(self, narrow):
        return (71, 91) if narrow else (80, 100)

    def paint(self):
        self._job = None
        w, h = self.winfo_width(), self.winfo_height()
        if w < 850 or h < (508 if self.bound_page else 560) or not self.desk:
            return
        self.delete("ink")
        self.targets.clear()
        self.points, self.graph = [], None
        d, row = self.desk, self.desk._selected
        self.narrow = w < 1080 or h < 720
        top, footer = self.margins(self.narrow)
        nav = 0 if self.bound_page else 96 if self.narrow else 112
        bottom = h-footer
        right = w - max(276, min(400, int(w*.29)))
        self.header(w, top)
        if nav:
            self.navigation(nav, top, bottom)
        x, y, u, v = nav+10, top+9, right-6, bottom-6
        if d.kind == "data":
            self.story.place_forget()
            self._story_at = None
            self.trend(x, y, u, v, d, row)
            self.records(right+5, y, w-13, v, d, row)
        else:
            # 新闻工位给正文与标题队列各一块独立的屏幕。
            split = nav+round((w-nav)*.48)
            self.news(x, y, split-5, v, d, row)
            self.reader(split+6, y, w-13, v, d, row)
        self.commands(w, bottom, d)
        if self.focused in self.targets and self.focus_get() == self:
            a, b, c, e, _ = self.targets[self.focused]
            self.box(a+3, b+3, c-3, e-3, edge=K, weight=3)
            self.box(a+3, b+3, c-3, e-3, edge=WHITE)
            self.rule(a+4, b+16, a+4, b+4, a+18, b+4, ink=WHITE, width=3)

    def header(self, w, top):
        d = self.desk
        cy = (top-2)//2
        # 单色字标和分隔条。右端始终显示筛选口径，提供本地搜索和清空。
        self.hint.configure(text="筛选本页年份或指标" if d.kind == "data" else "筛选本页新闻标题或摘要")
        self.box(0, 0, w, top-1, S)
        self.rule(0, top, w, top, ink=EDGE)
        for i, n in enumerate((12, 24, 30, 19)):
            self.box(20+i*8, cy+13-n, 24+i*8, cy+13, WHITE)
        self.label(65, cy-8, "星", 22, bold=True)
        self.label(65, cy+15, "STARRY", 12, LIGHT, bold=True, mono=True)
        self.rule(143, 14, 143, top-15, ink=EDGE)
        self.label(163, cy-8, "数据分析工位", 19, bold=True)
        self.label(164, cy+15, "ANALYSIS  /  STATION", 12, MUTE, mono=True)
        left, end = max(360, int(w*.36)), w-20
        self.box(left, cy-21, end, cy+21, K, WHITE if self.focus_get() == self.filter_entry else EDGE,
                 2 if self.focus_get() == self.filter_entry else 1)
        self.dot(left+21, cy-2, 6, K, WHITE, 2)
        self.rule(left+26, cy+3, left+32, cy+9, ink=WHITE, width=2)
        self.filter_entry.place(x=left+45, y=cy-16, width=end-left-148, height=32)
        if self.host.address.get():
            self.hint.place_forget()
            self.button("clear", (end-81, cy-14, end-8, cy+14), "清空", self.clear, size=13)
        else:
            self.hint.place(x=left+47, y=cy-16, width=end-left-154, height=32)
            self.label(end-18, cy, "CTRL + L", 13, MUTE, "e", mono=True)
            self.target("findlabel", (end-96, cy-20, end, cy+20), self.focus_filter)

    def navigation(self, nav, top, bottom):
        choices = [
            ("data", "数据", lambda: self.choose("data")),
            ("news", "新闻", lambda: self.choose("news")),
            ("notes", "研究夹", self.host.research),
            ("search", "检索", self.host.on_search),
            ("ai", "AI 助手", self.host.ai),
            ("collect", "采集", self.host.on_collect),
        ]
        step = int((bottom-top-16)/len(choices))
        for i, (key, name, action) in enumerate(choices):
            a, b = 12, top+9+i*step
            c, e = nav-2, b+step-5
            self.target(key, (a, b, c, e), action)
            active = self.desk.kind == key
            hot = self.hot == key
            bg, main, sub, stripe = self.nav_active
            ink, sub = (main, sub) if active else (WHITE, MUTE)
            self.box(a, b, c, e, bg if active else H if hot else S,
                     self.accent if active else WHITE if hot else R)
            self.label(a+9, b+12, f"{i+1:02d}", 12, sub, bold=True, mono=True)
            if active:
                for j in range(4):
                    self.rule(c-12-j*5, b+7, c-17-j*5, b+15, ink=stripe, width=2)
            else:
                self.rule(c-19, b+12, c-8, b+12, ink=EDGE)
            self.label((a+c)/2, (b+e)/2+7, name, 15, ink, "center", True)
        self.rule(nav+3, top+9, nav+3, bottom-6, ink=R)

    def panel(self, x, y, u, v, title, code):
        self.box(x, y, u, v, P, EDGE)
        self.box(x+1, y+1, u-1, y+38, H)
        self.rule(x, y+38, u, y+38, ink=R)
        self.box(x+11, y+12, x+14, y+26, self.accent)
        self.label(x+23, y+19, title, 15, bold=True)
        self.label(u-13, y+19, code, 13, LIGHT, "e", mono=True)

    def trend(self, x, y, u, v, d, row):
        self.panel(x, y, u, v, "指标监测", "01  /  SERIES")
        if row is None:
            self.label((x+u)/2, (y+v)/2, "[ ! ]   无匹配记录，请清空筛选", 17, LIGHT, "center")
            return
        pad = 18 if self.narrow else 26
        fy = y+65 if self.narrow else y+73
        index = d._indices[row.date]
        previous = d._all[index-1] if index else None
        w = u-x
        gap = min(205, max(158, int(w*.28)))
        self.label(x+pad, fy, row.title, 16, LIGHT, bold=True, limit=w-gap-pad*2-8)
        big = _format(row.value)
        size = 45 if self.narrow else 52
        available = w-gap-pad*2-self.face(15).measure(row.unit)-16
        while size > 20 and self.face(size, True, True).measure(big)>available:
            size -= 1
        face = self.face(size, True, True)
        value_y = fy + (38 if self.narrow else 46)
        self.label(x+pad, value_y, big, size, WHITE, bold=True, mono=True, limit=available)
        self.label(x+pad+min(available,face.measure(big))+12, value_y+6, row.unit, 15, LIGHT, limit=55)
        self.rule(u-gap-8, fy-9, u-gap-8, value_y+19, ink=R)
        self.label(u-pad, fy, row.date, 18, WHITE, "e", True, True)
        self.label(u-pad, value_y-7, d._delta(row), 17, WHITE, "e", True, True, gap-9)
        self.label(u-pad, value_y+16, f"较 {previous.date}" if previous else "首条记录", 12, MUTE, "e")
        low = value_y + (40 if self.narrow else 47)
        self.graphic(x+pad, low, u-pad, v-(62 if self.narrow else 69), d, row)
        self.rule(x+1, v-47, u-1, v-47, ink=R)
        for i, n in enumerate((0, 10, 5)):
            a = x+12+i*(84 if self.narrow else 87)
            self.button("range"+str(n), (a, v-38, a+76, v-8), "全部" if not n else f"近 {n} 期",
                        lambda n=n: d._window(n), primary=d._range==n, size=13)
        n = len(d._series)
        if n>1:
            self.button("series", (u-170, v-38, u-12, v-8), f"下一指标 {d.group.current()+1}/{n}",
                        self.cycle, size=13)
        else:
            self.label(u-14, v-23, f"{d.rows[0].date} — {d.rows[-1].date}", 13, LIGHT, "e", mono=True)

    def cycle(self):
        d = self.desk
        d.group.current((d.group.current()+1)%len(d._series))
        d._render()

    def graphic(self, x, y, u, v, d, row):
        rows = d.rows
        vals = [r.value for r in rows]
        dates = [date.fromisoformat((r.date+"-01-01")[:10]).toordinal() for r in rows]
        lo, hi = min(vals), max(vals)
        span = hi-lo or max(abs(hi)/10, Decimal(1))
        goal = span / (3 if self.narrow else 4)
        mag = Decimal(10)**goal.adjusted()
        tick = next(Decimal(k)*mag for k in ("1","1.5","2","2.5","3","4","5","6","8","10") if Decimal(k)*mag>=goal)
        bottom = (lo/tick).to_integral_value(rounding=ROUND_FLOOR)*tick
        ticks = max(2, int((hi-bottom)/tick)+1)
        ceiling = bottom+tick*ticks
        unit, suffix = (100000000,"亿") if max(abs(lo),abs(hi))>=100000000 else (10000,"万") if max(abs(lo),abs(hi))>=10000 else (1,"")
        labels = [_format((ceiling-i*tick)/unit)+suffix for i in range(ticks+1)]
        left = x+min((u-x)*.26,max(self.face(13).measure(t) for t in labels)+16)
        right = u-9
        height = v-y
        self._has_bars = show_bars = height >= 188 and len(rows) <= 168 and any(d._indices[r.date] for r in rows)
        h = y+round(height*.67) if show_bars else v-24
        self.graph = left-6, y-8, u, v-15
        self.points = [(left+(right-left)*(t-dates[0])/(dates[-1]-dates[0]) if dates[-1]!=dates[0] else (right+left)/2,
                        h-float((value-bottom)/(ceiling-bottom))*(h-y)) for t,value in zip(dates,vals)]
        for i, name in enumerate(labels):
            yy = y+(h-y)*i/ticks
            self.rule(left, yy, right, yy, ink=R, dash=(2,4))
            self.rule(left-5, yy, left, yy, ink=LIGHT)
            self.label(left-11, yy, name, 13, LIGHT, "e", limit=left-x-8)
        self.rule(left, y, left, h, right, h, ink=EDGE)
        deltas = [r.value-d._all[d._indices[r.date]-1].value if d._indices[r.date] else None for r in rows]
        if show_bars:
            zero = (h+v-9)/2
            half = max(12,(v-h-48)/2)
            self.rule(left, zero, right, zero, ink=EDGE)
            self.label(left-11, zero, "期差", 12, MUTE, "e")
            peak = max((abs(c) for c in deltas if c is not None), default=1) or 1
        previous = -math.inf
        max_label = max(self.face(13,mono=True).measure(t.date) for t in (rows[0],rows[-1]))
        n = len(rows)
        width = max(1,min(10, (right-left)/n*.25))
        for i,(xx,yy) in enumerate(self.points):
            if (i==n-1 or (xx-previous>=max_label+20 and right-xx>=max_label+20)):
                self.rule(xx,h,xx,h+5,ink=EDGE)
                self.label(xx, v-4, rows[i].date, 13, LIGHT, "e" if i==n-1 and n>1 else "center", mono=True)
                previous=xx
            if n < 28:
                self.rule(xx, y, xx, h, ink=BORDER)
            value = deltas[i]
            if show_bars and value is not None and n<=168:
                self.box(xx-width, zero, xx+width, zero-half*float(value/peak), WHITE if value>0 else P, LIGHT)
        if n>1:
            self.rule(*[z for pt in self.points for z in pt], ink=WHITE, width=2, joinstyle="round")
        for i,(xx,yy) in enumerate(self.points):
            if rows[i]==row:
                self.rule(xx,y-4,xx,v-22,ink=LIGHT,dash=(4,4))
                self.dot(xx,yy,7, P, WHITE, 2)
                self.dot(xx,yy,3,WHITE)
            elif n<=30:
                self.dot(xx,yy,3,P,WHITE)

    def records(self, x, y, u, v, d, row):
        self.panel(x, y, u, v, "来源与明细", "02  /  LOG")
        if not row:
            self.label(x+19, y+78, "[ 0 ]  无可用记录", 15, MUTE)
            return
        top = y+(129 if self.narrow else 153)
        count = len(d.rows)
        half = (top-y-40)//2
        active = d.rows.index(row)
        cx, cy = x+half+4, y+40+half
        radius = min(37,half-10)
        self.dot(cx,cy,radius+4,K,R)
        for i in range(36):
            angle = 2*math.pi*i/36 - math.pi/2
            dx, dy = math.cos(angle), math.sin(angle)
            self.rule(cx+dx*(radius-5), cy+dy*(radius-5), cx+dx*radius, cy+dy*radius,
                      ink=WHITE if i<max(1,round(36*(count-active)/count)) else R,width=2)
        cursor = f"{count-active:02d}/{count:02d}" if count < 100 else str(count-active)
        self.label(cx,cy-9,"表序",10,MUTE,"center")
        self.label(cx,cy+8,cursor,11 if self.narrow else 14,WHITE,"center",True,True)
        a = cx+radius+18
        self.label(a, cy-22, row.source, 14, WHITE, bold=True, limit=u-a-8)
        self.label(a, cy, d.edition.label, 13, LIGHT, limit=u-a-8)
        self.label(a, cy+21, "SP.POP.TOTL" if d.edition.world_bank_population(row) else f"{count} 条记录",
                   13, MUTE, mono=d.edition.world_bank_population(row), limit=u-a-8)
        if row.link and d.source_allowed(row.link):
            self.target("link",(a-3,cy-34,u-13,cy+34),d._open_source)
            self.rule(a+1,cy-11,min(a+self.face(14,True).measure(row.source),u-12),cy-11,ink=LIGHT)
        bar = top+31
        self.box(x+1,top,u-1,bar,H)
        self.label(x+16, top+15, "时间", 13, LIGHT)
        self.label(u-15, top+15, f"数值   /   {row.unit}" if row.unit else "数值",13,LIGHT,"e",limit=u-x-116)
        self.capacity = max(1,int((v-bar-39)/(32 if self.narrow else 35)))
        start = self._first["data"] = max(0,min(count-self.capacity,self._first["data"]))
        dh = (v-bar-39)/self.capacity
        for k in range(start,min(start+self.capacity,count)):
            i = count-k-1
            item = d.rows[i]
            b = bar+(k-start)*dh
            self.target(f"row{i}",(x+1,b,u-1,b+dh),lambda i=i:self.select(i))
            lit = item == row
            bg = WHITE if lit else H if self.hot==f"row{i}" else P
            ink = K if lit else WHITE
            self.box(x+1,b,u-1,b+dh,bg)
            self.rule(x+12,b+dh,u-11,b+dh,ink=BORDER)
            self.label(x+16,b+dh/2,item.date,14,ink,bold=lit,mono=True)
            a = self.face(14,lit,True).measure(item.date)+33
            self.label(u-16,b+dh/2,_format(item.value),15,ink,"e",lit,True,u-x-a-12)
        self.pager(x,u,v,count,start,d.kind)

    def pager(self, x, u, v, count, start, kind, *, descending=False):
        self.rule(x,v-38,u,v-38,ink=R)
        first, last = start+1, min(count,start+self.capacity)
        if descending:
            first, last = count-last+1, count-first+1
        page=f"{first:02d} - {last:02d}   /   {count:02d}"
        if self.face(13,mono=True).measure(page)>u-x-120:
            page=f"{first:02d}–{last:02d}/{count:02d}"
        self.label(x+15,v-19,page,13,LIGHT,mono=True)
        for i,(label,step) in enumerate((("↑",-1),("↓",1))):
            a = u-93+42*i
            def flip(step=step):
                bound = count-1 if descending else count-self.capacity
                page_start = max(0,min(bound,start+step*self.capacity))
                self._first[kind] = page_start
                self.select(page_start if kind=="news" else count-page_start-1)
            self.button("up" if i==0 else "down",(a,v-33,a+35,v-6),label,flip,
                        enabled=(start>0 if i==0 else start+self.capacity<count))

    def news(self,x,y,u,v,d,row):
        self.panel(x,y,u,v,"新闻序列","01  /  FEED")
        if not row:
            self.label(x+20,y+84,"[ ! ]   无匹配的新闻",17,LIGHT)
            return
        count = len(d.rows)
        self.capacity = max(1,int((v-y-78)/(65 if self.narrow else 78)))
        start = self._first["news"] = max(0,min(count-self.capacity,self._first["news"]))
        dh = (v-y-78)/self.capacity
        for i,item in enumerate(d.rows[start:start+self.capacity],start):
            b = y+39+(i-start)*dh
            self.target(f"row{i}",(x+1,b,u-1,b+dh),lambda i=i:self.select(i))
            lit = item == row
            bg = WHITE if lit else H if self.hot==f"row{i}" else P
            ink = K if lit else WHITE
            sub = H if lit else MUTE
            self.box(x+1,b,u-1,b+dh,bg)
            self.rule(x+14,b+dh,u-12,b+dh,ink=R)
            self.label(x+16,b+dh*.29,f"{i+1:02d}   /   {item.date or '—'}",13,sub,bold=True,mono=True)
            self.label(x+15,b+dh*.67,item.title,15,ink,bold=True,limit=u-x-33)
        self.pager(x,u,v,count,start,d.kind)

    def _scroll_feedback(self,first,last):
        if not self.story_bar.winfo_exists():
            return
        self.story_bar.set(first,last)
        if float(first)<=0 and float(last)>=1:
            self.story_bar.place_forget()
        elif not self.story_bar.winfo_manager():
            self.story_bar.place(in_=self.story,relx=1,x=3,y=0,width=11,relheight=1)

    def restore_reading(self,row,anchor,offset,fraction):
        # 长新闻按可见字符和行内像素恢复。Map 时 Tk 还没算完换行，直接设置百分比会漂移。
        self._reading_anchor=(row,anchor,offset,fraction)

    def _story_mapped(self,_event):
        self._queue_metrics()
        if self._reading_anchor and not self._reading_job:
            self._reading_job=self.after_idle(self._restore_position)

    def _queue_metrics(self):
        if not self._metrics_job:
            self._metrics_job=self.after_idle(self._sync_metrics)

    def _sync_metrics(self):
        self._metrics_job=None
        if not self.story.winfo_ismapped() or not self._story_at:
            return
        # Tk 的长行高度会随惰性换行不断变化。仅在短文初次排版时结算，不同步遍历超大订阅。
        if len(self._story_at.title)+len(self._story_at.summary)<8192:
            self.story.count("1.0","end","update","ypixels")
        self._scroll_feedback(*self.story.yview())

    def _restore_position(self):
        self._reading_job=None
        row,anchor,offset,fraction=self._reading_anchor
        self._reading_anchor=None
        if row!=self._story_at or not self.story.winfo_ismapped():
            return
        if anchor:
            self.story.yview(anchor)
            if offset:
                self.story.yview_scroll(offset,"pixels")
        else:
            self.story.yview_moveto(fraction)
        self._scroll_feedback(*self.story.yview())

    def copy_source(self):
        row=self.desk._selected
        if not row:
            return
        values=(row.source,row.title,row.date,row.link,row.credit)
        self.clipboard_clear()
        self.clipboard_append("\n".join(s for s in values if s))
        self._notice="已复制标题与来源信息，不含摘要。"
        self.request()

    def reader(self,x,y,u,v,d,row):
        self.panel(x,y,u,v,"文摘详情" if d.edition.is_digest else "订阅摘要","02  /  BRIEF")
        if not row:
            self.story.place_forget()
            self.story_bar.place_forget()
            self._story_at=None
            return
        self.label(x+18,y+69,row.date or "时间未注明",14,LIGHT,mono=True)
        self.label(u-19,y+69,d.edition.label,14,WHITE,"e",True)
        self.rule(x+18,y+91,u-18,y+91,ink=R)
        times = [(i, item.date[11:]) for i, item in enumerate(d.rows)
                 if len(item.date) == 16 and item.date[:10] == row.date[:10]]
        # 中等窗口已有表盘和时刻列，优先让读者看到其他标题，宽屏再保留完整时间轴。
        timeline = (v-y >= (710 if self.bound_page else 564) and getattr(self, "_clock", True)
                    and 1 < len(times) <= 30 and len(times)==len(d.rows)
                    and len(set(t for _,t in times))==len(times)
                    and len(row.summary)<144 and len(row.title)<42 and len(row.credit)<68)
        if timeline:
            self.timeline(x+18, v-202, u-18, v-87, times, row.date[11:])
        height = v-y-206-(126 if timeline else 0)
        if self.bound_page and v-y >= 538 and len(d.rows)>1:
            height -= self.related(x+18,y+110,u-18,height,d,row)
        self.story.place(x=x+17,y=y+110,width=u-x-36,height=height)
        body_font = self.face(self.compact_story_size if self.narrow else 16)
        if str(self.story["font"]) != str(body_font):
            self.story.configure(font=body_font)
        if self._story_at!=row:
            compact=len(row.title)>40
            self.story.tag_configure("head",font=self.face((16 if self.narrow else 18) if compact else 20,True),
                                     spacing2=3 if compact else 7,spacing3=12 if compact else 20)
            self.story.configure(state="normal")
            self.story.delete("1.0","end")
            insert_readable(self.story, row.title+"\n","head")
            insert_readable(self.story, row.summary or "来源未提供摘要。")
            if row.credit and "演示" not in d.edition.label:
                insert_readable(self.story, "\n"+row.credit,"meta")
            self.story.configure(state="disabled")
            self.story.yview_moveto(0)
            self._story_at=row
            self._queue_metrics()
        self.rule(x+18,v-80,u-18,v-80,ink=R)
        self.label(x+18,v-56,row.source,14,LIGHT,bold=True,limit=u-x-137)
        origin = "虚构演示，非实时新闻" if "演示" in d.edition.label else "北京时间   /   只读订阅摘要"
        if d.edition.is_digest:
            origin = "本机采集结果   /   来源未经核实"
        self.label(x+18,v-28,origin,13,MUTE,limit=u-x-137)
        if row.link and d.source_allowed(row.link):
            self.button("link",(u-112,v-61,u-15,v-19),"打开原文",d._open_source,size=13)
        else:
            self.button("copy",(u-112,v-61,u-15,v-19),"复制来源",self.copy_source,size=13)

    def related(self, x, y, u, height, d, row):
        """仅用短摘要剩下的空间。长文、窄栏和筛选后仅一条时优先正文。"""
        if len(row.title)>42 or len(row.summary)>150 or len(row.credit)>68 or u-x<365:
            return 0
        # 最窄栏也要给标题、来源和换行留出空间，避免为了推荐而让正文新增滚动。
        def lines(text, size, bold=False):
            face = self.face(size, bold)
            count = sum(1+face.measure(s)//(u-x-32) for s in text.split("\n"))
            return count * (face.metrics("linespace")+7)
        required = 48 + lines(row.title,20,True) + lines(row.summary or "来源未提供摘要。",16)
        if row.credit and "演示" not in d.edition.label:
            required += lines(row.credit,14)
        slots = min(5 if height>=460 else 3, len(d.rows)-1, int((height-required-40)//42))
        if slots < min(2,len(d.rows)-1):
            return 0
        used = 40+42*slots
        top = y+height-used
        self.rule(x,top,u,top,ink=R)
        self.label(x,top+18,"同一文件" if d.edition.is_digest else "同一订阅",14,LIGHT,bold=True)
        self.label(u,top+18,f"显示 {slots} / {len(d.rows)-1} 条",
                   12,MUTE,"e")
        other = [(i,item) for i,item in enumerate(d.rows[:slots+1]) if item is not row][:slots]
        same_day = all(len(item.date) == 16 and item.date[:10]==row.date[:10] for _,item in other)
        stamp_width = 75 if same_day else 163
        for j,(i,item) in enumerate(other):
            top_row = top+38+j*42
            key = f"related{i}"
            active = self.hot==key or self.held==key
            self.target(key,(x,top_row,u,top_row+40),lambda i=i:self.select(i))
            self.box(x,top_row,u,top_row+40,H if active else P)
            self.rule(x,top_row,u,top_row,ink=R)
            stamp = item.date[11:] if same_day else item.date or "未注明时间"
            self.label(x+8,top_row+20,stamp,14,LIGHT,mono=True,limit=stamp_width-8)
            self.label(x+stamp_width,top_row+20," ".join(item.title.split()),15,WHITE,
                       bold=active, limit=u-x-stamp_width-36)
            self.label(u-9,top_row+20,"→",16,WHITE if active else MUTE,"e")
        return used

    def timeline(self,x,y,u,v,times,current):
        """同日短讯按北京时间在一条 24 小时时轴上定位。密集处按序列选择。"""
        self.rule(x,y,u,y,ink=R)
        self.label(x,y+22,"当日发布时间",14,LIGHT,bold=True)
        self.label(u,y+22,f"{len(times):02d}  /  UTC+08",12,MUTE,"e",mono=True)
        line = y+78
        left, right = x+13, u-13
        self.rule(left,line,right,line,ink=EDGE)
        for i in range(49):
            a = left+(right-left)*i/48
            self.rule(a,line,a,line+(10 if i%12==0 else 4),ink=LIGHT if i%12==0 else EDGE)
            if i%12==0:
                self.label(a,line+24,f"{i//2:02d}",12,MUTE,"center",mono=True)
        occupied = []
        for i,clock in times:
            hour, minute = map(int,clock.split(":"))
            a = left + (right-left)*(hour*60+minute)/1440
            chosen = clock==current
            self.rule(a,line-(19 if chosen else 12),a,line,ink=self.accent if chosen else MUTE,width=2)
            self.dot(a,line,4,self.accent if chosen else K,WHITE)
            if chosen:
                center = max(left+15,min(right-15,a))
                self.box(center-27,line-44,center+27,line-22,self.accent)
                self.label(center,line-33,clock,12,K,"center",True,True)
            if not any(abs(a-other)<16 for other in occupied):
                self.target(f"time{i}",(a-8,line-20,a+8,line+9),lambda i=i:self.select(i))
                occupied.append(a)

    def commands(self,w,y,d):
        busy = bool(d.busy or d._filter_job is not None)
        count = len(d.rows)
        status = d.status.get()
        if busy:
            msg = (status if status.startswith("正在联网") else "正在载入，当前仍为上一份结果。") if d.busy else "筛选中…"
        elif self._notice:
            msg = self._notice
        elif status.startswith(("读取失败", "无法", "仅支持", "请先", "已", "停止", "导出", "保留",
                                "上次在线读取", "在线核对")):
            msg = status
        elif not count:
            msg = "[ ! ]   没有匹配记录。按 Esc 清空筛选。"
        elif d.kind == "data":
            msg = "点击曲线选期   /   较上期：实心柱为增，空心柱为减" if self._has_bars else "点击曲线或用方向键选择记录"
        elif d.edition.is_digest:
            msg = "按 ↑ ↓ 阅读文摘，导出仅含筛选结果"
        else:
            msg = f"北京时间   /   已合并 {d.edition.removed} 条重复新闻"
        tasks = [
            ("import","导入文件",self.host.browse if self.bound_page else d.browse,not busy),
            ("fetch","停止等待" if d.busy else "在线读世行" if d.kind=="data" else "在线读公报",d.fetch,True),
            ("restore","恢复示例" if "演示" not in d.edition.label else "资料浏览器" if d.kind=="data" else "复制记录",
                d.reset if "演示" not in d.edition.label else self.original if d.kind=="data" else d.copy,
                not busy and (bool(count) or "演示" not in d.edition.label)),
            ("compare","版本对比" if d.kind=="data" else "资料浏览器",
                (lambda:self.host.research("compare")) if d.kind=="data" else self.original,not busy),
            ("export","导出 CSV",d.export,bool(count) and not busy),
            ("clip","收录所选",self.host.clip,bool(count) and not busy),
        ]
        if self.bound_page:
            # 浏览器顶栏已有主页、研究夹与 AI。正文只保留与资料相关的动作。
            tasks = [(k, "复制记录", d.copy, bool(count) and not busy) if title == "资料浏览器" and d.kind=="data"
                     else (k, "本地检索", self.host.on_search, True) if title == "资料浏览器"
                     else (k, title, f, enabled) for k, title, f, enabled in tasks]
        self.action_bar(w, y, d, msg, tasks)

    def action_bar(self, w, y, d, msg, tasks):
        self.rule(0,y,w,y,ink=EDGE)
        self.box(0,y+1,w,y+33,S)
        suffix = f"{len(d.rows)} / {len(d.edition.rows)} 条   ·   {d.edition.label}"
        if d.kind=="data" and d._selected and d.edition.world_bank_population(d._selected):
            suffix += "    CC BY 4.0"
        left = min(w*.4,self.face(13).measure(suffix)+35)
        self.label(16,y+17,msg,13,LIGHT,limit=w-left-35)
        self.label(w-18,y+17,suffix,13,LIGHT,"e",limit=left-12)
        gap = 7
        step = (w-26+gap)/len(tasks)
        for i,(name,title,command,enabled) in enumerate(tasks):
            a = 13+step*i
            self.button(name,(a,y+42,a+step-gap,self.winfo_height()-10),title,command,
                        primary=i==5,enabled=enabled)
