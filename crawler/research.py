"""本机研究夹：显式保存摘录、留存不可变基线、按时期核对修订。"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from contextlib import closing, contextmanager
from dataclasses import asdict, dataclass
from datetime import datetime
from decimal import Decimal, localcontext
from pathlib import Path
from typing import Optional, Sequence
from urllib.parse import parse_qsl, urlsplit

from .discovery import Edition, Record, _link, _number, _period
from .search_workspace import export_rows

MAX_CLIPS, MAX_SNAPSHOTS, MAX_PERIODS = 300, 12, 2000
MAX_NOTE = 320
_APP_ID = 0x584A5231  # XJR1
_CREDENTIAL = re.compile(
    r"(?i)(?:https?://[^\s/]+@|\b(?:password|passwd|token|authorization|api[_-]?key|secret|cookie)\s*[:=]"
    r"|\bbearer\s+\S+|\bsk-[a-zA-Z0-9_-]{16,})"
)


@dataclass(frozen=True)
class Clip:
    id: int
    name: str
    label: str
    row: Record
    note: str = ""

    @property
    def kind_title(self):
        if self.row.value is not None:
            return "数据"
        return "文摘" if self.label == "采集文摘" else "新闻"


@dataclass(frozen=True)
class Snapshot:
    name: str
    label: str
    rows: tuple[Record, ...]
    id: int = 0
    saved: str = ""


@dataclass(frozen=True)
class Change:
    date: str
    before: Optional[Decimal]
    after: Optional[Decimal]
    status: str
    delta: Optional[Decimal] = None
    percent: Optional[Decimal] = None


def _clean(text: str, *, multiline=False) -> str:
    if not isinstance(text, str) or "\x00" in text:
        raise ValueError("文字格式无效。")
    if _CREDENTIAL.search(text) or re.search(r"(?:\b[a-zA-Z]:[\\/]|\\\\[^\\]+\\)", text):
        raise ValueError("内容可能含凭据或本机路径，请先移除敏感信息。")
    # 正文在研究夹和 CSV 中保留段落；Markdown 输出时会再次按单行文字转义。
    return text if multiline else " ".join(text.split())


def _url(raw: str) -> str:
    """引用保留公开网址；不保留登录信息、疑似签名参数和片段。"""
    if not raw or not _link(raw) or len(raw) > 2048:
        return ""
    u = urlsplit(raw)
    if u.username is not None or u.password is not None or _CREDENTIAL.search(raw):
        return ""
    if any(re.search(r"(token|sign|secret|key|auth|session|pass|cookie|credential|^sig$|^code$)", k, re.I)
           for k, _ in parse_qsl(u.query, keep_blank_values=True)):
        return ""
    return u._replace(fragment="").geturl()


def _record(row: Record) -> Record:
    value = None if row.value is None else _number(str(row.value))
    return Record(_clean(row.date), _clean(row.title), _clean(row.source), _url(row.link),
                  value, _clean(row.unit), _clean(row.summary, multiline=True), _clean(row.credit))


def _checked(seq: Sequence[Record], name: str, label: str) -> None:
    if not seq or len(seq) > MAX_PERIODS:
        raise ValueError(f"基线仅支持 1–{MAX_PERIODS} 期完整指标。")
    first = seq[0]
    if (not first.title or first.title.split()[-1] in ("数值", "数量")
            or not first.unit or first.unit == "无单位"):
        raise ValueError("缺少指标或单位。请在原表中填写指标、单位和来源后再比较。")
    if (not first.source or first.source == "本地导入 · 世界银行格式"
            or (label == "本地文件" and first.source.casefold() == name.casefold())):
        raise ValueError("须提供明确的数据来源，不能把文件名当作来源。")
    dates = set()
    for row in seq:
        if row.value is None:
            raise ValueError("请选择数据指标，新闻不能当作基线。")
        if (row.title, row.unit, row.source) != (first.title, first.unit, first.source):
            raise ValueError("不能混用不同指标、地区、单位或来源。")
        if _period(row.date) != row.date or len(row.date) != len(first.date):
            raise ValueError("年份、月份和具体日期不能混为同一序列。")
        if row.date in dates:
            raise ValueError("同一时期出现多条数据，请先排除重复记录。")
        dates.add(row.date)


def checked_clip(edition: Edition, row: Record, index: int, note: str, *, require_metric=False) -> Clip:
    """复用研究夹的清洗和源链接规则；不打开 SQLite，供会话对读与导出使用。"""
    if row not in edition.rows:
        raise ValueError("所选记录不属于原资料。")
    entry = Clip(index, _clean(edition.name), _clean(edition.label), _record(row), _clean(note))
    if require_metric:
        _checked((entry.row,), entry.name, entry.label)
    return entry


def snapshot(edition: Edition, rows: Sequence[Record]) -> Snapshot:
    """快照只接收同一版次的完整序列，不能用筛选后的子集误判缺期。"""
    if edition.kind != "data" or not rows:
        raise ValueError("请先打开一份数据，再保存或比较基线。")
    group = rows[0].group
    if tuple(rows) != tuple(r for r in edition.rows if r.group == group):
        raise ValueError("只能保存完整指标，不能使用筛选后的部分数据。")
    if len(rows) > MAX_PERIODS:
        raise ValueError(f"基线最多支持 {MAX_PERIODS} 期，请先按指标拆分。")
    seq = tuple(sorted((_record(row) for row in rows), key=lambda r: r.date))
    name, label = _clean(edition.name), _clean(edition.label)
    _checked(seq, name, label)
    return Snapshot(name, label, seq)


def compare(before: Snapshot, after: Snapshot) -> tuple[Change, ...]:
    """根据观测时间逐条对齐。缺失不是零；旧值非正时不报告百分比。"""
    for version in (before, after):
        _checked(version.rows, version.name, version.label)
    a, b = before.rows[0], after.rows[0]
    if a.title != b.title:
        raise ValueError("指标或地区不同，不能比较。")
    if a.unit != b.unit:
        raise ValueError(f"单位不同（{a.unit[:15]} / {b.unit[:15]}），请先按同一单位整理。")
    if a.source != b.source or before.label != after.label:
        raise ValueError("来源或资料类型不同，不能把不同出处的数据当成同一序列。")
    if len(a.date) != len(b.date):
        raise ValueError("时间粒度不同，请使用同为年、月或日的两份数据。")
    old = {r.date: r.value for r in before.rows}
    new = {r.date: r.value for r in after.rows}
    results = []
    with localcontext() as ctx:
        ctx.prec = 72
        for when in sorted(old.keys() | new.keys()):
            x, y = old.get(when), new.get(when)
            if x is None or y is None:
                results.append(Change(when, x, y, "新增" if x is None else "缺期"))
                continue
            delta = y - x
            percent = delta * 100 / x if x > 0 else None
            results.append(Change(when, x, y, "变更" if delta else "未变", delta, percent))
    return tuple(results)


def example_pair() -> tuple[Snapshot, Snapshot]:
    """仅供演示的两版教学数据，不写入研究夹。"""
    def make(name, values):
        rows = tuple(Record(f"2026-{m:02d}", "精密模具产量", "实训中心（虚构）",
                            value=Decimal(n), unit="套", credit="教学示例，非真实统计") for m, n in values)
        return snapshot(Edition("data", "虚构演示", name, rows), rows)

    return (make("初报", [(1, 140), (2, 158), (3, 0), (4, 167), (5, 189), (6, 201)]),
            make("复核稿", [(1, 140), (2, 162), (3, 12), (5, 183), (6, 201), (7, 226)]))


def _encoded(name, label, rows, limit):
    try:
        raw = json.dumps([name, label, [asdict(r) for r in rows]], default=str, ensure_ascii=False,
                         separators=(",", ":")).encode("utf-8")
    except UnicodeError:
        raise ValueError("内容含无法保存的字符。") from None
    if len(raw) > limit:
        raise ValueError("所选内容过长，请先精简来源或摘要。")
    return raw


def _decoded(raw: bytes):
    try:
        name, label, values = json.loads(raw)
        rows = tuple(_record(Record(**v)) for v in values)
        if not rows:
            raise ValueError
        return _clean(name), _clean(label), rows
    except (TypeError, ValueError, AttributeError, RecursionError):
        raise ValueError("研究夹记录损坏，原文件已保留。") from None


class Shelf:
    """单机、限额；打开界面没有写入。多个实例各自使用短事务。"""
    def __init__(self, path: Path):
        self.path = Path(path)

    @contextmanager
    def _db(self, write=False):
        try:
            p = self.path.absolute()
            if str(p).startswith(("\\\\", "//")) or p.is_symlink() or p.parent.is_symlink():
                raise ValueError("研究夹仅支持本机普通目录。")
            fresh = False
            if not p.exists():
                if not write:
                    yield None
                    return
                p.parent.mkdir(exist_ok=True)
                try:
                    with p.open("xb"):
                        fresh = True
                except FileExistsError:
                    pass
            if not p.is_file() or p.stat().st_size > 32 * 1024**2:
                raise ValueError("研究夹不是有效的本机文件或已超过 32 MiB。")
            uri = p.as_uri() + ("?mode=rw" if write else "?mode=ro")
            with closing(sqlite3.connect(uri, uri=True, timeout=.8)) as db, db:
                db.execute("PRAGMA trusted_schema=OFF")
                if write:
                    db.execute("BEGIN IMMEDIATE")
                if fresh:
                    db.execute(f"PRAGMA application_id={_APP_ID}")
                    db.execute("PRAGMA user_version=1")
                    db.execute("""CREATE TABLE items(
                        id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, fingerprint TEXT UNIQUE NOT NULL,
                        payload BLOB NOT NULL, note TEXT NOT NULL DEFAULT '', saved TEXT NOT NULL)""")
                if (db.execute("PRAGMA application_id").fetchone()[0] != _APP_ID
                        or db.execute("PRAGMA user_version").fetchone()[0] != 1):
                    raise ValueError("文件不是兼容的研究夹，不会覆盖。")
                yield db
        except (OSError, sqlite3.Error):
            raise ValueError("研究夹不可用。请检查目录权限、可用空间或文件占用，其他功能仍可使用。") from None

    def _save(self, kind, raw, limit):
        fingerprint = hashlib.sha256(kind.encode()+raw).hexdigest()
        with self._db(True) as db:
            exists = db.execute("SELECT id FROM items WHERE fingerprint=?", (fingerprint,)).fetchone()
            if exists:
                return exists[0], False
            if db.execute("SELECT count(*) FROM items WHERE kind=?", (kind,)).fetchone()[0] >= limit:
                raise ValueError(f"已达 {limit} 项上限，请先导出并移除不再需要的内容。")
            cur = db.execute("INSERT INTO items(kind,fingerprint,payload,saved) VALUES(?,?,?,?)",
                             (kind, fingerprint, raw, datetime.now().isoformat(" ", timespec="seconds")))
            return cur.lastrowid, True

    def add(self, edition: Edition, row: Record) -> tuple[int, bool]:
        if row not in edition.rows:
            raise ValueError("选中记录已变更，请重新选择。")
        raw = _encoded(_clean(edition.name), _clean(edition.label), (_record(row),), 32*1024)
        return self._save("clip", raw, MAX_CLIPS)

    def store(self, snap: Snapshot) -> tuple[int, bool]:
        _checked(snap.rows, snap.name, snap.label)
        raw = _encoded(_clean(snap.name), _clean(snap.label), tuple(_record(r) for r in snap.rows), 768*1024)
        return self._save("snapshot", raw, MAX_SNAPSHOTS)

    def _list(self, kind):
        with self._db() as db:
            if db is None:
                return []
            return db.execute("SELECT id,payload,note,saved FROM items WHERE kind=? ORDER BY id DESC",
                              (kind,)).fetchall()

    def clips(self) -> list[Clip]:
        clips = []
        for key, raw, note, _ in self._list("clip"):
            name, label, rows = _decoded(raw)
            clips.append(Clip(key, name, label, rows[0], _clean(note)))
        return clips

    def snapshots(self) -> list[Snapshot]:
        return [Snapshot(*_decoded(raw), key, saved) for key, raw, _, saved in self._list("snapshot")]

    def _change(self, sql, args):
        if not self.path.exists():
            raise ValueError("研究夹已移走，请重新打开。")
        with self._db(True) as db:
            if db.execute(sql, args).rowcount != 1:
                raise ValueError("该项已移走，请重新打开研究夹。")

    def annotate(self, key: int, note: str):
        if len(note) > MAX_NOTE:
            raise ValueError(f"备注最多 {MAX_NOTE} 字。")
        self._change("UPDATE items SET note=? WHERE id=? AND kind='clip'", (_clean(note), key))

    def remove(self, key: int):
        self._change("DELETE FROM items WHERE id=? AND kind='clip'", (key,))

    def discard(self, key: int):
        self._change("DELETE FROM items WHERE id=? AND kind='snapshot'", (key,))


def number(value: Optional[Decimal], *, signed=False) -> str:
    if value is None:
        return "—"
    s = f"{value:,f}"
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return ("+" if signed and value > 0 else "") + s


def rate(change: Change) -> str:
    if change.percent is None:
        return "不适用" if change.delta is not None else "—"
    p = change.percent
    if 0 < abs(p) < Decimal(".005"):
        return "+<0.01%" if p > 0 else "−<0.01%"
    return f"{p:+.2f}%" if p else "0.00%"


def _md(text):
    # 标题、备注、网址均为单行文字。即使原文中有 HTML、远程图片或代码，也只按文字展示。
    value = _clean(text) or "未注明"
    tick = chr(96)
    fence = tick * (1+max((len(t) for t in re.findall(tick+"+", value)), default=0))
    return f"{fence} {value} {fence}"


def _write(path: Path, lines):
    if (str(path).startswith(("\\\\", "//")) or ":" in path.name or path.suffix.lower() != ".md"
            or path.is_symlink()):
        raise ValueError("请使用本机目录下的新 .md 文件。")
    raw = ("\n".join(lines)+"\n").encode("utf-8")
    if len(raw) > 12 * 1024**2:
        raise ValueError("简报过大，请减少收录内容。")
    out = path.open("xb")
    try:
        with out:
            out.write(raw)
    except OSError:
        # 独占新建成功后才可能清掉本次未写完的文件，不动任何已有文件。
        path.unlink(missing_ok=True)
        raise


def export_notes(path: Path, clips: Sequence[Clip]) -> int:
    if not clips:
        raise ValueError("先在数据或文本页收录一条记录。")
    if ":" in path.name or path.is_symlink():
        raise ValueError("请选用本机普通文件名。")
    if path.suffix.lower() == ".csv":
        cells = []
        for i, c in enumerate(clips, 1):
            r = c.row
            cells.append({"编号": i, "类型": c.kind_title,
                          "资料类型": c.label, "时间": r.date, "标题或指标": r.title, "数值": r.value,
                          "单位": r.unit, "摘要": r.summary, "备注": c.note, "来源": r.source,
                          "材料": c.name, "链接": r.link, "署名或许可": r.credit})
        return export_rows(path, cells)
    data_count = sum(c.row.value is not None for c in clips)
    digest_count = sum(c.kind_title == "文摘" for c in clips)
    news_count = len(clips) - data_count - digest_count
    parts = [f"数据 {data_count} 条"]
    if news_count or not digest_count:
        parts.append(f"新闻 {news_count} 条")
    if digest_count:
        parts.append(f"文摘 {digest_count} 条")
    lines = ["# 研究简报", "", " · ".join(parts) + "。下列编号对应文末来源，日期时间按北京时间显示。", ""]
    refs = ["## 来源与署名", ""]
    for i, clip in enumerate(clips, 1):
        r = clip.row
        kind = clip.kind_title
        lines += [f"## [{i}] {_md(r.title)}", "",
                  f"- {kind} · {_md(clip.label)} · {_md(r.date)}"]
        if r.value is not None:
            lines.append(f"- 观测：{number(r.value)} {_md(r.unit)}")
        elif r.summary:
            lines.append(f"- 摘要：{_md(r.summary)}")
        if clip.note:
            lines.append(f"- 备注：{_md(clip.note)}")
        lines.append("")
        refs += [f"### [{i}] {_md(r.source)}", "", f"- 材料：{_md(clip.name)} · {_md(clip.label)}"]
        if r.link:
            refs.append(f"- 网址：{_md(r.link)}")
        if r.credit:
            refs.append(f"- 署名：{_md(r.credit)}")
        refs.append("")
    _write(path, lines+refs)
    return len(clips)


def export_diff(path: Path, before: Snapshot, after: Snapshot) -> int:
    changes = compare(before, after)
    row = before.rows[0]
    lines = ["# 版本核对", "", f"指标：{_md(row.title)} · 单位：{_md(row.unit)} · 来源：{_md(row.source)}",
             "", "覆盖完整指标；缺期表示本版未见，不按 0 计算。幅度 = 差值 / 基线 × 100%，基线非正时不计算。", "",
             "| 观测期 | 状态 | 基线 [1] | 当前 [2] | 差值 | 幅度 |", "|---|---|---:|---:|---:|---:|"]
    for c in changes:
        lines.append(f"| {c.date} | {c.status} | {number(c.before)} | {number(c.after)} | "
                     f"{number(c.delta, signed=True)} | {rate(c)} |")
    lines += ["", "## 来源与署名", ""]
    for i, snap in enumerate((before, after), 1):
        lines += [f"### [{i}] {_md(snap.name)} · {_md(snap.label)}", "",
                  f"- 观测期：{snap.rows[0].date} 至 {snap.rows[-1].date}，共 {len(snap.rows)} 期。"]
        if snap.saved:
            lines.append("- 基线保存时间：" + _md(snap.saved))
        sources = {(r.link, r.credit) for r in snap.rows}
        for r in snap.rows[:1] if len(sources) == 1 else snap.rows:
            if r.link or r.credit:
                prefix = "来源" if len(sources) == 1 else r.date
                lines.append(f"- {prefix}：" + " · ".join(_md(t) for t in (r.link, r.credit) if t))
        lines.append("")
    _write(path, lines)
    return len(changes)
