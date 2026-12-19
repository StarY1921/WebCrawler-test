"""本地检索的业务入口：只读源材料、内存示例和独占新 CSV，不依赖 Tk。"""

from __future__ import annotations

import csv
import json
from decimal import Decimal
from pathlib import Path
from threading import Event
from typing import Any, Callable, Optional, Sequence, Tuple

from .records import iter_records
from .search import (
    SearchHit, SearchIndex, SearchOutcome, build_match_query, default_index_path, parse_query,
)

MAX_RESULTS = 500
FILE_TYPES = (".jsonl", ".csv", ".tsv", ".json")
DEMO_QUERIES = ("模具", "模具 city:广州", '"注塑模具" -入门')
_DEMO_ROWS = (
    ("注塑模具设计入门", "广州", "对照制件图，标注分型面、浇口位置和脱模方向。", ["设计", "材料"]),
    ("注塑模具的冷却水路", "佛山", "沿型腔轮廓布置水路，检查与顶针孔的间距。", ["工艺", "冷却"]),
    ("冲压模具装配检查表", "东莞", "用塞尺检查凸、凹模间隙，在记录表中标记偏差。", ["装配", "间隙"]),
    ("模具钢的材料选择", "广州", "从硬度、耐磨性和抛光要求出发，比较三类材料。", ["材料", "热处理"]),
    ("从试模记录定位缺陷", "深圳", "区分毛边与缩痕，记录模具温度及保压时间。", ["试模", "工艺"]),
    ("三坐标测量实训", "珠海", "根据图纸建立坐标系，复核孔位与基准平面。", ["检测", "公差"]),
)


def _demo_records():
    for i, (title, city, text, tags) in enumerate(_DEMO_ROWS, 1):
        yield {"title": title, "text": text, "city": city, "tags": tags, "id": f"课堂示例 {i:02d}"}


def _require_local(path: Path) -> None:
    if str(path).startswith(("\\\\", "//")):
        raise ValueError("请选择本机文件，不支持网络共享路径。")


def search_local(
    source: Optional[Path],
    query: str,
    limit: int,
    *,
    cancel: Optional[Event] = None,
    progress: Optional[Callable[[int], None]] = None,
) -> Tuple[SearchOutcome, str]:
    """source=None 明确选择内置示例，绝不因用户数据无命中而回退到示例。"""
    parsed = parse_query(query)
    if not build_match_query(parsed):
        raise ValueError("请至少输入一个正向关键词，不能只填排除词或字段筛选。")
    if not 1 <= limit <= MAX_RESULTS:
        raise ValueError(f"显示条数须在 1 到 {MAX_RESULTS} 之间。")
    if source is None:
        return SearchIndex.search_rows(_demo_records(), parsed, limit=limit), "内存示例"

    _require_local(source)
    if source.suffix.lower() not in FILE_TYPES:
        raise ValueError("请选择 CSV、TSV、JSONL 或 JSON 数组文件。")
    if not source.is_file():
        raise ValueError("数据文件不存在或不是普通文件，请重新选择。")
    index = SearchIndex(default_index_path(source))
    if index.is_fresh(source, []):
        state = "复用索引"
    else:
        index.build(source, iter_records(source), cancel=cancel, progress=progress)
        state = "索引已更新"
    return index.search(parsed, limit=limit, cancel=cancel), state


def field_text(value: Any) -> str:
    if isinstance(value, list):
        return " | ".join(field_text(item) for item in value)
    if isinstance(value, dict):
        return json.dumps(value, ensure_ascii=False)
    return "" if value is None else str(value)


def _cell(value: Any) -> str:
    text = field_text(value)
    # 保持原始数值；不让文本和字段名被电子表格当成公式。
    if not isinstance(value, (int, float, Decimal)) and (
        text.startswith(("\t", "\r", "\n"))
        or text.lstrip().lstrip("\ufeff").lstrip().startswith(("=", "+", "-", "@", "＝", "＋", "－", "＠"))
    ):
        return "'" + text
    return text


def export_hits(path: Path, hits: Sequence[SearchHit]) -> int:
    """按界面排序只写显示的记录；用独占创建保护源数据和已导出文件。"""
    return export_rows(path, [hit.record for hit in hits])


def export_rows(path: Path, rows: Sequence[dict]) -> int:
    """所有工作台共用的另存入口，保留数值并处理不受信任文本。"""
    _require_local(path)
    if path.suffix.lower() != ".csv":
        raise ValueError("请选择 .csv 文件名。")
    fields = list(dict.fromkeys(key for row in rows for key in row))
    if not fields:
        raise ValueError("没有可以导出的记录。")
    try:
        output = path.open("x", encoding="utf-8-sig", newline="")
    except FileExistsError as exc:
        raise FileExistsError("文件已存在，未覆盖。请换一个文件名。") from exc
    try:
        with output:
            writer = csv.writer(output)
            writer.writerow([_cell(field) for field in fields])
            for row in rows:
                writer.writerow([_cell(row.get(field)) for field in fields])
    except Exception:
        # 仅清掉本次独占创建且未写完的文件。
        path.unlink(missing_ok=True)
        raise
    return len(rows)
