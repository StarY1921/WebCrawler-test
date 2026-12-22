"""Bounded natural-language acquisition. Models never select arbitrary endpoints."""
import json
import re
from contextlib import nullcontext
from dataclasses import replace
from urllib.parse import urlencode

from . import missions as m
from .autodetect import fetch_page
from .config_io import _atomic_write
from .desk_ai import make_request, run_request
from .discovery import Edition, Record
from .secret_store import protect, unprotect, _DPAPI_PREFIX
from .url_plan import split_request

SOURCES = {"github": "GitHub", "news": "Bing 新闻", "web": "Brave Search"}
PROMPT = ('将采集需求转成一个 JSON 对象，只输出 JSON。source 选 github（开源仓库）、news（新闻）或 web（网页）。'
          'query 为精炼搜索词，fields 为原始网页需要的字段，用中文空格分隔。不得生成网址。')


def profile(home, msg, local=None):
    path = home / "settings.models.json"
    mode = msg.get("mode")
    if mode not in ("local", "cloud", "web"):
        raise ValueError("请选择本机或外部服务。")
    data = json.loads(path.read_text("utf8")) if path.exists() else {}
    item = data.get(mode) or (local.defaults if mode == "local" and local else {})
    if msg["op"] == "model":
        return dict(endpoint=item.get("endpoint", ""), model=item.get("model", ""), saved=bool(item.get("key")))
    if msg["op"] == "configure":
        key = msg.get("key", "")
        req = make_request(mode, msg["endpoint"], msg["model"], key, test=True) if mode != "web" else None
        encrypted = protect(req.key if req else key.strip())
        if encrypted and not encrypted.startswith(_DPAPI_PREFIX):
            raise ValueError("Windows 加密不可用，未保存密钥。")
        data[mode] = dict(endpoint=req.endpoint, model=req.model, key=encrypted) if req else dict(key=encrypted)
        _atomic_write(path, json.dumps(data))
        return {}
    if not item:
        raise ValueError("请先配置模型。")
    if mode == "web":
        if msg.get("webApproved") is not True:
            raise ValueError("请确认本次联网搜索。")
        return unprotect(item["key"])
    if mode == "cloud" and msg.get("approved") is not True:
        raise ValueError("请确认本次外部调用。")
    return dict(profile=mode, endpoint=item["endpoint"], model=item["model"], key=unprotect(item["key"]))


def plan(text, config, local=None, progress=None):
    if not 0 < len(text.strip()) <= 2560:
        raise ValueError("请输入网址或需求。")
    url, prompt = split_request("", text)
    if url:
        url = m.checked_url(url)
    source = "github" if re.search("github|开源项目", prompt, re.I) else "news" if re.search("新闻|资讯", prompt) else "web"
    query = re.sub(r"^(帮我|请|搜一下|搜索|找一下|收集|查找|找|采集|关于|\s)+", "", prompt)
    if source == "github":
        query = re.sub(r"github|开源项目", "", query, flags=re.I).strip() or "stars:>100"
    fields = prompt
    if config and prompt:
        req = make_request(**config, test=True)
        with local.use(req, progress) if local else nullcontext():
            result = run_request(replace(req, text=prompt[:512], test=False, planner=True), approved=True)
        try:
            obj = json.loads(result.strip().removeprefix("\x60\x60\x60json").strip("\x60\n "))
            if obj["source"] in SOURCES:
                source = obj["source"]
            if isinstance(obj.get("query"), str) and obj["query"].strip():
                query = obj["query"].strip()
            if isinstance(obj.get("fields"), str) and obj["fields"].strip():
                fields = obj["fields"][:200]
        except (KeyError, ValueError, TypeError):
            raise ValueError("模型未返回有效计划，请调整需求或切换自动模式。") from None
    if url:
        return {"source": "page", "url": url, "fields": fields}
    if not query:
        raise ValueError("请补充要搜索的主题。")
    return {"source": source, "query": query[:180]}


def web_search(query, key):
    import requests
    if not key:
        raise ValueError("请先保存 Brave Search 密钥。")
    with requests.Session() as session:
        session.trust_env = False
        response = session.get("https://api.search.brave.com/res/v1/web/search",
                               params={"q": query, "count": 15}, timeout=15, allow_redirects=False,
                               headers={"X-Subscription-Token": key, "Accept": "application/json"})
        if response.status_code != 200:
            raise ValueError(f"网页搜索失败，HTTP {response.status_code}。请核对订阅和额度。")
        items = response.json().get("web", {}).get("results", [])
    rows = tuple(Record("", item["title"], "Brave Search", item["url"],
                        summary=item.get("description", "")) for item in items if item.get("title") and item.get("url"))
    if not rows:
        raise ValueError("未找到网页，请修改搜索词。")
    return Edition("news", "Brave Search", query, rows), None


