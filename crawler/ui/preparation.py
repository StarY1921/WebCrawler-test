"""真实启动阶段的轻量提示。正式版和隔离预览使用同一实现。"""
from __future__ import annotations

import time
import tkinter as tk

from .theme import BORDER_STRONG, CARD, MUTED, TEXT
from .visual import SIGNAL, draw_index


class Preparation:
    """进度只随真实启动阶段变化；无开场片、倒计时、驻留时间或后台循环。"""

    def __init__(self, root, started, enabled=True, *, still=False):
        self.root = root
        self.started = started
        self.enabled = enabled
        self.still = still
        self.window = None

    def step(self, message, stage):
        # 只在另一项真实工作尚待执行时判断；快速启动不创建额外窗口。
        if not self.enabled or time.perf_counter() - self.started < .16:
            return
        opening = self.window is None
        if opening:
            self.window = box = tk.Toplevel(self.root)
            box.withdraw()
            box.overrideredirect(True)
            box.title("星 STARRY")
            x, y = (box.winfo_screenwidth()-360)//2, (box.winfo_screenheight()-92)//2
            box.geometry(f"360x92+{max(0,x)}+{max(0,y)}")
            self.card = c = tk.Canvas(box, bg=CARD, bd=0, highlightthickness=0)
            c.pack(fill="both", expand=True)
            c.create_rectangle(1, 1, 359, 91, outline=BORDER_STRONG)
            c.create_oval(24, 25, 66, 67, outline=BORDER_STRONG, width=2)
            self.mark = c.create_arc(24, 25, 66, 67, start=90, extent=-72,
                                     outline=SIGNAL, width=3, style="arc")
            draw_index(c, 31, 32, 28)
            c.create_text(89, 30, text="星 STARRY", font=("Microsoft YaHei UI",-19,"bold"),
                          fill=TEXT, anchor="w")
            self.line = c.create_text(89, 62, font=("Microsoft YaHei UI",-15),
                                      fill=MUTED, anchor="w")
            box.deiconify()
        self.card.itemconfigure(self.line, text=message)
        if not self.still:
            self.card.itemconfigure(self.mark, start=90-90*stage)
        if opening:
            # 此时主窗仍隐藏，尚未进入 mainloop。首次只跑空闲队列会留下未映射的黑画布。
            self.window.update()
        else:
            self.window.update_idletasks()

    def close(self):
        self.enabled = False
        if self.window is not None:
            self.window.destroy()
            self.window = None
