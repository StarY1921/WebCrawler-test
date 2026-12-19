"""只从当前检索范围给出地址栏建议。草稿、网址和本机路径永不提交给搜索服务。"""
from __future__ import annotations

import time
import tkinter as tk

from ..navigation import destination
from .discovery import _format, _short
from .phase import CORAL, SELECT
from .station import H, LIGHT, MUTE, WHITE
from .theme import BORDER_STRONG, CARD, DIVIDER


def suggestion_stream(sources, query, limit=4):
    """按资料顺序选代表记录。每 64 行返回控制权，由界面决定是否继续。"""
    terms = query.casefold().split()
    count = 0
    if not terms or limit <= 0:
        return
    for edition in sources:
        seen = set()
        rows = reversed(edition.rows) if edition.kind == "data" else edition.rows
        for i, row in enumerate(rows):
            if i and i % 64 == 0:
                yield None
            if not row.matches(terms):
                continue
            key = (row.title, row.unit, row.source) if row.value is not None else (row.title, row.date)
            if key in seen:
                continue
            seen.add(key)
            yield edition, row
            count += 1
            if count >= limit:
                return
            if len(seen) == 2:
                break


class AddressSuggestions(tk.Canvas):
    """不另开窗口，不改输入法焦点。方向键选中后才接管 Enter。"""
    _row = 48
    _top = 36

    def __init__(self, shell):
        super().__init__(shell.content, bg=CARD, highlightbackground=BORDER_STRONG,
                         highlightthickness=1, bd=0, takefocus=0)
        self.shell = shell
        self.job = self.stream = self.owner = None
        self.items = []
        self.index = self.hot = self.held = None
        self.bind("<Configure>", self._draw)
        self.bind("<Motion>", self._hover)
        self.bind("<Leave>", self._hover)
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<ButtonRelease-1>", self._release)
        self.bind("<Destroy>", self.close)
        self.shell.entry.bind("<FocusOut>", self.close, add="+")
        self.shell._field.bind("<Configure>", self._fit, add="+")

    def close(self, _event=None):
        if self.job is not None:
            self.after_cancel(self.job)
        self.job = self.stream = self.owner = None
        self.items.clear()
        self.index = self.hot = self.held = None
        if self.winfo_exists() and self.winfo_manager():
            self.place_forget()

    def schedule(self):
        self.close()
        s = self.shell
        text = s.address.get().strip()
        if (s.focus_get() is not s.entry or not s.winfo_ismapped() or s._help or s._current.pending
                or len(text) > 512 or destination(text) != "search"):
            return
        self.owner = s._current
        self.job = self.after(169, self._step)

    def _step(self):
        self.job = None
        s = self.shell
        if (self.owner is not s._current or s.focus_get() is not s.entry or not s.winfo_ismapped()
                or s._help or s._current.pending or not s._current.editing):
            return self.close()
        if self.stream is None:
            self.stream = suggestion_stream(s.sources(), s.address.get().strip())
        deadline = time.perf_counter() + .003
        for candidate in self.stream:
            if candidate:
                self.items.append(candidate)
            if time.perf_counter() >= deadline:
                self.job = self.after(1, self._step)
                return
        self.stream = None
        if self.items:
            self._fit()
        else:
            self.close()

    @property
    def visible(self):
        return self.owner is self.shell._current and bool(self.winfo_manager())

    def _fit(self, _event=None):
        if not self.items or self.stream is not None:
            return
        field = self.shell._field
        self.place(x=field.winfo_x(), y=0, width=field.winfo_width(),
                   height=self._top+len(self.items)*self._row+7)
        self.tk.call("raise", str(self))
        self._draw()

    def _draw(self, _event=None):
        w = self.winfo_width()
        if w < 280:
            return
        self.delete("all")

        def label(x, y, text, limit, *, size=13, ink=LIGHT, bold=False, anchor="w"):
            f = self.shell._font(size, bold)
            text = _short(" ".join(str(text).split()), f, max(1, int(limit)))
            self.create_text(x, y, text=text, font=f, fill=ink, anchor=anchor)

        label(15, 17, "本机匹配", 112, ink=CORAL, bold=True)
        label(w-17, 17, "↑ ↓ 选一条     Enter 打开或检索     Esc 收起", w-142, size=12, ink=MUTE, anchor="e")
        for i, (ed, row) in enumerate(self.items):
            top = self._top + i*self._row
            current = self.index == i
            if current or self.hot == i:
                self.create_rectangle(4, top, w-5, top+self._row, fill=SELECT if current else H, outline="")
            self.create_line(14, top, w-15, top, fill=DIVIDER)
            kind = "文摘" if ed.is_digest else "新闻" if row.value is None else "数据"
            label(17, top+23, kind, 58, ink=CORAL if current else MUTE)
            label(80, top+14, row.title, w-310, size=14, ink=WHITE, bold=True)
            label(80, top+34, ed.label+"   ·   "+row.source, w-310, size=12, ink=MUTE)
            label(w-18, top+14, row.date, 198, ink=WHITE, anchor="e")
            caption = ed.name if row.value is None else _format(row.value)+" "+row.unit
            label(w-18, top+34, caption, 200, size=12, ink=MUTE, anchor="e")

    def _hit(self, event):
        if event.type == tk.EventType.Leave or not 0 <= event.x < self.winfo_width():
            return None
        index = (event.y-self._top)//self._row
        return index if 0 <= index < len(self.items) else None

    def _hover(self, event):
        hit = self._hit(event)
        if self.hot != hit:
            self.hot = hit
            self.configure(cursor="hand2" if hit is not None else "")
            self._draw()

    def _press(self, event):
        self.held = self._hit(event)
        return "break"

    def _release(self, event):
        pressed, self.held = self.held, None
        if pressed is not None and self._hit(event) == pressed:
            self._open(pressed, bool(event.state & 4))
        return "break"

    def step(self, direction):
        if not self.visible:
            return self.shell.below() if direction > 0 else None
        if self.index is None:
            self.index = 0 if direction > 0 else len(self.items)-1
        else:
            index = self.index + direction
            self.index = index if 0 <= index < len(self.items) else None
        self.hot = None
        self._draw()
        return "break"

    def _open(self, index, background):
        if not self.visible:
            return
        edition, row = self.items[index]
        self.close()
        self.shell.open(edition.kind, edition=edition, row=row, background=background)

    def submit(self, event):
        if self.visible and self.index is not None:
            self._open(self.index, bool(event.state & 4))
        else:
            self.shell.go()
        return "break"
