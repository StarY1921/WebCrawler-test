"""寻据 · 错位索引。沿用 assets/xunju-deconstruct.svg 的 64 单位坐标。"""

SIGNAL = "#FF514D"
CORAL = "#FF8980"
SELECT = "#371B1E"
BED = "#111011"

_MARK = (
    ("#161417", (10, 2, 47, 2, 62, 17, 62, 53, 53, 62, 17, 62, 2, 47, 2, 10)),
    ("#333037", (10, 2, 47, 2, 62, 17, 62, 20, 46, 5, 12, 5, 5, 12, 5, 47, 2, 47, 2, 10)),
    ("#F0EEE9", (12, 14, 33, 14, 42, 23, 34, 23, 30, 20, 18, 20, 18, 31, 12, 37)),
    ("#F0EEE9", (50, 28, 50, 50, 31, 50, 21, 40, 30, 40, 34, 44, 44, 44, 44, 34)),
    ("#FF534D", (19, 41, 45, 15, 52, 15, 52, 21, 26, 47, 19, 47)),
)


def draw_index(canvas, x, y, size):
    """Draw the mark at native canvas size, without an image library or extra data files."""
    for color, coords in _MARK:
        points = [(x if i % 2 == 0 else y) + v * size / 64 for i, v in enumerate(coords)]
        canvas.create_polygon(*points, fill=color, outline="")
