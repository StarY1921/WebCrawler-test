"""显式打开本机采集结果。严格区分可计算的指标与只能并读的文本。

这不是 records.iter_records 的宽松全文检索：缺列、坏行、混合类型都要整份退回；
仅映射公开资料字段，忽略未声明的字段，不解析网页、不补抓来源、不写入研究夹。
"""
from __future__ import annotations

import csv
import io
import json
import re
from dataclasses import replace
from decimal import Decimal, InvalidOperation

from . import discovery as desk
from .research import _url

_TITLES = ("标题", "题名", "title", "headline", "subject", "name", "名称")
_BODIES = ("摘要", "summary", "description", "abstract", "正文", "content", "text", "body", "内容", "简介")
_AUTHORS = ("作者", "author", "byline", "writer")
_TAGS = ("标签", "tags", "tag", "关键词", "keywords")
_PUBLISHED = ("发布时间（北京时间）", "发布时间", "发布日期", "published", "pubdate", "published_at",
              "publish_time", "publishedat", "created_at", "createdat", "pub_time", "updated", *desk._DATE)
_EXTRA = (
    ("价格", ("price", "价格")), ("评分", ("rating", "评分")),
    ("播放", ("play", "plays", "play_count", "播放量")),
    ("浏览", ("view", "views", "view_count", "read_count", "reads", "浏览量", "阅读量")),
    ("点赞", ("like", "likes", "like_count", "点赞数", "点赞量")),
    ("评论", ("comment_count", "comments_count", "reply_count", "评论数")),
)
_IGNORED = {
    "id", "编号", "序号", "uid", "guid", "uuid", "aid", "mid", "rowid", "index", "rank",
    "timestamp", "comments", "replies", "favorites", "shares", "votes", "votes_count", "points",
    "page", "position", "score", "token", "password", "api_key", "secret", "cookie", "authorization",
}
_METADATA = {*_TAGS, *_AUTHORS, *_BODIES, *(k for _, keys in _EXTRA for k in keys)}
# 有明确指标、单位或数值列时，坏数据只能报错，不能降级成文本。
_MEASURE = {*desk._VALUE, *desk._UNIT, "indicator", "metric", "指标"}
_TEXT_KEYS = {*_TITLES, *_PUBLISHED, *desk._LINK, *desk._SOURCE, *desk._CREDIT, *_METADATA}
_HINT = "未识别表头：需时间和数值，或标题、正文。其他采集结果可按 Ctrl+Shift+F 全文查找。"
_INVALID = re.compile(r"[\x00\ud800-\udfff]")


def _key(name):
    if not isinstance(name, str) or not name.strip() or _INVALID.search(name):
        raise ValueError("字段名为空或含无效字符。")
    return name.strip().casefold()


def _pairs(pairs):
    row, keys = {}, set()
    for k, v in pairs:
        key = _key(k)
        if key in keys:
            raise ValueError("存在重复字段名。")
        keys.add(key)
        row[k] = v
    return row


def _nonfinite(_number):
    raise ValueError("JSON 中有非有限数字。")


def _json(text):
    try:
        return json.loads(text, object_pairs_hook=_pairs, parse_float=Decimal, parse_constant=_nonfinite)
    except (json.JSONDecodeError, RecursionError, InvalidOperation):
        raise ValueError("JSON 格式有误，请检查引号和括号。") from None


def _entries(text, suffix):
    if suffix == ".jsonl":
        # StringIO(newline=None) 只按真实 CR/LF 切行；保留 JSON 字符串中的 Unicode 分隔符。
        for no, line in enumerate(io.StringIO(text, newline=None), 1):
            if not line.strip():
                continue
            try:
                row = _json(line)
            except ValueError as exc:
                raise ValueError(f"第 {no} 行：{exc}") from None
            yield f"第 {no} 行", row
    elif suffix == ".json":
        items = _json(text)
        if not isinstance(items, list):
            raise ValueError("JSON 需要对象数组，每行一个对象的文件请使用 .jsonl。")
        if len(items) == 2 and isinstance(items[0], dict) and isinstance(items[1], list):
            # 沿用世行原始接口的两段形状。来自磁盘的文件不能变成受信任的在线来源。
            yield "世行数据", desk._bank(items, "本地文件")
            return
        for no, row in enumerate(items, 1):
            yield f"第 {no} 条", row
    else:
        reader = csv.reader(io.StringIO(text, newline=""), strict=True)
        try:
            names = next(reader, [])
            try:
                _pairs((n, None) for n in names)
            except ValueError as exc:
                raise ValueError(f"第 1 行：{exc}") from None
            for values in reader:
                if not values:
                    continue
                if len(values) != len(names):
                    raise ValueError(f"第 {reader.line_num} 行：列数与表头不一致。")
                yield f"第 {reader.line_num} 行", dict(zip(names, values))
        except csv.Error:
            raise ValueError(f"第 {reader.line_num or 1} 行：CSV 引号、分隔符或字段长度有误。") from None


