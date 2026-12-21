"""星 STARRY · 新标签与本地结果页。画布仅绘制可见行，完整检索结果不截断。"""
from __future__ import annotations

import re
import tkinter as tk

from ..navigation import Visit
from ..reading import is_demo
from .discovery import _format, _short
from .phase import BED, CORAL, DIM, SELECT, SIGNAL
from .station import H, LIGHT, MUTE, WHITE
from .theme import (
    ACTION_HOVER, ACTION_TEXT, BLUE_NOTE, BLUE_TINT, BORDER_STRONG, CARD, CARD_2, CITRUS,
    CITRUS_INK, CITRUS_LIGHT, DIVIDER, ERROR, ERROR_BG, FAINT, GRAPH, HEADER, WARN, WARN_BG,
)

PANEL = CARD
SOFT = CARD_2
HAIRLINE = DIVIDER
QUIET = FAINT
SCOPES = ("all", "loaded", "demo")


class ShortcutSheet(tk.Frame):
    """仅承载当前资料浏览器的快捷键，不占用标签或改变当前历史。"""
    def __init__(self,shell):
        super().__init__(shell.content,bg=PANEL,highlightthickness=1,highlightbackground=BORDER_STRONG)
        self.place(relx=1,x=-12,y=10,width=654,height=418,anchor="ne")
        def label(x,y,text,size,ink=LIGHT,bold=False):
            tk.Label(self,bg=PANEL,fg=ink,text=text,font=shell._font(size,bold),bd=0,padx=0,pady=0).place(
                x=x,y=y,anchor="w")
        label(22,30,"浏览器快捷键",18,WHITE,True)
        label(194,31,"资料工作台   /   Ctrl + K   命令面板",12,MUTE)
        close=shell._button(self,"关闭  Esc",shell.dismiss_help,bg=SOFT)
        close.place(x=542,y=15,width=94,height=31)
        columns=(
            ("标签与位置",(("Ctrl + L","地址栏"),("Ctrl+T / Ctrl+W","新建 / 关闭"),
                      ("Ctrl + Shift + T","恢复关闭的标签"),("Ctrl + Tab","下一个标签"),
                      ("Alt + ← / →","后退 / 前进"),("Alt + Home","本标签回首页"))),
            ("检索与阅读",(("Ctrl + O","打开采集结果"),("Ctrl + F","筛选本页"),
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
        if (excerpt and found and found.start() > 15
                and (found.end() > 512 or f.measure(value[:found.end()]) > limit)):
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
        self.box(0,h-32,w,h,HEADER)
        self.box(0,h-32,w,h-31,DIM)
        status = self.shell.message.get() if self.page == self.shell._current else ""
        tone = MUTE
        if status and self.shell._current.pending:
            self.box(0,h-31,w,h,WARN_BG)
            tone = WARN
        elif status.startswith("读取失败"):
            self.box(0,h-31,w,h,ERROR_BG)
            tone = ERROR
        elif status:
            tone = CORAL
        head = "Ctrl + L   在本机检索     /     输入完整网址后由系统浏览器打开"
        if self.visit.kind == "search":
            head = ("← → 切换类别    /    ↑ ↓ 选择    /    Enter 打开    /    Ctrl + 单击在后台打开"
                    if self.all_results else "Ctrl + L 修改关键词    /    Ctrl + O 导入本地资料")
        self.label(19,h-16,status or head,12,tone,limit=w-235)
        self.label(w-18, h-16, "仅本次会话保留浏览历史", 12, MUTE, anchor="e")

    def command(self, key, x, y, width, height, text, action, *, primary=False, subtle=False, size=14):
        """固定命中边界，避免悬停和聚焦时字号改变导致相邻控件跳动。"""
        self.actions[key] = (x, y, x + width, y + height, action)
        lit = key >= 0 and self.visit.index == key and self.focus_get() == self
        hot = self.hovered == key or lit
        bg = (ACTION_HOVER if hot else SIGNAL) if primary else H if hot else "" if subtle else SOFT
        if lit:
            self.box(x-3, y-3, x+width+3, y+height+3, "", WHITE)
        if bg:
            self.box(x, y, x + width, y + height, bg, "" if primary or subtle else DIM)
        self.label(x + width/2, y + height/2, text, size, ACTION_TEXT if primary else WHITE if hot else LIGHT,
                   bold=primary, anchor="center", limit=width - 10)

    def _chip(self, x, y, width, text, *, tint, ink, height=23):
        self.box(x, y-height/2, x+width, y+height/2, tint)
        self.label(x+width/2, y, text, 12, ink, bold=True, anchor="center", limit=width-8)

    def _sheets(self, cx, cy, scale):
        """用两张纸和柠黄书签表示资料归档，不使用栅格、渐变或图片资源。"""
        def polygon(points, fill, edge=""):
            at = [(cx if i % 2 == 0 else cy) + v * scale for i, v in enumerate(points)]
            self.create_polygon(*at, fill=fill, outline=edge)

        def line(x1, y1, x2, y2, fill):
            self.create_line(cx+x1*scale, cy+y1*scale, cx+x2*scale, cy+y2*scale,
                             fill=fill, width=max(1, round(scale*2.4)))

        self.create_oval(cx-59*scale, cy-51*scale, cx+59*scale, cy+54*scale,
                         fill=BLUE_TINT, outline="")
        polygon((-43, -29, 30, -42, 46, 20, -27, 36), SELECT, BORDER_STRONG)
        polygon((-24, -34, 43, -20, 33, 45, -34, 32), CARD, BORDER_STRONG)
        line(-15,-10, 20,-3, GRAPH)
        line(-17,  1, 20, 8, BORDER_STRONG)
        line(-19, 12,  7,17, BORDER_STRONG)
        polygon((16,-26, 32,-23, 27,9, 21,3, 11,7), CITRUS)

    def _loaded_page(self, start):
        self.visit.shelf_start = start
        self.hovered = None
        self.request()

    def browse_loaded(self, background=False):
        """显式进入本次资料的可筛选快照，不把地址栏里的用户草稿当作查询。"""
        sources = self.shell.sources()
        if not any(not is_demo(ed) for ed in sources):
            self.request()
            return
        self.shell._visit(Visit("search", editions=sources, audience="loaded"), background)

    def _files(self, x, y, u, b, editions, narrow):
        shell = self.shell
        self.box(x, y, u, b, CARD, DIM)
        if not editions:
            left = x + (22 if narrow else 28)
            leading = max(0, min(27, round((b-y-229)*.32)))
            top = y + leading
            self._chip(left, top+24, 72, "从这开始", tint=CITRUS_LIGHT, ink=CITRUS_INK)
            roomy = u-left > 405
            if roomy:
                self._sheets(u-(71 if narrow else 97), top+(78 if narrow else 106),
                             .79 if narrow else 1.18)
            available = u-left-(134 if roomy else 16)
            self.label(left, top+62, "打开自己的资料", 22 if narrow else 24, bold=True, limit=available)
            self.label(left, top+91, "把采集结果、数据表和订阅放在一处查找。", 14, LIGHT, limit=available)
            self.command(5, left, top+113, 206, 40, "打开采集结果   Ctrl+O",
                         lambda _: shell.browse(), primary=True)
            self.command(11, left+217, top+113, 102, 40, "批量打开", lambda _: shell.browse_batch())
            self.label(left, top+177, "表格与文摘  CSV / JSON / JSONL", 12, CORAL, limit=u-left-12)
            self.label(left+222, top+177, "订阅  RSS / Atom / XML", 12, BLUE_NOTE, limit=u-left-230)
            self.label(left, top+204, "单次最多 5 份  ·  单份 2 MiB、5,000 条以内", 12, QUIET, limit=u-left-12)
            return
        count = len(editions)
        total = sum(len(e.rows) for e in editions)
        self.label(x+17, y+28, f"已载入 {count} 份", 15, WHITE, bold=True)
        self.command(13, x+121, y+11, 143, 34, f"浏览全部 {total:,} 条",
                     self.browse_loaded, primary=True, size=13)
        self.command(11, u-242, y+11, 91, 34, "批量打开", lambda _: shell.browse_batch(), size=13)
        self.command(5, u-143, y+11, 127, 34, "打开采集结果", lambda _: shell.browse(), size=13)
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
            kind = "数据" if ed.kind == "data" else "文摘" if ed.is_digest else "新闻"
            self._chip(x+17, cy, 46, kind, tint=SELECT if ed.kind == "data" else BLUE_TINT,
                       ink=CORAL if ed.kind == "data" else BLUE_NOTE)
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
        self.box(x, y, u, b, PANEL, DIM)
        self.label(x+19, y+28, "继续阅读" if visits else "常用工具", 16, WHITE, bold=True)
        entries = ((7, "切换通用采集", "配置站点，采集网页", "Ctrl + Shift + G", s.on_collect),
                   (6, "全文查找", "在指定的输出文件中检索", "Ctrl + Shift + F", s.on_search),
                   (12, "资料对读", "并排查看两条记录与出处", "Ctrl + Shift + E", s.show_bench))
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
                key, title, note, hint, func = entries[j]

                def action(_bg, f=func):
                    f()

            self.actions[key] = (x+5, top, u-5, top+row_h, action)
            self.box(x+16, top, u-16, top+1, HAIRLINE)
            lit = self.visit.index == key and self.focus_get() == self
            if self.hovered == key or lit:
                self.box(x+5, top+1, u-5, top+row_h-2, H, WHITE if lit else "")
            double = visits or row_h >= 53
            self.label(x+20, cy-11 if double else cy, title, 14, WHITE,
                       bold=True, limit=u-x-(63 if visits else 189))
            if double:
                self.label(x+20, cy+11, note, 12, MUTE, limit=u-x-62)
            if not visits:
                self._chip(u-160, cy-11 if double else cy, 129, hint, tint=CARD_2, ink=MUTE, height=22)
            self.label(u-20, cy, "›", 21, CORAL if self.hovered == key else QUIET, anchor="e")

    def _examples(self, x, u, y, bottom):
        s = self.shell
        self.label(x, y, "资料来源", 15, bold=True)
        roomy = u-x >= 790
        left = x+94
        if roomy:
            self.label(left, y, "离线示例卡", 13, MUTE)
            left += 110
            self.box(left-9, y-8, left-8, y+8, DIM)
        for j, (kind, label) in enumerate((("data", "在线读世行"), ("news", "在线读公报"))):
            self.command(14+j, left, y-16, 108, 32, label, lambda _, k=kind: s.read_online(k), size=13)
            left += 116
        if u-left >= 320:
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
                     CORAL if lit else DIM)
            cy = (top+bottom)/2
            tag = "数据" if kind == "data" else "新闻"
            tint, ink = (SELECT, CORAL) if kind == "data" else (BLUE_TINT, BLUE_NOTE)
            self._chip(left+17, cy-29, 48, tag, tint=tint, ink=ink)
            self.label(left+78, cy-29, ed.label, 12, LIGHT, bold=True)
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
        self.label(x, y+19, "资料工作台", 23 if narrow else 26, WHITE, bold=True)
        self._chip(x+159, y+20, 99, "仅在本机检索", tint=SELECT, ink=CORAL)
        if loaded and u-x >= 780:
            self.label(x+272, y+20, "本次会话", 13, MUTE)
        if visits:
            self.command(6, u-246, y+2, 104, 35, "全文查找", lambda _: s.on_search(), subtle=True)
            self.command(7, u-136, y+2, 136, 35, "切换通用采集", lambda _: s.on_collect())
        else:
            self.label(u, y+20, "Ctrl + L   搜索本次资料", 13, MUTE, anchor="e")
        top = y + (57 if narrow else 78)
        demo_y = bottom - max(136, min(190, int(usable*.29)))
        lower = demo_y - (39 if narrow else 57)
        split = x + int((u-x)*.604)
        self._files(x, top, split, lower, loaded, narrow)
        self._shortcuts(split+16, top, u, lower, visits)
        self._examples(x, u, demo_y, bottom)
        if self._initial_home and self.visit.index == 0:
            self.visit.index = 13 if loaded else 8 if visits else 5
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
        self.create_line(*[v for p in points for v in p], fill=GRAPH, width=2)
        a, c = points[rows.index(current)]
        if not miniature:
            self.create_line(a, y-4, a, b+5, fill=BORDER_STRONG, dash=(3, 3))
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

    def _hits(self, row):
        """只解释当前检索器实际查找的字段，来源标签和显示文件名不是检索字段。"""
        terms = self.visit.query.casefold().split()
        if not terms:
            return ""
        fields = (("指标" if row.value is not None else "标题", row.title),
                  ("摘要", row.summary), ("时间", row.date), ("来源", row.source), ("单位", row.unit))
        hits = [key for key, text in fields if text and any(t in text.casefold() for t in terms)]
        if row.value is not None:
            value, grouped = str(row.value).casefold(), f"{row.value:,f}"
            if any(t in value or (any(c.isdecimal() for c in t) and t.replace("，", ",") in grouped)
                   for t in terms):
                hits.append("数值")
        return "命中：" + "、".join(hits) if hits else ""

    def _preview(self, x, y, u, b, ed, row):
        self.box(x, y, u, b, CARD, DIM)
        pad = 18 if u-x < 370 else 25
        left, right = x+pad, u-pad
        width = right-left
        self.label(left, y+24, f"预览   {self.visit.index+1:,} / {len(self.results):,}",
                   13, CORAL, bold=True, limit=width-95)
        self.label(right, y+24, ed.label, 12, BLUE_NOTE if ed.kind == "news" else MUTE,
                   anchor="e", limit=92)
        self.box(left, y+46, right, y+47, HAIRLINE)
        self._lines(left, y+71, width, row.title, 2, size=16, ink=WHITE, bold=True)
        date = row.date or "时间未注明"
        self.label(left, y+120, date, 13, MUTE, limit=width)
        hits = self._hits(row)
        if hits:
            self.label(right, y+120, hits, 12, CORAL, anchor="e",
                       limit=width-self.shell._font(13).measure(date)-14)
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
            text = row.summary or "此条没有摘要，可打开原记录查看出处。"
            # 关键词落在长文末尾时，预览要看到原句，而不只展示开头。
            match = next((m for word in self.terms if (m := word.search(text))), None)
            count = max(1, int((body_end-y-143)//25))
            if (match and match.start() > 20
                    and (match.end() > 1024 or self.shell._font(14).measure(text[:match.end()]) > width*count)):
                text = "…" + text[match.start()-15:]
            self._lines(left, y+158, width, text, count, spacing=25)
        self.box(left, body_end, right, body_end+1, HAIRLINE)
        self.label(left, body_end+21, "来源    " + (row.source or "未注明"), 13, LIGHT, limit=width)
        self.label(left, body_end+44, "资料    " + ed.name, 12, MUTE, limit=width)
        action = self.pin_label(ed, row, compact=False)
        btn = int((width-9)/2)
        self.command(-11, left, b-52, btn, 37, action, lambda _: self.shell.pin(), size=13)
        self.command(-12, left+btn+9, b-52, width-btn-9, 37, "打开原记录",
                     lambda bg: self.shell.open(ed.kind, edition=ed, row=row, background=bg),
                     primary=True, size=13)

    def _filters(self, x, right, u):
        v = self.visit
        self.label(x, 35, "检索结果" if v.query else "浏览资料", 19, bold=True)
        self.label(x+107, 35, v.query or "所有记录", 16, LIGHT, limit=u-x-536)
        for i, (scope, name) in enumerate(zip(SCOPES, ("全部来源", "已载资料", "演示"))):
            a = u - 408 + i*138
            key = -6-i
            self.actions[key] = (a, 17, a+132, 54, lambda _, k=scope: self.choose_audience(k))
            active = v.audience == scope
            self.box(a, 17, a+132, 54, H if key == self.hovered else SELECT if active else PANEL,
                     CORAL if active else DIM)
            self.label(a+66, 35, f"{name}  {self.totals[scope]:,}", 13,
                       CORAL if active else LIGHT, bold=active, anchor="center")
        self.box(x, 104, right, 105, DIM)
        offset = x
        for i, (key, name, minimum) in enumerate((("all", "全部类型", 104), ("data", "数据", 84),
                                                 ("news", "新闻 / 文摘", 127))):
            active = key == v.category
            hot = self.hovered == -3-i
            text = f"{name}  {self.counts[key]:,}"
            width = max(minimum, self.shell._font(13, True).measure(text)+24)
            if self.counts[key]:
                self.actions[-3-i] = (offset, 64, offset+width, 106, lambda _, k=key: self.category(k))
                if hot:
                    self.box(offset, 64, offset+width, 102, H)
            self.label(offset+width/2, 83, text, 13,
                       WHITE if active or hot else MUTE if self.counts[key] else QUIET,
                       bold=active, anchor="center")
            if active:
                self.box(offset+5, 102, offset+width-5, 105, SIGNAL)
            offset += width + 3
        self.label(right-5, 83, f"来自 {self.edition_count} 份资料", 12, MUTE, anchor="e", limit=right-offset-8)
        if self.results:
            self._bench_status(right+18, 65, u)

    def _bench_status(self, x, y, u):
        """对读槽位随 A/B 的清空与交换同步，位置不从已选条数推断。"""
        bench = self.shell.bench
        self.actions[-13] = (x, y, u, y+38, lambda _: self.shell.show_bench())
        if self.hovered == -13:
            self.box(x, y, u, y+38, H)
        self.label(x+7, y+18, "对读", 13, LIGHT, bold=True)
        if not len(bench):
            self.label(u-8, y+18, "Ctrl + E   加入当前记录", 12, MUTE, anchor="e")
            return
        size = (u-x-52)/2
        for i, slot in enumerate(bench.slots):
            left = x+52+i*size
            self.label(left, y+18, "AB"[i], 13, CORAL if slot else QUIET, bold=True)
            if slot:
                row = slot.row
                note = f"{row.date} · {row.title}" if row.value is not None else row.title
            else:
                note = "选另一条"
            self.label(left+20, y+18, note, 12, LIGHT if slot else QUIET, limit=size-30)

    def _empty(self, x, u, h):
        s = self.shell
        y = max(162, min(264, (h-150)//2))
        loaded = any(not is_demo(ed) for ed in self.visit.editions)
        if self.visit.audience == "loaded" and not loaded:
            title, hint = "还没有载入自己的资料", "打开采集结果、表格或新闻订阅，再查找其中的记录。"
        elif self.matches:
            title, hint = "这个范围没有匹配项", "可切换为全部来源，或从本机文件补充资料。"
        else:
            title = "没有匹配的本地记录"
            hint = "试试更短的关键词，或在已采集文件中全文查找。检索词不会发送到网上。"
        self._sheets(x+61, y+48, .78)
        self.label(x+145, y, title, 18, bold=True)
        self.label(x+145, y+40, hint, 14, LIGHT, limit=u-x-168)
        items = [("修改关键词", s.focus_bar), ("打开采集结果", s.browse), ("全文查找", s.on_search)]
        if self.matches:
            items.insert(0, ("查看全部", lambda: self.choose_audience("all")))
        for i, (label, action) in enumerate(items):
            self.command(i, x+145+i*147, y+76, 136, 40, label,
                         lambda _, f=action: f(), primary=i == 0)

    @staticmethod
    def pin_key(index):
        # 预览键为 -50-index，单个窗口的十份文件与演示总量低于 100,000 条。
        return -100_000-index

    def pin_label(self, ed, row, *, compact):
        bench = self.shell.bench
        slot = bench.position(ed, row)
        if slot is not None:
            return "查看 " + "AB"[slot]
        if len(bench) == 2:
            return "替换…" if compact else "选择替换"
        side = "AB"[bench.slots.index(None)]
        return ("加入 " if compact else "加入对读 ") + side

    def pin_result(self, i):
        if 0 <= i < len(self.results):
            self.preview(i)
            self.shell.pin()

    def preview(self, i):
        if 0 <= i < len(self.results):
            self.visit.index = i
            self.request()

    def _result_row(self, i, x, y, u, b, ed, row):
        v = self.visit
        active, button = v.index == i, -50-i
        pin = self.pin_key(i)
        self.actions[i] = (x, y, u-112, b, lambda bg, e=ed, r=row:
                           self.shell.open(e.kind, edition=e, row=r, background=bg))
        self.actions[button] = (u-112, y, u-68, b, lambda _bg, n=i: self.preview(n))
        self.actions[pin] = (u-68, y, u, b, lambda _bg, n=i: self.pin_result(n))
        self.box(x, y, u, b, SELECT if active else H if self.hovered in (i, button, pin) else CARD)
        if active:
            self.box(x, y, x+3, b, SIGNAL)
        upper, lower = (y+b)/2-12, (y+b)/2+12
        left, right = x+15, u-122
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
        tag = ed.label if ed.is_digest else ("数据" if ed.kind == "data" else "新闻") + " · " + ed.label
        self.matched(left, lower, date, 12, 146, ink=LIGHT)
        offset = min(self.shell._font(12).measure(date), 146) + 15
        self.label(left+offset, lower, tag, 12, MUTE)
        offset += self.shell._font(12).measure(tag) + 14
        note = "   /   ".join(part for part in (row.source, row.summary) if part)
        self.matched(left+offset, lower, note, 12, right-left-offset, ink=MUTE, excerpt=True)
        center = (y+b)/2
        if self.hovered == button:
            self.box(u-112, center-16, u-68, center+16, SOFT, CORAL)
        self.label(u-90, center, "预览", 12, CORAL if active or self.hovered == button else MUTE, anchor="center")
        mark = self.pin_label(ed, row, compact=True)
        filled = self.shell.bench.position(ed, row) is not None
        self.box(u-64, center-16, u-4, center+16, SOFT if self.hovered == pin else CARD,
                 CORAL if self.hovered == pin or filled else BORDER_STRONG)
        self.label(u-34, center, mark, 12, CORAL if filled else LIGHT, anchor="center")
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
                self.label(a+43, y, title, 13, QUIET, anchor="center")

    def page_by(self, direction):
        v = self.visit
        target = max(0, v.first+direction*self.batch)
        if self.results and target < len(self.results):
            v.index = v.first = target
            self.request()
        return "break"
