"""临时浏览历史与地址分类。纯本地，不解析 DNS、抓页、写入历史文件。"""
from __future__ import annotations

from dataclasses import dataclass, field
from ipaddress import ip_address
import re
from urllib.parse import urlsplit

from .discovery import Edition, Record


def destination(text: str) -> str:
    """仅用户主动提交的、形如公网网址的完整 HTTP(S) 交给系统浏览器。"""
    text = text.strip()
    if not text:
        return "home"
    if not re.match(r"(?i)^(?:[a-z][\w+.-]*:|www\.|[/\\])", text):
        return "search"
    if (not re.match(r"(?i)^https?://", text) or len(text) > 4096
            or re.search(r"[\s\\\x00-\x1f\x7f-\x9f\u200b-\u200f\u202a-\u202e\u2066-\u2069]", text)):
        return "blocked"
    try:
        url = urlsplit(text)
        if (not url.hostname or "@" in url.netloc or "%" in url.netloc
                or url.netloc.endswith(":") or url.port == 0):
            return "blocked"
        host = url.hostname.encode("idna").decode("ascii").lower().removesuffix(".")
    except (UnicodeError, ValueError):
        return "blocked"
    try:
        ip = ip_address(host)
    except ValueError:
        parts = host.split(".")
        if (len(parts) < 2 or len(host) > 253 or len(parts[-1]) < 2
                or parts[-1] in {"localhost","local","internal","invalid","localdomain",
                                 "test","example","lan","home","corp","onion","arpa"}
                or not re.fullmatch(r"(?:[a-z]+|xn--[a-z0-9-]+)", parts[-1])
                or not all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", p) for p in parts)):
            return "blocked"
    else:
        if not ip.is_global or ip.is_multicast or ip.is_reserved:
            return "blocked"
    return "external"


@dataclass
class Visit:
    """一个历史节点保存不可变资料快照引用和用户位置，不保留隐藏控件。"""
    kind: str = "home"
    query: str = ""
    editions: tuple[Edition, ...] = ()
    selected: Record | None = None
    index: int = 0
    first: int = 0
    scope: str = ""
    scroll: float = 0.
    anchor: str = ""
    offset: int = 0
    filter_text: str = ""
    span: int = 0
    category: str = "all"
    audience: str = "all"   # 本次快照：全部、已载、仅演示
    shelf_start: int = 0     # 首页资料翻页独立于检索结果游标

    @classmethod
    def document(cls, edition, row=None):
        return cls(edition.kind, editions=(edition,), selected=row, scope=row.group if row else "")

    @property
    def address(self):
        if not self.editions or self.kind not in ("data", "news"):
            return self.query
        text = self.editions[0].name
        if self.selected:
            text = self.selected.date if self.kind == "data" else self.selected.title
            if self.kind == "data" and len(self.editions[0].groups)>1:
                text = f"{self.selected.title} {self.selected.date}"
        # 导入资料里的标题和文件名不是用户提交的网址。
        text = " ".join(text.split())[:512]
        return text if destination(text)=="search" else ("数据" if self.kind=="data" else "新闻")

    def matches(self):
        terms = self.query.casefold().split()
        for ed in self.editions:
            for row in reversed(ed.rows) if ed.kind == "data" else ed.rows:
                if row.matches(terms):
                    yield ed, row


@dataclass
class Trail:
    """每标签独立，后退再导航时放弃旧的前进分支。"""
    nodes: list[Visit] = field(default_factory=lambda: [Visit()])
    cursor: int = 0
    limit: int = 24

    @property
    def current(self):
        return self.nodes[self.cursor]

    def can(self, delta):
        return 0 <= self.cursor + delta < len(self.nodes)

    def step(self, delta):
        if self.can(delta):
            self.cursor += delta
            return True
        return False

    def push(self, visit):
        self.nodes[self.cursor+1:] = [visit]
        if len(self.nodes) > self.limit:
            self.nodes.pop(0)
        self.cursor = len(self.nodes) - 1
