"""寻据 · 新标签与本地结果页。画布仅绘制可见行，完整检索结果不截断。"""
from __future__ import annotations

import re
import tkinter as tk

from ..reading import is_demo
from .discovery import _format, _short
from .phase import BED, CORAL, DIM, SELECT, SIGNAL
from .station import H, K, LIGHT, MUTE, WHITE

PANEL = "#181719"
SOFT = "#242124"
HAIRLINE = "#373339"
CARD = "#1B1A1D"
QUIET = "#A5A2A6"
SCOPES = ("all", "loaded", "demo")


class ShortcutSheet(tk.Frame):
    """仅承载当前资料浏览器的快捷键，不占用标签或改变当前历史。"""
    def __init__(self,shell):
        super().__init__(shell.content,bg=PANEL,highlightthickness=1,highlightbackground="#62565A")
        self.place(relx=1,x=-12,y=10,width=654,height=418,anchor="ne")
        def label(x,y,text,size,ink=LIGHT,bold=False):
            tk.Label(self,bg=PANEL,fg=ink,text=text,font=shell._font(size,bold),bd=0,padx=0,pady=0).place(
                x=x,y=y,anchor="w")
        label(22,30,"浏览器快捷键",18,WHITE,True)
        label(194,31,"资料工作台   /   2026.12.15",12,MUTE)
        close=shell._button(self,"关闭  Esc",shell.dismiss_help,bg=SOFT)
        close.place(x=542,y=15,width=94,height=31)
        columns=(
            ("标签与位置",(("Ctrl + L","地址栏"),("Ctrl+T / Ctrl+W","新建 / 关闭"),
                      ("Ctrl + Shift + T","恢复关闭的标签"),("Ctrl + Tab","下一个标签"),
                      ("Alt + ← / →","后退 / 前进"),("Alt + Home","本标签回首页"))),
            ("检索与阅读",(("Ctrl + O","导入本机资料"),("Ctrl + F","筛选本页"),
                     ("← / →","结果切换类别"),("↑ / ↓   Enter","选中并打开"),
                     ("Ctrl + 单击","后台打开结果"),("F5","刷新已读资料"))))
        for i,(title,items) in enumerate(columns):
            x=23+i*314
            label(x,74,title,13,CORAL,True)
            for j,(key,action) in enumerate(items):
                label(x,103+j*27,key,13,WHITE,True)
                label(x+151,103+j*27,action,13)
        label(23, 265, "Ctrl + Shift + G", 13, WHITE, True)
        label(174, 265, "切到通用采集", 13)
        label(337, 265, "Ctrl + 0", 13, WHITE, True)
        label(488, 265, "从采集返回资料", 13)
        label(23, 292, "Ctrl + Shift + O", 13, WHITE, True)
        label(174, 292, "批量打开 1–5 份", 13)
        label(337, 292, "Ctrl + Shift + K", 13, WHITE, True)
        label(488, 292, "切换检索范围", 13)
        label(23, 319, "Ctrl + E", 13, WHITE, True)
        label(174, 319, "加入对读", 13)
        label(337, 319, "Ctrl + Shift + E", 13, WHITE, True)
        label(488, 319, "展开或收起对读", 13)
        tk.Frame(self,bg=DIM,height=1).place(x=22,y=342,width=609)
        label(23,365,f"最多打开 {shell._limit} 个标签。检索最近五份已载资料、各打开的资料页和两份演示。",12,MUTE)
        label(23,389,"按 Esc 返回。检索只在本机进行；完整的公网网址交给系统浏览器打开。",12,MUTE)
        close.focus_set()


