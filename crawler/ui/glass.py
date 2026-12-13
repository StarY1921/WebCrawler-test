"""在普通不透明画布上绘制雾面底色，不改变窗口合成方式。"""
from __future__ import annotations

import math
import tkinter as tk

from .motion import color
from .theme import BG


def paint_matte(canvas: tk.Canvas, width: int, height: int, *, workspace: bool = False) -> None:
    """各底板按窗口坐标对齐渐变。只在布局或样式变化时绘制，避免逐帧刷新。"""
    if workspace:
        top = canvas.winfo_toplevel()
        offset = canvas.winfo_rooty() - top.winfo_rooty()
        span = max(1, top.winfo_height())
        tint = "#243245"
    else:
        offset, span, tint = 0, max(1, height), "#30455B"
    step = max(1, math.ceil(span / 48))
    end = min(height, span - offset)
    for y in range(-(offset % step), end, step):
        t = max(0.0, (offset + y) / span)
        shade = color(BG, tint, .14 + .72 * (1 - t) ** 2)
        canvas.create_rectangle(0, y, width, y + step, fill=shade, outline="", tags=("bd", "matte"))
    if not workspace:
        canvas.create_line(0, 0, width, 0, fill="#526174", tags=("bd", "matte"))
