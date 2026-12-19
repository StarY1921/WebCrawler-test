"""读取已有输出：CSV / TSV / JSONL / JSON 数组。

`dedupe`、`search` 等"对已有结果做后处理"的命令共用这一层，
避免每个命令各写一遍编码、坏行跳过和字段拼接逻辑。
"""

from __future__ import annotations

import csv
import json
from itertools import chain
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Sequence

# 超过这个长度就不再参与比较 / 建索引，避免单条超长正文拖慢整批。
MAX_TEXT = 4000

# 默认不把链接本身当正文：它会稀释相似度，也会让搜索摘要里全是网址。
_SKIP_FIELDS = {"url", "link", "_url"}


def iter_records(path: Path) -> Iterator[Dict[str, Any]]:
    """逐条读取 CSV / TSV / JSONL；JSON 数组仍由标准库整体解析。"""
    suffix = path.suffix.lower()
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        if suffix in (".csv", ".tsv"):
            delimiter = "\t" if suffix == ".tsv" else ","
            for row in csv.DictReader(handle, delimiter=delimiter):
                yield dict(row)
            return

        first = next((line for line in handle if line.strip()), "")
        if first.lstrip().startswith("["):
            data = json.loads(first + handle.read())
            if not isinstance(data, list):
                raise ValueError("JSON 文件应为对象数组")
            yield from (row for row in data if isinstance(row, dict))
            return

        for line in chain((first,), handle):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict):
                yield row


def read_records(path: Path) -> List[Dict[str, Any]]:
    """保留旧的列表接口，其他批量处理命令不必改调用方式。"""
    return list(iter_records(path))


def record_identity(
    record: Dict[str, Any], index: int, id_field: Optional[str] = None
) -> str:
    """给一条记录取稳定标识；没有可用字段时退回行号。"""
    if id_field:
        value = str(record.get(id_field, "") or "").strip()
        return value or f"#{index + 1}"
    for name in ("url", "link", "_url", "id", "key"):
        value = str(record.get(name, "") or "").strip()
        if value:
            return value
    return f"#{index + 1}"


def record_title(record: Dict[str, Any]) -> str:
    for name in ("title", "name", "subject"):
        value = str(record.get(name, "") or "").strip()
        if value:
            return value[:300]
    return ""


def record_text(
    record: Dict[str, Any],
    fields: Optional[Sequence[str]] = None,
    *,
    limit: int = MAX_TEXT,
) -> str:
    """把参与比较 / 索引的字段拼成一段文本；默认全部文本与数字列。"""
    if fields:
        parts = [str(record.get(name, "") or "") for name in fields]
    else:
        parts = [
            str(value)
            for key, value in record.items()
            if not str(key).startswith("_")
            and str(key) not in _SKIP_FIELDS
            and isinstance(value, (str, int, float))
        ]
    joined = " ".join(part.strip() for part in parts if str(part).strip())
    return joined[:limit]
