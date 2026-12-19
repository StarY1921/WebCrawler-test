"""会话对读：保存两个已经打开的内存快照，不加载路径、不联网、不自动存盘。"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import localcontext
from pathlib import Path

from .discovery import Edition, Record
from .research import Change, checked_clip, export_notes, number, rate


def is_demo(edition: Edition) -> bool:
    # 类型只由解析器/内置样例设置，不能根据第三方文本或文件名推断。
    return edition.label in ("演示快照", "虚构演示")


@dataclass(frozen=True)
class Evidence:
    edition: Edition
    row: Record

    def __post_init__(self):
        if self.row not in self.edition.rows:
            raise ValueError("所选记录与原资料不一致，请重新选择。")

    def clip(self, slot: int, note: str):
        return checked_clip(self.edition, self.row, slot + 1, note)


@dataclass(frozen=True)
class Reading:
    """两条记录的可解释关系，绝不把不同来源、单位或粒度当作同比。"""
    headline: str
    reason: str

    @property
    def note(self):
        return self.headline + " · " + self.reason


def contrast(left: Evidence, right: Evidence) -> Reading:
    a, b = left.row, right.row
    if is_demo(left.edition) != is_demo(right.edition):
        return Reading("含演示资料", "演示与已载资料仅供并读，不计算差值")
    if left.edition.is_digest or right.edition.is_digest:
        if a.value is None and b.value is None:
            return Reading("文本并读", "核对标题、出处和原文；未标日期的记录按文件顺序展示")
        return Reading("数据与文摘", "并排核对时间和出处，不推断因果关系")
    if a.value is None or b.value is None:
        if a.value is None and b.value is None:
            return Reading("两则新闻", "核对发布时间、来源和摘要；时间为北京时间")
        return Reading("数据与新闻", "并排核对时间和出处，不推断因果关系")
    if (a.title, a.unit, a.source) != (b.title, b.unit, b.source):
        return Reading("口径不同", "指标、单位或来源不一致，仅并读，不计算差值")
    if len(a.date) != len(b.date):
        return Reading("时间粒度不同", "年份、月份与日期不能直接相减")
    try:
        # 复用基线对比的指标检查，例如不能把缺失来源时的文件名当成机构。
        checked_clip(left.edition, a, 1, "", require_metric=True)
        checked_clip(right.edition, b, 2, "", require_metric=True)
    except ValueError:
        return Reading("缺少可比口径", "请核对明确的指标、单位、来源和日期")
    with localcontext() as ctx:
        # 导入器允许 18 位正指数、24 位小数。系统默认 28 位精度不足以精确相减。
        ctx.prec = 96
        delta = b.value - a.value
        percent = 100 * delta / a.value if a.value > 0 else None
        change = Change(b.date, a.value, b.value, "", delta, percent)
        ratio = f"相对 A {rate(change)}" if percent is not None else "A 不为正，不计算百分比"
        period = "同一期的两个读数" if a.date == b.date else f"{a.date} → {b.date}"
        return Reading(f"B − A   {number(delta, signed=True)} {b.unit}", f"{period} · {ratio}")


class ReadingBench:
    """A/B 槽位固定；关闭标签、换页、重读或清除另一个槽均不改变已选出处。"""

    def __init__(self):
        self._slots = [None, None]

    @property
    def slots(self) -> tuple[Evidence | None, Evidence | None]:
        return self._slots[0], self._slots[1]

    def __len__(self):
        return sum(item is not None for item in self._slots)

    def position(self, edition: Edition, row: Record) -> int | None:
        return next((i for i, item in enumerate(self._slots)
                     if item and row == item.row and edition == item.edition), None)

    def put(self, edition: Edition, row: Record, slot: int | None = None) -> int:
        present = self.position(edition, row)
        if present is not None:
            return present
        if slot is None:
            if len(self) == 2:
                raise ValueError("两栏已有资料，请指定要替换的一栏。")
            slot = self._slots.index(None)
        if slot not in (0, 1):
            raise ValueError("请选择 A 或 B。")
        self._slots[slot] = Evidence(edition, row)
        return slot

    def discard(self, slot: int):
        if slot not in (0, 1):
            raise ValueError("请选择 A 或 B。")
        self._slots[slot] = None

    def swap(self):
        self._slots.reverse()

    @property
    def reading(self):
        a, b = self.slots
        if not (a and b):
            return Reading("选择两条记录", "选中记录，按 Ctrl + E 放入空栏；可以跨标签选择")
        return contrast(a, b)

    def export(self, path: Path) -> int:
        if len(self) != 2:
            raise ValueError("请先选满两条记录。")
        if path.suffix.lower() not in (".md", ".csv") or str(path).startswith(("\\\\", "//")):
            raise ValueError("请选择本机的新 .md 或 .csv 文件。")
        notes = ("A · 对读基准", "B · " + self.reading.note)
        return export_notes(path, [item.clip(i, notes[i]) for i, item in enumerate(self._slots)])
