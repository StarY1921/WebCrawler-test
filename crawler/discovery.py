"""数据与新闻工作台：只读离线材料；联网只认两个显式指定的官方数据源。"""
from __future__ import annotations

import csv
import io
import json
import re
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from email.utils import parsedate_to_datetime
from functools import cached_property
from html.parser import HTMLParser
from http.client import HTTPException, HTTPSConnection
from pathlib import Path
from typing import Optional, Sequence
from urllib.parse import urldefrag, urlsplit

from lxml import etree

from .search_workspace import export_rows

MAX_BYTES = 2 * 1024 * 1024
MAX_ROWS = 5000
_ZONE = timezone(timedelta(hours=8))
_WB = "世界银行 WDI"
_WB_LINK = "https://data.worldbank.org/indicator/SP.POP.TOTL?locations=CN"
_WB_CREDIT = "世界银行 WDI · SP.POP.TOTL · CC BY 4.0 · 仅排序与格式化"
_HK = "香港特区政府新闻处"
_HK_CREDIT = "来源及版权：香港特别行政区政府新闻处、相关机构及 DATA.GOV.HK"
_FEEDS = {
    "data": ("api.worldbank.org", "/v2/country/CHN/indicator/SP.POP.TOTL?format=json&per_page=100"),
    "news": ("www.info.gov.hk", "/gia/rss/general_zh.xml"),
}


@dataclass(frozen=True)
class Record:
    date: str
    title: str
    source: str
    link: str = ""
    value: Optional[Decimal] = None
    unit: str = ""
    summary: str = ""
    credit: str = ""

    @property
    def group(self) -> str:
        if self.value is None:
            return ""
        return " · ".join(x.replace("·", "··") for x in (self.title, self.unit or "无单位", self.source))

    def matches(self, terms: Sequence[str]) -> bool:
        if not terms:
            return True
        number = str(self.value) if self.value is not None else ""
        text = " ".join((self.title, self.date, self.summary, self.source, self.unit, number)).casefold()
        for term in terms:
            if term in text:
                continue
            # 同时接受复制出的千位分隔值和未分组值。只在数字列比对，不删除标题中的标点。
            if (self.value is None or not any(c.isdecimal() for c in term) or
                    term.replace("，", ",") not in f"{self.value:,f}"):
                return False
        return True

    def fields(self) -> dict:
        if self.value is None:
            row = {"发布时间（北京时间）": self.date, "标题": self.title, "摘要": self.summary}
        else:
            row = {"时间": self.date, "指标": self.title, "数值": self.value, "单位": self.unit}
        return dict(row, 来源=self.source, 链接=self.link, 来源与许可=self.credit)


@dataclass(frozen=True)
class Edition:
    kind: str
    label: str
    name: str
    rows: tuple[Record, ...]
    removed: int = 0

    def world_bank_population(self, row: Record) -> bool:
        """来源名可由文件自填；只有程序的官方预设和随附快照才展示固定指标与许可。"""
        return (self.kind == "data" and self.label in ("演示快照", "在线采集")
                and row.source == _WB and row.link == _WB_LINK and row.credit == _WB_CREDIT)

    @cached_property
    def groups(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys(row.group for row in self.rows))

    def match(self, group: str = "", query: str = "") -> list[Record]:
        terms = query.casefold().split()
        return [row for row in self.rows if row.group == group and row.matches(terms)]


def _bounded(raw: bytes) -> None:
    if not raw.strip():
        raise ValueError("文件为空，请选择含记录的文件。")
    if len(raw) > MAX_BYTES:
        raise ValueError("文件超过 2 MB，请先缩小范围。")


def _link(text: str) -> str:
    """这里只规范化来源，不请求。界面另行限制可点击的官方资料页。"""
    try:
        parts = urlsplit(text)
        if (parts.scheme in ("https", "http") and parts.hostname and not parts.username
                and not parts.password and not re.search(r"[\x00-\x20\\]", text)):
            return text
    except ValueError:
        pass
    return ""


def _period(value: str) -> str:
    match = re.fullmatch(r"(\d{4})(?:[-/年](\d{1,2})(?:[-/月](\d{1,2}))?)?[年月日]?", value)
    if not match:
        raise ValueError("时间须为年、年月或年月日，如 2025-03。")
    y, m, d = match.groups()
    try:
        iso = date(int(y), int(m or 1), int(d or 1)).isoformat()
    except ValueError:
        raise ValueError("日期无效，请核对月份和天数。") from None
    return iso[:10 if d else 7 if m else 4]


