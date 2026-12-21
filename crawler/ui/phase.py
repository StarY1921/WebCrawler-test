"""星 STARRY相位盘：先显示可操作的记录，加载反馈仅在真实等待期间运行。"""
from __future__ import annotations

import math
import time
from datetime import date
from itertools import groupby
from pathlib import Path
from tkinter import font

from . import effects
from .discovery import _format
from .motion import color, ease_in_out, ease_out
from .station import EDGE, H, K, LIGHT, MUTE, P, R, WHITE, Station
from .theme import ACTION_TEXT, BORDER, BORDER_STRONG, CARD_2, DARK_UI, HEADER, TREND_FILL
from .visual import BED, CORAL, SELECT, SIGNAL

# 青色用于选择、焦点和进度；错误依然使用独立的状态色。
TRACK = BORDER_STRONG
DIM = BORDER
TAIL = (tuple(color(TREND_FILL, SIGNAL, level / 5) for level in range(6)) if DARK_UI
        else ("#DBECE6", "#C6E2D7", "#A1D2BF", "#6DBBA6", "#389E89", SIGNAL))
ARC = 144
DEMO_MS = 1100   # 仅用于显式命令行 --replay，正常启动不进入扫盘演示。
TARGET_HZ = 60
WAIT_MS = 160


def frame_slot(elapsed, scheduled, frames):
    """按绝对时钟取最近显示槽。错过时跳过旧槽，不在一轮回调里补帧。"""
    return min(frames, max(scheduled, round(elapsed * TARGET_HZ)))


def pass_angles(angle, clock):
    """数据取距选中日期更远的一端起扫；新闻在当前时刻落位。"""
    start = angle - 360 if clock else -ARC if angle >= 0 else ARC
    return start, angle - start


def positions(rows, news=False):
    """(序号, 角度)，数字按真实记录顺序；同日新闻使用北京时间，否则按顺序。"""
    n = len(rows)
    if not n:
        return [], False
    if news and all(len(r.date) == 16 and r.date[:10] == rows[0].date[:10] for r in rows):
        stamps = []
        for i, row in enumerate(rows):
            hour, minute = map(int, row.date[11:].split(":"))
            stamps.append((i, (hour * 60 + minute) / 1440 * 360))
        # 24 分钟 = 6°，最小半径上约 11px。过密和跨午夜相邻的点都切换为等距序号。
        angles = sorted(angle for _, angle in stamps)
        if all(b-a >= 6 for a,b in zip(angles, angles[1:]+[angles[0]+360])):
            return stamps, True
    return [(i, -ARC + 2*ARC*i/(n-1) if n > 1 else 0) for i in range(n)], False


def trend_geometry(rows, left, top, right, base):
    """保留每个原始命中点。像素不足时，按等宽日期段绘制范围和观测值均值。"""
    dates = [date.fromisoformat((row.date+"-01-01")[:10]).toordinal() for row in rows]
    lo = min(row.value for row in rows)
    hi = max(row.value for row in rows)
    span = hi-lo or 1
    days = dates[-1]-dates[0]
    points = [
        (left+(right-left)*(day-dates[0])/days if days else (left+right)/2,
         base-float((r.value-lo)/span)*(base-top) if hi!=lo else (top+base)/2)
        for day,r in zip(dates,rows)]
    if len(points) <= max(32, right-left) or not days:
        return points, points, []
    count = max(2, min(96, int((right-left)/12)))
    upper, lower, average = [], [], []
    def bucket(entry):
        # 以整数日期归档，不能用已经舍入的屏幕横坐标反推边界。
        return min(count-1, (dates[entry[0]]-dates[0])*count//days)
    for _, values in groupby(enumerate(points),bucket):
        segment = [p for _,p in values]
        # 真实观测的平均横坐标。无数据的日期不按 0 补点。
        px = sum(x for x,_ in segment)/len(segment)
        ys = [y for _,y in segment]
        upper.append((px,min(ys)))
        lower.append((px,max(ys)))
        average.append((px,sum(ys)/len(ys)))
    return points, average, upper + lower[::-1]


def labelled_slots(slots, current, radius, narrow):
    """稀疏盘面的选中项优先于附近的普通刻度，不显示互相覆盖的编号。"""
    n = len(slots)
    stride = max(1, math.ceil((n-1)/(8 if narrow else 10)))
    # 按屏幕距离避让；端点也不能盖住相邻的选中编号。
    chosen = []
    for i in (current, 0, n-1, *range(stride, n-1, stride)):
        item = slots[i]
        if all(abs(math.radians(item[1]-a))*(radius+26) >= 44 for _,a in chosen):
            chosen.append(item)
    return chosen


def point(x, y, r, angle):
    angle = math.radians(angle)
    return x + r*math.sin(angle), y - r*math.cos(angle)


def system_allows_motion():
    """读取系统客户端动画偏好，不更改 Windows 设置。"""
    try:
        import ctypes
        state = ctypes.c_int()
        ok = ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(state), 0)
        return bool(state.value) if ok else True
    except (AttributeError, OSError):
        return True


