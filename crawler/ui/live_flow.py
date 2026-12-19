"""采集现场。只消费 GUI 队列已收到的批次，不保留条目内容或请求地址。"""
from __future__ import annotations

import time
import tkinter as tk
from tkinter import font as tkfont

from ..quality import QualityTracker
from . import effects
from .glass import paint_matte
from .motion import DUR, FRAME_MS, color, ease_in_out
from .theme import (
    ACCENT, BG, BORDER_STRONG, CARD, ERROR, FONT_BOLD, FONT_CODE,
    FONT_SMALL, LIGHT_BG, LIGHT_INK, LIGHT_LINE, LIGHT_MUTED, MUTED,
    PAPER_HEAD, PAPER_SELECT, TEXT,
)

_STATES = {
    "idle": "待采集", "running": "采集中", "paused": "已暂停", "stopping": "正在停止",
    "stopped": "已停止", "done": "已完成", "partial": "有失败", "error": "运行失败",
}
_NAMES = ("页面请求", "字段提取", "去重检查", "写入结果")
# 每次动画代表同一次队列刷新的一个批次，绝不据动画位置推算进度。
_TRAVEL = DUR["module"] * 3 / 1000


class LiveFlow(tk.Canvas):
    """可切换的主窗口监视图。底图只在尺寸或配置变化时重建。"""

    def __init__(self, parent):
        super().__init__(parent, bg=LIGHT_BG, bd=0, highlightthickness=1, height=96, width=1,
                         highlightbackground=CARD, highlightcolor=ACCENT, takefocus=True)
        self.frosted = False
        self.summary = tk.StringVar(self)
        self.font = tkfont.Font(root=self, font=FONT_SMALL)
        self.leading = self.font.metrics("linespace")
        self.job = None
        self.pulses = []
        self._lift = [0] * 4
        self.below = False
        self.split = 0
        self.reset(None)
        self.bind("<Configure>", self._layout)
        self.bind("<Map>", self._layout)
        self.bind("<Unmap>", lambda _: self._cancel())
        self.bind("<Destroy>", lambda _: self._cancel())
        self.bind("<Button-1>", self._pick)
        self.bind("<Motion>", self._hover)
        for key, step in (("Left", -1), ("Right", 1)):
            self.bind(f"<{key}>", lambda _, step=step: self.select((self.index + step) % 4))
        self.bind("<Escape>", lambda _: self.select(1))
        self.bind("<MouseWheel>", lambda e: self.scroll_fields(-1 if e.delta > 0 else 1))
        self.bind("<Up>", lambda _: self.scroll_fields(-1))
        self.bind("<Down>", lambda _: self.scroll_fields(1))
        self.bind("<Leave>", lambda _: self.delete("hover"))

    def reset(self, site, running=False):
        self._cancel()
        self.index = 1
        self.offset = 0
        self.state = "running" if running else "idle"
        self.site = site.key if site else ""
        self.keys = "、".join(site.unique_by or []) if site else ""
        self.quality = QualityTracker(site.field_names if site else [])
        self.pages = self.details = self.errors = self.dups = self.written = 0
        self._refresh()

    def set_state(self, state):
        self.state = state
        if state != "running":
            self._cancel()
        self._refresh()

    def receive(self, live, rows, dups, errors):
        if self.state not in ("running", "paused", "stopping"):
            return
        before = self.pages + self.details, self.dups, self.errors
        if live:
            self.pages, self.details = live["pages"], live["details"]
            self.dups, self.errors = live["dups"], live["errors"]
        self.dups += dups
        self.errors += errors
        for row in rows:
            self.quality.observe(row)
        self.written = self.quality.items
        self._refresh()
        if self.state != "running" or not self.winfo_ismapped() or not effects.enabled():
            return
        # 已写入、重复、仅页面和请求失败分别在对应节点收束。
        if rows:
            self._pulse(3, ACCENT)
        if self.dups > before[1]:
            self._pulse(2, LIGHT_INK)
        elif not rows and self.pages + self.details > before[0]:
            self._pulse(1, ACCENT)
        if self.errors > before[2]:
            self._pulse(0, ERROR)

    def finish(self, stats, stopped):
        self.pages, self.details = stats.pages, stats.detail_pages
        self.written, self.dups, self.errors = stats.items, stats.duplicates, stats.errors
        if stopped or getattr(stats, "aborted", False):
            self.set_state("stopped" if stopped else "error")
        else:
            # 一次轮询就完成的离线示例也让最后一批走完，不再产生新脉冲。
            self.state = "partial" if stats.errors else "done"
            self._refresh()

    def _cancel(self):
        if self.job is not None:
            self.after_cancel(self.job)
            self.job = None
        self.pulses.clear()
        if self.winfo_exists():
            self.delete("motion")
            self._raise_stations([0] * 4)

    def _pulse(self, end, ink):
        now = time.monotonic()
        if self.pulses and self.pulses[-1][1:] == (end, ink) and now - self.pulses[-1][0] < .16:
            return
        self.pulses.append((now, end, ink))
        del self.pulses[:-8]
        if self.job is None:
            self._tick()

    def _tick(self):
        self.job = None
        self.delete("motion")
        if not self.winfo_ismapped() or not effects.enabled():
            self.pulses.clear()
            return
        now = time.monotonic()
        self.pulses = [p for p in self.pulses if now - p[0] < _TRAVEL]
        lift = [0] * 4
        rich = effects.enabled("rich") and not self.compact
        for start, end, ink in self.pulses:
            t = (now - start) / _TRAVEL
            pos = ease_in_out(t) * end
            y = self.axis
            if self.height < 82:
                continue
            # 轨道光带位于实体下方，不闪烁标签。只在有实际批次时点亮。
            x = self.centers[0] + pos * self.pitch
            if end and .05 < t < .93:
                length = min(self.pitch * .33, 76)
                for part in range(4):
                    a = x - length * (4 - part) / 4
                    b = a + length / 4
                    if b > self.centers[0]:
                        self.create_line(max(a, self.centers[0]), y, b, y, width=6,
                                         fill=color(LIGHT_LINE, ink, (part+1)/4), tags=("motion", "trail"))
                self.create_polygon(x-6, y-6, x+5, y, x-6, y+6, fill=ink, outline=LIGHT_INK,
                                    tags=("motion", "trail"))
                self.tag_lower("trail", "station")
            index = round(pos)
            k = abs(pos - index) * 4 if end else t
            if k >= 1:
                continue
            cx = self.centers[index]
            r = self.scale * (1.06 + .31 * k)
            self.create_line(cx-r, y, cx, y+r*.47, cx+r, y, cx, y-r*.47, cx-r, y,
                             fill=ink, width=2, tags=("motion", "trail"))
            self.tag_lower("trail", "station")
            if rich:
                lift[index] = max(lift[index], round((1 - k) * min(8, self.scale * .13)))
                phase = t if not end else (pos - index + .25) * 2
                sy = y - self.scale * (.88 - phase * 1.5)
                self.create_line(cx-r*.65, sy, cx+r*.65, sy, fill=ink, width=2, tags="motion")
        self._raise_stations(lift)
        if self.pulses:
            self.job = self.after(FRAME_MS * 4, self._tick)

    def _raise_stations(self, offsets):
        for i, (old, new) in enumerate(zip(self._lift, offsets)):
            if old != new:
                self.move(f"unit{i}", 0, old - new)
        self._lift = offsets

    def redraw(self):
        self.configure(bg=BG if self.frosted else LIGHT_BG)
        if not effects.enabled():
            self._cancel()
        self._layout()

    def _layout(self, _event=None):
        w, h = self.winfo_width(), self.winfo_height()
        if w < 20 or h < 20:
            return
        self.delete("all")
        self.height = h
        # 宽屏把明细横排在下方，节点和文字共享剩余高度。
        self.below = w >= 940 and h >= 390
        self.floor = h - 136 if self.below else h
        sidebar = w >= 680 and h >= max(88, self.leading * 4) and not self.below
        self.split = w - min(400, max(208, int(w * .24), self.font.measure("写入字段填充率") + 64)) if sidebar else w
        self.pitch = (self.split - 16) / 4
        self.centers = [round(8 + (i + .5) * self.pitch) for i in range(4)]
        self.compact = h < 118
        self.axis = round((self.floor - max(30 if self.compact else 48, self.leading * 2)) * .51)
        self.scale = max(5, min(self.pitch * .215, (self.floor - max(50, self.leading * 2)) * .39, 98))
        gap = 39 if self.below else 28
        self.label_y = min(self.floor - max(48 if self.below else 34, self.leading * 1.6 + 3),
                           round(self.axis + self.scale * .8 + gap))
        if self.frosted:
            paint_matte(self, self.split, self.floor)
        if self.below:
            self.create_rectangle(0, self.floor, w, h, fill=CARD, outline="")
            self.create_line(0, self.floor, w, self.floor, fill=BORDER_STRONG)
        elif sidebar:
            self.create_rectangle(self.split, 0, w, h, fill=CARD, outline="")
            self.create_line(self.split, 0, self.split, h, fill=BORDER_STRONG)
        self._lift = [0] * 4
        # 顺着底盘投影画浅色轴测网格，保留底部的文字留白。
        if effects.background() != "plain" and self.floor >= 96:
            grid = color(LIGHT_BG, LIGHT_LINE, .53 if self.frosted else .39)
            floor = self.floor - 1 if self.frosted else self.floor - (37 if self.compact else 48)
            span = floor / .47
            for x in range(-int(span), self.split, 84 if self.below else 56):
                a, b = max(x, 0), min(x + span, self.split - 1)
                if a >= b:
                    continue
                ya, yb = (a-x)*.47, (b-x)*.47
                self.create_line(a, ya, b, yb, fill=grid)
                self.create_line(a, floor-ya, b, floor-yb, fill=grid)
            self.create_line(0, floor, self.split, floor, fill=grid)
        for x in (14, self.split - 14):
            for y in (12, self.floor - 12):
                self.create_line(x - 4, y, x + 4, y, fill=LIGHT_MUTED)
                self.create_line(x, y - 4, x, y + 4, fill=LIGHT_MUTED)
        if h < 82:
            self._refresh()
            return
        for a, b in zip(self.centers, self.centers[1:]):
            y = self.axis
            mid = (a + b) / 2
            self.create_line(a, y, b, y, fill=LIGHT_MUTED, width=2)
            self.create_line(a, y + 5, b, y + 5, fill=LIGHT_LINE)
            for x in (mid - 5, mid + 1):
                self.create_line(x, y - 4, x + 5, y, x, y + 4, fill=MUTED if self.frosted else LIGHT_INK, width=2)
        if h >= 82:
            for i, x in enumerate(self.centers):
                r = self.scale * 1.18
                y = self.axis + self.scale * .16
                self.create_polygon(x-r, y, x, y-r*.47, x+r, y, x, y+r*.47, fill=LIGHT_LINE)
                self._station(x, self.axis, self.scale, i)
        self._refresh()

    def _station(self, x, y, r, index):
        """从同一投影构造四种实体。纸页、取样栅格、过滤斗和存储阵列。"""
        def project(a, b, z):
            return x + (a - b) * r / 2, y + ((a + b) * .235 - z) * r

        def plate(a, b, z, size, thickness, top, left=LIGHT_MUTED, right=PAPER_SELECT):
            corners = ((a-size, b-size), (a+size, b-size), (a+size, b+size), (a-size, b+size))
            pts = [project(u, v, z) for u, v in corners]
            low = [project(u, v, z-thickness) for u, v in corners]
            tags = ("station",) if size == 1 else ("station", f"unit{index}")
            for i, fill in ((1, right), (2, left)):
                self.create_polygon(pts[i], pts[i+1], low[i+1], low[i], fill=fill, outline=LIGHT_INK, tags=tags)
            self.create_polygon(*pts, fill=top, outline=LIGHT_INK, tags=tags)

        # 共同底盘与四角定位线。
        plate(0, 0, -.21, 1, .1, PAPER_HEAD)
        if index == 0:
            for i in range(3):
                plate(0, 0, -.08 + i * .25, .79, .08, LIGHT_BG if i != 1 else ACCENT)
            for v in (-.4, -.12, .16, .44):
                self.create_line(project(-.5, v, .43), project(.47 if v < .4 else .1, v, .43),
                                 fill=LIGHT_INK, width=2, tags=f"unit{index}")
        elif index == 1:
            for a in (-.54, 0, .54):
                for b in (-.54, 0, .54):
                    z = .56 if a == b == 0 else (.18 if a == 0 or b == 0 else .02)
                    plate(a, b, z, .23, z + .21, ACCENT if z > .1 else LIGHT_BG)
        elif index == 2:
            for z, size, fill in ((.02, .32, ACCENT), (.24, .58, PAPER_HEAD), (.48, .86, LIGHT_BG)):
                plate(0, 0, z, size, .16, fill)
            plate(0, 0, .49, .47, .01, LIGHT_INK)
            plate(0, 0, .50, .25, .01, ACCENT)
        else:
            for i in range(3):
                z = .02 + .24 * i
                plate(0, 0, z, .74, .21, ACCENT if i == 2 else LIGHT_LINE)
                self.create_line(project(.75, .16, z-.11), project(.75, .54, z-.11), fill=ACCENT, width=2, tags=f"unit{index}")
            for u in (-.3, 0, .3):
                self.create_line(project(u, -.34, .5), project(u, .34, .5), fill=LIGHT_INK, width=2, tags=f"unit{index}")

    def _hover(self, event):
        self.delete("hover")
        over = event.x < self.split and event.y < self.floor
        self.configure(cursor="hand2" if over else "")
        if over and self.height >= 82:
            x = min(self.centers, key=lambda pos: abs(pos - event.x))
            for side in (-1, 1):
                edge = x + side * self.scale * 1.23
                self.create_line(edge-side*5, self.axis-9, edge, self.axis-9, edge, self.axis+9,
                                 edge-side*5, self.axis+9, fill=ACCENT if self.frosted else LIGHT_INK, width=2, tags="hover")

    def _pick(self, event):
        if event.x < self.split and event.y < self.floor:
            self.focus_set()
            self.select(max(0, min(3, int((event.x - 8) / self.pitch))))

    def select(self, index):
        self.index = index
        self._refresh()

    def field_rows(self):
        fields = sorted(self.quality.fields.values(), key=lambda field: field.filled)
        count = max(1, min(8, (self.height - max(27, self.leading + 8)) // max(31, self.leading + 8)))
        self.offset = max(0, min(self.offset, len(fields) - count))
        return fields[self.offset:self.offset + count]

    def scroll_fields(self, step):
        if self.index == 1:
            self.offset += step
            self._refresh()
            return "break"

    def _short(self, text, width):
        if self.font.measure(text) <= width:
            return text
        text = text[:64]
        while text and self.font.measure(text + "…") > width:
            text = text[:-1]
        return text + "…"

    def _refresh(self):
        summary = f"{_STATES[self.state]}   /   {self.site}"
        if self.state != "idle":
            summary += f"    ·    列表 {self.pages}    详情 {self.details}"
        self.summary.set(summary)
        if not self.winfo_ismapped() or not hasattr(self, "centers"):
            return
        self.delete("readout")
        fields = len(self.quality.fields)
        hits = sum(f.filled for f in self.quality.fields.values())
        total = fields * self.quality.items
        rate = f"{hits / total:.0%}" if total else f"{fields} 字段"
        values = (f"{self.pages + self.details} 页", rate, f"{self.dups} 重复", f"{self.written} 条")
        h = self.height
        small = self.compact
        half_height = max(15 if self.below else 10, self.leading // 2 + 1)
        for i, x in enumerate(self.centers):
            selected = self.index == i
            gap = max(28 if self.below else 17 if small else 20, self.leading + 2)
            two_lines = h >= 2 * self.leading + 6
            y = min(h - gap - self.leading // 2 - 2, self.label_y) if h >= 82 else (h - gap * two_lines) / 2
            label = f"{i+1:02}   {_NAMES[i]}"
            if self.font.measure(label) + 32 > self.pitch:
                label = _NAMES[i]
            half_width = min(self.pitch * .49, max(68 if self.below else 53, self.font.measure(label) // 2 + 13))
            if selected:
                self.create_rectangle(x - half_width, y - half_height, x + half_width, y + half_height,
                                      fill=PAPER_SELECT, outline="", tags="readout")
                self.create_rectangle(x - half_width, y - half_height, x - half_width + 4, y + half_height,
                                      fill=ACCENT, outline="", tags="readout")
            self.create_text(x, y, text=label, fill=TEXT if selected or self.frosted else LIGHT_INK,
                             font=FONT_BOLD if self.below else FONT_SMALL, tags="readout")
            if two_lines:
                self.create_text(x, y + gap, text=values[i],
                                 fill=TEXT if self.frosted else LIGHT_MUTED, font=FONT_SMALL, tags="readout")
        width = self.winfo_width()
        if not self.below and self.split >= width:
            return
        top = self.floor if self.below else 0
        left = 22 if self.below else self.split + 18
        right = width - (22 if self.below else 8)
        title_y = top + (24 if self.below else max(14, self.leading // 2 + 3))
        titles = ("请求统计", "写入字段填充率", "去重统计", "输出统计")
        self.create_text(left, title_y, text=titles[self.index], font=FONT_BOLD, fill=TEXT,
                         anchor="w", tags="readout")
        rows = self.field_rows() if self.index == 1 else []
        code = f"[ 0{self.index+1} ]"
        if rows and len(rows) < fields:
            code = f"↕ {self.offset+1}–{self.offset+len(rows)}/{fields}"
        if self.font.measure(titles[self.index] + code) + 28 <= right - left:
            self.create_text(right, title_y, text=code, font=FONT_CODE, fill=ACCENT, anchor="e", tags="readout")
        if self.index == 1:
            columns = (len(rows) + 1) // 2 if len(rows) > 4 else len(rows)
            for i, field in enumerate(rows):
                if self.below:
                    pitch = (right - left + 36) / columns
                    x = left + (i % columns) * pitch
                    end = x + pitch - 36
                    y = top + (56 if len(rows) > 4 else 76) + i // columns * 44
                else:
                    x, end, y = left, right, title_y + max(29, self.leading + 2) + i * max(31, self.leading + 8)
                value = f"{field.rate:.0%}" if field.total else "—"
                self.create_text(x, y, text=self._short(field.name, end-x-50), anchor="w",
                                 font=FONT_SMALL, fill=TEXT, tags="readout")
                self.create_text(end, y, text=value, anchor="e", font=FONT_CODE, fill=TEXT, tags="readout")
                self.create_line(x, y+12, end, y+12, width=3, fill=BORDER_STRONG, tags="readout")
                if field.filled:
                    self.create_line(x, y+12, x+(end-x)*field.rate, y+12,
                                     width=3, fill=ACCENT, tags="readout")
            return
        lines = {
            0: (("列表页", self.pages), ("详情页", self.details), ("失败", self.errors)),
            2: (("重复跳过", self.dups), ("去重键", self.keys or "未配置")),
            3: (("成功写入", self.written), ("输出字段", fields), ("空值", total - hits)),
        }
        for i, (label, value) in enumerate(lines[self.index]):
            if self.below:
                x = left + i * (right - left) / len(lines)
                self.create_text(x, top+58, text=label, anchor="w", font=FONT_SMALL, fill=MUTED, tags="readout")
                size = (right - left) / len(lines) - 24
                self.create_text(x, top+92, text=self._short(str(value), size), anchor="w",
                                 font=FONT_BOLD, fill=ERROR if label == "失败" and value else TEXT, tags="readout")
                continue
            y = title_y + (i + 1) * min(35, (h - title_y - self.leading // 2) // 3)
            self.create_text(left, y, text=label, anchor="w", font=FONT_SMALL, fill=MUTED, tags="readout")
            self.create_text(right, y, text=self._short(str(value), right-left-75), anchor="e",
                             font=FONT_SMALL, fill=ERROR if label == "失败" and value else TEXT, tags="readout")
