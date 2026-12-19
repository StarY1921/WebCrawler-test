"""本地全文检索：给已抓取的数据建一个 SQLite FTS5 索引。

为什么不是直接 ``grep``：

* 需要排序（BM25），不是文件顺序；
* 需要中文检索，默认 tokenizer 对中文不友好，这里统一用 bigram；
* 需要短语、排除词、字段过滤，像搜索引擎一样组合；
* 索引可以复用，文件没变就不重建。

索引只存 token、标题、正文和原始 JSON，不改变原输出文件。
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

from .records import record_identity, record_text, record_title
from .textutil import token_list

INDEX_VERSION = "2"
MAX_BODY = 4000

_TOKEN_RE = re.compile(r'"([^"]*)"|(\S+)')
_FIELD_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


@dataclass(frozen=True)
class ParsedQuery:
    """解析后的查询：正向词 / 短语、排除词、字段过滤。"""

    raw: str
    positive: List[Tuple[str, bool]] = field(default_factory=list)  # (文本, 是否短语)
    negative: List[str] = field(default_factory=list)
    filters: Dict[str, str] = field(default_factory=dict)

    @property
    def terms(self) -> List[str]:
        return [text for text, _ in self.positive]


@dataclass
class SearchHit:
    key: str
    title: str
    snippet: str
    score: float
    record: Dict[str, Any]
    llm_score: float = 0.0


@dataclass
class SearchOutcome:
    hits: List[SearchHit] = field(default_factory=list)
    total: int = 0
    relaxed: bool = False
    match_query: str = ""
    index_path: str = ""


def parse_query(text: str) -> ParsedQuery:
    """支持 ``"短语"``、``-排除``、``field:value`` 三种写法。"""
    parsed = ParsedQuery(raw=str(text or "").strip())
    for match in _TOKEN_RE.finditer(parsed.raw):
        phrase = match.group(1)
        token = phrase if phrase is not None else match.group(2)
        token = (token or "").strip()
        if not token:
            continue
        if phrase is None and token.startswith("-") and len(token) > 1:
            value = token[1:].strip()
            if value:
                parsed.negative.append(value)
            continue
        if (
            phrase is None
            and ":" in token
            and not token.lower().startswith(("http:", "https:"))
        ):
            name, _, value = token.partition(":")
            if _FIELD_RE.fullmatch(name) and value.strip():
                parsed.filters[name] = value.strip()
                continue
        parsed.positive.append((token, phrase is not None))
    return parsed


def build_match_query(parsed: ParsedQuery, *, relaxed: bool = False) -> str:
    """拼 FTS5 查询串；``relaxed`` 把正向词从 AND 改成 OR。"""
    units: List[str] = []
    for text, phrase in parsed.positive:
        tokens = token_list(text)
        if not tokens:
            continue
        if phrase and len(tokens) > 1:
            units.append('"' + " ".join(tokens) + '"')
        else:
            unique = list(dict.fromkeys(tokens))
            units.append(" AND ".join(f'"{token}"' for token in unique))
    if not units:
        return ""
    joiner = " OR " if relaxed else " AND "
    expr = joiner.join(units)
    if len(units) > 1:
        expr = f"({expr})"
    negatives: List[str] = []
    for text in parsed.negative:
        for token in token_list(text):
            if token not in negatives:
                negatives.append(token)
    if negatives:
        expr += " NOT (" + " OR ".join(f'"{token}"' for token in negatives) + ")"
    return expr


def make_snippet(text: str, terms: Sequence[str], *, width: int = 140) -> str:
    """截取命中词附近的一段，并用「» «」标出命中词。"""
    value = " ".join(str(text or "").split())
    if not value:
        return ""
    lowered = value.lower()
    positions = []
    for term in terms:
        needle = str(term or "").strip().lower()
        if not needle:
            continue
        index = lowered.find(needle)
        if index >= 0:
            positions.append(index)
    if not positions:
        return value[:width] + ("…" if len(value) > width else "")
    start = max(0, min(positions) - 30)
    end = min(len(value), start + width)
    snippet = value[start:end]
    for term in sorted({str(item) for item in terms if str(item).strip()}, key=len, reverse=True):
        snippet = re.sub(
            re.escape(term), lambda match: f"«{match.group(0)}»", snippet, flags=re.IGNORECASE
        )
    prefix = "…" if start > 0 else ""
    suffix = "…" if end < len(value) else ""
    return prefix + snippet + suffix


def default_index_path(source: Path) -> Path:
    """保留扩展名，避免同目录的 source.csv 与 source.jsonl 互相重建。"""
    return source.with_name(source.name + ".search.sqlite")


def _check_cancel(cancel: Optional[Event]) -> None:
    if cancel is not None and cancel.is_set():
        raise InterruptedError("已停止检索")


def _populate(
    connection: sqlite3.Connection,
    records: Iterable[Dict[str, Any]],
    fields: Optional[Sequence[str]] = None,
    *,
    cancel: Optional[Event] = None,
    progress: Optional[Callable[[int], None]] = None,
) -> int:
    connection.executescript(
        """
        CREATE VIRTUAL TABLE docs USING fts5(
            key UNINDEXED,
            title UNINDEXED,
            body UNINDEXED,
            payload UNINDEXED,
            tokens,
            tokenize = 'unicode61'
        );
        CREATE TABLE meta (name TEXT PRIMARY KEY, value TEXT NOT NULL);
        """
    )
    count = 0
    for index, record in enumerate(records):
        _check_cancel(cancel)
        # 抓取结果的 tags 往往是字符串列表。只给检索展开，不改原记录或去重规则。
        searchable = {
            key: " | ".join(str(item) for item in value if isinstance(item, (str, int, float)))
            if isinstance(value, list) else value
            for key, value in record.items()
        }
        body = record_text(searchable, fields, limit=MAX_BODY)
        title = record_title(record)
        if not title:
            first = next((searchable.get(k) for k in ("text", "desc", "description", "content")
                          if not fields and isinstance(searchable.get(k), str) and searchable[k].strip()), body)
            title = " ".join(first.split())[:80]
        # 标题重复三次，保留原来的标题优先权重。
        tokens = " ".join(token_list(title) * 3 + token_list(body))
        connection.execute(
            "INSERT INTO docs(key, title, body, payload, tokens) VALUES (?, ?, ?, ?, ?)",
            (record_identity(record, index), title, body, json.dumps(record, ensure_ascii=False), tokens),
        )
        count += 1
        if progress is not None and count % 500 == 0:
            progress(count)
    _check_cancel(cancel)
    if not count:
        raise ValueError("文件里没有可索引的记录，请检查格式或换一份数据。")
    return count


class SearchIndex:
    """一个 JSONL / CSV 文件对应一个 FTS5 索引。"""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)

    # ------------------------------------------------------------------
    # 索引维护
    # ------------------------------------------------------------------

    def is_fresh(self, source: Path, fields: Sequence[str]) -> bool:
        if not self.path.exists():
            return False
        try:
            stat = source.stat()
        except OSError:
            return False
        try:
            connection = self._connect(readonly=True)
            try:
                rows = dict(connection.execute("SELECT name, value FROM meta").fetchall())
            finally:
                connection.close()
        except sqlite3.Error:
            return False
        return (
            rows.get("version") == INDEX_VERSION
            and rows.get("source") == str(source.resolve())
            and rows.get("mtime_ns") == str(stat.st_mtime_ns)
            and rows.get("size") == str(stat.st_size)
            and rows.get("fields") == _fields_signature(fields)
        )

    def _check_target(self, source: Path) -> None:
        if self.path.is_symlink() or self.path.resolve() == source.resolve():
            raise ValueError("索引不能指向源文件或符号链接，请改用其他文件名。")
        if not self.path.exists():
            return
        if self.path.samefile(source) or not self.path.is_file():
            raise ValueError("索引不能覆盖源数据或目录。")
        try:
            with closing(self._connect(readonly=True)) as db:
                rows = dict(db.execute("SELECT name, value FROM meta"))
                db.execute("SELECT key, title, body, payload, tokens FROM docs LIMIT 0")
        except sqlite3.Error:
            raise ValueError("同名文件不是本程序的索引，未覆盖。请另选索引位置。") from None
        if not rows.get("version") or rows.get("source") != str(source.resolve()):
            raise ValueError("同名文件不是这份数据的索引，未覆盖。请另选索引位置。")

    def build(
        self,
        source: Path,
        records: Iterable[Dict[str, Any]],
        fields: Optional[Sequence[str]] = None,
        *,
        cancel: Optional[Event] = None,
        progress: Optional[Callable[[int], None]] = None,
    ) -> int:
        """流式写入独立临时库；取消、源数据变化或失败时保留原索引。"""
        _check_cancel(cancel)
        before = source.stat()
        self._check_target(source)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=self.path.parent, prefix=".search-") as scratch:
            temp = Path(scratch) / "index.sqlite"
            with closing(sqlite3.connect(str(temp))) as connection:
                connection.execute("PRAGMA journal_mode=DELETE")
                count = _populate(connection, records, fields, cancel=cancel, progress=progress)
                meta = {
                    "version": INDEX_VERSION,
                    "source": str(source.resolve()),
                    "mtime_ns": str(before.st_mtime_ns),
                    "size": str(before.st_size),
                    "fields": _fields_signature(fields),
                    "count": str(count),
                }
                connection.executemany("INSERT INTO meta(name, value) VALUES (?, ?)", meta.items())
                connection.commit()

            self._check_target(source)
            after = source.stat()
            if (after.st_size, after.st_mtime_ns, after.st_ino) != (
                before.st_size, before.st_mtime_ns, before.st_ino
            ):
                raise ValueError("建索引时源文件发生变化，请等采集结束后重试。")
            _check_cancel(cancel)
            os.replace(temp, self.path)
        return count

    def _connect(self, *, readonly: bool = False) -> sqlite3.Connection:
        if readonly:
            # as_uri 会转义中文目录中的 #、% 等字符，避免 SQLite 把路径截断。
            return sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro", uri=True)
        return sqlite3.connect(str(self.path))

    @staticmethod
    def search_rows(
        records: Iterable[Dict[str, Any]], parsed: ParsedQuery, *, limit: int = 10
    ) -> SearchOutcome:
        """示例和文件共用相同的索引、排序和摘要，示例只存于内存。"""
        with closing(sqlite3.connect(":memory:")) as db:
            _populate(db, records)
            return SearchIndex._query(db, parsed, limit)

    def search(
        self, parsed: ParsedQuery, *, limit: int = 10, cancel: Optional[Event] = None
    ) -> SearchOutcome:
        _check_cancel(cancel)
        with closing(self._connect(readonly=True)) as db:
            if cancel is not None:
                db.set_progress_handler(cancel.is_set, 1000)
            try:
                found = self._query(db, parsed, limit)
            except sqlite3.OperationalError:
                _check_cancel(cancel)
                raise
        found.index_path = str(self.path)
        return found

    @staticmethod
    def _query(connection: sqlite3.Connection, parsed: ParsedQuery, limit: int) -> SearchOutcome:
        match = build_match_query(parsed)
        if not match:
            raise ValueError("查询里没有可检索的关键词")
        filter_sql, filter_params = _filter_sql(parsed.filters)
        total = _count(connection, match, filter_sql, filter_params)
        relaxed = False
        if total == 0 and len(parsed.positive) > 1:
            loosened = build_match_query(parsed, relaxed=True)
            loosened_total = _count(connection, loosened, filter_sql, filter_params)
            if loosened_total:
                match = loosened
                total = loosened_total
                relaxed = True
        rows = connection.execute(
            "SELECT key, title, body, payload, bm25(docs) AS rank "
            f"FROM docs WHERE docs MATCH ?{filter_sql} "
            "ORDER BY rank LIMIT ?",
            [match, *filter_params, max(1, int(limit))],
        ).fetchall()

        hits: List[SearchHit] = []
        raw_scores = [max(0.0, -float(row[4] or 0.0)) for row in rows]
        best = max(raw_scores) if raw_scores else 0.0
        for (key, title, body, payload, _rank), raw in zip(rows, raw_scores):
            try:
                record = json.loads(payload)
            except ValueError:
                record = {}
            hits.append(
                SearchHit(
                    key=str(key or ""),
                    title=str(title or ""),
                    snippet=make_snippet(body, parsed.terms),
                    # FTS5 的 bm25 是负值且量级很小，按本轮最高分归一化到 0–1，
                    # 显示成"相关度"更直观，也不影响排序。
                    score=round(raw / best, 4) if best > 0 else 0.0,
                    record=record if isinstance(record, dict) else {},
                )
            )
        return SearchOutcome(
            hits=hits,
            total=total,
            relaxed=relaxed,
            match_query=match,
        )


def _fields_signature(fields: Optional[Sequence[str]]) -> str:
    if not fields:
        return "*"
    return ",".join(str(item) for item in fields)


def _filter_sql(filters: Dict[str, str]) -> Tuple[str, List[str]]:
    if not filters:
        return "", []
    clauses: List[str] = []
    params: List[str] = []
    for name, value in filters.items():
        if not _FIELD_RE.fullmatch(name):
            continue
        clauses.append(f"json_extract(payload, '$.\"{name}\"') LIKE ?")
        params.append(f"%{value}%")
    if not clauses:
        return "", []
    return " AND " + " AND ".join(clauses), params


def _count(
    connection: sqlite3.Connection, match: str, filter_sql: str, params: List[str]
) -> int:
    try:
        row = connection.execute(
            f"SELECT count(*) FROM docs WHERE docs MATCH ?{filter_sql}", [match, *params]
        ).fetchone()
    except sqlite3.OperationalError as exc:
        if "json_extract" in str(exc):
            raise ValueError(
                "当前 SQLite 不支持 JSON 查询，请去掉 field:value 过滤后重试"
            ) from exc
        raise
    return int(row[0] or 0) if row else 0
