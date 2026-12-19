"""Keep very long single-line collector output responsive in Tk's text layout.

Only the read-only widget receives soft paragraph boundaries. The source, search
index, copied selection and exports retain the input's original line breaks.
"""
from __future__ import annotations

import re
import tkinter as tk

_BREAK = "xj_visual_break"
_WIDTH = 384


def selection(widget: tk.Text, start: str, end: str) -> str:
    """Read an actual selection, skipping only our tagged separator characters."""
    parts = []
    while boundary := widget.tag_nextrange(_BREAK, start, end):
        parts.append(widget.get(start, boundary[0]))
        start = boundary[1]
    return "".join(parts) + widget.get(start, end)


def _copy(event):
    widget = event.widget
    edges = widget.tag_ranges("sel")
    if len(edges) != 2 or not widget.tag_nextrange(_BREAK, *edges):
        return None
    content = selection(widget, *edges)
    if content:
        widget.clipboard_clear()
        widget.clipboard_append(content)
    return "break"


def insert_readable(widget: tk.Text, content: str, tag: str = "") -> None:
    """Tk wraps an entire logical line repeatedly; break only pathological lines."""
    if len(content) <= 1024:
        widget.insert("end", content, tag)
        return
    chunks, start = [], 0
    for line in re.finditer(r"[^\n]{1025,}", content):
        while line.end() - max(line.start(), start) > _WIDTH + 80:
            limit = max(line.start(), start) + _WIDTH
            pos = max(content.rfind(mark, limit - 80, limit) for mark in "。？！；，、.!?; ")
            stop = pos + 1 if pos >= 0 else limit
            chunks.extend((content[start:stop], tag, "\n", _BREAK))
            start = stop
    if chunks and _BREAK not in widget.tag_names():
        widget.tag_configure(_BREAK)
        widget.bind("<<Copy>>", _copy, add="+")
    chunks.extend((content[start:], tag))
    widget.insert("end", *chunks)