class MotionChoice:
    """只记用户主动切换的动效偏好。旧的首播记录不再读写。"""
    def __init__(self, workspace=None):
        self.folder = Path(workspace) if workspace else None
        self.enabled = not self._has("dial.still")
        self.writable = True

    def _has(self, name):
        if self.folder:
            try:
                f = self.folder/name
                return (not f.is_symlink() and f.is_file() and f.stat().st_size==13
                        and f.read_bytes()==b"XUNJU-PHASE-1")
            except OSError:
                pass
        return False

    def _flag(self, name, state=True):
        if self.folder:
            try:
                path = self.folder/name
                payload = b"XUNJU-PHASE-1" if state else b"XUNJU-PHASE-0"
                if path.is_symlink():
                    self.writable = False
                elif not path.exists():
                    with path.open("xb") as f:
                        f.write(payload)
                else:
                    with path.open("r+b") as f:
                        if f.read(14) not in (b"XUNJU-PHASE-0",b"XUNJU-PHASE-1"):
                            self.writable = False
                            return
                        f.seek(0)
                        f.write(payload)
            except OSError:
                self.writable = False

    def toggle(self):
        self.enabled = not self.enabled
        self._flag("dial.still", not self.enabled)


class PhaseStation(Station):
    """工位的相位导航，主指针始终指向已选记录，余辉只负责衔接。"""
    compact_story_size = 15
    accent = SIGNAL
    nav_active = (SELECT, WHITE, CORAL, SIGNAL)

    def __init__(self, host, *, workspace=None, still=False, replay=False, page=None):
        # 部分 Windows 注册表把两个雅黑字体合成一个名称；以当前 Tk 可见的族名为准。
        families = set(font.families(host))
        self.text_family = next((f for f in ("Microsoft YaHei UI", "Microsoft YaHei") if f in families),
                                self.text_family)
        self.motion = getattr(host, "motion_choice", None) or MotionChoice(workspace)
        self.force_still = still or not system_allows_motion()
        self._running = self._trace_job = None
        self._mark = self._ghost = None
        self._boot = 0.0 if replay and self.can_animate else 1.0
        self._pending = self._wait_job = None
        self._wait_at = 0.
        self._wait_frame = 0
        self._waiting = False
        self._warm_job = None
        self._idle_message = ""
        self._at = 0.
        self._frame = self._frames = 0
        self._record_bar = None
        self._trail = 1.0
        self._started = False
        self._dragging = False
        self.dial = None
        self._targets = []
        self._clock = False
        self._cache_id = None
        self._plot_rows = self._plot_area = self._geometry = None
        self._cache = ()
        super().__init__(host, page=page)
        # 相位盘嵌入单个标签时保留地址栏和其余标签；独立演示才覆盖整窗。
        if page is None:
            host.content.pack_forget()
        # 夜航的白亮强调色用作焦点，不覆盖白字选区。
        selection = SELECT if DARK_UI else CORAL
        self.filter_entry.configure(insertbackground=SIGNAL, selectbackground=selection)
        self.story.configure(selectbackground=selection)
        self.icon.put(SIGNAL, to=(10, 4, 14, 20))
        if not self.bound_page:
            self.root.iconphoto(False, self.icon)
        self.bind("<Unmap>", self.hide_motion)
        self.bind("<B1-Motion>", self.drag)
        for ctl in (self, self.filter_entry, self.story, self.hint):
            ctl.bind("<Escape>", self.escape)
            ctl.bind("<KeyPress>", self._cancel_key, add="+")
            if ctl is not self:
                ctl.bind("<ButtonPress-1>", self._cancel_key, add="+")

    @property
    def can_animate(self):
        return not self.force_still and self.motion.enabled and effects.enabled()

    def _mapped(self, *_):
        if self.bound_page:
            self.request()
            return
        super()._mapped()
        self.root.title("星 STARRY   /   赤线相位盘")
        if not self._started:
            self._started = True
            if self._boot < 1:
                self.play()
            else:
                self._warm_job = self.after(50, self._prepare_news)

    def _prepare_news(self):
        """首屏已可用后分批预量首条新闻字形；一旦操作或切走，立即让位。"""
        self._warm_job = None
        news = self.pages["news"].desk
        row = news._selected
        if not row or not self.winfo_ismapped() or self.desk.kind != "data":
            return
        body = self.compact_story_size if self.narrow else 16
        runs = ((23, True, row.title[:48]), (body, False, row.summary[:96]),
                (14, True, row.source[:32]+news.edition.label), (15, True, "订阅摘要"),
                (13, True, "新闻序列"), (14, False, "采集香港公报复制记录"),
                (13, False, "虚构演示，非实时新闻复制来源拖动刻度或用方向键逐条阅读，时间为北京时间"))
        chunks = iter((size, bold, text[i:i+4]) for size,bold,text in runs for i in range(0,len(text),4))

        def measure():
            self._warm_job = None
            if (not self.winfo_ismapped() or self.desk.kind != "data" or self.desk.busy
                    or self.desk._filter_job is not None or self._running or self.held or self._dragging):
                return
            part = next(chunks, None)
            if part:
                size, bold, text = part
                self.face(size,bold).measure(text)
                self._warm_job = self.after(4, measure)
        measure()

    def _cancel_key(self, *_):
        if self._boot < 1:
            self.stop()

    def escape(self, *_):
        if self.desk.busy:
            self.desk.cancel()
            self._end_wait()
        elif self._boot < 1 or self._running:
            self.stop()
        else:
            self.clear()
        return "break"

    def hide_motion(self, *_):
        if self._warm_job is not None:
            self.after_cancel(self._warm_job)
            self._warm_job = None
        self._end_wait()
        self._dragging = False
        self.stop(redraw=False)

    def _cleanup(self, event):
        if event.widget is self:
            self.hide_motion()
        super()._cleanup(event)

    def original(self):
        self.host.content.pack(fill="both", expand=True)
        super().original()

    def choose(self, kind):
        if self._started:
            self._end_wait()
            self.stop(redraw=False)
        self._mark = None
        # 页签切换直接显示目标数据，不做「扫描整盘」过场。
        super().choose(kind)

    def call(self, fn):
        if self._boot < 1:
            self.stop()
        return super().call(fn)

    def play(self):
        if self.can_animate and self.desk.rows:
            self._start("demo", DEMO_MS)

    def _start(self, kind, duration):
        self.stop(redraw=False)
        self._running = kind
        self._frame = 0
        self._duration = duration / 1000
        self._frames = max(1, round(self._duration * TARGET_HZ))
        if kind == "trail":
            self._trail = 0.
        else:
            self._boot = 0.
        # 首屏排版、字体和窗口映射不占用动画时间。等首轮静态绘制提交后再起钟。
        self.request()
        self._trace_job = self.after_idle(self._arm)

    def _arm(self):
        self._trace_job = self.after(8, self._begin)

    def _begin(self):
        if not self._running or not self.can_animate or not self.winfo_ismapped() or not self.dial:
            self._trace_job = None
            self.stop()
            return
        self._at = time.perf_counter()
        self._tick()

    def _tick(self):
        self._trace_job = None
        if not self._running:
            return
        if not self.can_animate or not self.winfo_ismapped() or not self.dial:
            self.stop()
            return
        self._frame = frame_slot(time.perf_counter() - self._at, self._frame, self._frames)
        value = self._frame / self._frames
        if self._running == "trail":
            self._trail = value
        else:
            self._boot = value
        # 每帧仅更新扫针与尾迹，不重建几百个静态对象、字形、输入框和表格。
        self._paint_motion()
        if self._frame == self._frames:
            self.stop()
            return
        self._frame += 1
        deadline = self._at + self._frame / TARGET_HZ
        delay_ms = max(1, round((deadline - time.perf_counter()) * 1000))
        self._trace_job = self.after(delay_ms, self._tick)

    def stop(self, redraw=True):
        if self._trace_job:
            self.after_cancel(self._trace_job)
            self._trace_job = None
        self._running = None
        self._boot = self._trail = 1.
        # Destroy 事件已撤销 Tcl 控件命令；仍要让父类继续解除订阅。
        if self.winfo_exists():
            self.delete("phase-fx")
            if redraw:
                self.request()

    def toggle(self):
        self.stop()
        self.motion.toggle()
        if not self.motion.writable:
            self._notice = "当前目录无法写入动效偏好，本次会话仍可调整。"

    def _changed(self, desk):
        super()._changed(desk)
        if desk is not self.desk or desk._selected not in desk.rows or self._boot < 1:
            return
        slots, clock = self._slots(desk)
        target = slots[desk.rows.index(desk._selected)][1]
        if (self._mark is not None and self._mark != target and self.can_animate
                and not self._dragging and self.winfo_ismapped()):
            self._ghost = self._mark
            if clock:
                self._ghost = target + (self._ghost-target+180) % 360 - 180
            self._start("trail", 183)
        self._mark = target

    def _slots(self, d):
        if self._cache_id is not d.rows:
            self._cache_id = d.rows
            self._cache = positions(d.rows, d.kind == "news")
            self._mark = None
        return self._cache

    def nearest(self, x, y, drag=False):
        if not self.dial or not self._targets:
            return
        cx, cy, radius = self.dial
        distance = math.hypot(x-cx, y-cy)
        if distance < radius * (.44 if drag else .68) or distance > radius + (96 if drag else 42):
            return
        angle = math.degrees(math.atan2(x-cx, cy-y))
        if self._clock:
            return min(self._targets, key=lambda pair: abs((pair[1]-angle+180)%360-180))[0]
        if abs(angle) > ARC+7:
            return
        if len(self._targets) == 1:
            return 0
        q = max(0., min(1., (angle+ARC)/(2*ARC)))
        return round(q*(len(self._targets)-1))

    def hover(self, event):
        super().hover(event)
        if self.nearest(event.x, event.y) is not None:
            self.configure(cursor="hand2")

    def press(self, event):
        if self._boot < 1:
            self.stop()
        index = None if self.hit(event) or self.on_graph(event) else self.nearest(event.x, event.y)
        if index is None:
            return super().press(event)
        self.focus_set()
        self.focused = self.held = None
        self._dragging = True
        self.select(index)

    def drag(self, event):
        if self._dragging:
            index = self.nearest(event.x, event.y, drag=True)
            if index is not None and self.desk.rows[index] != self.desk._selected:
                self.select(index)

    def release(self, event):
        if self._dragging:
            self.drag(event)
            self._dragging = False
            return
        return super().release(event)

    def wheel(self, event):
        self._cancel_key()
        return super().wheel(event)

    def move_row(self, step):
        self._cancel_key()
        return super().move_row(step)

    def margins(self, narrow):
        if self.bound_page:
            return (52, 70) if narrow else (56, 74)
        return (64, 76) if narrow else (68, 78)

    def _end_wait(self):
        if self._wait_job is not None:
            self.after_cancel(self._wait_job)
        self._wait_job = self._pending = None
        self._waiting = False
        if self.winfo_exists():
            self.delete("wait-fx")

    def _sync_wait(self):
        """用任务代号隔离取消、重试和切页；90ms 本地检索不会误点亮加载信号。"""
        d = self.desk
        token = (d, d._token) if d and d.busy and self.winfo_ismapped() else None
        if token != self._pending:
            self._notice = ""
            self._end_wait()
            if token is not None:
                self._pending = token
                self._wait_job = self.after(WAIT_MS, self._show_wait)

    def _still_waiting(self):
        d = self.desk
        return d and d.busy and self._pending == (d, d._token) and self.winfo_ismapped()

    def _show_wait(self):
        self._wait_job = None
        if not self._still_waiting():
            self._end_wait()
            return
        self._waiting = True
        self._wait_at = time.perf_counter()
        self._wait_frame = 0
        self.request()

    def _pulse(self):
        self._wait_job = None
        if not self._still_waiting():
            self._end_wait()
            return
        self.delete("wait-fx")
        if not self.can_animate:
            return
        # 旋转的是产品标志上的短弧，不是数据指针或进度百分比。
        cy = self.margins(self.narrow)[0]//2
        elapsed = time.perf_counter() - self._wait_at
        x,r = (199,9) if self.bound_page else (42,17)
        self.create_arc(x-r, cy-r, x+r, cy+r, start=90-(elapsed*250)%360, extent=-94,
                        style="arc", outline=SIGNAL, width=3, tags="wait-fx")
        self._wait_frame = max(self._wait_frame+1, math.floor(elapsed*TARGET_HZ)+1)
        deadline = self._wait_at + self._wait_frame/TARGET_HZ
        self._wait_job = self.after(max(1, math.ceil((deadline-time.perf_counter())*1000)), self._pulse)

    def _reader_header(self,w,top):
        """资料页自己只承担范围、来源和本页筛选；全局导航留给浏览器。"""
        cy=top//2
        d=self.desk
        self.box(0,0,w,top-1,BED)
        self.rule(0,top-1,w,top-1,ink=DIM)
        for j,(kind,title) in enumerate((("data","数据"),("news","新闻/文摘"))):
            x=12+82*j
            self.target(kind,(x,3,x+76,top-3),lambda k=kind:self.choose(k))
            active=d.kind==kind
            if self.hot==kind:
                self.box(x,7,x+76,top-6,H)
            self.label(x+38,cy,title,14,WHITE if active or self.hot==kind else MUTE,"center",active)
            if active:
                self.box(x+7,top-3,x+69,top,SIGNAL)
        self.rule(181,cy-11,181,cy+11,ink=DIM)
        end=w-12
        left=end-(306 if self.narrow else 342)
        if self._waiting:
            self.arc(199,cy,9,0,359,TRACK if self.can_animate else SIGNAL,2)
            self.label(219,cy,"正在读取，仍显示上一份结果",13,CORAL,limit=left-230)
        else:
            count=f"{len(d.rows)} / {len(d.edition.rows)} 条"
            count_width=self.face(13).measure(count)
            origin=d.edition.label
            tag=min(108,self.face(12,True).measure(origin)+18)
            self.box(201,cy-12,201+tag,cy+12,H)
            self.label(201+tag/2,cy,origin,12,LIGHT,"center",True,limit=tag-11)
            self.label(211+tag,cy,d.edition.name,14,LIGHT,bold=False,limit=left-count_width-253-tag)
            self.label(left-19,cy,count,13,MUTE,"e")
        focused=self.focus_get()==self.filter_entry
        self.box(left,cy-17,end,cy+17,K,SIGNAL if focused else DIM,2 if focused else 1)
        self.dot(left+17,cy-2,5,K,MUTE,2)
        self.rule(left+21,cy+2,left+26,cy+7,ink=MUTE,width=2)
        self.filter_entry.place(x=left+34,y=cy-13,width=end-left-107,height=26)
        if self.filter_text.get():
            self.hint.place_forget()
            self.button("clear",(end-64,cy-14,end-4,cy+14),"清空",self.clear,size=12)
        else:
            self.hint.configure(text="筛选本页")
            self.hint.place(x=left+35,y=cy-13,width=end-left-133,height=26)
            self.label(end-11,cy,"Ctrl + F",12,MUTE,"e")
            self.target("findlabel",(end-88,cy-17,end,cy+17),self.focus_filter)
        self._sync_pulse()

    def header(self, w, top):
        self._sync_wait()
        if self.bound_page:
            return self._reader_header(w,top)
        cy = top//2
        self.box(0, 0, w, top-1, HEADER)
        self.rule(0, top-1, w, top-1, ink=EDGE)
        # 两半圆形标记只作为产品图形，不代表网络状态。
        x = 42
        for a in (18, 198):
            self.arc(x, cy, 17, a, 144, TRACK if self._waiting and self.can_animate else SIGNAL, 3)
        self.dot(x, cy, 5, WHITE)
        self.rule(x-21, cy, x-11, cy, ink=SIGNAL, width=2)
        self.rule(x+11, cy, x+21, cy, ink=SIGNAL, width=2)
        self.label(77, cy-9, "星", 21, bold=True)
        self.label(78, cy+15, "STARRY", 12, MUTE, bold=True, mono=True)
        left, end = 149, w-163
        self.box(left, cy-21, end, cy+21, K, SIGNAL if self.focus_get() == self.filter_entry else EDGE,
                 2 if self.focus_get() == self.filter_entry else 1)
        self.dot(left+20, cy-2, 6, K, WHITE, 2)
        self.rule(left+24, cy+2, left+31, cy+9, ink=WHITE, width=2)
        self.filter_entry.place(x=left+42, y=cy-16, width=end-left-144, height=32)
        if self.filter_text.get():
            self.hint.place_forget()
            self.button("clear", (end-80, cy-15, end-8, cy+15), "清空", self.clear, size=13)
        else:
            self.hint.configure(text="筛选本页年份或指标" if self.desk.kind == "data" else "筛选本页新闻标题或摘要")
            self.hint.place(x=left+43, y=cy-16, width=end-left-146, height=32)
            self.label(end-13, cy, "CTRL + L", 12, MUTE, "e", mono=True)
            self.target("findlabel", (end-99, cy-20, end, cy+20), self.focus_filter)
        d = self.desk
        self.rule(end+16, cy-16, end+16, cy+16, ink=DIM)
        name = "正在读取" if self._waiting else d.edition.label
        detail = "显示上一份结果" if self._waiting else f"{len(d.rows)} / {len(d.edition.rows)} 条"
        self.label(w-18, cy-11, name, 13, CORAL if self._waiting else LIGHT, "e", True, limit=117)
        self.label(w-18, cy+11, detail, 13, MUTE, "e", limit=122)
        self._sync_pulse()

    def _sync_pulse(self):
        if self._waiting:
            if self.can_animate and self._wait_job is None:
                self._pulse()
            elif not self.can_animate:
                if self._wait_job is not None:
                    self.after_cancel(self._wait_job)
                    self._wait_job = None
                self.delete("wait-fx")

    def button(self, key, rect, text, action, *, primary=False, size=14, enabled=True):
        if not primary or not enabled:
            return super().button(key, rect, text, action, primary=primary, size=size, enabled=enabled)
        x, y, u, v = rect
        self.target(key, rect, action)
        hot = key == self.hot or key == self.held
        if key == "clip":
            self.box(x, y, u, v, CORAL if hot else SIGNAL)
            ink = ACTION_TEXT
        else:
            self.box(x, y, u, v, CARD_2 if hot else SELECT, CORAL if hot else SIGNAL)
            self.rule(x+4, v-2, u-4, v-2, ink=SIGNAL, width=2)
            ink = WHITE
        self.label((x+u)/2, (y+v)/2, text, size, ink, "center", True, limit=u-x-8)

    def arc(self, cx, cy, radius, first, extent, ink, width=1):
        # 从正上方沿顺时针计角。
        if extent > .03:
            self.create_arc(cx-radius,cy-radius,cx+radius,cy+radius,start=90-first,extent=-min(359.99,extent),
                            outline=ink, width=width, style="arc", tags="ink")

    def paint(self):
        self.dial, self._targets = None, []
        self._record_bar = None
        self.delete("phase-fx")
        super().paint()
        if self._running and self.dial:
            self._sweep()

    def trend(self, x, y, u, v, d, row):
        self._has_bars = False
        self.ring(x, y, u, v, d, row)

    def news(self, x, y, u, v, d, row):
        self.ring(x, y, u, v, d, row)

    def ring(self, x, y, u, v, d, row):
        news = d.kind == "news"
        self.box(x,y,u,v,BED,DIM)
        for a, s in ((x,1),(u,-1)):
            for b, t in ((y,1),(v,-1)):
                self.rule(a+17*s,b,a,b,a,b+t*16,ink=LIGHT,width=2)
        self.label(x+17,y+21,"相位盘",15,WHITE,bold=True)
        self.label(x+94,y+22,"/  TUNER",12,MUTE,mono=True)
        if not row:
            self.label((x+u)/2,(y+v)/2,"[ ! ]  无匹配记录，按 Esc 清空筛选",15,LIGHT,"center")
            return
        slots, clock = self._slots(d)
        self._clock = clock
        self.label(u-17,y+21,"北京时间  /  24 h" if clock else f"按记录序号  /  {len(slots):02d} 条",13,LIGHT,"e")
        n = len(slots)
        current = d.rows.index(row)
        angle = slots[current][1]
        self._mark = angle
        cx = (x+u)/2
        top = y+49
        graph_height = 95 if self.narrow else max(120,min(228,round((v-y)*.27)))
        floor = v-(95 if news else graph_height+(4 if self.narrow else 7))
        radius = min((u-x)/2-58, (floor-top)/(2 if clock else 1.84)-16)
        if not clock:
            # 端点的年份与下方折线分隔线之间留一个字高。
            radius -= 12 if self.narrow else 9
        cy = top + radius + 14
        self.dial, self._targets = (cx,cy,radius), slots
        r = radius
        basis, sweep = (0, 360) if clock else (-ARC, 2*ARC)
        def xy(dist, a):
            return point(cx, cy, dist, a)

        # 完整只读盘面从第一帧起即可操作。动画只是它的局部上层，不遮数据。
        self.arc(cx, cy, r, basis, sweep, TRACK, 2)
        self.arc(cx, cy, r-18, basis, sweep, DIM)
        self.arc(cx, cy, r-23, basis, sweep, BORDER)
        # 刻度不表示数值高低：日期和记录共同决定角度。
        divisions = 96 if clock else 90
        for i in range(divisions + int(not clock)):
            a = basis+sweep*i/divisions
            big = i%(8 if clock else 6)==0
            self.rule(*xy(r-14 if big else r-10,a),*xy(r-4,a),ink=LIGHT if big else BORDER_STRONG,
                      width=2 if big else 1)
        if clock:
            for hr in range(0,24,3):
                self.label(*xy(r+21,hr*15),f"{hr:02d}",12,LIGHT,"center",mono=True)
        else:
            for idx,a in labelled_slots(slots, current, r, self.narrow):
                label = str(idx+1).zfill(2) if news or len(d.rows[idx].date)>4 else d.rows[idx].date
                self.label(*xy(r+26,a),label,12 if self.narrow else 13,
                           CORAL if current==idx else LIGHT,"center",current==idx,True)
        seg = max(1, math.ceil(n/70))
        for idx in (*range(0,n-1,seg), n-1):
            if idx != current:
                self.dot(*xy(r, slots[idx][1]), 4 if n < 30 else 2, BED, LIGHT, 2 if n < 30 else 1)

        # 稳态指针始终指向真实记录；红色扫迹在指针内侧运动。
        self.arc(cx, cy, r-19, angle-7, 14, SIGNAL, 3)
        self.rule(*xy(r-26, angle), *xy(r+7, angle), ink=SIGNAL, width=2)
        px, py = xy(r, angle)
        self.dot(px, py, 8, BED, SIGNAL, 2)
        self.dot(px, py, 4, WHITE)
        self.readout(cx, cy, r, d, row, current, clock)
        if news:
            self.news_rail(x+19, v-67, u-19, v-11, d, current)
        else:
            self.trace(x+20, v-graph_height, u-20, v-12, d, current)

    def _paint_motion(self):
        self.delete("phase-fx")
        if self.dial and self._mark is not None:
            self._sweep()

    def _sweep(self):
        """只绘制最小必要的局部笔触。轨迹使用折线以限制 Canvas 的脏矩形。"""
        cx, cy, r = self.dial
        angle = self._mark
        if angle is None or r < 50:
            return
        if self._running == "trail" and self._ghost is not None:
            start = self._ghost
            span = angle - start
            t = self._trail
            travel, lock, align = ease_out(t), t, 1.
        else:
            start, span = pass_angles(angle, self._clock)
            t = self._boot
            travel = ease_in_out(max(0., min(1., (t-.105)/.765)))
            lock = ease_in_out(max(0., min(1., (t-.79)/.21)))
            align = ease_out(min(1., t/.17))
        if t >= 1:
            return

        def at(rad, a):
            return point(cx, cy, rad, a)

        def line(*coords, ink, width=2):
            self.create_line(*coords, fill=ink, width=width, tags="phase-fx")

        # 两侧各一短段白芯红轨，沿标尺收拢，不翻转、复制或滚动真读数。
        if align < 1:
            for side in (-1, 1):
                a = 90*side
                length = (1-align)*34
                line(*[q for j in range(9) for q in at(r-21, a-length+j*length/4)], ink=SIGNAL, width=3)
                line(*at(r-(24 if r < 160 else 33)+8*align, a), *at(r-15, a), ink=WHITE)
        heading = start + span*travel
        direction = -1 if span < 0 else 1
        # 启动时加速段拉长、靠近目标收束；日常浏览只保留短尾。
        boot = self._running == "demo"
        tail = 20 + 28 * math.sin(math.pi*travel) if boot else 24
        length = min(abs(span)*travel, tail) * (1-lock)
        orbit = r - 20 + 20*lock
        if length > .02:
            for j, ink in enumerate(TAIL):
                a = heading - direction*length*(1-j/len(TAIL))
                step = direction*length/len(TAIL)
                line(*at(orbit, a), *at(orbit, a+step/2), *at(orbit, a+step),
                     ink=ink, width=2 if j < 3 else 4 if boot and j >= 4 else 3)
        # 不碰日期文字；锁定时光点退回真实的空心记录指针。
        head = r-13-12*(1-align)+13*lock
        inner = max(r-22, head-8*(1-lock)) if r < 160 else head-18*(1-lock)
        line(*at(inner, heading), *at(min(r+3, head+13), heading), ink=SIGNAL, width=3)
        px, py = at(head, heading)
        radius = 3 + 2*(1-align) + 2*math.sin(math.pi*lock)
        self.create_oval(px-radius, py-radius, px+radius, py+radius,
                         fill=WHITE, outline=SIGNAL, width=2, tags="phase-fx")
        if boot and lock > 0:
            # 沿目标切线收束，不越过记录外侧的日期标签。
            tx, ty = at(r, angle)
            width = 13 - 5*lock
            for turn in (-90, 90):
                line(*[q for j in range(7) for q in point(tx, ty, width, angle+turn-30+j*10)],
                     ink=SIGNAL)
            if self._record_bar:
                x, y, u, v = self._record_bar
                fade = ease_in_out(max(0., (t-.91)/.09))
                line(x, v-2, x+(u-x)*min(1., lock*1.6), v-2, ink=color(SIGNAL, SELECT, fade))

    def readout(self,cx,cy,r,d,row,current,clock):
        compact = r<151
        limited = min(1.,r/166)
        if d.kind=="data":
            title = ' '.join(row.title.split())
            date_label = row.date
            value = _format(row.value)
            date_size = 23 if len(date_label)>4 else 33 if compact else 44
            unit_size = 13 if compact else 14
            measure = self.face(unit_size).measure(row.unit)
            unit_width = min(measure,r*.56)
            width = max(64,1.61*r-unit_width-10)
            size = 22 if compact else 27
            while size>11 and self.face(size,True,True).measure(value)>width:
                size-=1
            if compact and self.bound_page:
                date_size=min(date_size,30)
                size=min(size,19)
            while date_size>13 and self.face(date_size,True,True).measure(date_label)>r*1.48:
                date_size-=1
            if self.face(size,True,True).measure(value)>width:
                value = value.replace(",", "")
            if self.face(size,True,True).measure(value)>width:
                # 仅在读数位确实放不下时标明近似，绝不截断数字尾部冒充完整值。
                value=f"≈{row.value:.3E}"
            self.label(cx,cy-round(68*limited),title,14,CORAL,"center",True,limit=1.22*r)
            self.label(cx,cy-round(23*limited),date_label,date_size,WHITE,"center",True,True,r*1.50)
            value_width = min(width,self.face(size,True,True).measure(value))
            x = cx-(value_width+unit_width+8)/2
            self.label(x,cy+round(20*limited),value,size,WHITE,bold=True,mono=True,limit=width)
            self.label(x+value_width+8,cy+round(20*limited),row.unit,unit_size,LIGHT,limit=unit_width+4)
            prev = d._indices[row.date]
            caption = "首条记录" if not prev else f"较 {d._all[prev-1].date}   {d._delta(row)}"
            cap_size = 13 if compact else 14
            if prev and self.face(cap_size).measure(caption)>r*1.29:
                delta = row.value-d._all[prev-1].value
                if delta != 0 and delta % 10000 == 0:
                    caption=f"较 {d._all[prev-1].date}  {delta/10000:+,.0f}万"
                if self.face(cap_size).measure(caption)>r*1.29:
                    caption=f"较上期  {d._delta(row)}"
                while cap_size>11 and self.face(cap_size).measure(caption)>r*1.29:
                    cap_size-=1
                if self.face(cap_size).measure(caption)>r*1.29:
                    caption=f"较上期 ≈{delta:+.3E}"
            self.label(cx,cy+round(62*limited),caption,cap_size,LIGHT,"center",limit=r*1.32)
        else:
            self.label(cx,cy-round(48*limited),row.date[:10] or "未注明日期",14,CORAL,"center",mono=True)
            text = row.date[11:] if len(row.date)==16 else f"#{current+1}"
            self.label(cx,cy,text,32 if compact else 43,WHITE,"center",True,True,r*1.49)
            self.label(cx,cy+round(48*limited),f"第 {current+1} / {len(d.rows)} 条",14,LIGHT,"center")

    def trace(self,x,y,u,v,d,current):
        self.rule(x,y,u,y,ink=R)
        left, right = x+7, u-7
        top, base = y+12, v-26
        self.graph = (x,y+2,u,v)
        area = left,top,right,base
        if self._plot_rows is not d.rows or self._plot_area != area:
            self._geometry = trend_geometry(d.rows,*area)
            self._plot_rows,self._plot_area = d.rows,area
        pts,series,band = self._geometry
        self.points = pts
        self.rule(left,base,right,base,ink=DIM)
        if band:
            self.create_polygon(*[a for pair in band for a in pair],fill=TREND_FILL,outline="",tags="ink")
        if len(series)>1:
            self.rule(*[a for pair in series for a in pair],ink=LIGHT,width=2,joinstyle="round")
        if len(pts)<34:
            for px,py in pts:
                self.rule(px,base,px,base+4,ink=EDGE)
                self.dot(px,py,2,BED,WHITE)
        if current < len(pts):
            px,py = self.points[current]
            self.rule(px,top,px,base,ink=SIGNAL,dash=(2,3))
            self.dot(px,py,6,BED,SIGNAL,2)
            self.dot(px,py,2,WHITE)
        if len(d.rows)>1:
            self.label(x,v-4,d.rows[0].date,13,LIGHT,mono=True)
            self.label(u,v-4,d.rows[-1].date,13,LIGHT,"e",mono=True)
        note = "分段均值  /  阴影为范围" if band else "公历时间  /  趋势" if len(d.rows)>1 else "单条记录"
        self.label((x+u)/2,v-4,note,12,MUTE,"center")

    def news_rail(self,x,y,u,v,d,current):
        self.rule(x,y,u,y,ink=R)
        self.label(x+1,y+16,"新闻序列",13,MUTE,bold=True)
        slot = min(7,len(d.rows))
        first = max(0,min(len(d.rows)-slot,current-slot//2))
        stride = (u-x)/slot
        for j in range(slot):
            i = first+j
            t = d.rows[i].date[11:] if self._clock else f"#{i+1}"
            a = x+j*stride
            self.button(f"row{i}", (a,y+29,a+stride-4,v+2), t, lambda i=i:self.select(i),
                        primary=i==current,size=11 if self.narrow else 13)
        self.capacity = slot

    def records(self,x,y,u,v,d,row):
        self.panel(x,y,u,v,"记录源","01   /   INDEX")
        if not row:
            self.label(x+15,y+73,"[ ! ]  无匹配记录",15)
            return
        n = len(d.rows)
        seq = n-d.rows.index(row)
        number=f"{n-seq+1:02d}/{n:02d}"
        limit=u-x-47-self.face(15,True,True).measure(number)
        self.label(x+16,y+58,row.source,15,WHITE,bold=True,limit=limit)
        if row.link and d.source_allowed(row.link):
            self.target("link",(x+10,y+40,x+16+limit,y+73),d._open_source)
            self.rule(x+16,y+71,x+16+min(self.face(15,True).measure(row.source),limit),y+71,ink=SIGNAL)
        self.label(u-15,y+58,number,15,CORAL,"e",True,True)
        official=d.edition.world_bank_population(row)
        self.label(x+16,y+87,"SP.POP.TOTL" if official else d.edition.name,
                   13,LIGHT,mono=official,limit=u-x-(120 if official else 32))
        if official:
            self.label(u-14,y+87,"CC BY 4.0",13,MUTE,"e",mono=True)
        top = y+107
        if len(d._series)>1:
            self.button("series",(x+9,top,u-10,top+32),f"切换指标  {d.group.current()+1}/{len(d._series)}",self.cycle)
        else:
            width = (u-x-13)/3
            for j,span in enumerate((0,10,5)):
                a = x+8+width*j
                self.button(f"range{span}",(a,top,a+width-4,top+32),"全部" if not span else f"近{span}期",
                            lambda span=span:d._window(span),primary=d._range==span,size=13)
        top += 44
        bar = top+31
        self.box(x+1,top,u-1,bar,H)
        self.label(x+14,top+15,"时间  ↓",13,LIGHT)
        self.label(u-14,top+15,"数值"+(f"  /  {row.unit}" if row.unit else ""),13,LIGHT,"e",limit=u-x-105)
        self.capacity = max(1,int((v-bar-39)/(33 if self.narrow else 35)))
        start = 0 if n<=self.capacity else min(n-1,self._first["data"],seq-1)
        start = self._first["data"] = max(start,seq-self.capacity)
        dh = (v-bar-39)/self.capacity
        visible = [d.rows[n-k-1] for k in range(start,min(start+self.capacity,n))]
        # 列宽按整页定，防止金额最后几位被省略后多条看起来一样。
        available = u-x-43-max(self.face(14, True, True).measure(item.date) for item in visible)
        amounts = [_format(item.value) for item in visible]
        size = 15
        if max(map(self.face(size, True, True).measure,amounts)) > available:
            amounts = [a.replace(",", "") for a in amounts]
            while size > 11 and max(map(self.face(size, True, True).measure,amounts)) > available:
                size -= 1
        for k, amount in enumerate(amounts, start):
            i = n-k-1
            item = d.rows[i]
            b = bar+(k-start)*dh
            self.target(f"row{i}",(x+1,b,u-1,b+dh), lambda i=i:self.select(i))
            lit = row==item
            ink = WHITE
            self.box(x+1,b,u-1,b+dh,SELECT if lit else H if self.hot==f"row{i}" else P)
            self.rule(x+12,b+dh,u-11,b+dh,ink=BORDER)
            if lit:
                self._record_bar = (x+3, b, u-3, b+dh)
                self.box(x+1,b+1,x+5,b+dh-1,SIGNAL)
            self.label(x+14,b+dh/2,item.date,14,ink,bold=lit,mono=True)
            if self.face(size, lit, True).measure(amount) > available:
                amount = f"≈{item.value:.3E}"
            self.label(u-14,b+dh/2,amount,size,ink,"e",lit,True,available)
        self.pager(x,u,v,n,start,"data",descending=True)

    def commands(self,w,y,d):
        if self._boot < 1:
            tip = "演示模式   /   Esc 退出演示"
        elif d.kind == "data":
            tip = "拖动刻度或点选折线切换记录，导出仅含筛选结果"
        elif d.edition.is_digest:
            tip = "采集文摘   /   只读已载入的字段，不访问原网页"
            if d.edition.removed:
                tip += f"   /   已合并 {d.edition.removed} 条相同文摘"
        else:
            tip = "拖动刻度或用方向键逐条阅读，时间为北京时间"
        previous = self._notice
        if not previous and not d.busy and d._filter_job is None and d.rows and (
                d.status.get().startswith(("点曲线","北京时间"))):
            self._notice = tip
        super().commands(w,y,d)
        self._notice = previous

    def action_bar(self, w, y, d, msg, tasks):
        # 状态带独立可见，操作分成「取材、浏览、输出」；只强调收录。
        self.rule(0, y, w, y, ink=R)
        self.box(0, y+1, w, y+28, CARD_2)
        quick = d.busy and not self._waiting
        if quick:
            msg = self._idle_message
        elif d.busy:
            if not msg.startswith("正在联网"):
                msg = "正在读取，仍显示上一份结果。按 Esc 可停止等待。"
        elif d._filter_job is None:
            self._idle_message = msg
        self.label(17, y+14, msg, 13, LIGHT, limit=w-174)
        locked = self.force_still or not effects.enabled()
        if not locked:
            self.target("motion", (w-117,y+1,w-12,y+28), self.toggle)
        self.label(w-19, y+14, "动效：开" if self.can_animate else "动效：关", 13,
                   CORAL if self.hot == "motion" and not locked else MUTE, "e")
        cy = (y+28+self.winfo_height())/2
        step = min(180, int((w-56)/6))
        primary_width = 122
        for i,(key, title, command, enabled) in enumerate(tasks):
            if i < 2:
                left = 12+i*step
                right = left+step
            elif i < 4:
                left = w/2+(i-3)*step
                right = left+step
            elif i == 4:
                right = w-26-primary_width
                left = right-step
            else:
                left, right = w-14-primary_width, w-14
            rect = (left,cy-18,right,cy+18)
            if i == 5:
                if quick and d.rows:
                    # 短任务保持上一帧外观，但没有可误操作的点击目标。
                    self.box(*rect, SIGNAL)
                    self.label((left+right)/2, cy, title, 14, ACTION_TEXT, "center", True)
                else:
                    self.button(key, rect, title, command, primary=True, enabled=enabled)
                continue
            if quick and key == "fetch":
                title = "在线读世行" if d.kind == "data" else "在线读公报"
                enabled = False
            if enabled:
                self.target(key, rect, command)
            hot = enabled and key in (self.hot, self.held)
            if hot:
                self.box(*rect, H, EDGE)
            ink = WHITE if hot else LIGHT if enabled or quick else MUTE
            if self._waiting and key == "fetch":
                ink = CORAL
                half = self.face(14).measure(title)/2
                self.rule((left+right)/2-half, cy+13, (left+right)/2+half, cy+13, ink=SIGNAL, width=2)
            self.label((left+right)/2, cy, title, 14, ink, "center", limit=right-left-8)
        for x in ((12+2*step + w/2-step)/2, (w/2+step + w-26-primary_width-step)/2):
            self.rule(x, cy-10, x, cy+10, ink=DIM)
