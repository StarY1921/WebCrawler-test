"""流水线底板的实心浅色纸面，不启用窗口透明或模糊。"""
from __future__ import annotations

import tkinter as tk

from .theme import ACCENT_SOFT


def paint_matte(canvas: tk.Canvas, width: int, height: int) -> None:
    """保留已保存的底色偏好，用单个不透明矩形渲染。"""
    canvas.create_rectangle(0, 0, width, height, fill=ACCENT_SOFT, outline="", tags="matte")