def results(source, query):
    if source not in ("news", "github"):
        raise ValueError("不支持的来源。")
    if source == "github":
        url = "https://api.github.com/search/repositories?" + urlencode(dict(q=query, sort="stars", per_page=25))
    else:
        url = "https://www.bing.com/news/search?" + urlencode(dict(q=query, format="rss"))
    html, _ = fetch_page(url)
    if len(html) > 2_000_000:
        raise ValueError("结果过大，请缩小范围。")
    if source == "github":
        rows = [Record(r.get("updated_at", "")[:10], r["full_name"], "GitHub", r["html_url"],
                       summary=f"★ {r['stargazers_count']}　{r.get('description') or ''}")
                for r in json.loads(html).get("items", [])]
    else:
        from lxml import etree
        root = etree.fromstring(html.encode(), etree.XMLParser(resolve_entities=False, no_network=True, recover=True))
        rows = []
        for item in root.iter("item") if root is not None else []:
            link = item.findtext("link") or ""
            title = item.findtext("title")
            if title and link.startswith(("http://", "https://")):
                rows.append(Record(item.findtext("pubDate") or "", title, item.findtext("source") or SOURCES[source],
                                   link, summary=item.findtext("description") or ""))
    if not rows:
        raise ValueError("未找到可用结果。可换关键词，或在浏览器中选择公开列表页。")
    unique = tuple({r.link: r for r in rows}.values())
    return Edition("news", SOURCES[source], query, unique, len(rows)-len(unique)), dict(url=url, search=source, query=query)


def article(url, render=False):
    from .parser import make_soup
    from .readable import extract_text
    from urllib.parse import urlsplit

    url = m.checked_url(url)
    html, final = fetch_page(url, render=render)
    if len(html) > 2_000_000 or urlsplit(m.checked_url(final)).netloc.lower() != urlsplit(url).netloc.lower():
        raise ValueError("网页过大或来源已改变。")
    soup = make_soup(html)
    title = soup.title.get_text(strip=True) if soup.title else url
    body = extract_text(soup)
    if not body:
        raise ValueError("未提取到正文，请检查网址或开启动态渲染。")
    row = Record("", title, urlsplit(url).hostname, final, summary=body[:12000])
    return Edition("news", "网页正文", title[:120], (row,)), dict(url=url, article=True, render=render)


def explore(home, msg, progress, local=None):
    mode = msg.get("mode", "auto")
    text = msg["demand"]
    urls = msg.get("urls", [])
    if not isinstance(urls, list) or len(urls) > 8:
        raise ValueError("一次最多采集 8 个标签。")
    config = None if mode == "auto" else profile(home, msg, local)
    spec = plan((urls[0]+" " if urls else "") + text, config, local, progress)
    progress("extract")
    if spec["source"] != "page":
        if spec["source"] == "web" and msg.get("webApproved") is True:
            ed, recipe = web_search(spec["query"], profile(home, dict(msg, mode="web")))
        else:
            if spec["source"] == "web":
                spec["source"] = "news"
            ed, recipe = results(spec["source"], spec["query"])
        progress("dedup")
        return ed, recipe, SOURCES[spec["source"]] + " · " + spec["query"]
    body_only = bool(re.search("提取正文|提取全文|整篇文章|文章内容", text))
    if len(urls) < 2 and body_only:
        ed, recipe = article(spec["url"], msg.get("render") is True)
        progress("dedup")
        return ed, recipe, "网页正文 · 最多 12000 字"
    if len(urls) < 2:
        return m.trial(spec["url"], spec["fields"], pages=msg.get("pages", 1),
                       render=msg.get("render") is True, on_dedup=lambda: progress("dedup"))
    rows, failed = [], 0
    for url in dict.fromkeys(urls):
        try:
            if body_only:
                ed, _ = article(url, msg.get("render") is True)
            else:
                ed, _, _ = m.trial(m.checked_url(url), spec["fields"], render=msg.get("render") is True)
            rows.extend(ed.rows)
        except Exception:
            failed += 1
    if not rows:
        raise ValueError("未匹配到列表。请检查网页是否公开，或开启动态渲染。")
    progress("dedup")
    unique = tuple({r.link or r.title: r for r in rows}.values())
    return Edition("news", "多页汇总", text[:80] or "标签页汇总", unique, len(rows)-len(unique)), None, f"合并 {len(urls)} 个标签 · {failed} 个失败"