def _number(text: str) -> Decimal:
    if not text or len(text) > 48:
        raise ValueError("数值为空或过长。")
    if re.fullmatch(r"[+-]?\d{1,3}(,\d{3})+(\.\d+)?", text):
        text = text.replace(",", "")
    try:
        n = Decimal(text)
    except InvalidOperation:
        raise ValueError("数值列只能含数字，单位请单列。") from None
    if not n.is_finite() or abs(n.adjusted()) > 18 or abs(n.as_tuple().exponent) > 24:
        raise ValueError("数据中存在非有限数或超出范围的数。")
    return n


def _str(value) -> str:
    if isinstance(value, (dict, list)):
        raise ValueError("表格需要扁平字段，请先展开嵌套数据。")
    return "" if value is None else str(value).strip()


_DATE = ("时间", "日期", "年份", "年月", "年", "月份", "date", "year", "month", "time", "period")
_NAME = ("指标", "名称", "标题", "title", "name", "indicator", "metric")
_UNIT = ("单位", "unit")
_VALUE = ("数值", "值", "value", "数量")
_SOURCE = ("来源", "source", "数据来源")
_LINK = ("链接", "url", "link", "来源链接")
_REGION = ("地区", "区域", "城市", "region", "city")
_CREDIT = ("来源与许可", "credit", "许可")
_META = set(_DATE + _NAME + _UNIT + _VALUE + _SOURCE + _LINK + _REGION + _CREDIT)


def _observations(row: dict, filename: str):
    items = {str(k).casefold().strip(): _str(v) for k, v in row.items()}
    if None in row or len(items) != len(row):
        raise ValueError("列数不一致或字段名重复。")

    def field(keys):
        return next((items[k] for k in keys if items.get(k)), "")

    when = _period(field(_DATE))
    source = field(_SOURCE) or filename
    common = dict(date=when, unit=field(_UNIT), source=source,
                  link=_link(field(_LINK)), credit=field(_CREDIT))
    prefix = field(_REGION)
    if any(k in items for k in _VALUE):
        title = field(_NAME) or ("数量" if "数量" in items else "数值")
        yield Record(title=" ".join(filter(None, (prefix, title))), value=_number(field(_VALUE)), **common)
        return
    # 宽表（例如 年份 / 产量 / 销量）：数值列各成一个指标，文字列不画成曲线。
    found = False
    for key in row:
        norm = str(key).casefold().strip()
        if norm in _META:
            continue
        try:
            value = _number(items[norm])
        except ValueError:
            continue
        found = True
        title = " ".join(filter(None, (prefix, field(_NAME), str(key).strip())))
        yield Record(title=title, value=value, **common)
    if not found:
        raise ValueError("缺少数值列。示例：时间,指标,数值,单位,来源。")


def _bank_row(year, value) -> Record:
    return Record(_period(str(year)), "中国总人口", _WB, _WB_LINK,
                  _number(str(value)), "人", credit=_WB_CREDIT)


def _bank(obj, label: str) -> Edition:
    meta, raw = obj
    if not isinstance(raw, list) or meta.get("pages") != 1:
        raise ValueError("未取得完整年度序列。")
    rows = []
    for r in raw:
        if (not isinstance(r, dict) or not isinstance(r.get("indicator"), dict)
                or r["indicator"].get("id") != "SP.POP.TOTL" or r.get("countryiso3code") != "CHN"):
            raise ValueError("需要中国总人口 SP.POP.TOTL 序列。")
        if r.get("value") is not None:
            rows.append(_bank_row(r.get("date"), r["value"]))
    if len(rows) > MAX_ROWS or not rows or len({r.date for r in rows}) != len(rows):
        raise ValueError("年度序列缺失或重复。")
    if label == "本地文件":
        rows = [replace(r, source="本地导入 · 世界银行格式", credit="本地文件 · 未核实来源") for r in rows]
    stamp = str(meta.get("lastupdated") or "")
    caption = f"世行 · {stamp} 版" if stamp else "世行 · 中国总人口"
    return Edition("data", label, caption, tuple(sorted(rows, key=lambda r: r.date)))


