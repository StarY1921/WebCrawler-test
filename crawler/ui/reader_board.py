"""面向阅读的分析页。复用原有相位手势、筛选、来源、研究夹、导出与窗口生命周期。"""
from __future__ import annotations

from bisect import bisect_left
from decimal import localcontext
from tkinter import EventType
from types import SimpleNamespace

from .discovery import _format
from .phase import ARC, CORAL, DIM, SELECT, SIGNAL, PhaseStation, point, trend_geometry
from .station import H, LIGHT, MUTE, P, WHITE
from .theme import BORDER_STRONG, CARD_2, DIVIDER, FAINT, GRAPH, TREND_FILL


_SURFACE, _HAIRLINE, _MUTED = CARD_2, DIVIDER, FAINT


class ReaderBoard(PhaseStation):
    """图形只说明资料本身；小调谐盘用于选记录，不再占据趋势图和标题列表的空间。"""

    def __init__(self, *args, **kwargs):
        self._guide_xy = None
        self._tick_rows = None
        self._overview = None
        self._xs = ()
        super().__init__(*args, **kwargs)

    def _cleanup(self, event):
        super()._cleanup(event)
        if event.widget is self:
            # 在主线程主动释放已撤销的 Tk 观察者、字体和图标。历史仅保存数据。
            self.observers.clear()
            self._subscriptions.clear()
            self.targets.clear()
            self.pages.clear()
            self.faces.clear()
            self.filter_text = self.icon = None

    def label(self, x, y, text, *args, **kwargs):
        return super().label(x, y, " ".join(str(text).splitlines()), *args, **kwargs)

    def panel(self, x, y, u, v, title, code):
        self.box(x, y, u, v, P)
        self.box(x, y, u, y+38, _SURFACE)
        self.label(x+16, y+19, "记录明细" if title == "记录源" else title, 14, WHITE, bold=True)
        legend = "本地文件" if title == "文摘详情" else "北京时间"
        self.label(u-14, y+19, "按时间倒序" if title == "记录源" else legend, 12, _MUTED, "e")

    def button(self, key, rect, text, action, *, primary=False, size=14, enabled=True):
        if key == "clip":
            return super().button(key, rect, text, action, primary=primary, size=size, enabled=enabled)
        x, y, u, v = rect
        if enabled:
            self.target(key, rect, action)
        hot = enabled and key in (self.held, self.hot)
        self.box(x, y, u, v, H if hot else SELECT if primary else CARD_2 if enabled else P)
        ink = CORAL if primary else WHITE if hot else LIGHT if enabled else FAINT
        self.label((x+u)/2, (y+v)/2, text, size, ink, "center", primary, limit=u-x-9)

    def nearest(self, x, y, drag=False):
        if self.dial and not drag:
            a, b, radius = self.dial
            if (a-x)**2 + (b-y)**2 > (radius+15)**2:
                return None
        return super().nearest(x, y, drag)

    def _tuner(self, cx, cy, radius, d, index):
        slots, self._clock = self._slots(d)
        self.dial, self._targets = (cx, cy, radius), slots
        angle = self._mark = slots[index][1]
        start, extent = (0, 360) if self._clock else (-ARC, 2*ARC)
        self.arc(cx, cy, radius, start, extent, BORDER_STRONG)
        divisions = 24 if self._clock else 20
        for i in range(divisions + int(not self._clock)):
            a = start + extent*i/divisions
            length = 9 if i % 4 == 0 else 5
            self.rule(*point(cx, cy, radius-length, a), *point(cx, cy, radius-2, a), ink=BORDER_STRONG)
        if len(slots) < 28:
            for pos, a in slots:
                if pos != index:
                    self.dot(*point(cx, cy, radius, a), 2, LIGHT)
        self.arc(cx, cy, radius-13, angle-11, 22, SIGNAL, 2)
        self.rule(*point(cx, cy, radius-17, angle), *point(cx, cy, radius+3, angle), ink=SIGNAL, width=2)
        self.dot(*point(cx, cy, radius, angle), 5, SIGNAL, WHITE)
        current = d.rows[index].date[11:] if self._clock else f"{index + 1:02d}"
        self.label(cx, cy-6, current, 16, WHITE, "center", True, True)
        self.label(cx, cy+15, "时刻" if self._clock else "序号", 11, MUTE, "center")

    def _pin(self, x, y, d, row):
        busy = d.busy or d._filter_job is not None
        slot = self.host.bench.position(d.edition, row)
        title = "加入对读" if len(self.host.bench) < 2 else "选择替换"
        if slot is not None:
            title = "查看对读 " + "AB"[slot]
        self.button("pin", (x-102, y-17, x, y+17), title, self.host.pin,
                    size=13, enabled=not busy)

    def _amount(self, value, available, *, top=15, bottom=12):
        amount = _format(value)
        size = top
        while size > bottom and self.face(size, True, True).measure(amount) > available:
            size -= 1
        if self.face(size, True, True).measure(amount) > available:
            amount = amount.replace(",", "")
        if self.face(size, True, True).measure(amount) > available:
            amount = f"≈{value:.3E}"
        return amount, size

    def _details(self, x, cy, u, d, row):
        left = x + (179 if self.narrow else 212)
        reserved = 134
        self._pin(u-20, cy, d, row)
        avail = u - left - reserved - 8
        self.label(left, cy-44, row.title, 16, WHITE, bold=True, limit=avail-138)
        self.label(left+avail, cy-44, row.date, 15, CORAL, "e", True, True)
        unit = min(self.face(14).measure(row.unit), avail*.32)
        value, size = self._amount(row.value, avail-unit-16, top=27 if self.narrow else 32, bottom=14)
        self.label(left, cy, value, size, WHITE, bold=True, mono=True)
        offset = self.face(size, True, True).measure(value) + 10
        self.label(left+offset, cy+4, row.unit, 14, LIGHT, limit=avail-offset-1)
        previous = d._indices[row.date]
        note = "首条记录，暂无上期值"
        if previous:
            with localcontext() as ctx:
                ctx.prec = 96
                delta = row.value - d._all[previous-1].value
                note = f"较 {d._all[previous-1].date}    {d._delta(row)}"
                if self.face(14).measure(note) > avail:
                    note = f"较 {d._all[previous-1].date}    ≈{delta:+.4E}"
        self.label(left, cy+43, note, 14, LIGHT, limit=avail)

    def trend(self, x, y, u, v, d, row):
        self._has_bars = False
        self.box(x, y, u, v, P)
        if not row:
            self.label((x+u)/2, (y+v)/2, "没有匹配项，按 Esc 清空筛选", 15, LIGHT, "center")
            return
        current = d.rows.index(row)
        if self._tick_rows is not d.rows:
            self._tick_rows = d.rows
            # 只取当前筛选中的实际期数；跳到同值的最早一期。
            low = min(range(len(d.rows)), key=lambda i: d.rows[i].value)
            high = max(range(len(d.rows)), key=lambda i: d.rows[i].value)
            self._overview = low, high
        title_h = 156 if self.narrow else 188
        cy = y + title_h/2
        self.box(x, y, u, y+title_h, _SURFACE)
        self._tuner(x + (85 if self.narrow else 105), cy, 55 if self.narrow else 70, d, current)
        self._details(x, cy, u, d, row)
        footer = v - (65 if self.narrow else 76)
        self._plot(x+20, y+title_h, u-20, footer, d.rows, current)
        self._jump_strip(x+18, footer+3, u-18, v-7, d.rows, current)

    def _plot(self, x, y, u, v, rows, current):
        low, high = self._overview
        flat = rows[low].value == rows[high].value
        left, right = x+4, u-4
        t, b = y+47, v-37
        area = (left, t, right, b)
        if self._plot_rows is not rows or self._plot_area != area:
            self._geometry = trend_geometry(rows, *area)
            self._plot_rows, self._plot_area = rows, area
            self._xs = tuple(x for x, _ in self._geometry[0])
        pts, series, band = self._geometry
        self.points = pts
        self.graph = (x, t-10, u, b+9)
        self.label(x, y+22, "数值趋势", 14, WHITE, bold=True)
        self.label(x+89, y+23, f"筛选内  {len(rows):,} 期", 12, MUTE)
        if band:
            hint = "分段均值与区间范围，点击查看原值"
        elif flat:
            hint = "仅 1 期，不连线" if len(rows) == 1 else "各期数值相同"
        else:
            hint = "悬停预览    /    点击定位"
        self.label(u, y+23, hint, 12, MUTE, "e")
        for tick in (0, .5, 1):
            self.rule(left, t+(b-t)*tick, right, t+(b-t)*tick, ink=DIVIDER)
        if band:
            self.create_polygon(*[q for p in band for q in p], fill=TREND_FILL, outline="", tags="ink")
        if len(series) > 1:
            self.rule(*[q for p in series for q in p], ink=GRAPH, width=2, joinstyle="round")
        if len(rows) <= 36:
            for px, py in pts:
                self.dot(px, py, 2.5, P, GRAPH)
        px, py = pts[current]
        self.rule(px, t-3, px, b+3, ink=CORAL, dash=(3, 4))
        self.dot(px, py, 6, SIGNAL, WHITE, 1)
        if len(rows) > 1:
            self.label(left, v-15, rows[0].date, 13, MUTE, mono=True)
            self.label(right, v-15, rows[-1].date, 13, MUTE, "e", mono=True)
            if 0 < current < len(rows)-1:
                label_x = min(max(px, left+154), right-154)
                self.label(label_x, v-15, rows[current].date, 13, CORAL, "center", True, True)

    def _jump_strip(self, x, y, u, v, rows, current):
        mid = (x+u)/2
        for side, (name, i) in enumerate(zip(("最低", "最高"), self._overview)):
            a, b = (mid+3, u) if side else (x, mid-3)
            key = "peak" if side else "trough"
            self.target(key, (a, y, b, v), lambda n=i: self.select(n))
            self.box(a, y, b, v, H if self.hot == key else _SURFACE)
            self.label(a+13, (v+y)/2-11, name, 12, CORAL if i == current else MUTE)
            self.label(a+13, (v+y)/2+10, rows[i].date, 12, LIGHT, mono=True)
            text, size = self._amount(rows[i].value, b-a-141)
            self.label(b-30, (y+v)/2, text, size, WHITE, "e", True, True, b-a-139)
            self.label(b-11, (y+v)/2, "›", 20, CORAL if self.hot == key else _MUTED, "e")

    def _hover_point(self, event):
        self.delete("guide")
        if not self.on_graph(event) or self._plot_rows is not self.desk.rows or not self._xs:
            return
        pos = bisect_left(self._xs, event.x)
        i = min((n for n in (pos-1, pos) if 0 <= n < len(self._xs)),
                key=lambda n: abs(self._xs[n]-event.x))
        row = self._plot_rows[i]
        a, t, b, base = self.graph
        px, py = self.points[i]
        text = f"{row.date}    {_format(row.value)} {' '.join(row.unit.split())}"
        face = self.face(13, True)
        if face.measure(text) > b-a-30:
            text = f"{row.date}    {_format(row.value)}"
        width = min(b-a-4, face.measure(text)+26)
        left = max(a, min(px - width/2, b-width))
        top = t+1 if py > (t+base)/2 else base-33
        self.create_oval(px-4, py-4, px+4, py+4, outline=WHITE, fill=SIGNAL, tags="guide")
        self.create_rectangle(left, top, left+width, top+32, fill=H, outline=DIM, tags="guide")
        self.create_text(left+width/2, top+16, text=text, font=face, fill=WHITE, tags="guide")

    def hover(self, event):
        super().hover(event)
        if event.type == EventType.Leave or not self.on_graph(event):
            self._guide_xy = None
            self.delete("guide")
        else:
            self._guide_xy = event.x, event.y
            self._hover_point(event)

    def press(self, event):
        self._guide_xy = None
        super().press(event)

    def paint(self):
        self.delete("guide")
        super().paint()
        # 从按钮滑入图表时，上一控件取消悬停会额外请求一次重绘。
        if self._guide_xy and self.graph:
            x, y = self._guide_xy
            self._hover_point(SimpleNamespace(x=x, y=y))

    def news(self, x, y, u, v, d, row):
        self.box(x, y, u, v, P)
        if not row:
            self.label((x+u)/2, (y+v)/2, "没有匹配记录，按 Esc 清空筛选", 15, LIGHT, "center")
            return
        n, index = len(d.rows), d.rows.index(row)
        height = 146 if self.narrow else 172
        cy = y + height/2
        self.box(x, y, u, y+height, _SURFACE)
        self._tuner(x+80, cy, 53 if self.narrow else 63, d, index)
        self.label(x+164, cy-32, "文摘索引" if d.edition.is_digest else "新闻索引", 17, WHITE, bold=True)
        self.label(x+164, cy, f"第 {index+1} 条   /   共 {n} 条", 13, LIGHT, limit=u-x-296)
        self.label(x+164, cy+32, "按北京时间" if self._clock else "按记录顺序", 12, MUTE)
        self._pin(u-17, cy, d, row)
        top = y+height+5
        row_height = 31 if self.narrow and not self._clock and n <= 7 else (45 if self.narrow else 52)
        self.capacity = max(1, int((v-top-42)/row_height))
        start = min(index, n-1, self._first["news"])
        start = self._first["news"] = max(0, index-self.capacity+1, min(start, n-self.capacity))
        stride = min(69, (v-top-42)/self.capacity)
        for j, item in enumerate(d.rows[start:start+self.capacity]):
            i = start+j
            key = f"row{i}"
            a = top + j*stride
            self.target(key, (x, a, u, a+stride), lambda k=i: self.select(k))
            if i == index or key == self.hot:
                self.box(x, a, u, a+stride, SELECT if i == index else H)
            if i == index:
                self.box(x, a, x+3, a+stride, SIGNAL)
            stamp = item.date[11:] if self._clock else f"#{i+1}"
            leading = 85
            if not self._clock and item.date:
                leading = 172
                self.label(x+73, a+stride/2, item.date[:10], 12, MUTE, mono=True)
            self.label(x+16, a+stride/2, stamp, 13, CORAL if i == index else MUTE, mono=True)
            self.label(x+leading, a+stride/2, item.title, 14, WHITE, bold=i == index, limit=u-x-leading-17)
            self.rule(x+13, a+stride, u-12, a+stride, ink=_HAIRLINE)
        self.pager(x, u, v, n, start, "news")
