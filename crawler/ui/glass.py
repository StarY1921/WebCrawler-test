"""在普通不透明画布上绘制雾面底色，不改变窗口合成方式。"""
from __future__ import annotations

import math
import tkinter as tk

from .motion import color
from .theme import BG


def paint_matte(canvas: tk.Canvas, width: int, height: int) -> None:
    """低对比石墨渐变，按实际高度绘制至多 48 层。"""
    step = max(1, math.ceil(height / 48))
    for y in range(0, height, step):
        shade = color(BG, "#24272A", .34 + .66 * (1 - y / height) ** 2)
        canvas.create_rectangle(0, y, width, y + step, fill=shade, outline="", tags="matte")
