"""Selector picking shared by all desktop entry points, without a UI runtime."""
from __future__ import annotations

import json
import queue
import threading
import time
from dataclasses import dataclass

from .cdp import BrowserError, BrowserTimeout, CDPBrowser

BG, TEXT, ACCENT = "#f4f4f0", "#191c1f", "#ffde00"
CARD, BORDER_SOFT = "#ffffff", "#bcc1c3"
FAMILY, MONO = "Microsoft YaHei UI", "Consolas"

DEFAULT_TIMEOUT = 900.0  # 点选窗口最长挂 15 分钟，避免忘关后浏览器一直占着

def _rgba(color: str, alpha: float) -> str:
    raw = color.lstrip("#")
    red, green, blue = (int(raw[index:index + 2], 16) for index in (0, 2, 4))
    return "rgba(%d,%d,%d,%s)" % (red, green, blue, alpha)


def _themed_picker_js(source: str) -> str:
    """把点选脚本里的主题占位符换成当前进程的色值与字体。"""
    return (
        source.replace("__THEME_BG__", BG)
        .replace("__THEME_TEXT__", TEXT)
        .replace("__THEME_ACCENT__", ACCENT)
        .replace("__THEME_ACCENT_SOFT__", _rgba(ACCENT, 0.12))
        .replace("__THEME_CARD__", CARD)
        .replace("__THEME_BORDER__", BORDER_SOFT)
        .replace("__THEME_FAMILY__", FAMILY)
        .replace("__THEME_MONO__", MONO)
    )



