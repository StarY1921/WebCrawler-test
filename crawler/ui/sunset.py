"""资料浏览器共享外观。保留旧开发回放的控件接口，不改变系统设置。"""
from __future__ import annotations

import tkinter as tk

from .theme import (
    ACTION_HOVER, ACTION_TEXT, BG, BORDER, BORDER_STRONG, CARD, CARD_2, CARD_HOVER,
    ERROR, ERROR_BG, FAINT, GRAPH, HEADER, MUTED, PRESS_BG, TEXT, apply_dark_titlebar,
)
from .visual import CORAL, SIGNAL, SELECT as SELECT, draw_index, icon_tone

# 这组别名仍由阅读、研究夹、记录助手共用。
PAGE, PAPER, INK, QUIET, LINE = BG, CARD, TEXT, FAINT, BORDER
DARK, TAB, LIGHT = HEADER, CARD, MUTED
SIGNAL_HOVER, SIGNAL_TEXT, ACCENT = ACTION_HOVER, ACTION_TEXT, CORAL
APRICOT, PEACH, STAMP, GOLD, PLUM = GRAPH, CARD_HOVER, CARD_2, CORAL, CARD_HOVER
ALLOY, ENGRAVE, BED = CARD_2, FAINT, BG
PORTAL, PORTAL_HOVER, FOCUS = CARD, CARD_HOVER, CORAL


def dress_caption(window):
    """只覆盖本窗口的系统色值，不替换标题栏、系统命令或命中区域。"""
    window.caption_palette = (DARK, BORDER_STRONG, INK)
    apply_dark_titlebar(window)


def brand(parent, face):
    width = face.measure("星 STARRY")+36
    mark = tk.Canvas(parent, width=width, height=34, highlightthickness=0, bg=DARK, bd=0)
    draw_index(mark, 1, 3, 28)
    mark.create_text(34, 17, text="星 STARRY", font=face, anchor="w", fill=INK)
    return mark


def badge_font(size):
    """系统等宽字体仅用于短编号；中文沿用应用字体，缺字交 Tk 回退。"""
    return ("Consolas", -size, "bold")


class Chassis(tk.Canvas):
    """只保留机框和安装导轨；不画通屏网格，不依赖图片或循环刷新。"""
    def __init__(self, parent):
        super().__init__(parent, bg=BED, height=1, width=1, bd=0, highlightthickness=0)
        self.place(x=0, y=0, relwidth=1, relheight=1)
        self.bind("<Configure>", self._draw)

    def _draw(self, event):
        w, h = event.width, event.height
        self.delete("all")
        for x, s in ((0, 1), (w-1, -1)):
            self.create_rectangle(x, 0, x+27*s, h, width=0, fill=icon_tone("#181F24"))
            self.create_line(x+27*s, 0, x+27*s, h, fill=icon_tone("#0C1013"), width=2)
            self.create_line(x+29*s, 0, x+29*s, h, fill=icon_tone("#334046"))
            for y in (27, h-27):
                cx = x+13*s
                self.create_oval(cx-4, y-4, cx+4, y+4, fill=icon_tone("#0C1013"), outline=icon_tone("#414D52"))
                self.create_line(cx-2, y+1, cx+2, y-1, fill=icon_tone("#627077"))
            for y in (64, h-111):
                for i in range(8):
                    self.create_line(x+8*s, y+6*i, x+19*s, y+6*i, fill=icon_tone("#090D0F"), width=2)


