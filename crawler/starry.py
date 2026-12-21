"""Local desktop bridge. The renderer can submit operations, never paths or commands."""
from __future__ import annotations

import json
import os
import secrets
import subprocess
import sys
import tempfile
from pathlib import Path

from . import missions as m
from .desk_ai import run_request
from .discovery import Edition, Record


class Station:
    def __init__(self, home, bundle):
        self.analysis = None
        self.lib = m.Library(home / "ResearchData" / "missions.sqlite3")
        self.sample = bundle / "assets" / "demo" / "quotes.html"
        self.pending = None

    @staticmethod
    def row(record, name):
        return {"title": record.title[:160], "source": name[:100], "date": record.date[:32],
                "detail": m.describe(record)[:900], "link": record.link[:1024]}

    def handle(self, msg, progress=lambda stage: None):
        op = msg["op"]
        if op == "topics":
            return {"topics": list(dict.fromkeys(t for _, t, _, _ in self.lib.list()))}
        if op == "discard":
            if self.analysis and msg.get("token") == self.analysis[0]:
                self.analysis = None
            return {}
        if op == "prepare":
            self.analysis = None
            docs = self.lib.documents(m.topic_name(msg["topic"]))
            hits = m.retrieve(docs, msg.get("query", "")[:256], 8)
            req = m.research_request(msg["profile"], msg["endpoint"], msg["model"],
                                     msg["key"], msg["question"], hits)
            token = secrets.token_hex(16)
            self.analysis = token, req, len(hits)
            preview = req.confirm_text if req.profile == "cloud" else (
                f"本机服务　{req.destination}\n模型　{req.model}\n\n{req.text}")
            return {"token": token, "preview": preview}
        if op == "answer":
            if not self.analysis or msg.get("approved") is not True or msg.get("token") != self.analysis[0]:
                raise ValueError("请重新预览并确认本次发送。")
            _, req, count = self.analysis
            self.analysis = None
            try:
                text = run_request(req, approved=True)
            except Exception:
                raise ValueError("模型请求失败，请检查服务地址、模型名和认证信息。") from None
            if not m.valid_answer(text.split("\n\n本次依据\n")[0], count):
                raise ValueError("回答缺少有效的逐行引用，请调整问题后重新预览。")
            return {"text": text}
        if op == "search":
            docs = self.lib.documents(m.topic_name(msg["topic"]))
            hits = m.retrieve(docs, msg.get("query", "")[:256], 48)
            history = []
            for d in docs:
                delta = m.changes(d.previous, d.edition)
                history.append({"source": d.checked or "未检查", "date": d.edition.name,
                                "title": f"{len(delta)} 项变化" if d.previous else "首次收录",
                                "detail": "\n".join(delta[:12]) or "暂无变化记录", "link": ""})
            return {"history": history, "rows": [self.row(h.row, h.doc.edition.name) for h in hits],
                    "count": sum(len(d.edition.rows) for d in docs), "sources": len(docs)}
        if op == "save" and self.pending:
            ed, recipe = self.pending
            self.lib.save(msg["topic"], ed, recipe)
            self.pending = None
            progress("save")
            return {"count": len(ed.rows)}
        if op not in ("trial", "demo"):
            raise ValueError("请先试跑公开网址。")
        self.pending = None
        progress("request")
        if op == "demo":
            from .parser import make_soup
            html = self.sample.read_text(encoding="utf8")
            progress("extract")
            rows = tuple(Record("", el.select_one(".text").get_text(strip=True),
                                el.select_one(".author").get_text(strip=True),
                                summary=" · ".join(t.get_text(strip=True) for t in el.select(".tag")))
                         for el in make_soup(html).select(".quote"))
            progress("dedup")
            unique = tuple(dict.fromkeys(rows))
            ed = Edition("news", "离线样本", "quotes.html", unique, len(rows)-len(unique))
            note = "离线样本  /  .quote  /  正文、作者、标签"
        else:
            url, demand = msg.get("url", ""), msg.get("demand", "")
            if len(url) > 2048 or len(demand) > 512:
                raise ValueError("网址或需求过长。")
            ed, recipe, note = m.trial(url, demand, on_extract=lambda: progress("extract"),
                                       on_dedup=lambda: progress("dedup"))
            self.pending = ed, recipe
        progress("preview")
        return {"count": len(ed.rows), "duplicates": ed.removed, "note": note[:256],
                "rows": [self.row(r, r.source) for r in ed.rows[:50]]}


def panel_message(msg):
    panel = msg["panel"]
    if panel not in ("reader", "collector", "research", "assistant"):
        raise ValueError("未识别的工作区。")
    return {"panel": panel, "topic": str(msg.get("topic", ""))[:80], "query": str(msg.get("query", ""))[:256]}


class Workbench:
    """Keep navigation private to the current desktop session."""

    def __init__(self, home):
        self.home = home
        self.child = None

    def open(self, msg):
        route = panel_message(msg)
        if self.child is None or self.child.poll() is not None:
            cmd = [sys.executable]
            if not getattr(sys, "frozen", False):
                cmd.append(str(self.home / "launcher_gui.py"))
            env = dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1")
            self.child = subprocess.Popen(
                [*cmd, "--classic", "--station-input"], cwd=self.home, env=env,
                stdin=subprocess.PIPE, text=True, encoding="utf8",
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.child.stdin.write(json.dumps(route, ensure_ascii=True) + "\n")
        self.child.stdin.flush()


def run(home, host, proof=False):
    """Private anonymous pipes only. The renderer gets no filesystem or shell access."""
    scratch = tempfile.TemporaryDirectory() if proof else None
    station = Station(Path(scratch.name) if scratch else home, Path(getattr(sys, "_MEIPASS", home)))
    if proof:
        station.lib.save("星际通信 · 本机测试", Edition("news", "采集文摘", "演示通讯",
                         tuple(Record("2026-12", name, "测试样例") for name in
                               ("高海拔天线阵列调试", "深空观测站信号记录", "多频段接收机对照"))))
    desktop = Workbench(home)
    child = subprocess.Popen([str(host), *(["--proof"] if proof else [])], cwd=host.parent,
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8")

    def reply(data):
        child.stdin.write(json.dumps(data, ensure_ascii=True) + "\n")
        child.stdin.flush()

    try:
        for line in child.stdout:
            ident = None
            try:
                msg = json.loads(line)
                ident = msg["id"]
                if msg["op"] == "open":
                    desktop.open(msg)
                    result = {}
                else:
                    result = station.handle(msg, lambda phase: reply({"id": ident, "phase": phase}))
                reply({"id": ident, "result": result})
            except ValueError as exc:
                reply({"id": ident, "error": str(exc)[:180]})
            except Exception:
                reply({"id": ident, "error": "读取失败，请检查网址、访问许可或本机资料库。"})
    except (BrokenPipeError, OSError):
        pass
    finally:
        child.stdin.close()
        child.stdout.close()
        if scratch:
            scratch.cleanup()
    return child.wait()
