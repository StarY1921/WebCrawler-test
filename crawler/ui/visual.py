"""错位索引：主窗和离屏准备层都采用当前主题原生图形。"""

import tkinter as tk
from math import ceil

from .theme import ACCENT, ACCENT_SOFT_2, ACTION, BG, DARK_UI

SIGNAL, CORAL, SELECT, BED = ACTION, ACCENT, ACCENT_SOFT_2, BG

_MARK = (
    ("#127368", (10, 2, 47, 2, 62, 17, 62, 53, 53, 62, 17, 62, 2, 47, 2, 10)),
    ("#45A794", (10, 2, 47, 2, 62, 17, 62, 20, 46, 5, 12, 5, 5, 12, 5, 47, 2, 47, 2, 10)),
    ("#FFFEF6", (12, 14, 33, 14, 42, 23, 34, 23, 30, 20, 18, 20, 18, 31, 12, 37)),
    ("#FFFEF6", (50, 28, 50, 50, 31, 50, 21, 40, 30, 40, 34, 44, 44, 44, 44, 34)),
    ("#FFE18F", (19, 41, 45, 15, 52, 15, 52, 21, 26, 47, 19, 47)),
)


def icon_tone(hex_color: str) -> str:
    """仅用于程序绘制的固定装饰；不处理导入内容或操作系统画面。"""
    if not DARK_UI:
        return hex_color
    rgb = [int(hex_color[i:i+2], 16) for i in (1, 3, 5)]
    v = round(.21*rgb[0] + .72*rgb[1] + .07*rgb[2])
    return f"#{v:02X}{v:02X}{v:02X}"


_MARK = tuple((icon_tone(color), coords) for color, coords in _MARK)


def draw_index(canvas, x, y, size):
    """Draw the mark at native canvas size, without an image library or extra data files."""
    for color, coords in _MARK:
        points = [(x if i % 2 == 0 else y) + v * size / 64 for i, v in enumerate(coords)]
        canvas.create_polygon(*points, fill=color, outline="")


def photo_index(master: tk.Misc, size: int = 32) -> tk.PhotoImage:
    """栅格化同一标识用于本进程标题栏。不改 EXE 的图标资源或安装入口。"""
    image = tk.PhotoImage(master=master, width=size, height=size)
    ratio = size / 64
    for fill, coordinates in _MARK:
        poly = [(x*ratio, y*ratio) for x,y in zip(coordinates[::2], coordinates[1::2])]
        edges = tuple(zip(poly, (*poly[1:], poly[0])))
        for row in range(size):
            y = row + .5
            hits = sorted(x1 + (x2-x1)*(y-y1)/(y2-y1)
                          for (x1,y1),(x2,y2) in edges if min(y1,y2) <= y < max(y1,y2))
            for left, right in zip(hits[::2], hits[1::2]):
                a, b = max(0, ceil(left-.5)), min(size, ceil(right-.5))
                if a < b:
                    image.put(fill, to=(a, row, b, row+1))
    return image
