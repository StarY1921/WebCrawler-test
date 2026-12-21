"""研究专题。显式收录的本地快照、首屏复查、证据检索与离线报告。"""
from __future__ import annotations

import json
import re
import sqlite3
import time
from collections import Counter, defaultdict
from contextlib import closing
from dataclasses import asdict, dataclass, replace
from datetime import datetime
from decimal import Decimal
from html import escape
from pathlib import Path
from urllib.parse import urlsplit

from .autodetect import fetch_page
from .capture_import import parse_table
from .desk_ai import make_request
from .discovery import Edition, Record, MAX_ROWS
from .navigation import destination
from .parser import extract_items, find_next_url, make_soup
from .quick_site import site_config_from_dict
from .reading import is_demo
from .research import _clean, _record, _url
from .url_plan import discover, split_request


@dataclass(frozen=True)
class Document:
    key: int
    topic: str
    edition: Edition
    previous: Edition | None
    recipe: dict
    position: dict
    checked: str


def encode(ed):
    if is_demo(ed) or not 0 < len(ed.rows) <= MAX_ROWS:
        raise ValueError("请收录真实资料，每份最多 5000 条。")
    data = dict(kind=ed.kind, label=_clean(ed.label), name=_clean(ed.name),
                rows=[asdict(_record(r)) for r in ed.rows], removed=ed.removed)
    raw = json.dumps(data, ensure_ascii=False, default=str)
    if len(raw.encode()) > 4 * 1024**2:
        raise ValueError("整理后超过 4 MiB，请拆分资料。")
    return raw


def decode(raw):
    data = json.loads(raw)
    records = []
    for item in data.pop("rows"):
        if item["value"] is not None:
            item["value"] = Decimal(item["value"])
        records.append(_record(Record(**item)))
    return Edition(rows=tuple(records), **data)


def topic_name(topic):
    topic = _clean(topic)
    if not 1 <= len(topic) <= 80:
        raise ValueError("请输入 1 至 80 字的专题名或研究目标。")
    return topic