def parse_data(raw: bytes, name: str, *, official: bool = False) -> Edition:
    _bounded(raw)
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeError:
        raise ValueError("请将表格另存为 UTF-8 后重试。") from None
    if name.lower().endswith(".json") or official:
        try:
            items = json.loads(text, parse_float=Decimal)
        except (ValueError, RecursionError, InvalidOperation):
            raise ValueError("JSON 格式有误，需要对象数组。") from None
        if not isinstance(items, list):
            raise ValueError("JSON 需要一组记录，如 [{…}, {…}]。")
        if len(items) == 2 and isinstance(items[0], dict) and isinstance(items[1], list):
            return _bank(items, "在线采集" if official else "本地文件")
        if official:
            raise ValueError("数据源没有返回预期的年度序列。")
    else:
        items = csv.DictReader(io.StringIO(text, newline=""), strict=True)
        try:
            names = items.fieldnames or []
        except csv.Error:
            raise ValueError("文件表头无效，请检查 CSV 分隔与引号。") from None
        if len(set(names)) != len(names) or any(not n.strip() for n in names):
            raise ValueError("字段名为空或重复，请检查首行。")
    rows, used = [], set()
    idx = 0
    try:
        for idx, row in enumerate(items, 1):
            if not isinstance(row, dict):
                raise ValueError("每条记录应为对象。")
            for obs in _observations(row, name):
                if len(rows) >= MAX_ROWS:
                    raise ValueError("超过 5,000 条，请分批导入。")
                if (obs.group, obs.date) in used:
                    raise ValueError("同来源、指标和单位下时间重复，请补地区或区分指标。")
                used.add((obs.group, obs.date))
                rows.append(obs)
    except (csv.Error, ValueError) as exc:
        raise ValueError(f"第 {idx or 1} 条：{exc}") from None
    if not rows:
        raise ValueError("没有数据行，请检查表头及内容。")
    return Edition("data", "本地文件", name, tuple(sorted(rows, key=lambda r: r.date)))


class _Plain(HTMLParser):
    def __init__(self):
        super().__init__()
        self.out = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.hidden += 1
        elif tag in ("p", "br", "li", "div", "section", "tr"):
            self.out.append(" ")

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.hidden = max(0, self.hidden - 1)
        elif tag in ("p", "li", "div", "section", "tr"):
            self.out.append(" ")

    def handle_data(self, data):
        if not self.hidden:
            self.out.append(data)


def _plain(text: str) -> str:
    reader = _Plain()
    reader.feed(text)
    reader.close()
    return " ".join("".join(reader.out).split())


def _published(text: str) -> str:
    if not text:
        return ""
    try:
        try:
            parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            parsed = parsedate_to_datetime(text)
        if parsed.tzinfo is not None:
            parsed = parsed.astimezone(_ZONE)
        return parsed.strftime("%Y-%m-%d" if len(text) == 10 else "%Y-%m-%d %H:%M")
    except (ValueError, TypeError, OverflowError):
        return ""


def _text(node, *names):
    for name in names:
        child = node.find("{*}" + name)
        if child is not None:
            return "".join(child.itertext()).strip()
    return ""


def parse_news(raw: bytes, name: str, *, official: bool = False) -> Edition:
    _bounded(raw)
    parser = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False, huge_tree=False)
    try:
        root = etree.fromstring(raw, parser)
    except (etree.XMLSyntaxError, ValueError):
        raise ValueError("订阅文件无法解析，请选择 RSS 或 Atom 格式的 XML。") from None
    if root.getroottree().docinfo.doctype:
        raise ValueError("不接受带文档类型声明的订阅文件。")
    is_atom = etree.QName(root).localname == "feed"
    channel = root if is_atom else root.find("{*}channel")
    if channel is None:
        raise ValueError("没有找到 RSS 频道或 Atom 订阅。")
    channel_name = _HK if official else _text(channel, "title") or name
    entries = channel.findall("{*}entry" if is_atom else "{*}item")
    if len(entries) > MAX_ROWS:
        raise ValueError("超过 5,000 条，请分批导入。")
    rows = []
    for entry in entries:
        title = _plain(_text(entry, "title"))
        if not title:
            continue
        link = _text(entry, "link")
        if is_atom:
            link = next((node.get("href", "") for node in entry.findall("{*}link")
                         if node.get("rel", "alternate") == "alternate"), "")
        published = _published(_text(entry, "pubDate", "published", "updated", "date"))
        summary = _plain(_text(entry, "description", "summary", "content", "encoded"))
        source = channel_name if official else _text(entry, "source") or channel_name
        rows.append(Record(published, title, source, _link(link), summary=summary,
                           credit=_HK_CREDIT if official else ""))
    if not rows:
        raise ValueError("订阅中没有带标题的新闻。")
    unique = {}
    for row in sorted(rows, key=lambda r: r.date, reverse=True):
        key = urldefrag(row.link).url if row.link else (row.source, row.date, row.title)
        unique.setdefault(key, row)
    return Edition("news", "在线采集" if official else "本地文件", channel_name,
                   tuple(unique.values()), len(rows) - len(unique))