PICKER_JS = r"""
(function () {
  if (window.__crawlerPickerInstalled) { return; }
  window.__crawlerPickerInstalled = true;

  var CONTAINER = __CONTAINER__;
  var MODE = __MODE__;
  var STATE_CLASSES = ['active', 'selected', 'hover', 'focus', 'open', 'expanded',
                       'disabled', 'hidden', 'show', 'visible', 'current', 'checked',
                       'highlight', 'loaded', 'ready'];

  function stableClass(name) {
    if (!name || name.length > 40) { return false; }
    if (!/^[A-Za-z][\w-]*$/.test(name)) { return false; }
    if (/\d{3,}/.test(name)) { return false; }
    if (/^(css|sc|jsx|emotion|svelte|styled|ng|v)-/.test(name)) { return false; }
    if (name.charAt(0) === '_') { return false; }
    if (STATE_CLASSES.indexOf(name) >= 0) { return false; }
    return true;
  }

  function stableId(id) {
    return !!id && /^[A-Za-z][\w-]{0,39}$/.test(id) && !/\d{3,}/.test(id);
  }

  function segment(el) {
    var tag = el.tagName.toLowerCase();
    if (stableId(el.id)) { return tag + '#' + CSS.escape(el.id); }
    var classes = [];
    for (var i = 0; i < el.classList.length && classes.length < 2; i++) {
      if (stableClass(el.classList[i])) { classes.push(el.classList[i]); }
    }
    if (classes.length) {
      return tag + '.' + classes.map(function (c) { return CSS.escape(c); }).join('.');
    }
    return tag;
  }

  function countIn(sel, root) {
    try { return root.querySelectorAll(sel).length; } catch (e) { return -1; }
  }

  // 从 el 往上拼到 root（不含 root），同级同名元素多于一个时补 :nth-of-type
  function pathTo(el, root) {
    var parts = [];
    var node = el;
    while (node && node.nodeType === 1) {
      if (node === root) { break; }
      var seg = segment(node);
      var parent = node.parentElement;
      if (parent) {
        var same = [];
        for (var i = 0; i < parent.children.length; i++) {
          if (parent.children[i].tagName === node.tagName) { same.push(parent.children[i]); }
        }
        var hits = same.filter(function (x) {
          try { return x.matches(seg); } catch (e) { return false; }
        });
        if (hits.length > 1) {
          seg += ':nth-of-type(' + (same.indexOf(node) + 1) + ')';
        }
      }
      parts.unshift(seg);
      if (node === document.documentElement) { break; }
      node = parent;
    }
    // 只要还能保持唯一，就去掉多余的祖先：选择器越短越好维护
    while (parts.length > 1) {
      var shorter = parts.slice(1).join(' > ');
      if (countIn(shorter, root) === 1) { parts.shift(); } else { break; }
    }
    return parts.join(' > ');
  }

  function describe(el) {
    var absolute = pathTo(el, document);
    // 容器要的是「能匹配所有列表项」的写法：从点击处往上找最外层、重复出现的块，
    // 这样点列表里的文字也能拿到整行的选择器，而不是文字自己的选择器。
    var patternCount = 0;
    var patternFound = false;
    if (MODE === 'pattern') {
      var walk = el;
      for (var level = 0; level < 5 && walk && walk.nodeType === 1; level++) {
        if (walk === document.body || walk === document.documentElement) { break; }
        var candidate = segment(walk);
        var hits = countIn(candidate, document);
        if (hits >= 2) { absolute = candidate; patternCount = hits; patternFound = true; }
        walk = walk.parentElement;
      }
      // 点在空白处或只出现一次的元素上，不是列表容器，交给界面提示重新点
      if (!patternFound) {
        return {
          selector: '',
          warning: 'no_pattern',
          absolute: '',
          relative: '',
          count: 0,
          tag: el.tagName.toLowerCase(),
          sample: '',
          in_iframe: window.top !== window.self
        };
      }
    }
    var relative = '';
    var containers = [];
    if (CONTAINER) {
      var scope = null;
      try { scope = el.closest(CONTAINER); } catch (e) { scope = null; }
      if (scope && scope !== el) {
        var candidate = pathTo(el, scope);
        if (candidate && countIn(candidate, scope) === 1) {
          try { containers = document.querySelectorAll(CONTAINER); } catch (e) {}
          var ok = containers.length > 0;
          for (var i = 0; i < containers.length && i < 8 && ok; i++) {
            if (countIn(candidate, containers[i]) < 1) { ok = false; }
          }
          if (ok) { relative = candidate; }
        }
      }
    }
    var count = patternCount || countIn(absolute, document);
    if (relative && containers.length) {
      var total = 0;
      for (var j = 0; j < containers.length; j++) { total += countIn(relative, containers[j]); }
      if (total > 0) { count = total; }
    }
    var tag = el.tagName.toLowerCase();
    var text = '';
    if (tag === 'a') { text = el.getAttribute('href') || ''; }
    if (!text && (tag === 'img' || tag === 'source')) {
      text = el.getAttribute('src') || el.getAttribute('data-src') || '';
    }
    if (!text) { text = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim(); }
    return {
      selector: relative || absolute,
      absolute: absolute,
      relative: relative,
      count: Math.max(count, 0),
      tag: tag,
      sample: text.slice(0, 80),
      in_iframe: window.top !== window.self
    };
  }

  var style = document.createElement('style');
  // 配色跟界面主题保持一致：石墨底、酸柠檬信息色；色值在注入前替换
  style.textContent = [
    '#__crawler_pick_bar{position:fixed;left:0;right:0;top:0;z-index:2147483647;',
    'background:__THEME_BG__;color:__THEME_TEXT__;font:13px/1.7 "__THEME_FAMILY__",system-ui,sans-serif;',
    'padding:7px 14px;border-bottom:1px solid __THEME_ACCENT__;pointer-events:none;}',
    '#__crawler_pick_bar b{color:__THEME_ACCENT__;margin-right:10px;letter-spacing:.08em;}',
    '#__crawler_pick_box{position:fixed;z-index:2147483646;border:1px solid __THEME_ACCENT__;',
    'background:__THEME_ACCENT_SOFT__;pointer-events:none;display:none;}',
    '#__crawler_pick_tip{position:fixed;z-index:2147483647;background:__THEME_CARD__;color:__THEME_TEXT__;',
    'border:1px solid __THEME_BORDER__;font:12px/1.5 "__THEME_MONO__",Consolas,monospace;padding:3px 8px;',
    'pointer-events:none;display:none;max-width:60vw;overflow:hidden;',
    'text-overflow:ellipsis;white-space:nowrap;}'
  ].join('');

  var bar = null;
  var box = null;
  var tip = null;

  function hide() {
    if (box) { box.style.display = 'none'; }
    if (tip) { tip.style.display = 'none'; }
  }

  function onMove(e) {
    var el = e.target;
    if (!box || !(el instanceof Element) || el.id === '__crawler_pick_bar') { hide(); return; }
    var r = el.getBoundingClientRect();
    box.style.display = 'block';
    box.style.left = r.left + 'px';
    box.style.top = r.top + 'px';
    box.style.width = r.width + 'px';
    box.style.height = r.height + 'px';
    tip.style.display = 'block';
    tip.textContent = segment(el);
    tip.style.left = Math.max(4, Math.min(r.left, window.innerWidth - 360)) + 'px';
    tip.style.top = (r.top > 26 ? r.top - 24 : r.bottom + 4) + 'px';
  }

  function onClick(e) {
    if (e.target && e.target.id === '__crawler_pick_bar') { return; }
    e.preventDefault();
    e.stopPropagation();
    if (e.stopImmediatePropagation) { e.stopImmediatePropagation(); }
    var el = e.target;
    if (!(el instanceof Element)) { return; }
    var payload;
    try { payload = describe(el); } catch (err) { return; }
    try { window.__crawlerPick(JSON.stringify(payload)); } catch (err) {}
  }

  function onKey(e) {
    if (e.key !== 'Escape') { return; }
    try { window.__crawlerPick(JSON.stringify({ cancelled: true })); } catch (err) {}
  }

  // 初始化脚本在文档刚创建时就执行，此时 documentElement 可能还不存在；
  // 直接 appendChild 会抛异常并让监听器全部失效，所以等 DOM 就绪再挂浮层。
  function boot() {
    if (window.__crawlerPickerMounted) { return; }
    if (!document.documentElement) { setTimeout(boot, 30); return; }
    // iframe 里的元素选择器在主页面不生效，不在这里挂浮层
    if (window.top !== window.self) { return; }
    window.__crawlerPickerMounted = true;

    document.documentElement.appendChild(style);

    bar = document.createElement('div');
    bar.id = '__crawler_pick_bar';
    bar.innerHTML = '<b>点选模式</b>点击页面元素生成选择器 · Esc 退出 · 可直接在地址栏换页';
    document.documentElement.appendChild(bar);

    box = document.createElement('div');
    box.id = '__crawler_pick_box';
    document.documentElement.appendChild(box);

    tip = document.createElement('div');
    tip.id = '__crawler_pick_tip';
    document.documentElement.appendChild(tip);

    document.addEventListener('mousemove', onMove, true);
    document.addEventListener('click', onClick, true);
    document.addEventListener('auxclick', onClick, true);
    document.addEventListener('keydown', onKey, true);
    window.addEventListener('scroll', hide, true);
  }

  boot();
})();
"""