class Library:
    """每个来源只保留当前和上次不同的快照。读取空库不创建文件。"""
    def __init__(self, path):
        self.path = Path(path)

    def _db(self):
        if (str(self.path.absolute()).startswith(("\\\\", "//")) or self.path.is_symlink()
                or self.path.parent.is_symlink()):
            raise ValueError("专题只支持本机普通目录。")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.path, timeout=2)
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("""CREATE TABLE IF NOT EXISTS docs (
            id INTEGER PRIMARY KEY AUTOINCREMENT, topic TEXT, identity TEXT, name TEXT,
            current TEXT, previous TEXT, recipe TEXT, position TEXT, checked TEXT,
            UNIQUE(topic, identity))""")
        return db

    def list(self):
        if not self.path.exists():
            return []
        with closing(self._db()) as db:
            return db.execute("SELECT id,topic,name,checked FROM docs ORDER BY checked DESC,id DESC").fetchall()

    def get(self, key):
        with closing(self._db()) as db:
            row = db.execute("SELECT topic,current,previous,recipe,position,checked FROM docs WHERE id=?",
                             (key,)).fetchone()
        if not row:
            raise ValueError("资料已移出，请刷新。")
        topic, raw, prev, recipe, pos, checked = row
        return Document(key, topic, decode(raw), decode(prev) if prev else None,
                        json.loads(recipe), json.loads(pos), checked)

    def documents(self, topic):
        return [self.get(k) for k, group, _, _ in self.list() if topic == group]

    def save(self, topic, edition, recipe=None, position=None):
        return self.batch(topic, [(edition, recipe, position)])[0]

    def batch(self, topic, entries):
        topic = topic_name(topic)
        keys = []
        with closing(self._db()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            for ed, recipe, pos in entries:
                raw = encode(ed)
                recipe = recipe or {}
                identity = ("url:" + checked_url(recipe["url"]) if recipe else
                            json.dumps((ed.kind, ed.label, ed.name)))
                old = db.execute("SELECT id FROM docs WHERE topic=? AND identity=?", (topic, identity)).fetchone()
                if old:
                    key = old[0]
                    self._replace(db, key, raw, ed.name, pos, recipe)
                else:
                    if db.execute("SELECT count(*) FROM docs WHERE topic=?", (topic,)).fetchone()[0] >= 12:
                        raise ValueError("每个专题最多 12 份资料，请另建专题。")
                    key = db.execute("""INSERT INTO docs(topic,identity,name,current,recipe,position,checked)
                        VALUES(?,?,?,?,?,?,?)""", (topic, identity, ed.name, raw, json.dumps(recipe),
                                                   json.dumps(pos or {}), self._now())).lastrowid
                if key in keys:
                    raise ValueError("有同名来源，请分别另存到不同专题。")
                keys.append(key)
        return keys

    @staticmethod
    def _now():
        return datetime.now().isoformat(timespec="seconds", sep=" ")

    def _replace(self, db, key, raw, name, pos=None, recipe=None):
        cur = db.execute("""UPDATE docs SET previous=CASE WHEN current<>? THEN current ELSE previous END,
            position=COALESCE(?,CASE WHEN current<>? THEN '{}' ELSE position END),
            recipe=COALESCE(?,recipe),current=?,name=?,checked=? WHERE id=?""",
                         (raw, json.dumps(pos) if pos is not None else None, raw,
                          json.dumps(recipe) if recipe is not None else None, raw, name, self._now(), key))
        if not cur.rowcount:
            raise ValueError("资料已移出。")

    def update(self, key, edition):
        with closing(self._db()) as db, db:
            self._replace(db, key, encode(edition), edition.name)

    def remove(self, key):
        with closing(self._db()) as db, db:
            db.execute("DELETE FROM docs WHERE id=?", (key,))


def checked_url(url):
    address, _ = split_request(url, "")
    if destination(address) != "external" or _url(address) != address:
        raise ValueError("请使用不带凭据、签名或片段的公开列表网址。")
    return address


def _web_edition(rows, recipe):
    host = urlsplit(recipe["url"]).hostname
    items = []
    for row in rows:
        data = {k: v for k, v in row.items() if not k.startswith("_")}
        if not any(data.values()):
            continue
        if not any(data.get(k) for k in ("title", "text", "summary")):
            data["title"] = data.get("link") or str(data.get("sku") or host)
        data["source"] = data.get("source") or host
        extra = [f"{k}：{data[k]}" for k in ("stock", "location", "sku", "image") if data.get(k)]
        if extra:
            data["summary"] = "\n".join([str(data.get("summary") or data.get("text") or ""), *extra])
        items.append(data)
    if not items:
        raise ValueError("规则未命中，保留上次结果。请重新试跑。")
    raw = json.dumps(items, ensure_ascii=False).encode()
    return parse_table(raw, host + ".json")


def _collect(recipe, first=None):
    """Use the same bounded, same-origin pagination for collection and monitoring."""
    url = checked_url(recipe["url"])
    base = urlsplit(url)
    pages = recipe.get("pages", 1)
    if type(pages) is not int or not 1 <= pages <= 10:
        raise ValueError("请选择 1 至 10 页。")
    rule = dict(name="复查", start_urls=[url], list=recipe["listing"],
                max_pages=pages, output="data/watch", respect_robots=True)
    if recipe.get("next"):
        rule["next"] = {"selector": recipe["next"], "attr": "href"}
    site = site_config_from_dict("watch", rule)
    seen, rows = set(), []
    current = url
    limit = recipe["limit"] or MAX_ROWS
    while current and len(seen) < pages and current not in seen:
        current = checked_url(current)
        seen.add(current)
        if first and len(seen) == 1:
            rows.extend(first.records)
            current = first.next_url
        else:
            if len(seen) > 1:
                time.sleep(1)
            html, final = fetch_page(current, render=recipe.get("render") is True)
            dest = urlsplit(final)
            if len(html) > 2_000_000 or (dest.scheme, dest.netloc) != (base.scheme, base.netloc):
                raise ValueError("页面过大或来源已改变，请重新试跑。")
            soup = make_soup(html)
            records = [r for r in extract_items(soup, site, final) if any(r.values())]
            if not records:
                raise ValueError("页面没有匹配记录，保留上次结果。")
            rows.extend(records)
            current = find_next_url(soup, final, site.next_rule) if site.next_rule else ""
        if len(rows) >= limit or len(seen) == pages or not current:
            break
        dest = urlsplit(current)
        if (dest.scheme, dest.netloc) != (base.scheme, base.netloc):
            raise ValueError("下一页超出原站范围，请重新选择页数。")
    return rows[:limit], len(seen)


def trial(address, request, *, on_extract=None, on_dedup=None, pages=1, render=False):
    url, prompt = split_request(address, request)
    draft = discover(checked_url(url), prompt, set(), render=render, on_extract=on_extract)
    recipe = dict(url=url, listing=draft.listing, limit=draft.plan.limit, pages=pages, render=render)
    if draft.plan.site.next_rule and pages > 1:
        recipe["next"] = draft.plan.site.next_rule.selector
    rows, count = _collect(recipe, draft)
    if on_dedup:
        on_dedup()
    ed = _web_edition(rows, recipe)
    note = f"已读取 {count} 页 · {draft.listing['container']} · " + "、".join(draft.fill)
    return ed, recipe, note + (" · " + draft.warning if draft.warning else "")


def refresh(doc):
    if doc.recipe.get("article"):
        from .orbit import article
        return article(doc.recipe["url"], doc.recipe.get("render") is True)[0]
    if doc.recipe.get("search"):
        from .orbit import results
        return results(doc.recipe["search"], doc.recipe["query"])[0]
    rows, _ = _collect(doc.recipe)
    return _web_edition(rows, doc.recipe)


def describe(r):
    return f"{r.value} {r.unit}" if r.value is not None else " ".join(r.summary.split())


def changes(before, after):
    """链接优先。重复标识先抵消完全相同的行，剩余行逐项比较。"""
    if not before:
        return []
    def groups(ed):
        result = defaultdict(list)
        for row in ed.rows:
            identity = (row.group, row.date) if row.value is not None else (row.link or row.title,)
            result[identity].append(row)
        return result
    old, new = groups(before), groups(after)
    result = []
    for identity in dict.fromkeys([*old, *new]):
        a, b = old[identity], new[identity]
        left, right = Counter(a), Counter(b)
        a, b = list((left - right).elements()), list((right - left).elements())
        for x, y in zip(a, b):
            result.append(f"变更  {x.title} {x.date} {describe(x)[:160]} → {y.title} {y.date} {describe(y)[:160]}")
        result.extend(f"新增  {r.title} {describe(r)[:100]}" for r in b[len(a):])
        result.extend(f"移出  {r.title} {describe(r)[:100]}" for r in a[len(b):])
    return result


@dataclass(frozen=True)
class Hit:
    doc: Document
    index: int

    @property
    def row(self):
        return self.doc.edition.rows[self.index]

    @property
    def source(self):
        return f"{self.doc.edition.name} · 第 {self.index+1} 条 · {self.row.source}"


def retrieve(documents, query="", limit=24):
    """同一专题内按相关性排序，先各取一条，避免大文件淹没其它来源。"""
    terms = query.casefold().split()
    buckets = []
    for doc in documents:
        scores = []
        for i, r in enumerate(doc.edition.rows):
            if r.matches(terms):
                scores.append((sum(t in r.title.casefold() for t in terms), i))
        if scores:
            scores.sort(key=lambda pair: -pair[0])
            buckets.append([Hit(doc, i) for _, i in scores[:limit]])
    return [group[i] for i in range(limit) for group in buckets if i < len(group)][:limit]


def research_request(profile, endpoint, model, key, question, hits):
    if not 1 <= len(hits) <= 8:
        raise ValueError("请先选取 1–8 条证据。")
    base = make_request(profile, endpoint, model, key, question=question, record=hits[0].row)
    texts, citations = [], []
    for i, hit in enumerate(hits, 1):
        r = hit.row
        snippet = " ".join(f"{r.date[:32]} {r.title[:100]} {describe(r)[:260]}".split())
        snippet = re.sub(r"https?://\S+", "（链接略）", snippet, flags=re.I)
        texts.append(f"[{i}] {snippet}")
        citations.append(f"[{i}] {hit.source} · {r.title[:70]}")
    return replace(base, text="问题：" + question.strip() + "\n" + "\n".join(texts),
                   citation="\n".join(citations), multi=True)


def valid_answer(text, count):
    lines = [line for line in text.splitlines() if line.strip()]
    for line in lines:
        refs = re.findall(r"\[(\d+)\]", line)
        if not refs or any(len(n) > 2 or n.startswith("0") or not 1 <= int(n) <= count for n in refs):
            return False
    return bool(lines)


def report(path, topic, hits, answer, question=""):
    """只导出界面已预览的证据集，不引用外部脚本或图片。"""
    if not hits:
        raise ValueError("专题中暂无匹配的证据。")
    if path.suffix.lower() != ".html" or path.is_symlink() or ":" in path.name or str(path).startswith(("//", "\\\\")):
        raise ValueError("请另选本机的新 HTML 文件。")
    groups = defaultdict(int)
    for hit in hits:
        groups[hit.doc.key] += 1
    if answer and not valid_answer(answer, len(hits)):
        raise ValueError("请先核对回答中的证据编号。")
    lines = ["""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>星 STARRY · 研究简报</title><style>body{font:16px/1.7 system-ui;color:#192329;max-width:840px;
padding:5%;margin:auto}header{color:#bb402c;font-weight:bold;letter-spacing:2px}
article{padding:1em 0;border-top:1px solid #ddd;break-inside:avoid}small{color:#526170}
div{height:7px;background:#cb4836;margin:4px 0 12px}p,article{overflow-wrap:anywhere}
a{color:#b23924}h1{line-height:1.3}</style><header>星 STARRY　/　研究简报</header>""",
             "<h1>" + escape(topic) + "</h1>",
             f"<small>{Library._now()}　·　{len(groups)} 份资料　·　{len(hits)} 条入选记录</small>",
             "<h2>证据分布</h2>"]
    for key, n in groups.items():
        doc = next(h.doc for h in hits if h.doc.key == key)
        lines.append(f"{escape(doc.edition.name)}　{n} 条<div style='width:{n/max(groups.values()):.1%}'></div>")
        if doc.previous:
            diff = changes(doc.previous, doc.edition)
            lines.append(f"<small>与上份不同快照比较，共 {len(diff)} 项变化</small>")

    if answer:
        lines.append("<h2>AI 草稿 · 请核对原文</h2><p>" + escape(question) + "</p>")
        linked = re.sub(r"\[(\d+)\]", r'<a href="#ref\1">[\1]</a>', escape(answer))
        lines.append("<p>" + linked.replace("\n", "<br>") + "</p>")
    lines.append("<h2>原始证据</h2>")
    for i, hit in enumerate(hits, 1):
        r = hit.row
        link = _url(r.link) or _url(hit.doc.recipe.get("url", ""))
        lines.append(f'<article id="ref{i}"><b>[{i}] {escape(r.title)}</b><p>{escape(describe(r))}</p>'
                     f'<small>{escape(hit.source)}　{escape(r.date)}　{escape(r.credit)}　{escape(link)}</small></article>')
    raw = "\n".join(lines + ["</html>"]).encode()
    if len(raw) > 12 * 1024**2:
        raise ValueError("报告过大，请减少证据。")
    with path.open("xb") as stream:
        stream.write(raw)