def read_file(kind: str, path: Path) -> Edition:
    if str(path).startswith(("\\\\", "//")):
        raise ValueError("请选择本机文件。")
    extensions = {"data": (".csv", ".json"), "news": (".xml", ".rss", ".atom")}
    if path.suffix.lower() not in extensions.get(kind, ()):
        raise ValueError("数据支持 CSV、JSON；新闻支持 RSS、Atom 或 XML。")
    if not path.is_file():
        raise ValueError("文件不可用，请重新选择。")
    with path.open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    return parse_data(raw, path.name) if kind == "data" else parse_news(raw, path.name)


def fetch_official(kind: str) -> Edition:
    """只读官方发布接口；不使用站点配置、Cookie、代理、重试和重定向。"""
    if kind not in _FEEDS:
        raise ValueError("只支持预设公开来源。")
    host, route = _FEEDS[kind]
    conn = HTTPSConnection(host, timeout=8)
    try:
        conn.request("GET", route, headers={"User-Agent": "Xunju-Desktop/1.0", "Accept-Encoding": "identity"})
        response = conn.getresponse()
        if response.status != 200:
            raise ValueError(f"来源返回 HTTP {response.status}，没有跳转或重试。")
        raw = response.read(MAX_BYTES + 1)
    except (HTTPException, OSError):
        raise ValueError("暂时连不上公开来源，可稍后重试或导入本地文件。") from None
    finally:
        conn.close()
    if kind == "data":
        return parse_data(raw, "population.json", official=True)
    return parse_news(raw, "general_zh.xml", official=True)


def export_csv(path: Path, rows: Sequence[Record]) -> int:
    return export_rows(path, [r.fields() for r in rows])


# 公开离线教学快照。来源、时间和授权与每条记录一起展示，新闻示例为虚构。
_POPULATION = (
    1337705000, 1345035000, 1354190000, 1363240000, 1371860000, 1379860000,
    1387790000, 1396215000, 1402760000, 1407745000, 1411100000, 1412360000,
    1412175000, 1410710000, 1408975000, 1406585000,
)
_BRIEF = (
    ("15:40", "工业设计室开放预约", "本周新增三维扫描、逆向建模和检测工位。可分别预约基础练习和项目实训。"),
    ("14:20", "智能制造实训周公布课表", "实训分为三个模块：从产品拆解到零件建模，最后对照图纸检验尺寸偏差。"),
    ("12:05", "机加工车间试行刀具共享", "不同小组可按刀具编号查找加工记录，归还时同步更新刀具磨损情况。"),
    ("10:30", "模具工坊招募学生助教", "本期助教将带小组检查注塑模具的冷却水路，并协助记录常见试模问题。"),
    ("09:15", "图书馆新增开放数据课程", "从一份公开统计表开始，学习单位换算、缺失值处理和新闻来源核对。"),
    ("08:00", "工业设计展今日开放", "现场展出三十组概念模型与制造工艺样件，参观者可从材料选择和可维护性两个方向比较设计。"),
)


def sample(kind: str) -> Edition:
    if kind == "data":
        rows = tuple(_bank_row(y, v) for y, v in enumerate(_POPULATION, 2010))
        return Edition(kind, "演示快照", "世界银行 · 中国总人口", rows)
    if kind != "news":
        raise ValueError("请选择数据或新闻。")
    entries = "".join(
        f"<item><title>{title}</title><pubDate>2026-05-08T{t}:00+08:00</pubDate>"
        f"<description>{body}</description><link>https://example.invalid/news/{i % len(_BRIEF)}</link></item>"
        for i, (t, title, body) in enumerate(_BRIEF + (_BRIEF[0],))
    )
    raw = "<rss><channel><title>校园快讯（演示）</title>" + entries + "</channel></rss>"
    return replace(parse_news(raw.encode(), "demo.xml"), label="虚构演示", name="校园快讯 · 订阅示例")