class StartPage(tk.Canvas):
    def __init__(self, shell, page):
        super().__init__(page.frame, bg=BED, bd=0, highlightthickness=0, takefocus=1)
        self.shell, self.page, self.visit = shell, page, page.trail.current
        self.matches = tuple(self.visit.matches()) if self.visit.kind == "search" else ()
        self.loaded = tuple(item for item in self.matches if not is_demo(item[0]))
        demo = len(self.matches) - len(self.loaded)
        self.totals = {"all": len(self.matches), "loaded": len(self.loaded), "demo": demo}
        self._select_scope()
        self._chart = None
        self._initial_home = True
        words=set(self.visit.query.split())
        for word in tuple(words):
            if re.fullmatch(r"[+-]?\d{1,3}(?:，\d{3})+(?:\.\d+)?",word):
                words.add(word.replace("，",","))
            elif re.fullmatch(r"\d{4,19}(?:\.\d+)?",word):
                digits,dot,decimal=word.partition(".")
                words.add(f"{int(digits):,}"+dot+decimal)
        self.terms = tuple(re.compile(re.escape(w),re.I) for w in sorted(words,key=len,reverse=True))
        self.actions = {}
        self.hovered = self.pressed = None
        self.batch = 1
        self._job = None
        for seq in ("<Configure>", "<Map>", "<FocusIn>", "<FocusOut>"):
            self.bind(seq, self.request)
        self.bind("<Destroy>", self.cleanup)
        self.bind("<Motion>", self.hover)
        self.bind("<Leave>", self.hover)
        self.bind("<Button-1>", self.press)
        self.bind("<ButtonRelease-1>", self.release)
        self.bind("<Button-2>", self.middle)
        self.bind("<MouseWheel>", lambda e: self.move(-1 if e.delta > 0 else 1))
        for key, inc in (("Up", -1), ("Down", 1), ("Left",-1), ("Right",1)):
            self.bind("<"+key+">", lambda e, step=inc: self.move(step))
        if self.visit.kind == "search":
            self.bind("<Left>",lambda _:self.cycle(-1))
            self.bind("<Right>",lambda _:self.cycle(1))
        self.bind("<Prior>", lambda _: self.page_by(-1))
        self.bind("<Next>", lambda _: self.page_by(1))
        self.bind("<Home>", lambda _: self.move(-100000))
        self.bind("<End>", lambda _: self.move(100000))
        self.bind("<Return>", self.activate)
        self.bind("<KP_Enter>", self.activate)
        self.bind("<space>", self.activate)

    def _select_scope(self):
        scope = self.visit.audience
        if scope == "demo":
            self.all_results = tuple(item for item in self.matches if is_demo(item[0]))
        else:
            self.all_results = self.loaded if scope == "loaded" else self.matches
        data = sum(ed.kind == "data" for ed, _ in self.all_results)
        n = len(self.all_results)
        self.counts = {"all": n, "data": data, "news": n - data}
        self.results = self.selected_results()

    def choose_audience(self, scope):
        if scope in SCOPES and scope != self.visit.audience:
            self.visit.audience = scope
            self.visit.first = self.visit.index = 0
            self._select_scope()
            self.hovered = None
            self.request()
        self.focus_set()
        return "break"

    def cycle_audience(self):
        return self.choose_audience(SCOPES[(SCOPES.index(self.visit.audience) + 1) % len(SCOPES)])

    def selected_results(self):
        kind=self.visit.category
        if not self.counts.get(kind):
            self.visit.category="all"
        rows = self.all_results if self.visit.category == "all" else tuple(
            item for item in self.all_results if item[0].kind == kind)
        self.edition_count = len({id(ed) for ed, _ in rows})
        return rows

    def category(self,kind):
        if self.counts[kind] and self.visit.category!=kind:
            self.visit.category=kind
            self.results=self.selected_results()
            self.visit.index=self.visit.first=0
            self.hovered=None
            self.request()
        return "break"

    def cycle(self, step):
        choices=[k for k in self.counts if self.counts[k]]
        if not choices:
            return "break"
        return self.category(choices[(choices.index(self.visit.category)+step)%len(choices)])

    def cleanup(self, event):
        if event.widget is self and self._job:
            self.after_cancel(self._job)

    def request(self, *_):
        if self._job is None and self.winfo_exists():
            self._job = self.after_idle(self.paint)

    def hit(self, e):
        return next((i for i, (x,y,u,v,_) in self.actions.items() if x <= e.x < u and y <= e.y < v), None)

    def hover(self, e):
        index = self.hit(e) if e.type != tk.EventType.Leave else None
        if index != self.hovered:
            self.hovered = index
            self.configure(cursor="hand2" if index is not None else "")
            self.request()

    def press(self, e):
        self.focus_set()
        self.pressed = self.hit(e)
        if self.pressed is not None and self.pressed >= 0:
            self.visit.index = self.pressed
            self.request()

    def release(self, e):
        index, self.pressed = self.pressed, None
        if index is not None and index == self.hit(e):
            self.actions[index][-1](bool(e.state & 4))

    def middle(self, e):
        index = self.hit(e)
        if index is not None and index >= 0:
            self.visit.index = index
            self.actions[index][-1](True)
            self.request()
        return "break"

    def move(self, step):
        self.focus_set()
        v = self.visit
        if self.results:
            v.index = max(0, min(len(self.results)-1, v.index + step))
            v.first = max(v.index-self.batch+1, min(v.first,v.index))
        else:
            keys=[k for k in self.actions if k>=0]
            if keys:
                pos=keys.index(v.index) if v.index in keys else 0
                v.index=keys[max(0,min(len(keys)-1,pos+step))]
        self.hovered = None
        self.request()
        return "break"

    def activate(self, event):
        # 键盘切换类别、翻页和确认可能在同一轮 Tk 消息内到达，绘制缓存尚未更新。
        index=self.visit.index
        if self.results and 0 <= index < len(self.results):
            ed,row=self.results[index]
            self.shell.open(ed.kind,edition=ed,row=row,background=bool(event.state & 4))
        elif not self.results and index in self.actions:
            self.actions[index][-1](bool(event.state & 4))
        return "break"

    def label(self, x, y, value, size=14, ink=WHITE, *, bold=False, anchor="w", limit=None):
        f = self.shell._font(size,bold)
        if limit is not None:
            value = _short(value.replace("\n"," ").replace("\r"," "), f, max(1,round(limit)))
        self.create_text(x,y,text=value,anchor=anchor,font=f,fill=ink)

    def matched(self,x,y,value,size,limit,*,bold=False,ink=LIGHT,anchor="w",excerpt=False):
        """只强调真实命中；摘要从命中附近截取，不把日期/指标拼成无来源的正文。"""
        f=self.shell._font(size,bold)
        value=" ".join(value.split())
        if not value:
            return
        # 只在已显示的行里排字。同一个词反复出现时也不反复点亮整行。
        found=next((m for word in self.terms if (m:=word.search(value))),None)
        if excerpt and found and found.start()>15 and f.measure(value[:found.end()])>limit:
            value="…"+value[max(0,found.start()-10):]
            found=next((m for word in self.terms if (m:=word.search(value))),None)
        shown=_short(value,f,round(limit))
        if not found or found.end()>len(shown.rstrip("…")):
            self.label(x,y,shown,size,ink,bold=bold,anchor=anchor)
            return
        if anchor=="e":
            x-=f.measure(shown)
        for part,tint in ((shown[:found.start()],ink),(shown[found.start():found.end()],CORAL),
                          (shown[found.end():],ink)):
            if part:
                self.label(x,y,part,size,tint,bold=bold)
                x+=f.measure(part)

    def box(self,x,y,u,v,fill,edge=""):
        self.create_rectangle(x,y,u,v,fill=fill,outline=edge)

    def tile(self,index,x,y,u,v,action,*,faint=False):
        self.actions[index] = (x,y,u,v,action)
        lit = self.focus_get() == self and self.visit.index == index
        hover = index == self.hovered
        self.box(x,y,u,v, H if hover else SELECT if lit else BED if faint else PANEL,
                 WHITE if lit else CORAL if hover else DIM if not faint else "")
        if lit:
            self.box(x,y,x+3,v,SIGNAL)
        return lit or hover

    def paint(self):
        self._job = None
        w,h = self.winfo_width(), self.winfo_height()
        if w < 400 or h < 280:
            return
        self.delete("all")
        self.actions = {}
        narrow = w < 1100 or h < 630
        margin = max(26, int(w * .04), round((w - 1320) / 2))
        if self.visit.kind == "home":
            self.home(margin, w-margin,h,narrow)
        else:
            self.search(margin,w-margin,h,narrow)
        self.box(0,h-32,w,h,"#1B191A")
        status = self.shell.message.get() if self.page == self.shell._current else ""
        head = "Ctrl + L   在本机检索     /     输入完整网址后由系统浏览器打开"
        if self.visit.kind == "search":
            head = ("← → 切换类别    /    ↑ ↓ 选择    /    Enter 打开    /    Ctrl + 单击在后台打开"
                    if self.all_results else "Ctrl + L 修改关键词    /    Ctrl + O 导入本地资料")
        self.label(19,h-16,status or head,12,CORAL if status else MUTE,limit=w-235)
        self.label(w-18, h-16, "仅本次会话保留浏览历史", 12, MUTE, anchor="e")

    def command(self, key, x, y, width, height, text, action, *, primary=False, subtle=False, size=14):
        """固定命中边界，避免悬停和聚焦时字号改变导致相邻控件跳动。"""
        self.actions[key] = (x, y, x + width, y + height, action)
        lit = key >= 0 and self.visit.index == key and self.focus_get() == self
        hot = self.hovered == key or lit
        bg = (CORAL if hot else "#FF625A") if primary else H if hot else "" if subtle else SOFT
        if bg or lit:
            self.box(x, y, x + width, y + height, bg, WHITE if lit else "")
        self.label(x + width/2, y + height/2, text, size, K if primary else WHITE if hot else LIGHT,
                   bold=primary, anchor="center", limit=width - 10)

    def _sheets(self, cx, cy, scale):
        """与应用图标同源的错位索引，暗示两份材料的叠合；不绘制伪数据。"""
        def ring(points, color, outline=""):
            coords = [(cx if i % 2 == 0 else cy) + v * scale for i, v in enumerate(points)]
            self.create_polygon(*coords, fill=color, outline=outline)

        ring((-43,-27, 15,-47, 42,-25, 43,32, -15,51, -43,29), "#211F23", "#4D4145")
        ring((-26,-34, 32,-54, 32,15, -26,35), "#30292D", "#726367")
        ring((-9,-21, 49,-41, 49,28, -9,48), "#1C1A1E", "#A08380")
        ring((1,-13, 39,-26, 39,-21, 1,-8), "#F7F4ED")
        ring((1,-2, 29,-12, 29,-9, 1,1), "#A29898")
        ring((1,7, 19,1, 19,4, 1,10), "#A29898")
        ring((-51,13, 19,-11, 19,-3, -51,21), SIGNAL)
        ring((-51,13, -41,3, 29,-21, 19,-11), CORAL)

    def _loaded_page(self, start):
        self.visit.shelf_start = start
        self.hovered = None
        self.request()

    def _files(self, x, y, u, b, editions, narrow):
        shell = self.shell
        self.box(x, y, u, b, CARD)
        if not editions:
            mid = (y + b) / 2
            pad = 24 if narrow else 32
            left = x + pad
            self.label(left, mid - 56, "从自己的资料开始", 20 if narrow else 22, bold=True)
            self.label(left, mid - 15, "表格 CSV、JSON   /   新闻 RSS、Atom", 14, LIGHT)
            self.command(5, left, mid + 24, 164, 43, "＋ 导入资料    Ctrl+O",
                         lambda _: shell.browse(), primary=True)
            self.command(11, left + 175, mid + 24, 114, 43, "批量打开", lambda _: shell.browse_batch())
            self._sheets(u - (75 if narrow else 106), mid, .95 if narrow else 1.3)
            return
        count = len(editions)
        total = sum(len(e.rows) for e in editions)
        self.label(x + 17, y + 28, f"已载入  {count} 份", 15, WHITE, bold=True)
        if u - x > 559:
            self.label(x + 137, y + 28, f"{total:,} 条", 13, MUTE)
        self.command(11, u - 235, y + 11, 96, 34, "批量打开", lambda _: shell.browse_batch(), size=13)
        self.command(5, u - 130, y + 11, 114, 34, "＋ 导入资料", lambda _: shell.browse(), primary=True, size=13)
        capacity = max(1, int((b - y - 56) // 53))
        paged = count > capacity
        if paged:
            capacity = max(1, int((b-y-92)//53))
        start = self.visit.shelf_start = min((count-1)//capacity, self.visit.shelf_start//capacity) * capacity
        stop = min(start + capacity, count)
        row_h = min(81, (b-y-56-(36 if paged else 0))/(stop-start))
        seen = set()
        for n, ed in enumerate(editions):
            key = (3 if ed.kind == "data" else 4) if ed.kind not in seen else 20 + n
            seen.add(ed.kind)
            if n < start or n >= stop:
                continue
            top = y + 56 + (n-start)*row_h
            bottom = top + row_h
            self.box(x+16, top, u-16, top+1, HAIRLINE)
            row = ed.rows[-1] if ed.kind == "data" else ed.rows[0]
            self.actions[key] = (x+4, top, u-63, bottom,
                                 lambda bg, e=ed, r=row: shell.open(e.kind, edition=e, row=r, background=bg))
            lit = self.focus_get() == self and self.visit.index == key
            if self.hovered == key or lit:
                self.box(x+5, top+2, u-63, bottom-2, H, WHITE if lit else "")
            cy = (top + bottom) / 2
            self.label(x + 18, cy, "数据" if ed.kind == "data" else "新闻", 13, CORAL, bold=True)
            name = ed.name
            if sum(name == e.name for e in editions) > 1:
                name = f"#{n+1}   " + name
            self.label(x + 81, cy-11, name, 14, WHITE, bold=True, limit=u-x-231)
            meta = "   ·   ".join(s for s in (ed.label, row.title, row.date) if s)
            self.label(x + 81, cy+11, meta, 12, MUTE, limit=u-x-228)
            self.label(u-75, cy, f"{len(ed.rows):,} 条", 13, LIGHT, anchor="e")
            self.command(60+n, u-61, cy-16, 51, 32, "移出", lambda _, e=ed: shell.omit(e), subtle=True, size=12)
        if paged:
            self.label(x+18, b-19, f"{start+1}–{stop} / {count}", 12, MUTE)
            for enabled, offset, label, direction, key in (
                    (start > 0, 176, "上一组", -1, 30), (stop < count, 90, "下一组", 1, 31)):
                if enabled:
                    self.command(key, u-offset, b-33, 78, 28, label,
                                 lambda _, d=direction: self._loaded_page(start + d*capacity), size=12)

    def _shortcuts(self, x, y, u, b, visits):
        s = self.shell
        self.box(x, y, u, b, PANEL)
        self.label(x+19, y+28, "继续阅读" if visits else "快速入口", 15, WHITE, bold=True)
        entries = (("查找已采集", "Ctrl + Shift + F", s.on_search),
                   ("通用采集", "Ctrl + Shift + G", s.on_collect),
                   ("资料对读", "Ctrl + Shift + E", s.show_bench))
        row_h = min(86, (b-y-57) / 3)
        if visits:
            row_h = min(95, (b-y-57) / len(visits))
        for j in range(len(visits) if visits else 3):
            top = y + 56 + row_h*j
            cy = top + row_h/2
            if visits:
                item = visits[j]
                row = item.selected
                key = 8 + j
                title = row.title
                note = "   ·   ".join(s for s in (item.editions[0].label, row.date, row.source) if s)

                def action(bg, v=item):
                    self.shell.resume(v, background=bg)
            else:
                key = (6, 7, 12)[j]
                title, note, func = entries[j]

                def action(_bg, f=func):
                    f()

            self.actions[key] = (x+5, top, u-5, top+row_h, action)
            self.box(x+16, top, u-16, top+1, HAIRLINE)
            lit = self.visit.index == key and self.focus_get() == self
            if self.hovered == key or lit:
                self.box(x+5, top+1, u-5, top+row_h-2, H, WHITE if lit else "")
            self.label(x+20, cy-11 if visits else cy, title, 14, WHITE,
                       bold=bool(visits), limit=u-x-(63 if visits else 187))
            if visits:
                self.label(x+20, cy+11, note, 12, MUTE, limit=u-x-62)
            else:
                self.label(u-47, cy, note, 12, MUTE, anchor="e")
            self.label(u-20, cy, "›", 21, CORAL if self.hovered == key else QUIET, anchor="e")

    def _examples(self, x, u, y, bottom):
        s = self.shell
        self.label(x, y, "演示资料", 15, bold=True)
        self.label(x+92, y, "内置离线样例", 13, MUTE)
        a = u - 279
        self.label(a-14, y, "试搜", 13, MUTE, anchor="e")
        for j, (keyword, width) in enumerate((("工业设计", 97), ("2015", 82), ("建模", 84))):
            self.command(j, a, y-16, width, 32, keyword, lambda bg, k=keyword: s.search(k, background=bg),
                         size=13)
            a += width + 8
        top, mid = y+32, (x+u)/2
        for kind, left, right, key in (("data", x, mid-8, 3), ("news", mid+8, u, 4)):
            if key in self.actions:
                key += 40
            ed = s._samples[kind]
            row = ed.rows[-1] if kind == "data" else ed.rows[0]
            self.actions[key] = (left, top, right, bottom, lambda bg, e=ed, r=row:
                                 s.open(e.kind, edition=e, row=r, background=bg))
            lit = self.focus_get() == self and self.visit.index == key
            self.box(left, top, right, bottom, H if self.hovered == key else PANEL,
                     WHITE if lit else HAIRLINE)
            cy = (top+bottom)/2
            tag = "数据" if kind == "data" else "新闻"
            self.label(left+18, cy-29, f"{tag}   /   {ed.label}", 12, CORAL, bold=True)
            self.label(right-18, cy-29, f"{len(ed.rows)} 条", 12, QUIET, anchor="e")
            self.label(left+18, cy+1, ed.name if kind == "data" else row.title, 15, WHITE, bold=True,
                       limit=right-left-(158 if kind == "data" else 38))
            note = " · ".join((row.date, _format(row.value) + " " + row.unit)) if kind == "data" else (
                row.date + "   ·   " + row.source)
            self.label(left+18, cy+30, note, 13, LIGHT, limit=right-left-(136 if kind == "data" else 38))
            if kind == "data":
                self._sparkline(right-113, cy-6, right-21, cy+34, ed.rows, row, miniature=True)

    def home(self, x, u, h, narrow):
        s = self.shell
        visits = s.recent_readings()
        loaded = [e for e in s.sources() if not is_demo(e)]
        usable = min(699, h-51)
        y = max(16, (h-usable-42)//2)
        bottom = y + usable - 20
        self.label(x, y+19, "资料工作台", 22 if narrow else 24, WHITE, bold=True)
        self.box(x+145, y+10, x+146, y+30, DIM)
        self.label(x+164, y+20, "本次会话 · 最近打开" if loaded else "仅在本机检索", 13, MUTE)
        if visits:
            self.command(6, u-241, y+2, 121, 35, "查找已采集", lambda _: s.on_search(), subtle=True)
            self.command(7, u-112, y+2, 112, 35, "通用采集", lambda _: s.on_collect())
        else:
            self.label(u, y+20, "Ctrl + L   搜索本次资料", 13, MUTE, anchor="e")
        top = y + (57 if narrow else 78)
        demo_y = bottom - max(136, min(190, int(usable*.29)))
        lower = demo_y - (39 if narrow else 57)
        split = x + int((u-x)*.604)
        self._files(x, top, split, lower, loaded, narrow)
        self._shortcuts(split+16, top, u, lower, visits)
        self._examples(x, u, demo_y, bottom)
        if self._initial_home and not loaded and not visits and self.visit.index == 0:
            self.visit.index = 5
        elif self.visit.index not in self.actions:
            self.visit.index = next(iter(self.actions))
        self._initial_home = False

    def _sparkline(self, x, y, u, b, rows, current, *, miniature=False):
        if not rows:
            return
        lo, hi = min(r.value for r in rows), max(r.value for r in rows)
        center = (y+b)/2
        if not miniature:
            for py in (y, center, b):
                self.box(x, py, u, py+1, HAIRLINE)
        if len(rows) == 1:
            self.label(x, center, "仅 1 期，不绘制趋势", 13, MUTE)
            return
        dx = (u-x)/(len(rows)-1)
        points = [(x+i*dx, b-(b-y)*float((r.value-lo)/(hi-lo)) if hi != lo else center)
                  for i, r in enumerate(rows)]
        self.create_line(*[v for p in points for v in p], fill=CORAL, width=2)
        a, c = points[rows.index(current)]
        if not miniature:
            self.create_line(a, y-4, a, b+5, fill="#9E7477", dash=(3, 3))
            self.label(x, b+20, rows[0].date, 12, QUIET, limit=(u-x)/2-4)
            self.label(u, b+20, rows[-1].date, 12, QUIET, anchor="e", limit=(u-x)/2-4)
        radius = 3.5 if miniature else 5
        self.create_oval(a-radius, c-radius, a+radius, c+radius, fill=SIGNAL,
                         outline="" if miniature else WHITE)

    def _lines(self, x, y, width, text, count, *, size=14, spacing=24, ink=LIGHT, bold=False):
        face = self.shell._font(size, bold)
        text = " ".join(text.split())
        for i in range(count):
            if not text:
                return
            line = _short(text[:300] + ("…" if len(text) > 300 else ""), face, width)
            if i < count-1 and line != text:
                line = line.removesuffix("…")
            self.label(x, y + i*spacing, line, size, ink, bold=bold)
            text = text[len(line):].lstrip()

    def _preview(self, x, y, u, b, ed, row):
        self.box(x, y, u, b, CARD)
        pad = 18 if u-x < 370 else 25
        left, right = x+pad, u-pad
        width = right-left
        self.label(left, y+24, "选中预览", 13, CORAL, bold=True)
        self.label(right, y+24, ed.label, 12, MUTE, anchor="e", limit=width-105)
        self.box(left, y+46, right, y+47, HAIRLINE)
        self._lines(left, y+71, width, row.title, 2, size=16, ink=WHITE, bold=True)
        self.label(left, y+120, row.date or "时间未注明", 13, MUTE, limit=width)
        body_end = b - 111
        if row.value is not None:
            metric = _format(row.value)
            size = 22
            while size > 13 and self.shell._font(size, True).measure(metric) > width - 62:
                size -= 1
            fit = self.shell._font(size, True).measure(metric)
            self.label(left, y+152, metric, size, WHITE, bold=True, limit=width-55)
            if row.unit:
                offset = min(fit, width-55) + 9
                self.label(left+offset, y+153, row.unit, 13, MUTE, limit=width-offset)
            if self._chart is None or self._chart[0] is not ed or self._chart[1] != row.group:
                series = tuple(r for r in ed.rows if r.group == row.group)
                self._chart = ed, row.group, series, {id(r): i for i, r in enumerate(series)}
            _, _, series, lookup = self._chart
            start = max(0, min(lookup[id(row)] - 12, len(series)-26))
            shown = series[start:start+26]
            self._sparkline(left+4, y+192, right-4, body_end-41, shown, row)
            if body_end-y > 344:
                self.label(left, y+181, f"同一指标   ·   所选附近 {len(shown)}/{len(series)} 期", 12, QUIET,
                           limit=width)
        else:
            self._lines(left, y+158, width, row.summary or "此条没有摘要，可打开原记录查看出处。",
                        max(1, int((body_end-y-143)//25)), spacing=25)
        self.box(left, body_end, right, body_end+1, HAIRLINE)
        self.label(left, body_end+21, "来源    " + (row.source or "未注明"), 13, LIGHT, limit=width)
        self.label(left, body_end+44, "资料    " + ed.name, 12, MUTE, limit=width)
        filled = self.shell.bench.position(ed, row)
        action = "加入对读" if len(self.shell.bench) < 2 else "选择替换"
        if filled is not None:
            action = "查看对读 " + "AB"[filled]
        btn = int((width-9)/2)
        self.command(-11, left, b-52, btn, 37, action, lambda _: self.shell.pin(), size=13)
        self.command(-12, left+btn+9, b-52, width-btn-9, 37, "打开原记录",
                     lambda bg: self.shell.open(ed.kind, edition=ed, row=row, background=bg),
                     primary=True, size=13)

    def _filters(self, x, right, u):
        v = self.visit
        self.label(x, 35, "检索结果", 19, bold=True)
        self.label(x+107, 35, v.query, 16, LIGHT, limit=u-x-536)
        for i, (scope, name) in enumerate(zip(SCOPES, ("全部来源", "已载资料", "演示"))):
            a = u - 408 + i*138
            key = -6-i
            self.actions[key] = (a, 17, a+132, 54, lambda _, k=scope: self.choose_audience(k))
            active = v.audience == scope
            self.box(a, 17, a+132, 54, H if key == self.hovered else SELECT if active else PANEL,
                     "#8C4746" if active else "")
            self.label(a+66, 35, f"{name}  {self.totals[scope]:,}", 13,
                       CORAL if active else LIGHT, bold=active, anchor="center")
        self.box(x, 104, right, 105, DIM)
        for i, (key, name) in enumerate((("all", "全部类型"), ("data", "数据"), ("news", "新闻"))):
            a = x + i*103
            active = key == v.category
            hot = self.hovered == -3-i
            if self.counts[key]:
                self.actions[-3-i] = (a, 64, a+98, 106, lambda _, k=key: self.category(k))
                if hot:
                    self.box(a, 64, a+98, 102, H)
            self.label(a+49, 83, f"{name}  {self.counts[key]:,}", 13,
                       WHITE if active or hot else MUTE if self.counts[key] else "#888084",
                       bold=active, anchor="center")
            if active:
                self.box(a+5, 102, a+93, 105, SIGNAL)
        self.label(right-5, 83, f"来自 {self.edition_count} 份资料", 12, MUTE, anchor="e")
        self.label(u, 83, "Ctrl + E   加入对读", 12, MUTE, anchor="e")

    def _empty(self, x, u, h):
        s = self.shell
        y = max(162, min(264, (h-150)//2))
        loaded = any(not is_demo(ed) for ed in self.visit.editions)
        if self.visit.audience == "loaded" and not loaded:
            title, hint = "还没有载入自己的资料", "导入本机表格或新闻订阅，再搜索其中的记录。"
        elif self.matches:
            title, hint = "这个范围没有匹配项", "其他范围有匹配项。换到全部资料查看，或尝试另一个关键词。"
        else:
            title, hint = "没有匹配的本地记录", "试试更短的关键词，或导入表格与新闻订阅。没有把你的输入发送到网上。"
        self._sheets(x+61, y+48, .78)
        self.label(x+145, y, title, 18, bold=True)
        self.label(x+145, y+40, hint, 14, LIGHT, limit=u-x-168)
        items = [("修改关键词", s.focus_bar), ("导入资料", s.browse)]
        if self.matches:
            items.insert(0, ("查看全部", lambda: self.choose_audience("all")))
        for i, (label, action) in enumerate(items):
            self.command(i, x+145+i*147, y+76, 136, 40, label,
                         lambda _, f=action: f(), primary=i == 0)

    def preview(self, i):
        if 0 <= i < len(self.results):
            self.visit.index = i
            self.request()

    def _result_row(self, i, x, y, u, b, ed, row):
        v = self.visit
        active, button = v.index == i, -50-i
        self.actions[i] = (x, y, u-43, b, lambda bg, e=ed, r=row:
                           self.shell.open(e.kind, edition=e, row=r, background=bg))
        self.actions[button] = (u-43, y, u, b, lambda _bg, n=i: self.preview(n))
        if active or self.hovered in (i, button):
            self.box(x, y, u, b, SELECT if active else H)
        if active:
            self.box(x, y, x+3, b, SIGNAL)
        upper, lower = (y+b)/2-12, (y+b)/2+12
        left, right = x+15, u-49
        if row.value is not None:
            metric = (_format(row.value)+" "+row.unit).strip()
            font = 14
            while font > 12 and self.shell._font(font).measure(metric) > (u-x)*.41:
                font -= 1
            reserve = min((u-x)*.41, self.shell._font(font).measure(metric)+5)
            self.matched(right, upper, metric, font, reserve, ink=WHITE, anchor="e")
        else:
            reserve = 0
        self.matched(left, upper, row.title, 14, right-left-reserve-12, bold=True, ink=WHITE, excerpt=True)
        date = row.date or "时间未注明"
        tag = ("数据" if ed.kind == "data" else "新闻") + "  ·  " + ed.label
        self.matched(left, lower, date, 12, 146, ink=LIGHT)
        offset = min(self.shell._font(12).measure(date), 146) + 17
        note = "   /   ".join(part for part in (tag, row.source, row.summary) if part)
        self.matched(left+offset, lower, note, 12, right-left-offset, ink=MUTE, excerpt=True)
        if self.hovered == button:
            self.box(u-41, y+5, u-3, b-5, H)
        self.label(u-22, (y+b)/2, "预览", 12, CORAL if active or self.hovered == button else QUIET,
                   anchor="center")
        self.box(x, b, u, b+1, HAIRLINE)

    def search(self, x, u, h, narrow):
        v, total = self.visit, len(self.results)
        col = x + int((u-x)*.604)
        self._filters(x, col, u)
        if not total:
            self._empty(x, u, h)
            return
        top, bottom = 109, h-51
        height = 66 if narrow else 74
        self.batch = max(1, (h-201)//height)
        v.index = min(max(v.index, 0), total-1)
        v.first = max(0, min(v.first, total-1, v.index), v.index-self.batch+1)
        for i in range(v.first, min(total, v.first+self.batch)):
            y = top + (i-v.first)*height
            self._result_row(i, x, y, col, y+height-1, *self.results[i])
        self._preview(col+18, top, u, bottom, *self.results[v.index])
        y = h-66
        self.label(x, y, f"{v.first+1}–{min(total, v.first+self.batch)} / {total:,} 条", 13, MUTE)
        for j, (title, delta) in enumerate((("上一页", -1), ("下一页", 1))):
            a = col-181+j*94
            enabled = v.first > 0 if delta < 0 else v.first+self.batch < total
            if enabled:
                self.command(-j-1, a, y-17, 86, 34, title, lambda _, d=delta: self.page_by(d), size=13)
            else:
                self.label(a+43, y, title, 13, "#827B7D", anchor="center")

    def page_by(self, direction):
        v = self.visit
        target = max(0, v.first+direction*self.batch)
        if self.results and target < len(self.results):
            v.index = v.first = target
            self.request()
        return "break"