class PickerError(RuntimeError):
    """点选前置条件不满足（缺依赖 / 浏览器起不来），消息直接展示给用户。"""


@dataclass
class PickResult:
    selector: str = ""
    absolute: str = ""
    relative: str = ""
    count: int = 0
    tag: str = ""
    sample: str = ""
    in_iframe: bool = False


def _decode_binding(payload: str) -> dict:
    try:
        data = json.loads(payload)
    except (TypeError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def run_picker(
    url: str,
    container: str,
    sink: "queue.Queue[tuple]",
    cancel: threading.Event,
    timeout: float = DEFAULT_TIMEOUT,
    mode: str = "unique",
) -> None:
    """在后台线程里跑完整的点选会话；结果通过 sink 队列交给界面线程。

    消息类型：
    * ``("ready", None)``      页面已打开
    * ``("pick", dict)``       点到了一个元素（可能多次）
    * ``("cancel_button", None)`` 页面里的 Esc
    * ``("closed", reason)``   浏览器被用户关掉
    * ``("timeout", None)``    超时
    * ``("error", message)``   启动 / 打开失败
    """
    browser = CDPBrowser(headless=False, width=1360, height=900, timeout=30.0)
    try:
        browser.start()
    except BrowserError as exc:
        raise PickerError(
            "没能启动浏览器。\n\n"
            "点选需要系统安装 Microsoft Edge 或 Google Chrome"
            "（Windows 11 自带 Edge），也可以用环境变量 "
            "WEBCRAWLER_BROWSER 指定浏览器路径。\n\n"
            f"详细原因：{exc}"
        ) from exc

    try:
        assert browser.session is not None

        def on_binding(params: dict) -> None:
            if params.get("name") != "__crawlerPick":
                return
            payload = _decode_binding(str(params.get("payload") or ""))
            if payload.get("cancelled"):
                sink.put(("cancel_button", None))
            elif payload:
                sink.put(("pick", payload))

        browser.session.on("Runtime.bindingCalled", on_binding)
        browser.add_binding("__crawlerPick")
        browser.add_init_script(
            _themed_picker_js(
                PICKER_JS.replace("__CONTAINER__", json.dumps(container or "")).replace(
                    "__MODE__", json.dumps(mode)
                )
            )
        )

        try:
            browser.navigate(url, wait_until="domcontentloaded", timeout=45.0)
        except BrowserTimeout:
            # 页面慢但结构已经能点了，不必因此中断
            pass
        except BrowserError as exc:
            sink.put(("error", f"打开页面失败：{exc}"))
            return

        sink.put(("ready", None))
        deadline = time.time() + timeout
        while not cancel.is_set() and time.time() < deadline:
            if not browser.is_alive():
                sink.put(("closed", "浏览器已关闭"))
                return
            try:
                browser.session.pump(0.2)
            except BrowserError:
                sink.put(("closed", "浏览器已关闭"))
                return
        if cancel.is_set():
            sink.put(("closed", ""))
        else:
            sink.put(("timeout", None))
    finally:
        browser.close()
