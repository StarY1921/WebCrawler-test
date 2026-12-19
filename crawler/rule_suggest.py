"""解析规则建议：把页面压成 HTML 骨架，交给模型猜选择器，再用真实页面校验。

设计上刻意"不自动应用"：模型给的是候选，真正的判断标准是在当前页面上
命中多少条、字段填充率多少。校验复用爬虫自己的 ``extract_items``，所以
建议结果和正式抓取的行为一致。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

import yaml

from .config import ConfigError, ListRule, NextRule, SiteConfig
from .parser import extract_items, find_next_url, make_soup

# 这些标签对"找列表项"没有帮助，反而占满骨架。
_SKIP_TAGS = {
    "script", "style", "noscript", "svg", "path", "template", "iframe",
    "link", "meta", "head", "br", "hr", "source", "track",
}
_MAX_TEXT = 60
_MAX_DEPTH = 24


@dataclass
class RuleSuggestion:
    """一次规则建议的结果：候选 + 校验数字。"""

    url: str
    container: str = ""
    fields: Dict[str, Dict[str, str]] = field(default_factory=dict)
    next_rule: Optional[Dict[str, str]] = None
    notes: str = ""
    hits: int = 0
    fill: Dict[str, int] = field(default_factory=dict)
    samples: List[Dict[str, Any]] = field(default_factory=list)
    next_url: str = ""
    rejected: List[str] = field(default_factory=list)
    error: str = ""

    @property
    def ok(self) -> bool:
        return not self.error and self.hits > 0


def _classes(node: Any) -> tuple:
    raw = node.get("class") or []
    if isinstance(raw, str):
        return tuple(raw.split())
    return tuple(raw)


def _signature(node: Any) -> tuple:
    return (node.name, _classes(node))


def _short_link(value: Any) -> str:
    text = str(value or "").strip()
    if len(text) > 80:
        text = text[:77] + "..."
    return text.replace('"', "'")


def _describe(node: Any) -> str:
    parts: List[str] = [f"<{node.name}"]
    node_id = node.get("id")
    if node_id:
        parts.append(f' id="{str(node_id)[:40]}"')
    classes = _classes(node)
    if classes:
        parts.append(f' class="{" ".join(classes[:3])}"')
    for name in ("role", "itemprop", "name", "type"):
        value = node.get(name)
        if value:
            parts.append(f' {name}="{str(value)[:24]}"')
    if node.name in ("a", "area") and node.get("href"):
        parts.append(f' href="{_short_link(node.get("href"))}"')
    if node.name in ("img", "video", "audio") and node.get("src"):
        parts.append(f' src="{_short_link(node.get("src"))}"')
    if node.name == "input" and node.get("placeholder"):
        parts.append(f' placeholder="{str(node.get("placeholder"))[:24]}"')
    line = "".join(parts) + ">"
    if not [child for child in node.children if getattr(child, "name", None)]:
        text = " ".join(" ".join(str(item).split()) for item in node.stripped_strings)
        text = " ".join(text.split())
        if text:
            line += f" 「{text[:_MAX_TEXT]}」"
    return line


def outline_html(html: str, *, max_nodes: int = 400, max_chars: int = 12000) -> str:
    """把页面压成只含标签 / id / class / 少量文本的骨架。

    连续重复的兄弟节点只保留第一个，并标注数量——列表页的结构信息保留，
    token 却能降一个数量级。
    """
    soup = make_soup(html)
    root = soup.body or soup
    lines: List[str] = []
    used = 0
    nodes = 0

    def emit(line: str, depth: int) -> None:
        nonlocal used, nodes
        if nodes >= max_nodes or used >= max_chars:
            return
        text = "  " * min(depth, _MAX_DEPTH) + line
        if used + len(text) > max_chars:
            return
        lines.append(text)
        used += len(text) + 1
        nodes += 1

    def walk(parent: Any, depth: int) -> None:
        if nodes >= max_nodes or used >= max_chars:
            return
        children = [
            child
            for child in parent.children
            if getattr(child, "name", None) and child.name not in _SKIP_TAGS
        ]
        index = 0
        while index < len(children):
            node = children[index]
            signature = _signature(node)
            end = index + 1
            while end < len(children) and _signature(children[end]) == signature:
                end += 1
            repeat = end - index
            emit(_describe(node), depth)
            walk(node, depth + 1)
            if repeat > 3:
                emit(f"…（同类节点 {repeat} 个，已省略）", depth + 1)
            else:
                for extra in children[index + 1:end]:
                    emit(_describe(extra), depth)
                    walk(extra, depth + 1)
            index = end

    walk(root, 0)
    return "\n".join(lines)


def _field_raw(spec: Any) -> Optional[Dict[str, str]]:
    if isinstance(spec, str):
        selector, attr = spec.strip(), "text"
    elif isinstance(spec, dict):
        selector = str(spec.get("selector") or "").strip()
        attr = str(spec.get("attr") or "text").strip() or "text"
    else:
        return None
    if not selector:
        return None
    return {"selector": selector, "attr": attr}


def validate_suggestion(
    html: str,
    suggestion: Any,
    base_url: str,
    *,
    url: str = "",
    show: int = 3,
) -> RuleSuggestion:
    """用真实页面校验模型给的选择器，返回命中数与字段填充数。"""
    report = RuleSuggestion(url=url or base_url)
    if not isinstance(suggestion, dict):
        report.error = "模型没有返回可用的规则"
        return report
    report.container = str(suggestion.get("container") or "").strip()
    report.notes = str(suggestion.get("notes") or "")[:300]
    raw_fields = suggestion.get("fields")
    if isinstance(raw_fields, dict):
        for name, spec in raw_fields.items():
            cleaned = _field_raw(spec)
            if cleaned is not None:
                report.fields[str(name)] = cleaned
    if not report.container:
        report.error = "模型没有给出 container"
        return report
    if not report.fields:
        report.error = "模型没有给出字段选择器"
        return report

    try:
        rule = ListRule.parse(
            {"container": report.container, "fields": dict(report.fields)},
            "建议规则",
        )
    except ConfigError as exc:
        report.error = f"选择器不合法：{exc}"
        return report

    next_rule: Optional[NextRule] = None
    next_raw = suggestion.get("next")
    if isinstance(next_raw, dict):
        next_selector = str(next_raw.get("selector") or "").strip()
        next_attr = str(next_raw.get("attr") or "href").strip() or "href"
    else:
        next_selector = str(next_raw or "").strip()
        next_attr = "href"
    if next_selector:
        try:
            next_rule = NextRule.parse(
                {"selector": next_selector, "attr": next_attr}, "建议规则.next"
            )
            report.next_rule = {"selector": next_rule.selector, "attr": next_rule.attr}
        except ConfigError as exc:
            report.rejected.append(f"next：{exc}")

    site = SiteConfig(
        key="suggest",
        name="suggest",
        start_urls=[base_url],
        list_rule=rule,
        output="data/suggest",
        next_rule=next_rule,
    )
    soup = make_soup(html)
    items = extract_items(soup, site, base_url)
    report.hits = len(items)
    for name in rule.fields:
        report.fill[name] = sum(
            1 for item in items if not _is_empty(item.get(name))
        )
    report.samples = items[:max(0, int(show))]
    report.next_url = find_next_url(soup, base_url, next_rule) or ""
    return report


def _is_empty(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    if isinstance(value, (list, tuple, dict)):
        return len(value) == 0
    return False


def _field_yaml(spec: Dict[str, str]) -> Any:
    selector = str(spec.get("selector") or "")
    attr = str(spec.get("attr") or "text")
    if attr == "text":
        return selector
    return {"selector": selector, "attr": attr}


def format_yaml(
    key: str,
    url: str,
    report: RuleSuggestion,
    *,
    name: str = "",
) -> str:
    """生成可直接粘进 sites.yaml 的站点片段（只写建议，不自动应用）。"""
    block: Dict[str, Any] = {
        "name": name or key,
        "start_urls": [url],
        "list": {
            "container": report.container,
            "fields": {
                field_name: _field_yaml(spec)
                for field_name, spec in report.fields.items()
            },
        },
    }
    if report.next_rule:
        block["next"] = dict(report.next_rule)
    return yaml.safe_dump(
        {key: block}, allow_unicode=True, sort_keys=False, default_flow_style=False
    )
