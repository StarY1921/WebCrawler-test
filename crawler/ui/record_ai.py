"""AI 读一条：只读快照、每次确认外部目的和内容，关闭即清理凭据。"""
from __future__ import annotations

import queue
import threading
import tkinter as tk
from tkinter import messagebox, ttk

from ..desk_ai import make_request, run_request
from ..llm_client import DEFAULT_LOCAL_BASE_URL, DEFAULT_LOCAL_MODEL
from .discovery import _Action
from .sunset import ACCENT, dress_caption
from .sunset import (INK, LINE, PAGE, PAPER, QUIET, SIGNAL as ACTION,
                     SIGNAL_HOVER as ACTION_HOVER, SIGNAL_TEXT as ACTION_TEXT)
from .workers import start_worker


class RecordAI(tk.Toplevel):
    def __init__(self, desk, record, preferences, *, hits=(), on_answer=None):
        super().__init__(desk)
        self.hits, self.on_answer = tuple(hits), on_answer
        title = "专题问答" if hits else "AI 读一条"
        self.title("星 STARRY · " + title)
        self.configure(bg=PAPER)
        self.transient(desk.winfo_toplevel())
        dress_caption(self)
        self.bind("<Map>", lambda e: dress_caption(self) if e.widget is self else None, add="+")
        self.geometry("740x610")
        self.minsize(650, 540)
        self.rowconfigure(6, weight=1)
        self.columnconfigure(1, weight=1)
        self.record = record
        self.preferences = preferences
        self.mode = tk.StringVar(self, value=preferences.get("mode", "off"))
        self.endpoint = tk.StringVar(self)
        self.model = tk.StringVar(self)
        self.key = tk.StringVar(self)
        self.question = tk.StringVar(self, value="逐条比较各来源，注明分歧与证据编号。" if hits else "简述这条记录，哪些结论还不能确定？")
        self.status = tk.StringVar(self)
        self.job = None
        self._closed = False
        self._events = queue.Queue()
        self._body, self._small = desk._font(14), desk._font(13)
        self._modes = []
        top = tk.Frame(self, bg=PAPER)
        top.grid(row=0, column=0, columnspan=2, sticky="ew", padx=18, pady=(14, 8))
        tk.Label(top, text=title, font=desk._font(18, True), fg=INK, bg=PAPER).pack(side="left", padx=(0, 22))
        for title, value in (("关闭", "off"), ("本机", "local"), ("外部 API", "cloud")):
            btn = tk.Radiobutton(top, text=title, variable=self.mode, value=value, font=self._body,
                                 fg=INK, bg=PAPER, activebackground=PAPER, activeforeground=ACCENT,
                                 selectcolor=PAGE, disabledforeground=QUIET, command=self._switch)
            btn.pack(side="left", padx=4)
            self._modes.append(btn)
        self.inputs = []
        for i, (label, var) in enumerate((("服务地址", self.endpoint), ("模型名", self.model),
                                          ("密钥", self.key), ("问题", self.question)), 1):
            tk.Label(self, text=label, bg=PAPER, fg=QUIET, font=self._small).grid(row=i, column=0, padx=(20, 10))
            field = tk.Entry(self, font=self._body, bg=PAGE, fg=INK, relief="flat", textvariable=var,
                             highlightthickness=1, highlightbackground=LINE, highlightcolor=ACCENT, bd=4,
                             disabledbackground=PAPER, disabledforeground=QUIET, insertbackground=INK)
            if var is self.key:
                field.configure(show="•", exportselection=False)
            field.grid(row=i, column=1, sticky="ew", padx=(0, 20), pady=4)
            self.inputs.append(field)
        info = tk.Label(self, textvariable=self.status, bg=PAPER, fg=QUIET, anchor="w", justify="left",
                        font=self._small, wraplength=585)
        info.grid(row=5, column=0, columnspan=2, sticky="ew", padx=20, pady=5)
        self.content = tk.Text(self, bg=PAGE, fg=INK, font=self._body, bd=0, padx=14, pady=12,
                               wrap="char", spacing2=4, height=4, width=12, state="disabled")
        self.content.grid(row=6, column=0, columnspan=2, sticky="nsew", padx=(20, 35))
        scroll = ttk.Scrollbar(self, command=self.content.yview, style="Dark.Vertical.TScrollbar")
        scroll.grid(row=6, column=1, sticky="nse", padx=(0, 20))
        self.content.configure(yscrollcommand=scroll.set)
        bottom = tk.Frame(self, bg=PAPER)
        bottom.grid(row=7, column=0, columnspan=2, sticky="ew", padx=20, pady=14)
        _Action(bottom, "关闭窗口", self.close, self._body).pack(side="left")
        self.ask_btn = _Action(bottom, "分析所选", lambda: self.send(False), self._body, fill=ACTION, ink=ACTION_TEXT,
                               hover=ACTION_HOVER)
        self.ask_btn.pack(side="right")
        self.probe_btn = _Action(bottom, "测试连接", lambda: self.send(True), self._body, line=LINE)
        self.probe_btn.pack(side="right", padx=8)
        self.endpoint.trace_add("write", lambda *_: self.key.set(""))
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.bind("<Escape>", lambda e: self.close())
        self._switch()
        self.grab_set()

    def _switch(self):
        mode = self.mode.get()
        defaults = (DEFAULT_LOCAL_BASE_URL, DEFAULT_LOCAL_MODEL) if mode == "local" else ("", "")
        endpoint, model = self.preferences.get(mode, defaults)
        self.endpoint.set(endpoint)
        self.model.set(model)
        self._enable(True)
        self.status.set({"off": "默认关闭。选择本机或外部的 OpenAI 兼容聊天接口，普通搜索不依赖 AI。",
                         "local": "仅访问本机回环地址。请先启动服务并填写实际模型名；密钥可留空。",
                         "cloud": "仅支持 HTTPS。每次请求发送前须确认，密钥在关闭窗口或更改地址时清空。"}[mode])
        if self.hits:
            from ..missions import describe
            self._display("逐行标注证据编号。发送前请核对以下片段。\n\n" + "\n\n".join(
                f"[{i}] {h.source}\n{h.row.date} {h.row.title[:100]}  {describe(h.row)[:260]}"
                for i, h in enumerate(self.hits, 1)))
        elif self.record is None:
            self._display("AI 目前已关闭。选择本机或外部 API 后可以测试连接。"
                          if mode == "off" else "要分析资料，请先在数据或新闻标签页中选择一条记录。")
        else:
            row = self.record
            snippet = row.summary[:360] if row.value is None else f"{row.value} {row.unit}"
            self._display(f"所选记录 · 仅此一条\n\n{row.date}   {row.title[:120]}\n{snippet}\n\n"
                          "只附上问题和以上片段。不附目录、链接、文件名、历史或其他记录。")

    def _enable(self, state):
        for btn in self._modes:
            btn.configure(state="normal" if state else "disabled")
        enabled = state and self.mode.get() != "off"
        for field in self.inputs:
            field.configure(state="normal" if enabled else "disabled")
        self.ask_btn.enable(enabled and self.record is not None)
        self.probe_btn.enable(enabled)

    def _display(self, text):
        self.content.configure(state="normal")
        self.content.delete("1.0", "end")
        self.content.insert("1.0", text)
        self.content.configure(state="disabled")

    def send(self, test):
        if self.job is not None:
            return
        try:
            args = self.mode.get(), self.endpoint.get(), self.model.get(), self.key.get()
            self.sent_question, self.testing = self.question.get(), test
            if self.hits and not test:
                from ..missions import research_request
                req = research_request(*args, self.sent_question, self.hits)
            else:
                req = make_request(*args, question=self.sent_question, record=self.record, test=test)
        except ValueError as e:
            self.status.set(str(e))
            return
        approved = False
        if req.profile == "cloud":
            approved = messagebox.askyesno("确认此次外部请求", req.confirm_text, parent=self, default="no")
            if not approved:
                self.status.set("已取消，本次未发送。")
                return
        self.preferences[req.profile] = (req.endpoint, req.model)
        self._enable(False)
        self.status.set("正在测试连接…" if test else "正在分析所选证据…")
        mailbox = self._events

        def worker():
            try:
                mailbox.put((run_request(req, approved=approved), True))
            except ValueError as e:
                mailbox.put((str(e), False))
            except Exception:
                mailbox.put(("服务未响应，当前资料和检索仍可使用。", False))

        start_worker(threading.Thread(target=worker, daemon=True))
        self.job = self.after(80, self._poll)

    def _poll(self):
        if self._closed:
            return
        try:
            result, success = self._events.get_nowait()
        except queue.Empty:
            self.job = self.after(80, self._poll)
            return
        self.job = None
        self._enable(True)
        self.status.set("已收到回复。模型可能出错，请核对原记录。" if success else "请求失败，原资料保留。")
        if success and self.hits and not self.testing:
            from ..missions import valid_answer
            body = result.rsplit("\n\n本次依据\n", 1)[0]
            if not valid_answer(body, len(self.hits)):
                self.status.set("引用缺失或越界，本次回答未加入简报。请要求每行附 [编号]。")
            elif self.on_answer:
                self.on_answer(body, self.sent_question)
        self._display(result)

    def close(self):
        self.preferences["mode"] = self.mode.get()
        self._closed = True
        self.key.set("")
        if self.job is not None:
            self.after_cancel(self.job)
        self.destroy()