def _technical(key):
    return key.startswith("_") or key.endswith("_id") or key in _IGNORED


def _classify(fields):
    keys = {k for k in fields if not _technical(k)}
    if keys & _MEASURE:
        return "data"
    if keys.intersection(_TITLES + _BODIES):
        # 年份、指标名和多个数值列的宽表仍应成图。技术 ID、价格、评分等
        # 并不是可比较的观测值，新闻的附加数值也不应凭空形成时间序列。
        if keys.intersection(desk._DATE) and not keys.intersection(_BODIES + _AUTHORS + _TAGS + desk._LINK):
            for k in keys - _TEXT_KEYS - desk._META:
                try:
                    desk._number(desk._str(fields[k]))
                except ValueError:
                    continue
                return "data"
        return "news"
    if keys.intersection(desk._DATE) and keys - desk._META:
        return "data"
    raise ValueError(_HINT)


def _digest(fields):
    def field(keys, *, many=False):
        for k in keys:
            raw = fields.get(k)
            if many and isinstance(raw, list):
                text = " | ".join(desk._str(item) for item in raw)
            else:
                text = desk._str(raw)
            if _INVALID.search(text):
                raise ValueError("文字含无效字符。")
            if text:
                return text
        return ""

    title = field(_TITLES)
    body = field(_BODIES)
    if not title and not body:
        raise ValueError("标题和正文不能同时为空。")
    if not title:
        flat = " ".join(body.split())
        title = flat[:52] + ("…" if len(flat) > 52 else "")
        if title == body:
            body = ""
    raw_date = field(_PUBLISHED)
    when = desk._published(raw_date)
    if raw_date and not when:
        raise ValueError("发布日期有误，请用 YYYY-MM-DD 或 ISO 日期时间；未知可留空。")
    source = field(desk._SOURCE) or "未注明"
    link = _url(field(desk._LINK + ("_url",)))
    additions = []
    for label, names in (("作者", _AUTHORS), ("标签", _TAGS), *_EXTRA):
        value = field(names, many=names in (_TAGS, _AUTHORS))
        if value:
            additions.append(f"{label}：{value}")
    summary = "\n".join(s for s in (body, *additions) if s)
    return desk.Record(when, title, source, link, summary=summary, credit=field(desk._CREDIT))


def parse_table(raw: bytes, name: str, *, only_data=False) -> desk.Edition:
    """最多 2 MiB / 5,000 行或观测；单条出错时不产生部分 Edition。"""
    desk._bounded(raw)
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeError:
        raise ValueError("请将文件另存为 UTF-8 后重试。") from None
    suffix = "." + name.rsplit(".", 1)[-1].lower()
    rows, seen, kind, removed = [], set(), None, 0
    for index, (where, row) in enumerate(_entries(text, suffix), 1):
        if isinstance(row, desk.Edition):
            return row
        try:
            if index > desk.MAX_ROWS:
                raise ValueError("超过 5,000 条，请分批导入。")
            if not isinstance(row, dict):
                raise ValueError("每条记录应为一个对象。")
            fields = {_key(k): v for k, v in row.items()}
            if any(_INVALID.search(v) for v in fields.values() if isinstance(v, str)):
                raise ValueError("记录含无效字符。")
            shape = _classify(fields)
            if only_data and shape != "data":
                raise ValueError("这里需要指标数据，请用资料工作台打开文本。")
            if kind and kind != shape:
                raise ValueError("不可混合指标和文本，请分别另存后批量打开。")
            kind = shape
            if kind == "news":
                entry = _digest(fields)
                if entry in seen:
                    removed += 1
                else:
                    seen.add(entry)
                    rows.append(entry)
            else:
                # 分类和出图都排除技术列。无标题的宽表保留“年度 / 价格”等真实指标。
                excluded = _METADATA if fields.keys() & set(_TITLES) else ()
                table = {k: v for k, v in row.items() if not _technical(_key(k)) and _key(k) not in excluded}
                for obs in desk._observations(table, name):
                    if len(rows) >= desk.MAX_ROWS:
                        raise ValueError("超过 5,000 条，请分批导入。")
                    key = (obs.group, obs.date)
                    if key in seen:
                        raise ValueError("同来源、指标和单位下时间重复，请补地区或区分指标。")
                    seen.add(key)
                    rows.append(replace(obs, link=_url(obs.link)))
        except ValueError as exc:
            raise ValueError(f"{where}：{exc}") from None
    if not rows:
        raise ValueError("没有可读记录，请检查表头和内容。")
    rows.sort(key=lambda r: r.date, reverse=kind == "news")
    return desk.Edition(kind, "采集文摘" if kind == "news" else "本地文件", name, tuple(rows), removed)