class InstrumentPlate(tk.Canvas):
    """实心铭板和两组状态读数。标签计数取自本窗口，绝不读取外部系统状态。"""
    def __init__(self, parent, font, limit):
        self.heading = font(27, True)
        self.label = font(13)
        self.value = font(17, True)
        self.mono = badge_font(max(17, int(self.value.metrics("linespace")*.85)))
        self.legend = badge_font(max(12, int(self.label.metrics("linespace")*.63)))
        self.limit = limit
        self.count = 1
        h = max(95, self.heading.metrics("linespace")+self.label.metrics("linespace")+36)
        super().__init__(parent, bg=ALLOY, height=h, width=1, bd=0, highlightthickness=0)
        self.bind("<Configure>", self._draw)

    def set_count(self, count):
        self.count = count
        self.itemconfigure("counter", text=self.counter)

    @property
    def counter(self):
        return f"{self.count:02d} / {self.limit:02d}"

    def _draw(self, event):
        w, h = event.width, event.height
        if w < 400:
            return
        self.delete("all")
        for x in (14, w-15):
            self.create_oval(x-5, 9, x+5, 19, fill=icon_tone("#979F9F"), outline=icon_tone("#E2E7E7"))
            self.create_oval(x-4, 9, x+4, 17, fill=icon_tone("#778282"), outline=icon_tone("#5A6469"))
            self.create_line(x-2, 15, x+3, 11, fill=icon_tone("#354144"), width=2)
        left, top = 32, 17
        self.create_text(left+1, top, text="STARRY   /   RESEARCH TERMINAL", anchor="nw",
                         font=self.legend, fill=ENGRAVE)
        self.create_text(left, h-15, text="资料检索终端", anchor="sw", font=self.heading, fill=INK, tags="masthead")
        # 嵌入式读数窗：两项各有明确口径。边框模拟机壳内缘，不是按钮。
        width = max(277, self.value.measure("本机资料")+self.label.measure("已开标签")+154)
        x1, x2 = w-31-width, w-31
        cy = h//2 + 1
        half = max(30, (self.value.metrics("linespace")+self.label.metrics("linespace"))//2+6)
        y1, y2 = cy-half, cy+half
        self.create_rectangle(x1-2, y1-2, x2+2, y2+2, fill=icon_tone("#586165"), outline=icon_tone("#8A9597"))
        self.create_line(x1-2, y2+3, x2+3, y2+3, x2+3, y1-2, fill=icon_tone("#EDF0EF"))
        self.create_rectangle(x1, y1, x2, y2, fill=PAGE, outline=icon_tone("#05090B"))
        split = (x1+x2)//2
        self.create_line(split, y1+10, split, y2-10, fill=LINE)
        for x, label, text, face, tag in (
            (x1+18, "搜索范围", "本机资料", self.value, "scope"),
            (split+18, "已开标签", self.counter, self.mono, "counter"),
        ):
            self.create_text(x, y1+5, text=label, anchor="nw", fill=QUIET, font=self.label)
            self.create_text(x, y2-5, text=text, anchor="sw", fill=INK, font=face, tags=tag)
        # 同一安装面上的散热槽，窄时先让给文字。
        if x1 - (left+self.heading.measure("资料检索终端")) > 210:
            for x in range(x1-124, x1-35, 8):
                self.create_line(x+1, cy-12, x+1, cy+14, fill=icon_tone("#F1F2EC"), width=4)
                self.create_line(x, cy-13, x, cy+13, fill=icon_tone("#596468"), width=4)
                self.create_line(x, cy-13, x, cy+11, fill=icon_tone("#343F42"), width=2)


def heading_mark(parent):
    mark = tk.Canvas(parent, width=18, height=24, bg=PAPER, bd=0, highlightthickness=0)
    mark.create_polygon(0, 2, 11, 2, 11, 16, 6, 22, 0, 22, fill=SIGNAL, width=0)
    mark.create_line(2, 7, 8, 7, fill=SIGNAL_TEXT, width=2)
    return mark


class IndexTile(tk.Canvas):
    """首页两组内嵌读数；本地快照和虚构新闻各占一项，整块可键盘操作。"""
    def __init__(self, parent, font, edition, action):
        self.points = ()
        self.channel = "01" if edition.kind == "data" else "02"
        self.callback = action
        self.large, self.small, self.head = font(23, True), font(13), font(15, True)
        if edition.kind == "data":
            # 首页只预览内置快照，绝不在首页展示用户导入的内容。
            rows = sorted(edition.rows, key=lambda row: row.date)
            record = rows[-1]
            self.title = "数据趋势"
            self.points = tuple(row.value for row in rows)
            self.period = (rows[0].date, rows[-1].date)
            self.readout = f"{record.value / 100_000_000:.2f} 亿{record.unit}"
            self.caption = f"{record.date} 年  ·  {record.title}"
            self.origin = f"{record.source}  /  {edition.label}"
        else:
            record = edition.rows[0]
            self.title = "新闻简报"
            self.readout = record.title
            self.caption = f"{record.date}    /    共 {len(edition.rows)} 条"
            self.origin = f"校园快讯  /  {edition.label}"
        height = sum(face.metrics("linespace") for face in (self.large, self.head, self.small)) + 72
        super().__init__(parent, bg=BED, width=1, height=height, highlightthickness=0,
                         takefocus=1, cursor="hand2", bd=0)
        self._hot = self._focus = self._held = False
        self._painted = None
        self.bind("<Configure>", self._draw)
        for sequence, key, value in (("<Enter>", "_hot", True), ("<Leave>", "_hot", False),
                                     ("<FocusIn>", "_focus", True), ("<FocusOut>", "_focus", False)):
            self.bind(sequence, lambda _, k=key, v=value: self._set(k, v))
        self.bind("<ButtonPress-1>", self._down)
        self.bind("<ButtonRelease-1>", self._up)
        self.bind("<Return>", self.invoke)
        self.bind("<space>", self.invoke)

    def _set(self, key, value):
        setattr(self, key, value)
        self._draw()

    def _down(self, event):
        self.focus_set()
        self._set("_held", True)

    def _up(self, event):
        held = self._held
        self._set("_held", False)
        if held and 0 <= event.x < self.winfo_width() and 0 <= event.y < self.winfo_height():
            self.invoke()

    def invoke(self, _event=None):
        self.callback()
        return "break"

    def _draw(self, _event=None):
        w, h = self.winfo_width(), self.winfo_height()
        key = w, h, self._hot, self._focus, self._held
        if w < 120 or self._painted == key:
            return
        self._painted = key
        self.delete("all")
        fill = PORTAL_HOVER if self._hot or self._focus else PORTAL
        if self._hot and self._held:
            fill = PRESS_BG
        x = 22
        # 两个模块共用机框比例，只有数据区的内容不同。标题先给来源/示例性质。
        rim = FOCUS if self._focus or self._hot else BORDER_STRONG
        k = 11
        self.create_polygon(1, 1, w-k, 1, w-2, k, w-2, h-2, k, h-2, 1, h-k,
                            fill=fill, outline=rim, width=2 if self._hot or self._focus else 1, tags="tile-body")
        header = 16 + self.head.metrics("linespace")//2
        self.create_polygon(2, 2, w-k, 2, w-3, k, w-3, header+20, 2, header+20, width=0,
                            fill=PRESS_BG if self._held else CARD_HOVER if self._hot or self._focus else HEADER,
                            tags="tile-header")
        self.create_line(2, header+20, w-2, header+20, fill=BORDER_STRONG)
        self.create_text(x, header+1, anchor="w", text=self.channel, font=badge_font(16), fill=LIGHT, tags="tile-header-text")
        self.create_line(x+29, header-8, x+29, header+9, fill=BORDER_STRONG)
        self.create_text(x+42, header, anchor="w", text=self.title, font=self.head, fill=INK, tags="tile-header-text")
        self.create_text(w-x, header, anchor="e", text=self.origin, font=self.small, fill=LIGHT, tags="tile-header-text")
        self.create_text(x, round(h*.565), anchor="w", text=self.readout, font=self.large, fill=INK, tags="tile-body-text")
        self.create_text(x, h-17, anchor="sw", text=self.caption, font=self.small, fill=LIGHT, tags="tile-body-text")
        if self.points:
            self._trend(w, h, header)
        if self._hot:
            self.create_line(w-51, h-6, w-6, h-6, w-6, h-23, fill=SIGNAL, width=2)
        if self._focus:
            self.create_line(6, h-22, 6, 6, w-25, 6, width=3, fill=FOCUS, tags="tile-focus")

    def _trend(self, w, h, header):
        lo, hi = min(self.points), max(self.points)
        span = float(hi-lo) or 1
        start = max(w*.55, 44+self.large.measure(self.readout), 44+self.small.measure(self.caption))
        end = w-26
        bottom = h-26-self.small.metrics("linespace")
        top = header+36
        if end-start < 95 or bottom-top < 13:
            return
        n = max(1, len(self.points)-1)
        coords = [(start+i*(end-start)/n, bottom-(bottom-top)*float(v-lo)/span)
                  for i, v in enumerate(self.points)]
        self.create_line(start, bottom+4, end, bottom+4, fill=icon_tone("#565963"), dash=(3, 4))
        if n > 1:
            self.create_line(*coords, fill=APRICOT, width=2)
        tx, ty = coords[-1]
        self.create_oval(tx-3, ty-3, tx+3, ty+3, fill=LIGHT, outline=LIGHT)
        for date, anchor, x in ((self.period[0], "sw", start), (self.period[1], "se", end)):
            self.create_text(x, h-17, text=date, anchor=anchor, font=self.small, fill=LIGHT)


class Meter(tk.Canvas):
    """卡片的实际占比；文字、数值与键盘操作不依赖这条图形。"""
    def __init__(self, parent, ink):
        super().__init__(parent, bg=BORDER, bd=0, width=1, height=3, highlightthickness=0)
        self.ink = ink
        self.fraction = 0
        self.place(relx=0, rely=1, y=-3, relwidth=1)
        self.bind("<Configure>", self._paint)

    def set(self, count, total):
        self.fraction = count / total if total else 0
        self._paint()

    def _paint(self, _event=None):
        self.delete("all")
        if self.fraction:
            self.create_rectangle(0, 0, max(2, round(self.winfo_width()*self.fraction)), 3,
                                  fill=self.ink, width=0)


class RailGlyph(tk.Canvas):
    """页签关闭与新建键。系统标题栏仍由 Windows 处理。"""
    def __init__(self, parent, callback, fill, ink, size, *, add=False):
        super().__init__(parent, bg=fill, width=size, height=size, bd=0, highlightthickness=0,
                         takefocus=1, cursor="hand2")
        self._size, self._fill, self._ink = size, fill, ink
        self._action, self._add = callback, add
        if add:
            self.bind("<Configure>", lambda _: self._draw())
        self._hover = self._focus = self._pressed = False
        for event, flag, state in (("<Enter>", "_hover", True), ("<Leave>", "_hover", False),
                                   ("<FocusIn>", "_focus", True), ("<FocusOut>", "_focus", False)):
            self.bind(event, lambda _, f=flag, v=state: self._set(f, v))
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<ButtonRelease-1>", self._release)
        self.bind("<Return>", self.invoke)
        self.bind("<space>", self.invoke)
        self._draw()

    def _set(self, flag, state):
        setattr(self, flag, state)
        self._draw()

    def _press(self, _event):
        self.focus_set()
        self._set("_pressed", True)
        return "break"

    def _release(self, event):
        held = self._pressed
        self._set("_pressed", False)
        if held and 0 <= event.x < self._size and 0 <= event.y < self._size:
            self.invoke()
        return "break"

    def invoke(self, _event=None):
        self._action()
        return "break"

    def _draw(self):
        self.delete("all")
        p = self._size//2
        r = 6 if self._add else 4 if self._size < 30 else 5
        fill = self._fill
        ink = self._ink
        if self._pressed and self._hover:
            fill, ink = (PLUM, INK) if self._add else (ERROR, ACTION_TEXT)
        elif self._hover or self._focus:
            fill, ink = (PLUM, INK) if self._add else (ERROR_BG, ERROR)
        ring = (ERROR if fill == ERROR_BG else ACCENT) if self._focus else fill
        self.create_polygon(3, 3, self._size-8, 3, self._size-3, 8, self._size-3,
                            self._size-3, 3, self._size-3, fill=fill, outline=ring, width=2)
        for dx, dy in (((r, 0), (0, r)) if self._add else ((r, r), (r, -r))):
            self.create_line(p-dx, p-dy, p+dx, p+dy, fill=ink, capstyle="round", width=2)


class PageTab(tk.Canvas):
    """切角页签与独立关闭区。文字和关闭键均使用原生 Tk 焦点遍历。"""
    def __init__(self, parent, title, face, selected, choose, close):
        glyph_size = 32 if face.metrics("linespace") >= 26 else 26
        w = max(68, face.measure(title))+glyph_size+35
        h = max(glyph_size+8, face.metrics("linespace")+15)
        super().__init__(parent, width=w, height=h, bd=0, highlightthickness=0,
                         takefocus=1, bg=DARK, cursor="hand2")
        self._normal = TAB if selected else HEADER
        self._hover = CARD_HOVER if selected else CARD_2
        self._edge = self.create_polygon(0, 0, w-9, 0, w, 9, w, h, 0, h, fill=self._normal, width=0)
        self.create_line(0, h, 0, 0, w-10, 0, w-1, 9, fill=BORDER_STRONG if selected else BORDER, width=2)
        self._ring = self.create_line(5, h-4, w-5, h-4, fill="", width=2)
        if selected:
            self.create_line(0, 2, w-13, 2, fill=SIGNAL, width=3)
            self.create_rectangle(10, h//2-3, 16, h//2+4, fill=SIGNAL, width=0)
        self.create_text(22, h//2, text=title, font=face, fill=INK if selected else LIGHT, anchor="w")
        self.close = RailGlyph(self, close, self._normal, LIGHT, glyph_size)
        self.create_window(w-6, h//2, window=self.close, anchor="e")
        self._held = False
        self.bind("<Enter>", lambda _: self.itemconfigure(self._edge, fill=self._hover))
        self.bind("<Leave>", lambda _: self.itemconfigure(self._edge, fill=self._normal))
        self.bind("<FocusIn>", lambda _: self.itemconfigure(self._ring, fill=ACCENT if selected else APRICOT))
        self.bind("<FocusOut>", lambda _: self.itemconfigure(self._ring, fill=""))
        self.bind("<Return>", lambda _: choose())
        self.bind("<space>", lambda _: choose())

        def press(_):
            self._held = True
            self.focus_set()

        def release(e):
            active, self._held = self._held, False
            if active and 0 <= e.x < w-glyph_size-6 and 0 <= e.y < h:
                choose()

        self.bind("<ButtonPress-1>", press)
        self.bind("<ButtonRelease-1>", release)
